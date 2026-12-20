"""Music source separation with Demucs v4, streamed in chunks to bound RAM usage.

The track is processed in ~30 s blocks with a 4 s overlap that is linearly
cross-faded, so memory stays constant regardless of song length. Each block is
separated by `demucs.apply.apply_model`, which itself splits into the model's
training segment size with overlap-add (that is where most of the quality comes
from). Output is first written as float32 WAV, then peak-safe converted to
24-bit FLAC with a single gain shared by all stems (preserves the relative mix).
"""
from __future__ import annotations

import gc
import logging
import os
import sys
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf
import torch

import demucs.apply
from demucs.apply import BagOfModels, apply_model
from demucs.pretrained import get_model

log = logging.getLogger("trackroom.separation")

from .config import MODELS  # noqa: E402

BLOCK_S = 30
OVERLAP_S = 4

ProgressFn = Callable[[float], None]


class _ProgressTqdm:
    """Drop-in replacement for the `tqdm` module used inside demucs.apply.

    Demucs calls `tqdm.tqdm(futures, ...)` once per sub-model (4 times for the
    bagged htdemucs_ft). We translate iteration into a 0..1 fraction of the
    current block.
    """

    def __init__(self, n_models: int, cb: ProgressFn) -> None:
        self.n_models, self.cb, self.model_idx = n_models, cb, 0

    def tqdm(self, iterable, **_kw):  # noqa: D401 - mimic tqdm API
        items = list(iterable)
        m = self.model_idx
        self.model_idx += 1
        for i, x in enumerate(items):
            self.cb(min(1.0, (m + i / max(1, len(items))) / self.n_models))
            yield x


PlanEntry = tuple[str, "list[float] | None", "set[str] | None"]


def _yaml_plan(name: str) -> list[tuple[str, list[float] | None]]:
    from demucs.pretrained import REMOTE_ROOT

    import yaml

    cfg = yaml.safe_load((REMOTE_ROOT / f"{name}.yaml").read_text())
    sigs = cfg["models"]
    return list(zip(sigs, cfg.get("weights") or [None] * len(sigs)))


def model_plan(name: str) -> list[PlanEntry]:
    """Return [(network signature, per-source weights, allowed stem names)].

    - Bags such as htdemucs_ft are 4 specialist networks, each weighted 1 for a
      single source. Running them one at a time (instead of loading the whole
      bag) keeps only ~1 network in RAM: that is what makes htdemucs_ft fit on
      an 8 GB machine.
    - Composite models (config.MODELS[name]["parts"]) take each stem from the
      model that does it best, e.g. vocals/drums/bass from htdemucs_ft and
      guitar/piano/other from htdemucs_6s.
    """
    from .config import MODELS

    parts = MODELS.get(name, {}).get("parts")
    if not parts:
        return [(sig, w, None) for sig, w in _yaml_plan(name)]
    plan: list[PlanEntry] = []
    for base, stems in parts:
        plan += [(sig, w, set(stems)) for sig, w in _yaml_plan(base)]
    return plan


def load_model(sig: str):
    model = get_model(sig)
    if isinstance(model, BagOfModels):  # a signature always maps to one network
        model = model.models[0]
    model.eval()
    return model


def _separate_block(model, block: np.ndarray, device: str, cb: ProgressFn) -> np.ndarray:
    """block: (frames, 2) float32 -> (n_sources, frames, 2)."""
    demucs.apply.tqdm = _ProgressTqdm(1, cb)  # type: ignore[assignment]
    wav = torch.from_numpy(block.T.copy())  # (2, frames)
    ref = wav.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    wav = (wav - mean) / std
    with torch.inference_mode():
        out = apply_model(model, wav[None], device=device, shifts=1, split=True, overlap=0.25, progress=True)[0]
    out = out * std + mean
    res = out.cpu().numpy().transpose(0, 2, 1).astype(np.float32)
    del out, wav
    if device == "cuda":
        torch.cuda.empty_cache()
    return res


def _is_gpu_failure(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return any(k in msg for k in ("cuda", "out of memory", "cudnn", "cublas"))


def _run_network(sig: str, weights: list[float] | None, allowed: set[str] | None, src_wav: Path,
                 out_dir: Path, tag: str, device: str, progress: ProgressFn
                 ) -> tuple[str, dict[str, tuple[Path, float, float]]]:
    """Separate the whole file with one network, streaming 30 s blocks with
    cross-faded overlap. Writes the sources this network contributes (non-zero
    weight and allowed by the plan) as float32 WAV.
    Returns (device actually used, {stem: (temp file, weight, peak)})."""
    model = load_model(sig)
    sr = model.samplerate
    names: list[str] = list(model.sources)
    wts = weights or [1.0] * len(names)
    wanted = [i for i, n in enumerate(names) if wts[i] > 0 and (allowed is None or n in allowed)]
    if not wanted:
        del model
        return device, {}
    out_paths = {i: out_dir / f"{names[i]}.{tag}.f32.wav" for i in wanted}
    info = sf.info(str(src_wav))
    if info.samplerate != sr:
        raise RuntimeError(f"Taxa de amostragem inesperada {info.samplerate} (esperado {sr}).")
    total = info.frames
    block, ov = BLOCK_S * sr, OVERLAP_S * sr
    starts = [0]
    while starts[-1] + block < total:
        starts.append(starts[-1] + block - ov)

    writers = {i: sf.SoundFile(str(out_paths[i]), "w", sr, 2, subtype="FLOAT") for i in wanted}
    peaks = {i: 0.0 for i in wanted}
    fade_in = np.linspace(0, 1, ov, dtype=np.float32)[:, None]
    tail: np.ndarray | None = None
    try:
        with sf.SoundFile(str(src_wav)) as f:
            for bi, start in enumerate(starts):
                f.seek(start)
                data = f.read(min(block, total - start), dtype="float32", always_2d=True)
                cb = lambda x, bi=bi: progress((bi + x) / len(starts))  # noqa: E731
                try:
                    est = _separate_block(model, data, device, cb)
                except RuntimeError as exc:
                    if device != "cuda" or not _is_gpu_failure(exc):
                        raise
                    # GPU failed (VRAM taken by other apps, driver reset...): finish on CPU.
                    # Reload weights from disk; the CUDA context may be unusable.
                    print(f"GPU falhou ({exc}); continuando na CPU", file=sys.stderr, flush=True)
                    del model
                    gc.collect()
                    device = "cpu"
                    torch.set_num_threads(max(1, (os.cpu_count() or 2) - 1))
                    model = load_model(sig)
                    est = _separate_block(model, data, device, cb)
                est = est[wanted]
                is_last = bi == len(starts) - 1
                if tail is not None:
                    est[:, :ov] = tail * (1 - fade_in) + est[:, :ov] * fade_in
                keep = est if is_last else est[:, : len(data) - ov]
                tail = None if is_last else est[:, len(data) - ov :].copy()
                for j, i in enumerate(wanted):
                    writers[i].write(keep[j])
                    peaks[i] = max(peaks[i], float(np.abs(keep[j]).max()))
                del est, keep, data
                gc.collect()
    finally:
        for w in writers.values():
            w.close()
        del model
        gc.collect()
        if device == "cuda":
            torch.cuda.empty_cache()
    return device, {names[i]: (out_paths[i], wts[i], peaks[i]) for i in wanted}


def _merge_into(merged: dict, src: str, dst: str, out_dir: Path, sr: int) -> dict:
    """Sum stem `src` into `dst` (float, streamed) and drop `src`."""
    if src not in merged or dst not in merged:
        return merged
    a_path, b_path = merged[dst][0], merged[src][0]
    out = out_dir / f"{dst}.sum.f32.wav"
    peak = 0.0
    with sf.SoundFile(str(a_path)) as a, sf.SoundFile(str(b_path)) as b, \
            sf.SoundFile(str(out), "w", sr, 2, subtype="FLOAT") as w:
        while True:
            x = a.read(sr * 30, dtype="float32", always_2d=True)
            y = b.read(sr * 30, dtype="float32", always_2d=True)
            if not len(x) and not len(y):
                break
            n = max(len(x), len(y))
            acc = np.zeros((n, 2), np.float32)
            acc[:len(x)] += x
            acc[:len(y)] += y
            peak = max(peak, float(np.abs(acc).max()))
            w.write(acc)
    a_path.unlink()
    b_path.unlink()
    merged = dict(merged)
    del merged[src]
    merged[dst] = (out, peak)
    return merged


def _split_guitar(merged: dict, out_dir: Path, sr: int, device: str, progress: ProgressFn,
                  refined: bool = False) -> dict:
    """guitar -> guitar_rhythm + guitar_lead. On any failure keep the single guitar stem.
    refined: re-estimate both with joint soft masks (less solo left in the rhythm track)."""
    from . import guitar_split

    def run(dev: str):
        lead, rhythm = guitar_split.split(guitar, dev, progress)
        return guitar_split.refine(guitar, lead, 2.0) if refined else (lead, rhythm)

    g_path = merged["guitar"][0]
    try:
        guitar, _ = sf.read(str(g_path), dtype="float32", always_2d=True)
        try:
            lead, rhythm = run(device)
        except Exception as exc:
            if device != "cuda" or not _is_gpu_failure(exc):
                raise
            log.warning("guitar split on GPU failed (%s); retrying on CPU", exc)
            lead, rhythm = run("cpu")
    except Exception:
        log.exception("lead/rhythm guitar split failed; keeping a single guitar stem")
        return merged
    merged = dict(merged)
    for name, data in (("guitar_rhythm", rhythm), ("guitar_lead", lead)):
        path = out_dir / f"{name}.f32.wav"
        sf.write(str(path), data, sr, subtype="FLOAT")
        merged[name] = (path, float(np.abs(data).max()))
    del merged["guitar"]
    g_path.unlink()
    return merged


def _run_sw(src_wav: Path, stems: list[str], out_dir: Path, sr: int, device: str,
            progress: ProgressFn) -> tuple[str, dict[str, tuple[Path, float, float]]]:
    """BS-RoFormer SW pass; keeps only `stems`. Accumulates on disk (memmap) to spare RAM."""
    from . import roformer_sep

    mix, _ = sf.read(str(src_wav), dtype="float32", always_2d=True)
    for attempt_device in ([device, "cpu"] if device == "cuda" else [device]):
        try:
            with roformer_sep.tempdir(out_dir) as tmp:
                out = roformer_sep.separate_sw(mix, attempt_device, progress, workdir=Path(tmp))
                parts = {}
                for stem in stems:
                    data = np.array(out[stem], dtype=np.float32)  # copy: detach from the memmap
                    path = out_dir / f"sw-{stem}.f32.wav"
                    sf.write(str(path), data, sr, subtype="FLOAT")
                    parts[stem] = (path, 1.0, float(np.abs(data).max()))
                    del data
                del out
                gc.collect()  # release the memmap before the temp dir is removed (Windows locks it)
            return attempt_device, parts
        except Exception as exc:
            if attempt_device != "cuda" or not _is_gpu_failure(exc):
                raise
            log.warning("BS-RoFormer SW on GPU failed (%s); retrying on CPU", exc)
            torch.cuda.empty_cache()
    raise RuntimeError("unreachable")


def separate(src_wav: Path, out_dir: Path, model_name: str, device: str, progress: ProgressFn) -> tuple[dict[str, Path], str]:
    """Separate `src_wav` into stems in `out_dir`. Returns ({stem: path}, device_used)."""
    plan = model_plan(model_name)
    out_dir.mkdir(parents=True, exist_ok=True)
    sr = sf.info(str(src_wav)).samplerate

    # contributions[stem] = [(temp file, weight, peak)], in the order networks run.
    contributions: dict[str, list[tuple[Path, float, float]]] = {}
    spec = MODELS.get(model_name, {})
    post = spec.get("post", [])
    sw_stems = spec.get("roformer_sw", [])
    splits = any(p.startswith("split_guitar") for p in post)
    # Progress bar shares: Demucs networks, then BS-RoFormer SW (slowest), then the guitar split.
    d_end = 0.3 if sw_stems else (0.8 if splits else 1.0)
    sw_end = 0.88 if sw_stems else d_end
    for k, (sig, weights, allowed) in enumerate(plan):
        device, parts = _run_network(sig, weights, allowed, src_wav, out_dir, f"part{k}", device,
                                     lambda f, k=k: progress(d_end * (k + f) / len(plan)))
        for stem, part in parts.items():
            contributions.setdefault(stem, []).append(part)
    if sw_stems:
        device, parts = _run_sw(src_wav, sw_stems, out_dir, sr, device,
                                lambda f: progress(d_end + (sw_end - d_end) * f))
        for stem, part in parts.items():
            contributions.setdefault(stem, []).append(part)
    share = sw_end

    # Weighted average when several networks produce the same stem (a single
    # contribution per stem for all models currently offered).
    merged: dict[str, tuple[Path, float]] = {}
    for stem, parts in contributions.items():
        if len(parts) == 1:
            merged[stem] = (parts[0][0], parts[0][2])
            continue
        dst = out_dir / f"{stem}.f32.wav"
        tot = sum(wt for _, wt, _ in parts)
        readers = [sf.SoundFile(str(p)) for p, _, _ in parts]
        peak = 0.0
        with sf.SoundFile(str(dst), "w", sr, 2, subtype="FLOAT") as wr:
            while True:
                chunks = [r.read(sr * 30, dtype="float32", always_2d=True) for r in readers]
                if not len(chunks[0]):
                    break
                acc = sum(c * (wt / tot) for c, (_, wt, _) in zip(chunks, parts))
                peak = max(peak, float(np.abs(acc).max()))
                wr.write(acc)
        for r in readers:
            r.close()
        for p, _, _ in parts:
            p.unlink()
        merged[stem] = (dst, peak)
    if not merged:
        raise RuntimeError("Nenhuma faixa foi gerada pelo modelo.")
    if "merge_piano_into_other" in post:
        merged = _merge_into(merged, "piano", "other", out_dir, sr)
    if splits and "guitar" in merged:
        merged = _split_guitar(merged, out_dir, sr, device, lambda f: progress(share + (1 - share) * f),
                               refined="split_guitar_refined" in post)

    # Float WAV -> 24-bit FLAC with one shared headroom gain (no clipping, relative mix preserved).
    peak = max(pk for _, pk in merged.values())
    gain = 0.999 / peak if peak > 0.999 else 1.0
    final: dict[str, Path] = {}
    for stem, (tmp, _) in merged.items():
        dst = out_dir / f"{stem}.flac"
        with sf.SoundFile(str(tmp)) as r, sf.SoundFile(str(dst), "w", sr, 2, subtype="PCM_24", format="FLAC") as w:
            for chunk in r.blocks(blocksize=sr * 30, dtype="float32", always_2d=True):
                w.write(chunk * gain)
        tmp.unlink()
        final[stem] = dst
    return final, device
