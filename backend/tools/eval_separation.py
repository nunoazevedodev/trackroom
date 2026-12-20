"""Compare the current separation engine with the new one on mixtures whose answer is known.

Test A (guitar/vocal extraction): guitar from song X + vocals/drums/bass/other from song Y,
  summed. Each engine must recover the guitar (and the vocals); SDR against the known parts.
Test B (lead vs rhythm): a lead-guitar passage + a rhythm-only passage, summed. Each method
  must give back both; the rhythm SDR measures how much solo leaks into the rhythm track.

SDR = 10*log10(|target|^2 / |target - estimate|^2): higher is better; +3 dB ~ half the error energy.
The reference parts are themselves earlier separations, so absolute numbers are optimistic for the
engine that produced them (Demucs); the comparison is still apples to apples.

Usage (from backend/):  .venv\\Scripts\\python -m tools.eval_separation
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db, guitar_split, roformer_sep, separation, storage  # noqa: E402

SR = 44100


def sdr(ref: np.ndarray, est: np.ndarray) -> float:
    n = min(len(ref), len(est))
    ref, est = ref[:n], est[:n]
    return float(10 * np.log10(np.sum(ref ** 2) / (np.sum((ref - est) ** 2) + 1e-12) + 1e-12))


def seg(song_id: str, stem: str, start: float, secs: float) -> np.ndarray:
    path = storage.song_dir(song_id) / "stems" / f"{stem}.flac"
    with sf.SoundFile(str(path)) as f:
        f.seek(int(start * SR))
        return f.read(int(secs * SR), dtype="float32", always_2d=True)


def find(title: str) -> dict:
    return next(s for s in db.list_songs() if s["title"].lower().startswith(title.lower()))


def demucs(mix: np.ndarray, model: str, tmp: Path) -> dict[str, np.ndarray]:
    src = tmp / f"mix-{model}.wav"
    sf.write(str(src), mix, SR, subtype="FLOAT")
    out, _ = separation.separate(src, tmp / f"out-{model}", model, "cuda", lambda f: None)
    return {k: sf.read(str(p), dtype="float32", always_2d=True)[0] for k, p in out.items()}


def main() -> None:
    db.init()
    secs = 30.0
    gx, ys = find("Livin"), find("Mágica")
    guitar = seg(gx["id"], "guitar", 60, secs)
    parts = {s: seg(ys["id"], s, 60, secs) for s in ("vocals", "drums", "bass", "other", "piano")}
    mix = guitar + sum(parts.values())
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        print(f"Test A — guitar of '{gx['title']}' + rest of '{ys['title']}', {secs:.0f} s")
        t0 = time.time()
        d6 = demucs(mix, "htdemucs_6s", tmp)
        dft = demucs(mix, "htdemucs_ft", tmp)
        t_old = time.time() - t0
        t0 = time.time()
        sw = roformer_sep.separate_sw(mix, "cuda")
        t_new = time.time() - t0
        print(f"  guitar SDR  current (htdemucs_6s): {sdr(guitar, d6['guitar']):6.2f} dB   new (BS-RoFormer SW): {sdr(guitar, sw['guitar']):6.2f} dB")
        print(f"  vocals SDR  current (htdemucs_ft): {sdr(parts['vocals'], dft['vocals']):6.2f} dB   new (BS-RoFormer SW): {sdr(parts['vocals'], sw['vocals']):6.2f} dB")
        print(f"  bass   SDR  current (htdemucs_ft): {sdr(parts['bass'], dft['bass']):6.2f} dB   new (BS-RoFormer SW): {sdr(parts['bass'], sw['bass']):6.2f} dB")
        print(f"  drums  SDR  current (htdemucs_ft): {sdr(parts['drums'], dft['drums']):6.2f} dB   new (BS-RoFormer SW): {sdr(parts['drums'], sw['drums']):6.2f} dB")
        print(f"  time: current {t_old:.0f} s, new {t_new:.0f} s (for {secs:.0f} s of audio)")

    cn = find("Comfortably")
    lead = seg(cn["id"], "guitar_lead", 120, secs)
    rhythm = seg(cn["id"], "guitar_rhythm", 200, secs)
    g = lead + rhythm
    print(f"\nTest B — solo (2:00) + rhythm-only passage (3:20) of '{cn['title']}', {secs:.0f} s")
    rows = []
    t0 = time.time(); l0, r0 = guitar_split.split(g, "cuda"); rows.append(("current: 1 pass, rhythm = guitar - lead", l0, r0, time.time() - t0))
    t0 = time.time(); lt = guitar_split.predict_lead(g, "cuda", tta=3); tt = time.time() - t0
    rows.append(("TTA x3, overlap 4", lt, g - lt, tt))
    for p in (1.0, 2.0, 3.0):
        t0 = time.time(); l2, r2 = guitar_split.refine(g, lt, p)
        rows.append((f"TTA x3 + joint masks p={p:g}", l2, r2, tt + time.time() - t0))
    for name, le, re, dt in rows:
        print(f"  {name:42s} lead {sdr(lead, le):6.2f} dB  rhythm {sdr(rhythm, re):6.2f} dB  ({dt:.0f} s)")


if __name__ == "__main__":
    main()
