"""Imported tablature files (Guitar Pro / MusicXML) attached to a song.

Stored next to the song: tabfiles/<id>.<ext> plus tabfiles/index.json with per-file
settings (score track shown, linked stem, audio sync). Rendering happens in the browser
(alphaTab); the server only stores and serves the files.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

EXTENSIONS = {".gp", ".gp3", ".gp4", ".gp5", ".gpx", ".musicxml", ".xml", ".mxl", ".capx"}
MAX_BYTES = 30 * 1024 * 1024
DEFAULTS = {"track": 0, "stem": None, "start_beat": 0.0, "beat_ratio": 1.0, "offset_ms": 0}


def _dir(song_dir: Path) -> Path:
    return song_dir / "tabfiles"


def _index(song_dir: Path) -> list[dict[str, Any]]:
    p = _dir(song_dir) / "index.json"
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return []


def _save(song_dir: Path, items: list[dict[str, Any]]) -> None:
    d = _dir(song_dir)
    d.mkdir(exist_ok=True)
    tmp = d / "index.tmp"
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(d / "index.json")


def list_files(song_dir: Path) -> list[dict[str, Any]]:
    return [{**DEFAULTS, **i, "aligned": sync_path(song_dir, i["id"]).exists()} for i in _index(song_dir)]


def add(song_dir: Path, name: str, data: bytes) -> dict[str, Any]:
    ext = Path(name).suffix.lower()
    if ext not in EXTENSIONS:
        raise ValueError("Formato não suportado. Use Guitar Pro (.gp, .gp3, .gp4, .gp5, .gpx) ou MusicXML (.musicxml, .xml, .mxl).")
    if not data:
        raise ValueError("Arquivo vazio.")
    if len(data) > MAX_BYTES:
        raise ValueError("Arquivo grande demais (máximo 30 MB).")
    fid = uuid.uuid4().hex[:10]
    d = _dir(song_dir)
    d.mkdir(exist_ok=True)
    (d / f"{fid}{ext}").write_bytes(data)
    item = {"id": fid, "name": Path(name).name[:200], "ext": ext, "added_at": time.time(), **DEFAULTS}
    items = _index(song_dir)
    items.append(item)
    _save(song_dir, items)
    return item


def path_of(song_dir: Path, fid: str) -> Path | None:
    for i in _index(song_dir):
        if i["id"] == fid:
            p = _dir(song_dir) / f"{fid}{i['ext']}"
            return p if p.exists() else None
    return None


def update(song_dir: Path, fid: str, patch: dict[str, Any]) -> dict[str, Any] | None:
    items = _index(song_dir)
    for i in items:
        if i["id"] == fid:
            i.update({k: v for k, v in patch.items() if k in DEFAULTS})
            _save(song_dir, items)
            return {**DEFAULTS, **i}
    return None


def sync_path(song_dir: Path, fid: str) -> Path:
    return _dir(song_dir) / f"{fid}.sync.json"


def get_sync(song_dir: Path, fid: str) -> list | None:
    p = sync_path(song_dir, fid)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return None


def set_sync(song_dir: Path, fid: str, anchors: list) -> None:
    p = sync_path(song_dir, fid)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(anchors), encoding="utf-8")
    tmp.replace(p)


def remove(song_dir: Path, fid: str) -> bool:
    items = _index(song_dir)
    keep = [i for i in items if i["id"] != fid]
    if len(keep) == len(items):
        return False
    p = path_of(song_dir, fid)
    if p:
        p.unlink(missing_ok=True)
    sync_path(song_dir, fid).unlink(missing_ok=True)
    _save(song_dir, keep)
    return True
