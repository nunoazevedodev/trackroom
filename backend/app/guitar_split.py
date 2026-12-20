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


# ---------------------------------------------------------------------------
# Improved split (new engine). The legacy split() above is kept unchanged for A/B.
# ---------------------------------------------------------------------------

def predict_lead(guitar: np.ndarray, device: str = "cpu", tta: int = 3, overlap: int = 4,
                 progress=None) -> np.ndarray:
    """Lead estimate averaged over test-time augmentations (TTA):
    as-is, left/right swapped, polarity inverted (each undone after inference).
    Averaging independent passes cancels part of the model's random errors and the
    "metallic" artefacts without touching timbre; higher overlap removes window seams."""
    import torch

    from .roformer_sep import demix

    model = load_model(device)
    variants = [(lambda x: x, lambda y: y),
                (lambda x: x[:, ::-1], lambda y: y[:, ::-1]),
                (lambda x: -x, lambda y: -y)][:max(1, tta)]
    acc = np.zeros_like(guitar, dtype=np.float32)
    try:
        for i, (fwd, back) in enumerate(variants):
            def prog(f, i=i):
                if progress:
                    progress((i + f) / len(variants))
            out = demix(model, np.ascontiguousarray(fwd(guitar)), CHUNK, 1, device, overlap=overlap, progress=prog)
            acc += back(np.asarray(out[0]))
    finally:
        del model
        if device == "cuda":
            torch.cuda.empty_cache()
    lead = acc / len(variants)
    if lead.shape != guitar.shape or not np.isfinite(lead).all():
        raise RuntimeError("guitar model produced invalid audio")
    return lead


def refine(guitar: np.ndarray, lead: np.ndarray, power: float = 2.0, n_fft: int = 4096,
           hop: int = 1024) -> tuple[np.ndarray, np.ndarray]:
    """Joint soft-mask refinement of lead vs rhythm.

    The model only estimates the lead; plain subtraction (rhythm = guitar - lead) dumps
    every under-estimated bit of the solo into the rhythm track. Here both sources are
    re-estimated together from the guitar STFT with ratio masks
        M_lead = |L|^p / (|L|^p + |R|^p),  R = guitar - lead
    computed on the stereo power (same mask for L and R channels -> stereo image kept),
    applied to the original complex guitar spectrum (phase/transients kept). p > 1
    gives each time-frequency cell to the source that clearly dominates it, so solo
    residue that is weaker than the solo estimate moves from rhythm to lead.
    lead' + rhythm' == guitar exactly (rhythm' is the complement).
    """
    import torch

    g = torch.from_numpy(np.ascontiguousarray(guitar.T, dtype=np.float32))
    l_ = torch.from_numpy(np.ascontiguousarray(lead.T, dtype=np.float32))
    win = torch.hann_window(n_fft)
    spec = lambda x: torch.stft(x, n_fft, hop, window=win, return_complex=True)  # noqa: E731
    G, L = spec(g), spec(l_)
    R = G - L
    pl = (L.abs() ** 2).sum(0) ** (power / 2)
    pr = (R.abs() ** 2).sum(0) ** (power / 2)
    mask = pl / (pl + pr + 1e-12)
    lead2 = torch.istft(G * mask, n_fft, hop, window=win, length=g.shape[-1])
    lead2 = lead2.numpy().T.astype(np.float32)
    return lead2, (guitar - lead2).astype(np.float32)


def split_hq(guitar: np.ndarray, device: str = "cpu", progress=None, tta: int = 3,
             power: float = 2.0) -> tuple[np.ndarray, np.ndarray]:
    lead = predict_lead(guitar, device, tta=tta, progress=progress)
    if power and power > 0:
        return refine(guitar, lead, power)
    return lead, guitar - lead
