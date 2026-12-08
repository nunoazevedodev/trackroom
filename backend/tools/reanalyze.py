"""Re-run key/BPM analysis for every finished project (keeps stems and user settings).

Use after improving the analysis (e.g. to add beat positions to older projects).
Usage (from backend/):  .venv\Scripts\python -m tools.reanalyze
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import analysis, audio_io, config, db, storage  # noqa: E402


def main() -> None:
    db.init()
    for song in db.songs_with_status("done"):
        d = storage.song_dir(song["id"])
        stems = {s: d / "stems" / f"{s}.flac" for s in song["stems"]}
        with tempfile.TemporaryDirectory() as tmp:
            mix = Path(tmp) / "mix.wav"
            audio_io.to_wav(d / song["original_file"], mix, config.PROC_SAMPLE_RATE)
            result = analysis.analyze(stems, mix)
        db.update_song(song["id"], analysis=result)
        storage.write_meta(song["id"])
        print(f"{song['title'][:40]:40s} {result['key']:4s} {result['bpm']:6.1f} BPM  {len(result['beats'])} batidas, 1ª em {result['first_beat']:.2f}s")


if __name__ == "__main__":
    main()
