"""Per-song directory helpers. Each song lives in data/songs/<id>/ with:
original.<ext>, stems/<name>.flac and meta.json (a human-readable mirror of the DB row,
written atomically so a crash never leaves a half-written file)."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from . import config, db


def song_dir(song_id: str) -> Path:
    return config.SONGS_DIR / song_id


def write_meta(song_id: str) -> None:
    song = db.get_song(song_id)
    if song is None:
        return
    d = song_dir(song_id)
    if not d.exists():
        return
    tmp = d / "meta.json.tmp"
    tmp.write_text(json.dumps(song, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, d / "meta.json")


def remove(song_id: str) -> None:
    shutil.rmtree(song_dir(song_id), ignore_errors=True)
