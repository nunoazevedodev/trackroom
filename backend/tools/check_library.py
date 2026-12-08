"""Verify the integrity of the TRACK ROOM library.

For every project: the files the database refers to exist; every stem has
exactly the same length; stems are time-aligned with the original (the sum of
the stems correlates best with the original at lag 0); the sum reconstructs
the original reasonably; waveform caches and meta.json are present.

Usage (from backend/):  .venv\Scripts\python -m tools.check_library [--quick]
--quick skips the audio comparison (only checks files and lengths).
"""
from __future__ import annotations

import subprocess
import sys

import numpy as np
import soundfile as sf

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

from app import audio_io, config, db, storage  # noqa: E402

SR = config.PROC_SAMPLE_RATE
WINDOW = (30.0, 20.0)  # compare 20 s starting at 0:30 (or the start for short songs)


def _decode(path, start, dur):
    raw = subprocess.run(
        # Output-side seek (-ss after -i): decodes from the start exactly like the
        # pipeline does, so codec priming delay (AAC/MP3) is handled identically.
        [audio_io.FFMPEG, "-loglevel", "error", "-i", str(path), "-ss", str(start), "-t", str(dur),
         "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
        capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def check(song: dict, quick: bool, notes: list[str]) -> list[str]:
    problems: list[str] = []
    d = storage.song_dir(song["id"])
    if not (d / song["original_file"]).exists():
        problems.append("arquivo original ausente")
    if not (d / "meta.json").exists():
        problems.append("meta.json ausente")
    if song["status"] != "done":
        return problems + [f"status = {song['status']}"]
    lengths = {}
    for stem in song["stems"]:
        p = d / "stems" / f"{stem}.flac"
        if not p.exists():
            problems.append(f"faixa {stem} ausente")
            continue
        lengths[stem] = sf.info(str(p)).frames
        if not (d / "stems" / f"{stem}.peaks").exists():
            notes.append(f"forma de onda de {stem} ainda não gerada (é criada ao abrir o projeto)")
    if len(set(lengths.values())) > 1:
        problems.append(f"faixas com durações diferentes: {lengths}")
    if lengths and song["duration"]:
        diff = abs(next(iter(lengths.values())) / SR - song["duration"])
        if diff > 0.1:
            problems.append(f"duração das faixas difere do original em {diff:.2f} s")
    if quick or not lengths or len(lengths) != len(song["stems"]):
        return problems

    start = WINDOW[0] if (song["duration"] or 0) > WINDOW[0] + WINDOW[1] else 0.0
    n = int(WINDOW[1] * SR)
    mix = _decode(d / song["original_file"], start, WINDOW[1])[:n]
    total = sum(sf.read(str(d / "stems" / f"{s}.flac"), start=int(start * SR), frames=len(mix), dtype="float32")[0]
                for s in song["stems"])
    m = min(len(mix), len(total))
    mix, total = mix[:m, 0], total[:m, 0]
    lags = range(-64, 65)
    corr = [float(np.dot(mix[100:-100], np.roll(total, k)[100:-100])) for k in lags]
    best = list(lags)[int(np.argmax(corr))]
    if best != 0:
        problems.append(f"faixas desalinhadas em {best} amostras ({best / SR * 1000:.2f} ms)")
    g = float(np.dot(total, mix) / (np.dot(total, total) + 1e-12))
    snr = 10 * np.log10(np.sum(mix**2) / (np.sum((mix - g * total) ** 2) + 1e-12))
    song["_snr"] = round(snr, 1)
    if snr < 10:
        problems.append(f"soma das faixas reconstrói mal o original (SNR {snr:.1f} dB)")
    return problems


def main() -> int:
    quick = "--quick" in sys.argv
    db.init()
    songs = db.list_songs()
    bad = 0
    for s in songs:
        notes: list[str] = []
        probs = check(s, quick, notes)
        tag = "OK " if not probs else "!! "
        bad += bool(probs)
        extra = f" - SNR {s['_snr']:.1f} dB, alinhamento 0 amostras" if "_snr" in s and not probs else ""
        print(f"{tag}{s['title'][:40]:40s} [{s['model']}, {len(s['stems'])} faixas, {(s['duration'] or 0) / 60:.1f} min]{extra}")
        for p in probs:
            print(f"     - {p}")
        for n in notes:
            print(f"     (aviso) {n}")
    print(f"\n{len(songs)} projetos, {bad} com problemas.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
