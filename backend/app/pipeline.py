"""Processing pipeline, run in a separate process per song.

Running in a child process guarantees that all RAM/VRAM used by PyTorch is
returned to the OS after each job and that a crash cannot take down the API.
Communicates with the parent through JSON lines on stdout.

Two processes per job, so peak memory stays low on 8 GB machines:
  python -m app.pipeline <song_id> <model> <device>   prepare + separate (PyTorch)
  python -m app.pipeline <song_id> --analyze <mix>     key/BPM analysis (no PyTorch)
The first ends with a "separated" message; the worker then starts the second,
after the PyTorch process has exited and returned its memory to the system.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")


def emit(**msg) -> None:
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def main() -> None:
    if len(sys.argv) >= 4 and sys.argv[2] == "--analyze":
        return analyze_main(sys.argv[1], Path(sys.argv[3]))
    song_id, model_name, device = sys.argv[1], sys.argv[2], sys.argv[3]
    from . import audio_io, config, db  # noqa: E402

    song = db.get_song(song_id)
    if song is None:
        emit(type="error", message="Música não encontrada.")
        return
    song_dir = config.SONGS_DIR / song_id
    original = song_dir / song["original_file"]
    source = song_dir / "source.wav"
    stems_dir = song_dir / "stems"

    # Stage weights for the overall progress bar.
    W = {"prepare": (0.0, 0.05), "separate": (0.05, 0.90), "analyze": (0.90, 1.0)}
    last = [0.0]

    def prog(stage: str, frac: float) -> None:
        a, b = W[stage]
        now = time.monotonic()
        if now - last[0] > 0.5 or frac >= 1:
            last[0] = now
            emit(type="progress", stage=stage, progress=round(a + (b - a) * frac, 4))

    if song["model"] == "multitrack":
        _run_multitrack(song, song_dir, prog)
        return

    # 1. Prepare: decode/convert to 44.1 kHz stereo float WAV.
    prog("prepare", 0)
    if not source.exists():
        audio_io.to_wav(original, source, config.PROC_SAMPLE_RATE)
    prog("prepare", 1)

    # 2. Separate
    from . import separation

    import torch

    if device == "cuda" and not torch.cuda.is_available():
        device = "cpu"
    if device == "cpu":
        torch.set_num_threads(max(1, (os.cpu_count() or 2) - 1))
    emit(type="device", device=device)
    prog("separate", 0)
    t0 = time.time()
    stems, used = separation.separate(source, stems_dir, model_name, device, lambda f: prog("separate", f))
    emit(type="device", device=used, separation_seconds=round(time.time() - t0, 1))

    # Waveform overviews for the timeline (cheap; avoids a delay on first open).
    from . import waveform

    for path in stems.values():
        waveform.get_or_create(path)

    # 3. Analysis runs in a separate, PyTorch-free process (see module docstring).
    emit(type="separated", stems=list(stems), device=used, mix=str(source))


def _run_multitrack(song: dict, song_dir: Path, prog) -> None:
    """Imported multitrack: group + align + sum tracks instead of AI separation."""
    from . import multitrack, waveform

    manifest = json.loads((song_dir / "tracks.json").read_text(encoding="utf-8"))
    tracks = [(song_dir / "tracks" / t["file"], t["group"]) for t in manifest]
    emit(type="device", device="multitrack")
    stems = multitrack.build_stems(
        tracks, song_dir / "work", song_dir / "stems", song_dir / song["original_file"],
        lambda f: prog("separate", f),
    )
    for path in stems.values():
        waveform.get_or_create(path)
    emit(type="separated", stems=list(stems), device="multitrack", mix=str(song_dir / song["original_file"]))


def analyze_main(song_id: str, mix: Path) -> None:
    """Second process of a job: key/BPM analysis of the separated stems."""
    from . import analysis, config

    song_dir = config.SONGS_DIR / song_id
    stems = {p.stem: p for p in sorted((song_dir / "stems").glob("*.flac"))}
    emit(type="progress", stage="analyze", progress=0.9)
    result = analysis.analyze(stems, mix)
    emit(type="progress", stage="analyze", progress=1.0)
    if mix.name == "source.wav":  # intermediate; regenerated from the original when needed
        mix.unlink(missing_ok=True)
    emit(type="result", stems=list(stems), analysis=result)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # report every failure to the parent
        emit(type="error", message=f"{type(exc).__name__}: {exc}", trace=traceback.format_exc()[-2000:])
        sys.exit(1)
