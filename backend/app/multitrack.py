"""Multitrack import: many individual tracks (Kick.wav, Bass DI.wav, Lead Vox.wav…)
become TRACK ROOM's instrument stems.

1. Each track is assigned to a group (vocals, drums, bass, guitar, piano, other)
   by its file name; the user can correct the assignment before importing.
2. Every track is decoded to 44.1 kHz stereo float. Multitracks exported from a
   session all start at 0:00, so tracks are aligned at the first sample and the
   shorter ones are padded with silence (duration = longest track).
3. Tracks of the same group are summed into one stem. One shared gain avoids
   clipping and keeps the balance between stems. The sum of all stems is the
   song's reference mix.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from . import audio_io
from .config import PROC_SAMPLE_RATE

GROUPS = ["vocals", "drums", "bass", "guitar", "piano", "other"]

# Checked in order: the first matching group wins. Word-ish boundaries keep
# "bass drum" in drums and "lead gtr" in guitar.
_RULES: list[tuple[str, re.Pattern[str]]] = [
    # Unambiguous drum words first ("bass drum" must not become bass).
    ("drums", re.compile(r"bass ?drum|\bbd\b|kick|\bkik\b|snare|\bsnr\b|\bsn\b|hi ?hat|\bhh\b|\btoms?\b|"
                         r"floor ?tom|overhead|cymbal|\bride\b|\bcrash\b|\bdrums?\b|\bkit\b")),
    ("guitar", re.compile(r"gtr|guitar|guit|\bgit\b|dobro|banjo|mandolin|ukulele")),
    ("bass", re.compile(r"bass|\bbs\b|contrabass|upright")),
    ("piano", re.compile(r"piano|\bpno\b|keys|keyboard|rhodes|wurli|organ|hammond|\bclav|epiano|\bep\b")),
    ("vocals", re.compile(r"vox|vocal|\bvoc|\bvx\b|\blead ?v|\bbvs?\b|backing|harmony|\bharm\b|choir|adlib|"
                          r"\bdbl\b|\bvoice|\bsing|\bgang\b")),
    # Ambiguous ambience/percussion words last ("Gtr Room" stays guitar).
    ("drums", re.compile(r"\brooms?\b|\boh\b|perc|clap|shaker|tamb|conga|bongo|cowbell")),
]


def classify(filename: str) -> str:
    """Guess the instrument group of a track from its file name (and folder)."""
    name = Path(filename).stem.lower()
    name = re.sub(r"[_\-.]+", " ", name)
    name = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", name)  # "Gtr1" -> "gtr 1"
    for group, rx in _RULES:
        if rx.search(name):
            return group
    return "other"


ProgressFn = Callable[[float], None]


def build_stems(tracks: list[tuple[Path, str]], work: Path, out_dir: Path, mix_path: Path,
                progress: ProgressFn) -> dict[str, Path]:
    """Decode, align and sum `tracks` [(file, group)] into one FLAC per group.

    Writes the full mix to `mix_path` (FLAC) and returns {group: stem path}.
    """
    if not tracks:
        raise ValueError("Nenhuma faixa para importar.")
    work.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    sr = PROC_SAMPLE_RATE

    # 1. decode every track (these WAVs are also the alignment reference)
    decoded: list[tuple[Path, str]] = []
    for i, (src, group) in enumerate(tracks):
        dst = work / f"t{i:03d}.wav"
        audio_io.to_wav(src, dst, sr)
        decoded.append((dst, group))
        progress(0.5 * (i + 1) / len(tracks))
    total = max(sf.info(str(p)).frames for p, _ in decoded)
    groups = [g for g in GROUPS if any(gr == g for _, gr in decoded)]

    # 2. sum per group, streaming 30 s blocks (bounded memory regardless of track count)
    tmp = {g: work / f"{g}.f32.wav" for g in groups}
    writers = {g: sf.SoundFile(str(p), "w", sr, 2, subtype="FLOAT") for g, p in tmp.items()}
    readers = [(sf.SoundFile(str(p)), g) for p, g in decoded]
    block = sr * 30
    peak, mix_peak = 0.0, 0.0
    try:
        for start in range(0, total, block):
            n = min(block, total - start)
            acc = {g: np.zeros((n, 2), np.float32) for g in groups}
            for r, g in readers:
                data = r.read(n, dtype="float32", always_2d=True)
                if data.shape[1] == 1:
                    data = np.repeat(data, 2, axis=1)
                acc[g][: len(data)] += data  # shorter tracks: implicit silence
            mix = sum(acc.values())
            for g in groups:
                writers[g].write(acc[g])
                peak = max(peak, float(np.abs(acc[g]).max()))
            mix_peak = max(mix_peak, float(np.abs(mix).max()))
            progress(0.5 + 0.3 * min(1.0, (start + n) / total))
    finally:
        for w in writers.values():
            w.close()
        for r, _ in readers:
            r.close()

    # 3. one shared gain for stems AND mix (keeps their relationship exact)
    gain = 0.999 / max(peak, mix_peak) if max(peak, mix_peak) > 0.999 else 1.0
    final: dict[str, Path] = {}
    readers2 = {g: sf.SoundFile(str(p)) for g, p in tmp.items()}
    outs = {g: sf.SoundFile(str(out_dir / f"{g}.flac"), "w", sr, 2, subtype="PCM_24", format="FLAC") for g in groups}
    mix_out = sf.SoundFile(str(mix_path), "w", sr, 2, subtype="PCM_24", format="FLAC")
    try:
        for start in range(0, total, block):
            mix = None
            for g in groups:
                data = readers2[g].read(block, dtype="float32", always_2d=True) * gain
                outs[g].write(data)
                mix = data if mix is None else mix + data
            mix_out.write(mix)
            progress(0.8 + 0.2 * min(1.0, (start + block) / total))
    finally:
        for f in (*readers2.values(), *outs.values(), mix_out):
            f.close()
    for g, p in tmp.items():
        p.unlink(missing_ok=True)
        final[g] = out_dir / f"{g}.flac"
    for p, _ in decoded:
        p.unlink(missing_ok=True)
    return final
