"""Album cover for each song.

Order of sources (when the song has an artist):
1. the iTunes Search API (Apple, free, no account): the song's *original studio
   album* — live albums, compilations, covers and tributes are skipped and the
   earliest release wins. Only "artist title" is sent.
2. the Cover Art Archive (coverartarchive.org, via MusicBrainz) as a fallback
   (needs the MusicBrainz contact from the Pesquisar tab);
3. the picture embedded in the file — last, because files ripped from videos
   often embed a video thumbnail instead of the album cover.

The image is saved as `cover.jpg` in the song folder, with `cover.json` noting
where it came from and for which title/artist/album it was looked up, so an
online cover is refreshed when the user corrects those fields.
"""
from __future__ import annotations

import json
import re
import unicodedata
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
ITUNES = "https://itunes.apple.com/search"
# Albums that are not the song's original record.
NOT_ORIGINAL = re.compile(
    r"\b(live|ao vivo|en vivo|unplugged|greatest|hits|best of|the best|essential|collection|anthology|"
    r"compilation|karaoke|tribute|instrumental|cover|covers|remix|remixes|playlist|now that|lullaby|piano)\b", re.I)
_PAREN = re.compile(r"\s*[\(\[][^)\]]*[\)\]]")
_busy: set[str] = set()
_busy_lock = threading.Lock()
_again: set[str] = set()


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


def _write(song_id: str, data: bytes, source: str, key: str, album: str | None = None) -> None:
    d = storage.song_dir(song_id)
    if db.get_song(song_id) is None or not d.exists():
        return  # deleted while the lookup was running: don't recreate its folder
    tmp = d / (COVER + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(d / COVER)
    (d / META).write_text(json.dumps({"source": source, "key": key, "album": album}), encoding="utf-8")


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


def _norm(text: str) -> str:
    """Compare titles loosely: no accents, curly quotes, (Remastered) tags or punctuation."""
    t = re.sub(r"['’`´]", "", _PAREN.sub("", text or ""))  # Ain’t == Ain't == Aint
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\s+-\s+.*(remaster|version|mix|edit|live).*$", "", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def pick_itunes(results: list[dict], title: str, artist: str, album: str | None = None) -> dict | None:
    """Best iTunes track for the song's original album (pure, for tests)."""
    want_t, want_a, want_al = _norm(title), _norm(artist), _norm(album or "")
    cands = []
    for r in results:
        if r.get("wrapperType") != "track" or r.get("kind") not in (None, "song"):
            continue
        if _norm(r.get("artistName", "")) != want_a or _norm(r.get("trackName", "")) != want_t:
            continue
        coll = r.get("collectionName") or ""
        if NOT_ORIGINAL.search(coll) or r.get("collectionArtistName", "").lower() == "various artists":
            continue
        if not r.get("artworkUrl100"):
            continue
        cands.append(r)
    if not cands:
        return None
    if want_al:  # the user's album wins when it is in the list
        same = [r for r in cands if _norm(r.get("collectionName", "")) == want_al]
        if same:
            cands = same
    # Original release = earliest; at equal dates prefer plain album over singles/EPs.
    return min(cands, key=lambda r: (r.get("releaseDate", "9999"), " - single" in r.get("collectionName", "").lower()))


_JUNK = re.compile(r"\b(official|video|audio|lyrics?|hd|hq|1080p|720p|4k|remaster(ed)?|clipe|legendado)\b", re.I)


def guess_from_filename(name: str) -> tuple[str, str] | None:
    """'Artist - Title - uploader (1080p HQ).mp3' -> ('Artist', 'Title'), or None."""
    stem = Path(name).stem
    stem = re.sub(r"\s*\(\d+\)$", "", stem)  # "(1)" duplicates from downloads
    parts = [p.strip() for p in re.split(r"\s+[-–—]\s+", stem) if p.strip()]
    if len(parts) < 2:
        return None
    artist = parts[0]
    title = _JUNK.sub("", _PAREN.sub("", parts[1])).strip(" -_")
    return (artist, title) if artist and title else None


def _get(url: str, timeout: int = 20) -> bytes | None:
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "TRACK-ROOM/1.0"}), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 403, 404):
                return None
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(2 * (attempt + 1))
    return None


def fetch_itunes(title: str, artist: str, album: str | None) -> tuple[bytes, str] | None:
    """(image, album name) from the iTunes catalog, or None."""
    term = f"{artist} {_PAREN.sub('', title)}".replace("’", "'")
    raw = _get(f"{ITUNES}?{urllib.parse.urlencode({'term': term, 'entity': 'song', 'limit': 50})}")
    if not raw:
        return None
    try:
        results = json.loads(raw.decode("utf-8")).get("results", [])
    except ValueError:
        return None
    best = pick_itunes(results, title, artist, album)
    if not best:
        return None
    url = best["artworkUrl100"].replace("100x100bb", "600x600bb")
    img = _get(url)
    return (img, best.get("collectionName", "")) if img and len(img) > 1000 else None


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
    if has and not force and (meta.get("source") == "user" or (meta.get("key") == key and meta.get("source") == "itunes")):
        return "kept"
    if not song["artist"]:
        guess = guess_from_filename(song.get("original_name") or "")
        if guess:
            artist, title = guess
            if fetch_itunes(title, artist, None):  # only trust the guess if the catalog confirms it
                fields = {"artist": artist}
                if song["title"] == Path(song["original_name"]).stem:
                    fields["title"] = title
                db.update_song(song_id, **fields)
                storage.write_meta(song_id)
                song = db.get_song(song_id)
                key = "|".join((song["title"] or "", song["artist"] or "", song["album"] or "")).lower()
    if song["artist"]:
        found = fetch_itunes(song["title"], song["artist"], song["album"])
        if found:
            img, album_name = found
            _write(song_id, img, "itunes", key, album_name)
            # Fill in / correct the album when it is missing or not the original record.
            clean = _PAREN.sub("", album_name).replace(" - EP", "").replace(" - Single", "").strip()
            # pick_itunes keeps the user's album when the catalog has it, so a different
            # name here means the stored album is wrong (live/bootleg/compilation) or empty.
            if clean and _norm(clean) != _norm(song["album"] or ""):
                db.update_song(song_id, album=clean)
                storage.write_meta(song_id)
                key = "|".join((song["title"] or "", song["artist"] or "", clean)).lower()
                _write(song_id, img, "itunes", key, album_name)
            return "online"
        if settings.load()["musicbrainz_contact"].strip():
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
    original = storage.song_dir(song_id) / song["original_file"] if song.get("original_file") else None
    if original and original.exists():
        img = extract_embedded(original)
        if img:
            _write(song_id, img, "embedded", key)
            return "embedded"
    return "kept" if has else "none"


def ensure_async(song_id: str, force: bool = False) -> None:
    """Run `ensure` in the background (network lookups can take seconds).

    If a lookup for this song is already running (e.g. started at upload, before
    the Pesquisar import filled in the artist), it runs once more when it ends,
    so the newest title/artist/album are always used."""
    with _busy_lock:
        if song_id in _busy:
            _again.add(song_id)
            return
        _busy.add(song_id)

    def job() -> None:
        while True:
            try:
                ensure(song_id, force)
            except Exception:  # never let a cover failure affect the app
                log.exception("cover lookup failed for %s", song_id)
            with _busy_lock:
                if song_id in _again:
                    _again.discard(song_id)
                    continue
                _busy.discard(song_id)
                return

    threading.Thread(target=job, daemon=True).start()
