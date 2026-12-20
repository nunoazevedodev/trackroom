"""full6 pipeline post-processing: piano folded into other, guitar split into rhythm + lead."""
import numpy as np
import soundfile as sf

from app import config, guitar_split, separation

SR = 44100


def _wav(path, data):
    sf.write(str(path), data.astype(np.float32), SR, subtype="FLOAT")
    return path, float(np.abs(data).max())


def test_full6_is_the_only_offered_and_default():
    assert config.OFFERED_MODELS == ["full6"] and config.DEFAULT_MODEL == "full6"
    assert config.MODELS["full6"]["stems"] == ["guitar_rhythm", "guitar_lead", "vocals", "drums", "bass", "other"]


def test_merge_piano_into_other(tmp_path):
    rng = np.random.default_rng(0)
    other, piano = rng.normal(0, .1, (SR, 2)), rng.normal(0, .1, (SR // 2, 2))
    merged = {"other": _wav(tmp_path / "o.wav", other), "piano": _wav(tmp_path / "p.wav", piano)}
    out = separation._merge_into(merged, "piano", "other", tmp_path, SR)
    assert set(out) == {"other"}
    got, _ = sf.read(str(out["other"][0]), dtype="float32", always_2d=True)
    expect = other.copy()
    expect[: len(piano)] += piano
    assert np.allclose(got, expect, atol=1e-6)


def test_split_guitar_rhythm_plus_lead_is_guitar(tmp_path, monkeypatch):
    g = np.random.default_rng(1).normal(0, .1, (SR, 2)).astype(np.float32)
    monkeypatch.setattr(guitar_split, "split", lambda x, device, progress=None: (x * .3, x - x * .3))
    out = separation._split_guitar({"guitar": _wav(tmp_path / "g.wav", g)}, tmp_path, SR, "cpu", lambda f: None)
    assert set(out) == {"guitar_rhythm", "guitar_lead"}
    r, _ = sf.read(str(out["guitar_rhythm"][0]), dtype="float32", always_2d=True)
    lead, _ = sf.read(str(out["guitar_lead"][0]), dtype="float32", always_2d=True)
    assert np.allclose(r + lead, g, atol=1e-6)


def test_split_guitar_failure_keeps_single_guitar(tmp_path, monkeypatch):
    g = np.zeros((SR, 2), np.float32)

    def boom(*a, **k):
        raise RuntimeError("offline")

    monkeypatch.setattr(guitar_split, "split", boom)
    out = separation._split_guitar({"guitar": _wav(tmp_path / "g.wav", g)}, tmp_path, SR, "cpu", lambda f: None)
    assert set(out) == {"guitar"} and out["guitar"][0].exists()
