"""FFmpeg helpers (bundled binary from imageio-ffmpeg, no system install needed)."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import imageio_ffmpeg

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class AudioError(Exception):
    """Raised when a file cannot be decoded or has no audio stream."""


def probe(path: Path) -> dict:
    """Return {'duration': seconds, 'has_audio': bool} by parsing ffmpeg -i output."""
    proc = subprocess.run(
        [FFMPEG, "-hide_banner", "-i", str(path)],
        capture_output=True, text=True, errors="replace", creationflags=_NO_WINDOW,
    )
    info = proc.stderr
    if "Invalid data found" in info or "No such file" in info:
        raise AudioError("Arquivo inválido ou corrompido: o FFmpeg não conseguiu lê-lo.")
    has_audio = bool(re.search(r"Stream #\S+.*: Audio:", info))
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", info)
    duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None
    return {"duration": duration, "has_audio": has_audio}


def to_wav(src: Path, dst: Path, sample_rate: int) -> None:
    """Decode any audio/video file to 32-bit float stereo WAV (no quality loss for processing).

    Video streams are dropped (-vn). Resampling uses a high-quality swr windowed-sinc filter (soxr is not in the bundled build).
    """
    tmp = dst.with_suffix(".tmp.wav")
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
        "-vn", "-map", "0:a:0", "-ac", "2", "-ar", str(sample_rate),
        "-af", "aresample=resampler=swr:filter_size=64:phase_shift=10:linear_interp=1",
        "-c:a", "pcm_f32le", str(tmp),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", creationflags=_NO_WINDOW)
    if proc.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise AudioError(f"Falha ao converter o áudio: {proc.stderr.strip()[-400:]}")
    tmp.replace(dst)
