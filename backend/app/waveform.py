"""Waveform overview data ("peaks") for the timeline.

For each stem we store min/max sample values per 10 ms bin (both channels
combined) as interleaved int8 pairs: [min0, max0, min1, max1, ...]. A 5-minute
stem takes ~60 KB, small enough to send at once and zoom client-side. Files are
cached next to the stem (`stems/<name>.peaks`) and deleted with the stems when a
song is reprocessed.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import soundfile as sf

PEAKS_PER_SECOND = 100


def peaks_path(stem_file: Path) -> Path:
    return stem_file.with_suffix(".peaks")


def compute_peaks(audio: Path) -> bytes:
    with sf.SoundFile(str(audio)) as f:
        bin_frames = max(1, round(f.samplerate / PEAKS_PER_SECOND))
        chunk = bin_frames * 1000
        out: list[np.ndarray] = []
        for block in f.blocks(blocksize=chunk, dtype="float32", always_2d=True):
            n = len(block)
            pad = (-n) % bin_frames
            if pad:  # last partial bin: pad with its own edge value (doesn't invent peaks)
                block = np.concatenate([block, np.repeat(block[-1:], pad, axis=0)])
            bins = block.reshape(-1, bin_frames * block.shape[1])
            pair = np.stack([bins.min(axis=1), bins.max(axis=1)], axis=1)
            out.append(pair)
    data = np.concatenate(out) if out else np.zeros((0, 2), np.float32)
    return np.clip(np.round(data * 127), -127, 127).astype(np.int8).tobytes()


def get_or_create(stem_file: Path) -> bytes:
    cached = peaks_path(stem_file)
    if cached.exists() and cached.stat().st_mtime >= stem_file.stat().st_mtime:
        return cached.read_bytes()
    data = compute_peaks(stem_file)
    tmp = cached.with_suffix(".peaks.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, cached)
    return data
