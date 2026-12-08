"""Song / artist / album search through the MusicBrainz web service.

- Core data is CC0 (public domain).
- The service requires a User-Agent with contact information and allows about
  1 request per second per IP; both are enforced here.
- Results are cached in memory for the session.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import settings

API = "https://musicbrainz.org/ws/2/recording"
VERSION = "1.0"
_lock = threading.Lock()
_last = 0.0
_raw_cache: dict[str, dict] = {}


class SearchUnavailable(Exception):
    """Raised with a user-facing message when the search cannot run."""


def _escape(text: str) -> str:
    """Escape Lucene special characters in a user-entered phrase."""
    out = []
    for ch in text:
        if ch in '+-&|!(){}[]^"~*?:\\/':
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out).strip()


def build_query(title: str = "", artist: str = "", album: str = "") -> str:
    parts = []
    if title.strip():
        parts.append(f'recording:"{_escape(title)}"')
    if artist.strip():
        parts.append(f'artist:"{_escape(artist)}"')
    if album.strip():
        parts.append(f'release:"{_escape(album)}"')
    return " AND ".join(parts)


def parse(payload: dict) -> list[dict]:
    """Flatten MusicBrainz recording results into what the UI needs."""
    out: list[dict] = []
    seen: set[tuple] = set()
    for rec in payload.get("recordings", []):
        artist = "".join(
            (c.get("name") or c.get("artist", {}).get("name", "")) + c.get("joinphrase", "")
            for c in rec.get("artist-credit", [])
        )
        releases = rec.get("releases") or []
        # Prefer the original studio album: official, type Album, no secondary type
        # (Live, Compilation, Soundtrack…), earliest date.
        def rank(r: dict) -> tuple:
            rg = r.get("release-group") or {}
            return (
                0 if r.get("status") == "Official" else 1,
                0 if rg.get("primary-type") == "Album" else 1 if rg.get("primary-type") in ("EP", "Single") else 2,
                1 if rg.get("secondary-types") else 0,
                r.get("date") or "9999",
            )
        rel = min(releases, key=rank) if releases else {}
        key = (rec.get("title", "").lower(), artist.lower(), (rel.get("title") or "").lower())
        if key in seen:
            continue
        seen.add(key)
        length = rec.get("length")
        out.append({
            "id": rec.get("id"),
            "title": rec.get("title", ""),
            "artist": artist,
            "album": rel.get("title"),
            "year": (rel.get("date") or rec.get("first-release-date") or "")[:4] or None,
            "duration": round(length / 1000, 1) if isinstance(length, (int, float)) else None,
            "score": rec.get("score"),
            "url": f"https://musicbrainz.org/recording/{rec.get('id')}",
        })
    return out


def raw_recordings(title: str = "", artist: str = "", album: str = "", limit: int = 15) -> dict:
    """Rate-limited recording search; returns the raw MusicBrainz JSON."""
    global _last
    query = build_query(title, artist, album)
    if not query:
        raise SearchUnavailable("Informe música, artista ou álbum.")
    contact = settings.load()["musicbrainz_contact"].strip()
    if not contact:
        raise SearchUnavailable(
            "Para pesquisar no MusicBrainz é preciso informar um contato (e-mail ou site). "
            "O serviço exige isso de todos os aplicativos."
        )
    key = f"{query}|{limit}"
    if key in _raw_cache:
        return _raw_cache[key]
    url = f"{API}?{urllib.parse.urlencode({'query': query, 'fmt': 'json', 'limit': limit})}"
    req = urllib.request.Request(url, headers={
        "User-Agent": f"TRACK-ROOM/{VERSION} ( {contact} )",
        "Accept": "application/json",
    })
    with _lock:  # ≤ 1 request per second
        wait = 1.05 - (time.monotonic() - _last)
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 503:
                raise SearchUnavailable("O MusicBrainz está limitando as requisições. Tente de novo em alguns segundos.") from exc
            raise SearchUnavailable(f"O MusicBrainz respondeu com erro {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise SearchUnavailable("Sem conexão com o MusicBrainz (verifique a internet).") from exc
        finally:
            _last = time.monotonic()
    _raw_cache[key] = payload
    return payload


def search(title: str = "", artist: str = "", album: str = "", limit: int = 15) -> list[dict]:
    return parse(raw_recordings(title, artist, album, limit))
