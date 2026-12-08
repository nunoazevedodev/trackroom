"""Hardware detection and device selection for separation."""
from __future__ import annotations

import psutil

# Demucs v4 with default segments peaks at roughly 2-3 GB of VRAM.
MIN_VRAM_GB = 2.5


def detect() -> dict:
    import torch  # imported lazily: only the worker process needs it

    info: dict = {
        "torch": torch.__version__,
        "ram_total_gb": round(psutil.virtual_memory().total / 1024**3, 1),
        "ram_available_gb": round(psutil.virtual_memory().available / 1024**3, 1),
        "cpu_threads": psutil.cpu_count(logical=True),
        "cuda_available": torch.cuda.is_available(),
        "gpu_name": None,
        "vram_total_gb": None,
        "vram_free_gb": None,
    }
    if torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        free, total = torch.cuda.mem_get_info(0)
        info.update(
            gpu_name=props.name,
            vram_total_gb=round(total / 1024**3, 2),
            vram_free_gb=round(free / 1024**3, 2),
        )
    info["recommended_device"] = choose_device(info)
    return info


def choose_device(info: dict) -> str:
    if info.get("cuda_available") and (info.get("vram_free_gb") or 0) >= MIN_VRAM_GB:
        return "cuda"
    return "cpu"
