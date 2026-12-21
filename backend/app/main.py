"""FastAPI application: REST API for the library + static frontend."""
from __future__ import annotations

import hashlib
import json
import time
import re
import os
import logging
import shutil
import subprocess
import threading
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import mixdown
from . import audio_io, config, covers, db, youtube, multitrack, musicbrainz, providers, settings, storage, waveform
from .worker import Worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("trackroom")

worker = Worker()
HARDWARE: dict[str, Any] = {}


HW_CACHE = config.DATA_DIR / "hardware.json"
HW_CACHE_DAYS = 7


def _detect_hardware() -> dict:
    """GPU/CPU info. Detecting it loads PyTorch in a subprocess (~6 s, ~1 GB RAM for a moment),
    so the result is cached for a week instead of redone at every launch."""
    try:
        if time.time() - HW_CACHE.stat().st_mtime < HW_CACHE_DAYS * 86400:
            cached = json.loads(HW_CACHE.read_text(encoding="utf-8"))
            if cached.get("recommended_device"):
                return cached
    except (OSError, ValueError):
        pass
    info = _probe_hardware()
    if "error" not in info:
        try:
            HW_CACHE.write_text(json.dumps(info), encoding="utf-8")
        except OSError:
            pass
    return info


def _probe_hardware() -> dict:
    try:
        out = subprocess.run(
            [sys.executable, "-m", "app.hwinfo"], cwd=str(config.ROOT_DIR / "backend"),
            capture_output=True, text=True, timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return json.loads(out.stdout.strip().splitlines()[-1])
    except Exception as exc:
        log.warning("hardware detection failed: %s", exc)
        return {"cuda_available": False, "recommended_device": "cpu", "error": str(exc)}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init()
    if os.environ.get("TRACKROOM_SKIP_HW"):  # tests: don't spawn torch
        HARDWARE.update(cuda_available=False, recommended_device="cpu")
    else:
        HARDWARE.update(_detect_hardware())
    # TRACKROOM_DEVICE=cpu|cuda overrides the automatic choice.
    worker.device = os.environ.get("TRACKROOM_DEVICE") or HARDWARE.get("recommended_device", "cpu")
    log.info("hardware: %s", HARDWARE)
    worker.recover()
    if not os.environ.get("TRACKROOM_SKIP_HW"):
        threading.Thread(target=_backfill_covers, daemon=True).start()
    yield


def _backfill_covers() -> None:
    """Find covers for songs imported before this feature (one at a time, rate-limited)."""
    for song in db.list_songs():
        if covers.version(song["id"]) is None:
            try:
                covers.ensure(song["id"])
            except Exception:
                log.exception("cover backfill failed for %s", song["id"])


app = FastAPI(title="Track Room", lifespan=lifespan)


# ---------- helpers ----------

def _public(song: dict) -> dict:
    """Shape a DB row for the client."""
    out = {k: song[k] for k in (
        "id", "title", "original_name", "status", "stage", "progress", "error", "model",
        "device", "duration", "stems", "analysis", "mixer_state", "created_at", "updated_at",
        "folder_id", "artist", "album",
    )}
    out["pinned"] = bool(song["pinned"])
    out["cover"] = covers.version(song["id"])
    out["queue_position"] = worker.position(song["id"]) if song["status"] == "queued" else None
    return out


def _get(song_id: str) -> dict:
    song = db.get_song(song_id)
    if song is None:
        raise HTTPException(404, "Música não encontrada.")
    return song


# ---------- API ----------

@app.get("/api/intro")
def intro_page(t: float = 6.0):
    """The opening animation resumed at its final frame (symbol + waves), shown by the app over the
    library while it dissolves in, so the hand-off continues the very same particle scene."""
    from .desktop import splash_html

    html = splash_html().replace("<script>", f"<script>window.__TR_RESUME = {max(0.0, min(60.0, t)):.3f};</script><script>", 1)
    return Response(html, media_type="text/html", headers={"Cache-Control": "no-store"})


@app.get("/api/system")
def system() -> dict:
    return {
        "hardware": HARDWARE,
        "device": worker.device,
        "models": {k: config.MODELS[k] for k in config.OFFERED_MODELS},  # only the best pipeline is offered
        "default_model": config.DEFAULT_MODEL,
        "accepted_extensions": sorted(config.ALLOWED_EXTS),
        "queue": worker.status(),
    }


@app.get("/api/songs")
def list_songs(q: str | None = None, folder: str | None = None) -> list[dict]:
    return [_public(s) for s in db.list_songs(q, folder)]


# ---------- playlists & library order ----------

class PlaylistBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class IdList(BaseModel):
    ids: list[str] = Field(max_length=5000)


@app.get("/api/playlists")
def list_playlists() -> list[dict]:
    return db.list_playlists()


@app.post("/api/playlists", status_code=201)
def create_playlist(body: PlaylistBody) -> dict:
    pid = uuid.uuid4().hex[:12]
    db.insert_folder(pid, body.name.strip())
    return next(p for p in db.list_playlists() if p["id"] == pid)


@app.patch("/api/playlists/{playlist_id}")
def rename_playlist(playlist_id: str, body: PlaylistBody) -> dict:
    if not db.get_folder(playlist_id):
        raise HTTPException(404, "Playlist não encontrada.")
    db.rename_folder(playlist_id, body.name.strip())
    return next(p for p in db.list_playlists() if p["id"] == playlist_id)


@app.delete("/api/playlists/{playlist_id}", status_code=204)
def delete_playlist(playlist_id: str) -> None:
    """Deletes the playlist only; its songs stay in the library."""
    if not db.get_folder(playlist_id):
        raise HTTPException(404, "Playlist não encontrada.")
    db.delete_folder(playlist_id)


@app.put("/api/playlists/{playlist_id}/items")
def set_playlist_items(playlist_id: str, body: IdList) -> dict:
    """Set the playlist's songs and their order (add, remove and reorder in one call)."""
    if not db.get_folder(playlist_id):
        raise HTTPException(404, "Playlist não encontrada.")
    ids = list(dict.fromkeys(body.ids))  # drop duplicates, keep order
    missing = [i for i in ids if not db.get_song(i)]
    if missing:
        raise HTTPException(404, f"Música não encontrada: {missing[0]}")
    db.set_playlist_items(playlist_id, ids)
    return next(p for p in db.list_playlists() if p["id"] == playlist_id)


@app.put("/api/playlists-order")
def set_playlists_order(body: IdList) -> dict:
    db.set_playlist_order(body.ids)
    return {"ok": True}


@app.put("/api/library/order")
def set_library_order(body: IdList) -> dict:
    """Manual order of the library list (drag and drop)."""
    db.set_library_order(list(dict.fromkeys(body.ids)))
    return {"ok": True}


# ---------- folders (legacy API, same storage as playlists) ----------

class FolderBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)


@app.get("/api/folders")
def list_folders() -> list[dict]:
    return db.list_folders()


@app.post("/api/folders", status_code=201)
def create_folder(body: FolderBody) -> dict:
    fid = uuid.uuid4().hex[:12]
    db.insert_folder(fid, body.name.strip())
    return db.get_folder(fid)  # type: ignore[return-value]


@app.patch("/api/folders/{folder_id}")
def rename_folder(folder_id: str, body: FolderBody) -> dict:
    if not db.get_folder(folder_id):
        raise HTTPException(404, "Pasta não encontrada.")
    db.rename_folder(folder_id, body.name.strip())
    return db.get_folder(folder_id)  # type: ignore[return-value]


@app.delete("/api/folders/{folder_id}", status_code=204)
def delete_folder(folder_id: str) -> None:
    """Removes only the folder; its songs go back to the library root."""
    if not db.get_folder(folder_id):
        raise HTTPException(404, "Pasta não encontrada.")
    db.delete_folder(folder_id)


@app.get("/api/songs/{song_id}")
def get_song(song_id: str) -> dict:
    return _public(_get(song_id))


@app.post("/api/songs", status_code=201)
async def import_song(file: UploadFile = File(...), model: str = Form(config.DEFAULT_MODEL)) -> dict:
    name = Path(file.filename or "audio").name
    ext = Path(name).suffix.lower()
    if ext not in config.ALLOWED_EXTS:
        raise HTTPException(415, f"Formato não suportado: '{ext or '?'}'. Aceitos: {', '.join(sorted(config.ALLOWED_EXTS))}")
    if model not in config.MODELS:
        raise HTTPException(400, f"Modelo desconhecido: {model}")

    song_id = uuid.uuid4().hex[:12]
    sdir = storage.song_dir(song_id)
    sdir.mkdir(parents=True)
    dst = sdir / f"original{ext}"
    sha, size = hashlib.sha256(), 0
    try:
        with dst.open("wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > config.MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Arquivo muito grande (limite de 2 GB).")
                sha.update(chunk)
                f.write(chunk)
        if size == 0:
            raise HTTPException(400, "Arquivo vazio.")
        digest = sha.hexdigest()
    except BaseException:
        storage.remove(song_id)
        raise
    return _register(song_id, dst, name, digest, size, model)


def _register(song_id: str, dst: Path, name: str, digest: str, size: int, model: str,
              title: str | None = None, artist: str | None = None) -> dict:
    """Validate a file already saved in the song folder and queue it for separation.
    Removes the folder on any error or when the same audio is already in the library."""
    try:
        existing = db.get_by_hash(digest)
        if existing:
            storage.remove(song_id)
            return {"duplicate": True, "song": _public(existing)}
        try:
            info = audio_io.probe(dst)
        except audio_io.AudioError as exc:
            raise HTTPException(422, str(exc)) from exc
        if not info["has_audio"]:
            raise HTTPException(422, "O arquivo não contém nenhuma faixa de áudio.")
        if not info["duration"] or info["duration"] < 1:
            raise HTTPException(422, "Não foi possível determinar a duração do áudio (arquivo corrompido?).")
        if info["duration"] > config.MAX_DURATION_SECONDS:
            raise HTTPException(422, "Áudio com mais de 1 hora não é suportado.")
    except BaseException:
        storage.remove(song_id)
        raise

    db.insert_song(
        id=song_id, title=(title or Path(name).stem)[:200], original_name=name, original_file=dst.name,
        file_hash=digest, file_size=size, status="queued", progress=0, model=model,
        duration=info["duration"], sample_rate=config.PROC_SAMPLE_RATE, stems=[],
    )
    if artist:
        db.update_song(song_id, artist=artist[:200])
    storage.write_meta(song_id)
    worker.enqueue(song_id)
    covers.ensure_async(song_id)
    return {"duplicate": False, "song": _public(_get(song_id))}


class YouTubeImport(BaseModel):
    url: str = Field(min_length=5, max_length=500)
    title: str | None = Field(None, max_length=200)
    artist: str | None = Field(None, max_length=200)
    model: str = config.DEFAULT_MODEL


@app.post("/api/import/youtube", status_code=201)
def import_youtube(body: YouTubeImport) -> dict:
    """Download the audio of a YouTube video and queue it like an uploaded file."""
    if body.model not in config.MODELS:
        raise HTTPException(400, f"Modelo desconhecido: {body.model}")
    try:
        youtube.video_id(body.url)
    except youtube.YouTubeError as exc:
        raise HTTPException(422, str(exc)) from exc
    song_id = uuid.uuid4().hex[:12]
    sdir = storage.song_dir(song_id)
    sdir.mkdir(parents=True)
    try:
        path, info = youtube.download(body.url, sdir)
        data = path.read_bytes()
    except youtube.YouTubeError as exc:
        storage.remove(song_id)
        raise HTTPException(422, str(exc)) from exc
    except BaseException:
        storage.remove(song_id)
        raise
    title = (body.title or "").strip() or info.get("track") or info.get("title") or "YouTube"
    artist = (body.artist or "").strip() or info.get("artist") or None
    name = f"{info.get('title') or title} [YouTube {info.get('id', '')}]{path.suffix}"
    return _register(song_id, path, name, hashlib.sha256(data).hexdigest(), len(data), body.model, title, artist)


class SongPatch(BaseModel):
    """Partial update: only fields present in the request are changed.
    folder_id = null moves the song back to the root; empty artist/album clears it."""
    title: str | None = Field(None, min_length=1, max_length=200)
    artist: str | None = Field(None, max_length=200)
    album: str | None = Field(None, max_length=200)
    folder_id: str | None = None
    pinned: bool | None = None


@app.patch("/api/songs/{song_id}")
def update_song(song_id: str, body: SongPatch) -> dict:
    _get(song_id)
    fields = body.model_dump(exclude_unset=True)
    if "title" in fields:
        if fields["title"] is None or not fields["title"].strip():
            raise HTTPException(422, "O título não pode ficar vazio.")
        fields["title"] = fields["title"].strip()
    for k in ("artist", "album"):
        if k in fields:
            fields[k] = (fields[k] or "").strip() or None
    if fields.get("folder_id") and not db.get_folder(fields["folder_id"]):
        raise HTTPException(404, "Pasta não encontrada.")
    if "pinned" in fields:
        fields["pinned"] = int(bool(fields["pinned"]))
    if fields:
        db.update_song(song_id, **fields)
    storage.write_meta(song_id)
    if {"title", "artist", "album"} & fields.keys():
        covers.ensure_async(song_id)  # corrected names → look the cover up again
    return _public(_get(song_id))


@app.get("/api/songs/{song_id}/cover")
def cover_file(song_id: str) -> FileResponse:
    _get(song_id)
    path = covers.cover_path(song_id)
    if not path.exists():
        raise HTTPException(404, "Sem capa.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "max-age=31536000, immutable"})


@app.post("/api/songs/{song_id}/cover/refresh")
def refresh_cover(song_id: str) -> dict:
    """Look the cover up again now (embedded picture first, then the Cover Art Archive)."""
    _get(song_id)
    result = covers.ensure(song_id, force=True)
    return {"result": result, "song": _public(_get(song_id))}


@app.post("/api/songs/{song_id}/cover")
async def upload_cover(song_id: str, file: UploadFile = File(...)) -> dict:
    """Use the user's own image as the cover (kept even if the names change)."""
    _get(song_id)
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "Imagem grande demais (máx. 15 MB).")
    tmp = storage.song_dir(song_id) / "cover-upload.tmp"
    tmp.write_bytes(data)
    try:
        img = covers.extract_embedded(tmp)  # ffmpeg also decodes plain images → normalized JPEG
    finally:
        tmp.unlink(missing_ok=True)
    if not img:
        raise HTTPException(422, "Não consegui ler essa imagem (use JPG, PNG ou WebP).")
    covers._write(song_id, img, "user", "")
    return _public(_get(song_id))


class MixerState(BaseModel):
    volumes: dict[str, float] = {}
    muted: dict[str, bool] = {}
    solo: dict[str, bool] = {}
    master: float = Field(1.0, ge=0, le=1.5)
    loop_start: float | None = Field(None, ge=0)
    loop_end: float | None = Field(None, ge=0)
    loop_enabled: bool = False
    zoom: float | None = Field(None, gt=0, le=2000)  # timeline pixels per second
    follow: bool = True
    speed: float = Field(1.0, ge=0.5, le=1.5)
    transpose: int = Field(0, ge=-12, le=12)
    metronome_sync: bool = True
    metronome_bpm: float | None = Field(None, ge=20, le=300)
    metronome_volume: float = Field(0.6, ge=0, le=1)
    position: float = Field(0, ge=0)


@app.put("/api/songs/{song_id}/state")
def save_state(song_id: str, body: MixerState) -> dict:
    _get(song_id)
    db.update_song(song_id, mixer_state=body.model_dump())
    storage.write_meta(song_id)
    return {"ok": True}


class RetryBody(BaseModel):
    model: str | None = None


@app.post("/api/songs/{song_id}/retry")
def retry(song_id: str, body: RetryBody | None = None) -> dict:
    song = _get(song_id)
    if song["status"] in ("queued", "processing"):
        raise HTTPException(409, "A música já está na fila de processamento.")
    model = (body.model if body and body.model else None) or song["model"]
    if song["model"] == "multitrack":
        model = "multitrack"  # rebuilt from its original tracks, never AI-separated
    if model not in config.MODELS and model != "multitrack":
        raise HTTPException(400, f"Modelo desconhecido: {model}")
    shutil.rmtree(storage.song_dir(song_id) / "stems", ignore_errors=True)
    db.update_song(song_id, status="queued", stage=None, progress=0, error=None, model=model, stems=[], analysis=None)
    storage.write_meta(song_id)
    worker.enqueue(song_id)
    covers.ensure_async(song_id)
    return _public(_get(song_id))


@app.post("/api/songs/{song_id}/cancel")
def cancel(song_id: str) -> dict:
    song = _get(song_id)
    if song["status"] not in ("queued", "processing"):
        raise HTTPException(409, "A música não está em processamento.")
    worker.cancel(song_id)
    if song["status"] == "queued":
        db.update_song(song_id, status="error", error="Processamento cancelado pelo usuário.")
    return _public(_get(song_id))


@app.delete("/api/songs/{song_id}", status_code=204)
def delete(song_id: str) -> None:
    _get(song_id)
    worker.cancel(song_id, wait=10)  # processes must be gone before files can be removed
    db.delete_song(song_id)
    storage.remove(song_id)


@app.get("/api/songs/{song_id}/stems/{stem}")
def stem_file(song_id: str, stem: str) -> FileResponse:
    song = _get(song_id)
    if stem not in (song["stems"] or []):
        raise HTTPException(404, "Faixa não encontrada.")
    path = storage.song_dir(song_id) / "stems" / f"{stem}.flac"
    if not path.exists():
        raise HTTPException(410, "Arquivo da faixa ausente no disco. Use 'Processar novamente'.")
    # no-store: the files are already on this disk; letting the webview cache them kept a
    # second copy of every song (hundreds of MB) in its browser cache.
    return FileResponse(path, media_type="audio/flac", headers={"Cache-Control": "no-store"})


@app.get("/api/songs/{song_id}/tabfiles")
def list_tabfiles(song_id: str) -> list[dict[str, Any]]:
    from . import tabfiles
    _get(song_id)
    return tabfiles.list_files(storage.song_dir(song_id))


@app.post("/api/songs/{song_id}/tabfiles")
async def upload_tabfile(song_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    from . import tabfiles
    _get(song_id)
    data = await file.read(tabfiles.MAX_BYTES + 1)
    try:
        return tabfiles.add(storage.song_dir(song_id), file.filename or "tab", data)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/songs/{song_id}/tabfiles/{fid}")
def get_tabfile(song_id: str, fid: str) -> FileResponse:
    from . import tabfiles
    _get(song_id)
    p = tabfiles.path_of(storage.song_dir(song_id), fid)
    if not p:
        raise HTTPException(404, "Arquivo de tablatura não encontrado.")
    return FileResponse(p, media_type="application/octet-stream", headers={"Cache-Control": "no-cache"})


class TabFilePatch(BaseModel):
    track: int | None = Field(None, ge=0, le=200)
    stem: str | None = None
    start_beat: float | None = Field(None, ge=-64, le=100000)
    beat_ratio: float | None = Field(None, gt=0, le=8)
    offset_ms: int | None = Field(None, ge=-5000, le=5000)


@app.patch("/api/songs/{song_id}/tabfiles/{fid}")
def patch_tabfile(song_id: str, fid: str, body: TabFilePatch) -> dict[str, Any]:
    from . import tabfiles
    _get(song_id)
    patch = body.model_dump(exclude_unset=True)
    item = tabfiles.update(storage.song_dir(song_id), fid, patch)
    if not item:
        raise HTTPException(404, "Arquivo de tablatura não encontrado.")
    return item


class AlignBody(BaseModel):
    notes: list[tuple[float, float, int]] = Field(..., max_length=200000)
    quarters_ms: list[float] = Field(..., max_length=50000)
    unit: str = "quarter"  # grid: "quarter" or "eighth" (odd meters)


@app.post("/api/songs/{song_id}/tabfiles/{fid}/align")
def align_tabfile(song_id: str, fid: str, body: AlignBody) -> dict[str, Any]:
    """Automatic sync: align the score's notes (sent by the browser) to the recording."""
    from . import tab_align, tabfiles
    song = _get(song_id)
    d = storage.song_dir(song_id)
    if not tabfiles.path_of(d, fid):
        raise HTTPException(404, "Arquivo de tablatura não encontrado.")
    beats = (song.get("analysis") or {}).get("beats")
    try:
        anchors = tab_align.align_beats(d, song["stems"] or [], body.notes, body.quarters_ms, beats or [],
                                        eighth=body.unit == "eighth", duration=song.get("duration"))
        if os.environ.get("TRACKROOM_TAB_REFINE"):  # experimental, off: didn't help in tests
            anchors = tab_align.refine_with_onsets(d, song["stems"] or [], body.notes, anchors)
    except ValueError as e:
        raise HTTPException(400, str(e))
    tabfiles.set_sync(d, fid, anchors)
    tabfiles.update(d, fid, {"offset_ms": 0})
    return {"anchors": anchors}


@app.get("/api/songs/{song_id}/tabfiles/{fid}/sync")
def tabfile_sync(song_id: str, fid: str) -> dict[str, Any]:
    from . import tabfiles
    _get(song_id)
    return {"anchors": tabfiles.get_sync(storage.song_dir(song_id), fid)}


@app.delete("/api/songs/{song_id}/tabfiles/{fid}")
def delete_tabfile(song_id: str, fid: str) -> dict[str, bool]:
    from . import tabfiles
    _get(song_id)
    if not tabfiles.remove(storage.song_dir(song_id), fid):
        raise HTTPException(404, "Arquivo de tablatura não encontrado.")
    return {"ok": True}


_tab_jobs: dict[str, str] = {}  # song id -> "working" | error message
_tab_lock = threading.Lock()


@app.get("/api/songs/{song_id}/tabs")
def song_tabs(song_id: str) -> dict[str, Any]:
    """Automatic tablature of the guitar stems. First call starts the transcription in the
    background (~10-30 s); poll until status == "done"."""
    from . import tabs

    song = _get(song_id)
    stems = song["stems"] or []
    if not any(s in stems for s in tabs.GUITAR_STEMS):
        raise HTTPException(404, "Esta música não tem faixa de guitarra separada.")
    d = storage.song_dir(song_id)
    data = tabs.cached(d, stems)
    if data:
        return {"status": "done", **data}
    with _tab_lock:
        job = _tab_jobs.get(song_id)
        if job == "working":
            return {"status": "working"}
        if job is not None:
            _tab_jobs.pop(song_id)
            return {"status": "error", "error": job}
        _tab_jobs[song_id] = "working"

    def run() -> None:
        try:
            tabs.generate(d, stems)
            with _tab_lock:
                _tab_jobs.pop(song_id, None)
        except Exception as exc:  # noqa: BLE001
            log.exception("tab transcription failed")
            with _tab_lock:
                _tab_jobs[song_id] = f"Não foi possível gerar a tablatura: {exc}"

    threading.Thread(target=run, daemon=True).start()
    return {"status": "working"}


_songsterr_cache: dict[str, str | None] = {}


@app.get("/api/songs/{song_id}/songsterr")
def songsterr_link(song_id: str) -> dict[str, str | None]:
    """Link to this song's tab page on Songsterr, via its public search API (metadata only;
    the tab itself is never fetched or shown inside the app: their terms don't allow it)."""
    import urllib.parse
    import urllib.request

    song = _get(song_id)
    q = " ".join(x for x in (song.get("artist"), song["title"]) if x)
    if q in _songsterr_cache:
        return {"url": _songsterr_cache[q]}
    url = None
    try:
        req = urllib.request.Request(
            "https://www.songsterr.com/api/search?" + urllib.parse.urlencode({"pattern": q[:250], "size": 5}),
            headers={"User-Agent": "TrackRoom/1.0 (desktop app)"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.load(r)
        records = data if isinstance(data, list) else data.get("records") or data.get("songs") or []
        norm = lambda x: re.sub(r"[^a-z0-9]", "", (x or "").lower())  # noqa: E731
        for rec in records:
            if norm(rec.get("title")) == norm(song["title"]) and (
                    not song.get("artist") or norm(rec.get("artist")) == norm(song["artist"])):
                slug = re.sub(r"[^a-z0-9]+", "-", f"{rec['artist']} {rec['title']}".lower()).strip("-")
                url = f"https://www.songsterr.com/a/wsa/{slug}-tab-s{rec['songId']}"
                break
    except Exception as exc:  # noqa: BLE001 — offline etc.: just no link
        log.info("songsterr search failed: %s", exc)
        return {"url": None}
    _songsterr_cache[q] = url
    return {"url": url}


class UrlBody(BaseModel):
    url: str


@app.post("/api/open-url")
def open_url(body: UrlBody) -> dict[str, bool]:
    """Open a Songsterr page in the default browser (only that site is allowed)."""
    if not re.fullmatch(r"https://www\.songsterr\.com/[A-Za-z0-9/_\-.]+", body.url):
        raise HTTPException(400, "Endereço não permitido.")
    os.startfile(body.url)  # type: ignore[attr-defined]
    return {"ok": True}


class ExportBody(BaseModel):
    gains: dict[str, float] = Field(default_factory=dict)
    speed: float = Field(1.0, ge=0.5, le=1.5)
    transpose: float = Field(0.0, ge=-12, le=12)


@app.post("/api/songs/{song_id}/export")
def export_mix(song_id: str, body: ExportBody) -> dict[str, Any]:
    """Mix the stems with the given gains (volume × mute/solo × master) into a WAV in Downloads."""
    song = _get(song_id)
    stems = {}
    for stem in song["stems"] or []:
        path = storage.song_dir(song_id) / "stems" / f"{stem}.flac"
        if not path.exists():
            raise HTTPException(410, "Arquivo da faixa ausente no disco. Use 'Processar novamente'.")
        stems[path] = max(0.0, min(4.0, float(body.gains.get(stem, 0.0))))
    base = " - ".join(x for x in (song.get("artist"), song["title"]) if x)
    tags = []
    if body.transpose:
        tags.append(f"tom {body.transpose:+g}")
    if abs(body.speed - 1) > 1e-6:
        tags.append(f"{round(body.speed * 100)}%")
    if tags:
        base += f" ({', '.join(tags)})"
    base = mixdown.safe_name(base)
    dst = mixdown.unique_path(mixdown.downloads_dir(), base)
    try:
        info = mixdown.mix(stems, dst, body.speed, body.transpose)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        dst.unlink(missing_ok=True)
        raise
    return {"path": str(dst), "name": dst.name, **info}


class RevealBody(BaseModel):
    name: str


@app.post("/api/export/reveal")
def reveal_export(body: RevealBody) -> dict[str, bool]:
    """Open Explorer with the exported file selected (only files inside Downloads)."""
    folder = mixdown.downloads_dir().resolve()
    path = (folder / body.name).resolve()
    if path.parent != folder or not path.exists():
        raise HTTPException(404, "Arquivo não encontrado.")
    subprocess.Popen(["explorer.exe", f"/select,{path}"])
    return {"ok": True}


@app.get("/api/songs/{song_id}/peaks/{stem}")
def stem_peaks(song_id: str, stem: str) -> Response:
    """Waveform overview: int8 [min,max] pairs at PEAKS_PER_SECOND (computed once, then cached)."""
    song = _get(song_id)
    if stem not in (song["stems"] or []):
        raise HTTPException(404, "Faixa não encontrada.")
    path = storage.song_dir(song_id) / "stems" / f"{stem}.flac"
    if not path.exists():
        raise HTTPException(410, "Arquivo da faixa ausente no disco. Use 'Processar novamente'.")
    data = waveform.get_or_create(path)
    return Response(data, media_type="application/octet-stream",
                    headers={"X-Peaks-Rate": str(waveform.PEAKS_PER_SECOND), "Cache-Control": "no-cache"})


# ---------- loops / saved sections ----------

class LoopBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    start: float = Field(ge=0)
    end: float = Field(gt=0)


class LoopPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    start: float | None = Field(None, ge=0)
    end: float | None = Field(None, gt=0)


def _check_range(song: dict, start: float, end: float) -> None:
    if end - start < 0.05:
        raise HTTPException(422, "O trecho precisa ter pelo menos 50 ms e o fim deve ser depois do início.")
    if song["duration"] and end > song["duration"] + 0.5:
        raise HTTPException(422, "O trecho termina depois do fim da música.")


@app.get("/api/songs/{song_id}/loops")
def list_loops(song_id: str) -> list[dict]:
    _get(song_id)
    return db.list_loops(song_id)


@app.post("/api/songs/{song_id}/loops", status_code=201)
def create_loop(song_id: str, body: LoopBody) -> dict:
    song = _get(song_id)
    _check_range(song, body.start, body.end)
    lid = uuid.uuid4().hex[:12]
    db.insert_loop(lid, song_id, body.name.strip(), body.start, body.end)
    return db.get_loop(lid)  # type: ignore[return-value]


@app.patch("/api/songs/{song_id}/loops/{loop_id}")
def update_loop(song_id: str, loop_id: str, body: LoopPatch) -> dict:
    song = _get(song_id)
    loop = db.get_loop(loop_id)
    if not loop or loop["song_id"] != song_id:
        raise HTTPException(404, "Trecho não encontrado.")
    fields = body.model_dump(exclude_unset=True, exclude_none=True)
    if "name" in fields:
        fields["name"] = fields["name"].strip()
    _check_range(song, fields.get("start", loop["start"]), fields.get("end", loop["end"]))
    if fields:
        db.update_loop(loop_id, **fields)
    return db.get_loop(loop_id)  # type: ignore[return-value]


@app.delete("/api/songs/{song_id}/loops/{loop_id}", status_code=204)
def delete_loop(song_id: str, loop_id: str) -> None:
    loop = db.get_loop(loop_id)
    if not loop or loop["song_id"] != song_id:
        raise HTTPException(404, "Trecho não encontrado.")
    db.delete_loop(loop_id)


# ---------- settings ----------

class SettingsBody(BaseModel):
    musicbrainz_contact: str | None = Field(None, max_length=200)


@app.get("/api/settings")
def get_settings() -> dict:
    return settings.load()


@app.put("/api/settings")
def put_settings(body: SettingsBody) -> dict:
    changes = body.model_dump(exclude_none=True)
    if "musicbrainz_contact" in changes:
        c = changes["musicbrainz_contact"].strip()
        if c and not (re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", c) or re.fullmatch(r"https?://\S+", c)):
            raise HTTPException(422, "Informe um e-mail ou um endereço http(s) válido.")
        changes["musicbrainz_contact"] = c
    return settings.save(changes)


# ---------- search & multitrack sources ----------

@app.get("/api/providers")
def list_providers() -> list[dict]:
    return providers.PROVIDERS


@app.get("/api/search/recordings")
def search_recordings(title: str = "", artist: str = "", album: str = "") -> list[dict]:
    try:
        return musicbrainz.search(title, artist, album)
    except musicbrainz.SearchUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


# ---------- multitrack import ----------

class ClassifyBody(BaseModel):
    names: list[str] = Field(max_length=500)


@app.post("/api/multitracks/classify")
def classify_tracks(body: ClassifyBody) -> list[dict]:
    return [{"name": n, "group": multitrack.classify(n)} for n in body.names]


MAX_MULTITRACK_BYTES = 8 * 1024**3


@app.post("/api/multitracks", status_code=201)
async def import_multitrack(
    files: list[UploadFile] = File(...),
    groups: str = Form(...),
    title: str = Form(...),
    artist: str = Form(""),
    album: str = Form(""),
) -> dict:
    """Import a set of individual tracks as one project (no AI separation)."""
    try:
        group_list = json.loads(groups)
    except json.JSONDecodeError as exc:
        raise HTTPException(400, "Lista de grupos inválida.") from exc
    if not isinstance(group_list, list) or len(group_list) != len(files):
        raise HTTPException(400, "Cada faixa precisa de um grupo.")
    if any(g not in multitrack.GROUPS for g in group_list):
        raise HTTPException(400, f"Grupos válidos: {', '.join(multitrack.GROUPS)}")
    if not 1 <= len(files) <= 200:
        raise HTTPException(400, "Envie de 1 a 200 faixas.")
    if not title.strip():
        raise HTTPException(422, "Informe o título.")

    song_id = uuid.uuid4().hex[:12]
    sdir = storage.song_dir(song_id)
    tdir = sdir / "tracks"
    tdir.mkdir(parents=True)
    manifest, digests, total_size, max_dur = [], [], 0, 0.0
    try:
        for i, (f, group) in enumerate(zip(files, group_list)):
            name = Path(f.filename or f"faixa{i}").name
            ext = Path(name).suffix.lower()
            if ext not in config.AUDIO_EXTS:
                raise HTTPException(415, f"{name}: formato não suportado para multitrack (use arquivos de áudio).")
            safe = re.sub(r"[^\w\-. ]+", "_", Path(name).stem)[:60] or "faixa"
            dst = tdir / f"{i:03d}_{safe}{ext}"
            sha = hashlib.sha256()
            with dst.open("wb") as out:
                while chunk := await f.read(1024 * 1024):
                    total_size += len(chunk)
                    if total_size > MAX_MULTITRACK_BYTES:
                        raise HTTPException(413, "Multitrack muito grande (limite de 8 GB no total).")
                    sha.update(chunk)
                    out.write(chunk)
            try:
                info = audio_io.probe(dst)
            except audio_io.AudioError as exc:
                raise HTTPException(422, f"{name}: {exc}") from exc
            if not info["has_audio"] or not info["duration"]:
                raise HTTPException(422, f"{name}: arquivo sem áudio legível.")
            max_dur = max(max_dur, info["duration"])
            digests.append(sha.hexdigest())
            manifest.append({"file": dst.name, "name": name, "group": group, "duration": info["duration"]})
        if max_dur > config.MAX_DURATION_SECONDS:
            raise HTTPException(422, "Faixas com mais de 1 hora não são suportadas.")
        # Same set of files (any order) = same multitrack.
        digest = "mt:" + hashlib.sha256("".join(sorted(digests)).encode()).hexdigest()
        existing = db.get_by_hash(digest)
        if existing:
            storage.remove(song_id)
            return {"duplicate": True, "song": _public(existing)}
        (sdir / "tracks.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    except BaseException:
        storage.remove(song_id)
        raise

    db.insert_song(
        id=song_id, title=title.strip()[:200], original_name=f"Multitrack ({len(files)} faixas)",
        original_file="mix.flac", file_hash=digest, file_size=total_size, status="queued", progress=0,
        model="multitrack", duration=max_dur, sample_rate=config.PROC_SAMPLE_RATE, stems=[],
        artist=artist.strip()[:200] or None, album=album.strip()[:200] or None,
    )
    storage.write_meta(song_id)
    worker.enqueue(song_id)
    covers.ensure_async(song_id)
    return {"duplicate": False, "song": _public(_get(song_id))}


@app.get("/api/songs/{song_id}/tracks")
def song_tracks(song_id: str) -> list[dict]:
    """Original tracks of an imported multitrack and their group."""
    _get(song_id)
    p = storage.song_dir(song_id) / "tracks.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


@app.get("/api/songs/{song_id}/original")
def original_file(song_id: str) -> FileResponse:
    song = _get(song_id)
    path = storage.song_dir(song_id) / song["original_file"]
    if not path.exists():
        raise HTTPException(410, "Arquivo original ausente no disco.")
    return FileResponse(path, filename=song["original_name"])


# ---------- frontend ----------
class FrontendFiles(StaticFiles):
    """Static frontend with correct caching: hashed build assets are immutable,
    everything else (index.html) is revalidated on every load, so a rebuilt app
    is picked up immediately instead of running a stale bundle."""

    async def get_response(self, path, scope):  # type: ignore[override]
        response = await super().get_response(path, scope)
        if path.replace("\\", "/").startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


if config.FRONTEND_DIST.exists():
    app.mount("/", FrontendFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
