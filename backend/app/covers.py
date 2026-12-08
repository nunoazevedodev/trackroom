"""Album cover for each song.

Order of sources:
1. the picture embedded in the imported file (ID3/MP4/FLAC tags) — offline;
2. the Cover Art Archive (coverartarchive.org, linked to MusicBrainz), looked up by
   the song's title / artist / album. Needs the MusicBrainz contact (Pesquisar tab)
   and internet; nothing else is sent besides those search terms.

The image is saved as `cover.jpg` in the song folder, with `cover.json` noting
where it came from and for which title/artist/album it was looked up, so an
online cover is refreshed when the user corrects those fields.
"""
from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import audio_io, db, musicbrainz, settings, storage

log = logging.getLogger("trackroom.covers")
COVER = "cover.jpg"
META = "cover.json"
CAA = "https://coverartarchive.org/release-group/{id}/front-250"
_busy: set[str] = set()
_busy_lock = threading.Lock()


def cover_path(song_id: str) -> Path:
    return storage.song_dir(song_id) / COVER


def version(song_id: str) -> int | None:
    """Cache-busting token for the client, or None when there is no cover."""
    p = cover_path(song_id)
    return int(p.stat().st_mtime) if p.exists() else None


def _meta(song_id: str) -> dict:
    try:
        return json.loads((storage.song_dir(song_id) / META).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(song_id: str, data: bytes, source: str, key: str) -> None:
    d = storage.song_dir(song_id)
    tmp = d / (COVER + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(d / COVER)
    (d / META).write_text(json.dumps({"source": source, "key": key}), encoding="utf-8")


def extract_embedded(src: Path) -> bytes | None:
    """Return the embedded cover as a ≤500 px JPEG, or None."""
    try:
        out = subprocess.run(
            [audio_io.FFMPEG, "-hide_banner", "-loglevel", "error", "-i", str(src), "-an",
             "-frames:v", "1", "-vf", "scale='min(500,iw)':-2", "-f", "image2", "-c:v", "mjpeg", "pipe:1"],
            capture_output=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode == 0 and len(out.stdout) > 1000 else None


def _release_group(title: str, artist: str, album: str | None) -> str | None:
    """Best MusicBrainz release-group id for the song (official album preferred)."""
    payload = musicbrainz.raw_recordings(title=title, artist=artist, album=album or "", limit=10)
    best: tuple[int, str] | None = None
    for rec in payload.get("recordings", []):
        if (rec.get("score") or 0) < 80:
            continue
        for rel in rec.get("releases") or []:
            rg = rel.get("release-group") or {}
            if not rg.get("id"):
                continue
            rank = (2 if rg.get("primary-type") == "Album" else 1 if rg.get("primary-type") else 0) \
                + (2 if rel.get("status") == "Official" else 0) \
                - (3 if rg.get("secondary-types") else 0) \
                + (3 if album and (rel.get("title") or "").lower() == album.lower() else 0)
            if best is None or rank > best[0]:
                best = (rank, rg["id"])
    return best[1] if best else None


def fetch_online(title: str, artist: str, album: str | None) -> bytes | None:
    rgid = _release_group(title, artist, album)
    if not rgid:
        return None
    contact = settings.load()["musicbrainz_contact"].strip()
    req = urllib.request.Request(CAA.format(id=rgid), headers={"User-Agent": f"TRACK-ROOM/{musicbrainz.VERSION} ( {contact} )"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read()
            return data if len(data) > 1000 else None
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None  # that album has no cover in the archive
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(2 * (attempt + 1))  # transient network/server error: retry
    return None


def ensure(song_id: str, force: bool = False) -> str:
    """Find a cover if needed. Returns 'embedded', 'online', 'kept' or 'none'."""
    song = db.get_song(song_id)
    if not song:
        return "none"
    key = "|".join((song["title"] or "", song["artist"] or "", song["album"] or "")).lower()
    meta = _meta(song_id)
    has = cover_path(song_id).exists()
    if has and not force and (meta.get("source") in ("embedded", "user") or meta.get("key") == key):
        return "kept"
    if meta.get("source") != "embedded" or not has:
        original = storage.song_dir(song_id) / song["original_file"] if song.get("original_file") else None
        if original and original.exists():
            img = extract_embedded(original)
            if img:
                _write(song_id, img, "embedded", key)
                return "embedded"
    if song["artist"] and settings.load()["musicbrainz_contact"].strip():
        img = None
        for attempt in range(3):
            try:
                img = fetch_online(song["title"], song["artist"], song["album"])
                break
            except musicbrainz.SearchUnavailable as exc:  # rate limit / offline: retry a bit later
                log.info("cover lookup for %s failed (%s), attempt %d", song_id, exc, attempt + 1)
                time.sleep(3 * (attempt + 1))
        if img:
            _write(song_id, img, "online", key)
            return "online"
    return "kept" if has else "none"


def ensure_async(song_id: str, force: bool = False) -> None:
    """Run `ensure` in the background (network lookups can take seconds)."""
    with _busy_lock:
        if song_id in _busy:
            return
        _busy.add(song_id)

    def job() -> None:
        try:
            ensure(song_id, force)
        except Exception:  # never let a cover failure affect the app
            log.exception("cover lookup failed for %s", song_id)
        finally:
            with _busy_lock:
                _busy.discard(song_id)

    threading.Thread(target=job, daemon=True).start()
