"""Single-worker FIFO processing queue.

Jobs run one at a time (8 GB RAM / 4 GB VRAM cannot run two separations in
parallel). The queue's source of truth is the database: on startup, songs left
in 'queued' or 'processing' state (e.g. after a crash) are re-enqueued.
"""
from __future__ import annotations

import json
import logging
import queue
import subprocess
import sys
import threading
import time

import psutil

from . import config, db, storage

log = logging.getLogger("trackroom.worker")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Worker:
    def __init__(self) -> None:
        self.q: "queue.Queue[str]" = queue.Queue()
        self.current: str | None = None
        self.proc: subprocess.Popen | None = None
        self.device = "cpu"
        self._cancelled: set[str] = set()
        threading.Thread(target=self._loop, daemon=True, name="separation-worker").start()

    def recover(self) -> None:
        """Re-enqueue jobs interrupted by a crash or shutdown."""
        for s in db.songs_with_status("queued", "processing"):
            db.update_song(s["id"], status="queued", stage=None, progress=0)
            self.q.put(s["id"])

    def enqueue(self, song_id: str) -> None:
        self._cancelled.discard(song_id)
        self.q.put(song_id)

    def cancel(self, song_id: str, wait: float = 0) -> None:
        """Stop a song's job: kills the pipeline process *and its children*
        (FFmpeg), optionally waiting until they are gone (needed before deleting
        the song's files on Windows)."""
        self._cancelled.add(song_id)
        proc = self.proc
        if self.current != song_id or not proc or proc.poll() is not None:
            return
        try:
            parent = psutil.Process(proc.pid)
            family = parent.children(recursive=True) + [parent]
        except psutil.NoSuchProcess:
            return
        for p in family:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
        if wait:
            psutil.wait_procs(family, timeout=wait)

    def position(self, song_id: str) -> int | None:
        try:
            items = list(self.q.queue)
        except Exception:
            return None
        return items.index(song_id) + 1 if song_id in items else None

    def _loop(self) -> None:
        while True:
            song_id = self.q.get()
            if song_id in self._cancelled:
                continue
            song = db.get_song(song_id)
            if song is None or song["status"] not in ("queued", "processing"):
                continue
            try:
                self._run(song)
            except Exception as exc:  # never let the worker thread die
                log.exception("job failed")
                if db.get_song(song_id):
                    db.update_song(song_id, status="error", stage=None, error=str(exc))
            finally:
                self.current, self.proc = None, None

    RETRY_DELAY_S = 20

    @staticmethod
    def _retryable(out: dict) -> bool:
        """Crashes and out-of-memory failures are often transient on a busy PC."""
        msg = (out["error"] or "") + " " + out["err_tail"]
        if out["error"] is None and out["code"] != 0:
            return True  # hard crash (e.g. access violation) without a Python error
        return any(k in msg for k in ("MemoryError", "out of memory", "Unable to allocate"))

    def _spawn(self, sid: str, args: list[str]) -> dict:
        """Run one pipeline process; apply progress messages; collect the outcome."""
        cmd = [sys.executable, "-u", "-m", "app.pipeline", sid, *args]
        self.proc = subprocess.Popen(
            cmd, cwd=str(config.ROOT_DIR / "backend"), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW,
        )
        # Drain stderr on a thread so a full pipe can never block the child.
        err_lines: list[str] = []
        assert self.proc.stderr is not None and self.proc.stdout is not None
        t = threading.Thread(target=lambda: err_lines.extend(self.proc.stderr), daemon=True)  # type: ignore[union-attr]
        t.start()
        out: dict = {"separated": None, "result": None, "error": None, "code": 0, "err_tail": "", "deleted": False}
        for line in self.proc.stdout:
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if db.get_song(sid) is None:  # deleted while processing
                self.proc.kill()
                out["deleted"] = True
                break
            kind = msg.get("type")
            if kind == "progress":
                db.update_song(sid, stage=msg["stage"], progress=msg["progress"])
            elif kind == "device":
                db.update_song(sid, device=msg["device"])
            elif kind in ("separated", "result"):
                out[kind] = msg
            elif kind == "error":
                out["error"] = msg.get("message")
                log.error("pipeline error for %s: %s\n%s", sid, out["error"], msg.get("trace", ""))
        out["code"] = self.proc.wait()
        t.join(timeout=5)
        out["err_tail"] = " ".join(l.strip() for l in err_lines[-3:])
        return out

    def _run(self, song: dict) -> None:
        sid = song["id"]
        self.current = sid
        db.update_song(sid, status="processing", stage="prepare", progress=0, error=None)
        separated: dict | None = None
        for attempt in (1, 2):
            if separated is None:
                out = self._spawn(sid, [song["model"], self.device])
                separated = out["separated"]
            if separated is not None:  # stage 2: analysis (also reused on retry)
                out = self._spawn(sid, ["--analyze", separated["mix"]])
            if out["deleted"] or db.get_song(sid) is None:
                return
            if sid in self._cancelled:
                db.update_song(sid, status="error", stage=None, error="Processamento cancelado pelo usuário.")
                return
            if out["result"]:
                r = out["result"]
                db.update_song(
                    sid, status="done", stage=None, progress=1.0, stems=r["stems"],
                    analysis=r["analysis"], device=separated["device"] if separated else None, error=None,
                )
                storage.write_meta(sid)
                return
            if attempt == 1 and self._retryable(out):
                log.warning("job %s failed (%s); retrying in %ss", sid, out["error"] or out["code"], self.RETRY_DELAY_S)
                db.update_song(sid, stage="retry", error=None)
                time.sleep(self.RETRY_DELAY_S)
                continue
            error = out["error"]
            if not error:
                error = f"O processo terminou inesperadamente (código {out['code']}). {out['err_tail']}"
            if self._retryable(out):
                error += (" Falta de memória no Windows mesmo após nova tentativa: feche outros programas "
                          "(navegadores, apps de música) ou aumente o arquivo de paginação, e use \"Tentar novamente\".")
            db.update_song(sid, status="error", stage=None, error=error)
            return

    def status(self) -> dict:
        return {"current": self.current, "queued": self.q.qsize()}
