"""Test setup: every test session uses a throw-away data directory, and the
separation worker is replaced by a recorder so tests never start PyTorch."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

_TMP = Path(tempfile.mkdtemp(prefix="trackroom-test-"))
os.environ["TRACKROOM_DATA"] = str(_TMP)
os.environ["TRACKROOM_SKIP_HW"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    queued: list[str] = []
    monkeypatch.setattr(main.worker, "enqueue", queued.append)
    # Songs left "queued" by earlier tests must not be picked up by the real worker.
    monkeypatch.setattr(main.worker, "recover", lambda: None)
    monkeypatch.setattr(main.covers, "ensure_async", lambda *a, **k: None)  # no network in tests
    with TestClient(main.app) as c:
        c.queued = queued  # type: ignore[attr-defined]
        yield c


_WAV_COUNTER = [0]  # session-wide, so files never repeat across tests (would be duplicates)


@pytest.fixture()
def wav_bytes(tmp_path):
    """Factory for small, unique (distinct hash) stereo WAV files."""
    counter = _WAV_COUNTER

    def make(seconds: float = 2.0, freq: float = 440.0) -> bytes:
        counter[0] += 1
        sr = 44100
        t = np.arange(int(sr * seconds)) / sr
        y = 0.3 * np.sin(2 * np.pi * (freq + counter[0]) * t)
        p = tmp_path / f"t{counter[0]}.wav"
        sf.write(p, np.stack([y, y], axis=1), sr)
        return p.read_bytes()

    return make
