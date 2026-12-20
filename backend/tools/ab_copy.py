"""Make an A/B copy of a song, separated with a given engine, to compare by ear in the app.

The original project is not touched: the copy gets its own folder (original audio copied),
a title suffix, and is queued on the running TRACK ROOM server.

Usage (from backend/, app running):
    .venv\\Scripts\\python -m tools.ab_copy "Highway to Hell" full6 "motor atual"
    .venv\\Scripts\\python -m tools.ab_copy "Highway to Hell" full6_sw "motor novo"
"""
from __future__ import annotations

import json
import shutil
import sys
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, db, storage  # noqa: E402

URL = "http://127.0.0.1:8765"


def main(title: str, model: str, label: str) -> None:
    db.init()
    if model not in config.MODELS:
        raise SystemExit(f"modelo desconhecido: {model}")
    src = next(s for s in db.list_songs() if s["title"].lower() == title.lower())
    new_id = uuid.uuid4().hex[:12]
    d = storage.song_dir(new_id)
    d.mkdir(parents=True)
    shutil.copy2(storage.song_dir(src["id"]) / src["original_file"], d / src["original_file"])
    db.insert_song(
        id=new_id, title=f"{src['title']} ({label})", original_name=src["original_name"],
        original_file=src["original_file"], file_hash=f"{src['file_hash']}-ab-{model}",
        file_size=src["file_size"], status="error", progress=0, model=model,
        duration=src["duration"], sample_rate=src["sample_rate"], stems=[],
    )
    db.update_song(new_id, artist=src["artist"], album=src["album"])
    cover = storage.song_dir(src["id"]) / "cover.jpg"
    if cover.exists():
        shutil.copy2(cover, d / "cover.jpg")
    storage.write_meta(new_id)
    req = urllib.request.Request(f"{URL}/api/songs/{new_id}/retry", method="POST",
                                 data=json.dumps({"model": model}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        print(new_id, json.load(r)["status"])


if __name__ == "__main__":
    main(*sys.argv[1:4])
