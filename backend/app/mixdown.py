"""Mixdown export: sums the separated stems with the user's current mixer gains into a
lossless WAV (24-bit, original sample rate, stereo), streamed in blocks so RAM stays low."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import soundfile as sf

BLOCK = 1 << 18


def downloads_dir() -> Path:
    d = Path.home() / "Downloads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def safe_name(text: str) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", text).strip().rstrip(".")
    return text[:150] or "musica"


def unique_path(folder: Path, base: str, ext: str = ".wav") -> Path:
    p = folder / f"{base}{ext}"
    n = 2
    while p.exists():
        p = folder / f"{base} ({n}){ext}"
        n += 1
    return p


def _stretch(audio: np.ndarray, sr: int, speed: float, semitones: float) -> np.ndarray:
    """Key and speed change with Signalsmith Stretch (the same algorithm the player uses
    live). audio: (frames, 2) float32. Timing stays aligned with the original (latency handled)."""
    import python_stretch as ps

    st = ps.Signalsmith.Stretch()
    st.preset(2, sr)
    st.setTransposeSemitones(float(semitones))
    st.setTimeFactor(float(speed))
    return np.ascontiguousarray(st.process(np.ascontiguousarray(audio.T, dtype=np.float32)).T)


def mix(stems: dict[Path, float], dst: Path, speed: float = 1.0, semitones: float = 0.0) -> dict:
    """stems: {flac path: linear gain}. Two passes: peak first, then write; if the mix would clip,
    the whole file is scaled down uniformly (no limiter, no change of balance)."""
    active = {p: g for p, g in stems.items() if g > 0}
    if not active:
        raise ValueError("Todas as faixas estão mudas: não há nada para exportar.")
    infos = [sf.info(str(p)) for p in active]
    sr, frames = infos[0].samplerate, min(i.frames for i in infos)

    def blocks():
        readers = [sf.SoundFile(str(p)) for p in active]
        try:
            for start in range(0, frames, BLOCK):
                n = min(BLOCK, frames - start)
                out = np.zeros((n, 2), np.float64)
                for r, g in zip(readers, active.values()):
                    out += r.read(n, dtype="float64", always_2d=True)[:, :2] * g
                yield out
        finally:
            for r in readers:
                r.close()

    if abs(speed - 1) > 1e-6 or abs(semitones) > 1e-6:
        # Whole mix in memory (float32, ~170 MB for 8 min), then key/speed change.
        audio = _stretch(np.concatenate([b.astype(np.float32) for b in blocks()]), sr, speed, semitones)
        peak = float(np.abs(audio).max()) if len(audio) else 0.0
        scale = 0.999 / peak if peak > 0.999 else 1.0
        with sf.SoundFile(str(dst), "w", sr, 2, subtype="PCM_24", format="WAV") as w:
            for start in range(0, len(audio), BLOCK):
                w.write(audio[start:start + BLOCK] * scale)
        frames = len(audio)
    else:
        peak = max((float(np.abs(b).max()) for b in blocks()), default=0.0)
        scale = 0.999 / peak if peak > 0.999 else 1.0
        with sf.SoundFile(str(dst), "w", sr, 2, subtype="PCM_24", format="WAV") as w:
            for b in blocks():
                w.write(b * scale)
    return {"sample_rate": sr, "seconds": frames / sr,
            "reduced_db": round(float(-20 * np.log10(scale)), 1) if scale < 1 else 0.0}
