"""Render the TRACK ROOM logo (same design as frontend/public/favicon.svg) to assets/trackroom.ico."""
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.audio_io import FFMPEG  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def rrect(xx, yy, x, y, w, h, r):
    cx = np.clip(xx, x + r, x + w - r)
    cy = np.clip(yy, y + r, y + h - r)
    return (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r


def render(size: int) -> np.ndarray:
    ss = 4
    n = size * ss
    s = n / 24
    yy, xx = np.mgrid[0:n, 0:n] / s + 0.5 / s
    img = np.zeros((n, n, 4))
    outer = rrect(xx, yy, 0.3, 0.3, 23.4, 23.4, 6)
    inner = rrect(xx, yy, 0.9, 0.9, 22.2, 22.2, 5.4)
    img[outer] = (0.55, 0.55, 0.55, 1)  # border
    img[inner] = (0.08, 0.08, 0.08, 1)
    for x, h in zip([5, 8.5, 12, 15.5, 19], [6, 12, 16, 10, 7]):
        bar = rrect(xx, yy, x - 1, 12 - h / 2, 2, h, 1)
        img[bar] = (0.93, 0.93, 0.93, 1)
    img = img.reshape(size, ss, size, ss, 4).mean(axis=(1, 3))
    rgb = img[..., :3] / np.maximum(img[..., 3:], 1e-6)
    return (np.dstack([rgb, img[..., 3:]]) * 255).round().astype(np.uint8)


def png(arr: np.ndarray) -> bytes:
    h, w = arr.shape[:2]
    return subprocess.run([FFMPEG, "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}",
                           "-i", "pipe:0", "-f", "image2pipe", "-c:v", "png", "pipe:1"],
                          input=arr.tobytes(), capture_output=True, check=True).stdout


def main() -> None:
    sizes = [16, 24, 32, 48, 64, 128, 256]
    blobs = [png(render(s)) for s in sizes]
    out = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    for s, b in zip(sizes, blobs):
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(b), offset)
        offset += len(b)
    dest = ROOT / "assets" / "trackroom.ico"
    dest.write_bytes(out + b"".join(blobs))
    (ROOT / "assets" / "trackroom-256.png").write_bytes(blobs[-1])
    print(dest)


if __name__ == "__main__":
    main()
