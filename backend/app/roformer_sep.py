"""RoFormer inference shared by the new separation engine.

- BS-RoFormer SW (6 stems: bass, drums, other, vocals, guitar, piano) — top of the
  MVSep guitar leaderboard (guitar SDR ~9.05). Weights: community mirror
  FractalSurfer/BS-RoFormer-SW-6stem (byte-identical to enerjazzer/BS-ROFO-SW-Fixed),
  licence unknown; checked by SHA-256 and loaded with weights_only=True.
- Overlap-add exactly like the MSST reference demixer: fixed-size chunks, linear
  fades at the chunk borders, reflect padding at the song edges.
- Accumulators can live in disk-backed memmaps so a long song doesn't need GBs of RAM.
"""
from __future__ import annotations

import hashlib
import logging
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable

import numpy as np

log = logging.getLogger("trackroom.roformer")

CACHE = Path.home() / ".cache" / "trackroom"
VENDOR = Path(__file__).parent / "vendor" / "roformer"
SW_URL = "https://huggingface.co/FractalSurfer/BS-RoFormer-SW-6stem/resolve/main/BS-Rofo-SW-Fixed.ckpt"
SW_SHA256 = "24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e"
SW_PATH = CACHE / "bs_roformer_sw.ckpt"
SW_STEMS = ["bass", "drums", "other", "vocals", "guitar", "piano"]
SR = 44100

Progress = Callable[[float], None]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def ensure_file(path: Path, url: str, sha256: str, label: str) -> Path:
    if path.exists() and _sha256(path) == sha256:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    log.info("downloading %s", label)
    urllib.request.urlretrieve(url, tmp)
    if _sha256(tmp) != sha256:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"O arquivo do modelo {label} baixado não confere (checksum). Tente de novo.")
    tmp.replace(path)
    return path


def load_sw(device: str):
    import torch
    import yaml

    from .vendor.roformer.bs_roformer import BSRoformer

    cfg = yaml.load((VENDOR / "bs_roformer_sw.yaml").read_text(encoding="utf-8"), Loader=yaml.FullLoader)
    model = BSRoformer(**cfg["model"])
    state = torch.load(ensure_file(SW_PATH, SW_URL, SW_SHA256, "BS-RoFormer SW (~700 MB)"),
                       map_location="cpu", weights_only=True)
    model.load_state_dict(state, strict=True)
    return model.eval().to(device), int(cfg["audio"]["chunk_size"])


def demix(model, mix: np.ndarray, chunk: int, n_out: int, device: str, overlap: int = 2,
          progress: Progress | None = None, workdir: Path | None = None) -> np.ndarray:
    """Overlap-add inference. mix: (samples, 2) float32. Returns (n_out, samples, 2)
    (a memmap in `workdir` when given, so long songs don't need the RAM)."""
    import torch

    n = len(mix)
    step = chunk // overlap
    fade = chunk // 10
    border = chunk - step
    x = np.ascontiguousarray(mix.T, dtype=np.float32)  # (2, n)
    if n > 2 * border and border > 0:
        x = np.pad(x, ((0, 0), (border, border)), mode="reflect")
    else:
        border = 0
    total = x.shape[1]
    shape = (n_out, 2, total)
    if workdir is not None:
        acc = np.lib.format.open_memmap(workdir / "acc.npy", mode="w+", dtype=np.float32, shape=shape)
        acc[:] = 0
    else:
        acc = np.zeros(shape, np.float32)
    counter = np.zeros(total, np.float32)
    window = np.ones(chunk, np.float32)
    window[:fade] = np.linspace(0, 1, fade, dtype=np.float32)
    window[-fade:] = np.linspace(1, 0, fade, dtype=np.float32)
    starts = list(range(0, total, step))
    use_amp = device == "cuda"
    with torch.inference_mode():
        for k, start in enumerate(starts):
            part = x[:, start:start + chunk]
            size = part.shape[1]
            if size < chunk:
                mode = "reflect" if size > chunk // 2 else "constant"
                part = np.pad(part, ((0, 0), (0, chunk - size)), mode=mode)
            t = torch.from_numpy(np.ascontiguousarray(part))[None].to(device)
            with torch.autocast("cuda", dtype=torch.float16, enabled=use_amp):
                y = model(t)
            y = y.float().cpu().numpy()[0]  # (n_out, 2, chunk) or (2, chunk)
            if y.ndim == 2:
                y = y[None]
            w = window.copy()
            if start == 0:
                w[:fade] = 1
            if start + step >= total:
                w[-fade:] = 1
            acc[:, :, start:start + size] += y[:, :, :size] * w[:size]
            counter[start:start + size] += w[:size]
            if progress:
                progress((k + 1) / len(starts))
    acc /= np.maximum(counter, 1e-8)
    if border:
        acc = acc[:, :, border:total - border]
    return np.transpose(acc, (0, 2, 1))  # (n_out, n, 2)


def separate_sw(mix: np.ndarray, device: str, progress: Progress | None = None,
                workdir: Path | None = None) -> dict[str, np.ndarray]:
    """6-stem separation with BS-RoFormer SW. Returns {stem: (samples, 2) float32}."""
    import torch

    model, chunk = load_sw(device)
    try:
        out = demix(model, mix, chunk, len(SW_STEMS), device, overlap=2, progress=progress, workdir=workdir)
    finally:
        del model
        if device == "cuda":
            torch.cuda.empty_cache()
    return {name: out[i] for i, name in enumerate(SW_STEMS)}


def tempdir(base: Path) -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix=".roformer-", dir=base)
