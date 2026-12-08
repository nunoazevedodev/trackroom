"""User settings stored in data/settings.json (atomic writes)."""
from __future__ import annotations

import json
import os
import threading

from .config import DATA_DIR

PATH = DATA_DIR / "settings.json"
DEFAULTS = {
    # MusicBrainz requires contact info (e-mail or URL) in every request's
    # User-Agent. Empty = metadata search disabled until the user provides it.
    "musicbrainz_contact": "",
}
_lock = threading.Lock()


def load() -> dict:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    return {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}


def save(changes: dict) -> dict:
    with _lock:
        data = {**load(), **{k: v for k, v in changes.items() if k in DEFAULTS}}
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, PATH)
        return data
