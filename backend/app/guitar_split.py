"""Split a separated guitar stem into lead and rhythm guitar.

Model: community Mel-Band RoFormer "lead/rhythm guitar" checkpoint by listra92
(as used by the open-source Sound Razor project). Authorship/licence of the weights
are unverified; they are downloaded on first use to ~/.cache/trackroom and checked
against a fixed SHA-256, and loaded with weights_only=True (tensors only, no code).

The model predicts the LEAD guitar from the guitar stem; RHYTHM = guitar - lead, so
lead + rhythm always add back to the original guitar exactly.
"""
from __future__ import annotations

import hashlib
import json
import logging
import urllib.request
from pathlib import Path

import numpy as np

log = logging.getLogger("trackroom.guitar")

MODEL_URL = ("https://huggingface.co/noblebarkrr/mvsepless_resources/resolve/main/"
             "mel_band_roformer/mbr_lead_rhythm_guitar_listra92.ckpt")
MODEL_SHA256 = "b3c47bca33609ca1ba0bb2d2076410bfd1eb941b051b72afc1f3e24d12b17eef"
MODEL_PATH = Path.home() / ".cache" / "trackroom" / "lead_rhythm_listra92.ckpt"
CONFIG_PATH = Path(__file__).parent / "vendor" / "roformer" / "lead_rhythm.json"
SR = 44100
CHUNK, STEP, FADE = 132300, 66150, 13230  # 3 s windows, 50 % overlap, 0.3 s fades


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def ensure_weights() -> Path:
    """Download the checkpoint once and verify it; raise if the file doesn't match."""
    if MODEL_PATH.exists() and _sha256(MODEL_PATH) == MODEL_SHA256:
        return MODEL_PATH
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MODEL_PATH.with_suffix(".part")
    log.info("downloading lead/rhythm guitar model (~321 MB)")
    urllib.request.urlretrieve(MODEL_URL, tmp)
    if _sha256(tmp) != MODEL_SHA256:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("O modelo de guitarra base/solo baixado não confere (checksum). Tente de novo.")
    tmp.replace(MODEL_PATH)
    return MODEL_PATH


def load_model(device: str):
    import torch

    from .vendor.roformer.mel_band_roformer import MelBandRoformer

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    config["multi_stft_resolutions_window_sizes"] = tuple(config["multi_stft_resolutions_window_sizes"])
    model = MelBandRoformer(**config)
    state = torch.load(ensure_weights(), map_location="cpu", weights_only=True)
    model.load_state_dict(state, strict=True)
    return model.eval().to(device)


def split(guitar: np.ndarray, device: str = "cpu", progress=None) -> tuple[np.ndarray, np.ndarray]:
    """guitar: float32 array (samples, 2) at 44.1 kHz. Returns (lead, rhythm), same shape."""
    import torch

    if guitar.ndim != 2 or guitar.shape[1] != 2:
        raise ValueError("guitar stem must be stereo (samples, 2)")
    model = load_model(device)
    audio = torch.from_numpy(np.ascontiguousarray(guitar.T, dtype=np.float32))
    length = audio.shape[-1]
    padded = length > 2 * STEP
    if padded:
        audio = torch.nn.functional.pad(audio[None], (STEP, STEP), mode="reflect")[0]
    total = audio.shape[-1]
    result = torch.zeros_like(audio)
    counter = torch.zeros(total)
    window = torch.ones(CHUNK)
    window[:FADE] = torch.linspace(0, 1, FADE)
    window[-FADE:] = torch.linspace(1, 0, FADE)
    starts = list(range(0, total, STEP))
    with torch.inference_mode():
        for n, start in enumerate(starts):
            part = audio[:, start:start + CHUNK]
            size = part.shape[-1]
            mode = "reflect" if size > CHUNK // 2 else "constant"
            part = torch.nn.functional.pad(part[None], (0, CHUNK - size), mode=mode)
            pred = model(part.to(device))[0, ..., :size].float().cpu()
            blend = window.clone()
            if start == 0:
                blend[:FADE] = 1
            elif start + STEP >= total:
                blend[-FADE:] = 1
            result[:, start:start + size] += pred * blend[:size]
            counter[start:start + size] += blend[:size]
            if progress:
                progress((n + 1) / len(starts))
    result /= counter.clamp_min(1e-8)
    if padded:
        result = result[:, STEP:-STEP]
    lead = result.numpy().T.astype(np.float32)
    if lead.shape != guitar.shape or not np.isfinite(lead).all():
        raise RuntimeError("guitar model produced invalid audio")
    del model
    if device == "cuda":
        torch.cuda.empty_cache()
    return lead, guitar - lead
