"""full6 pipeline post-processing: piano folded into other, guitar split into rhythm + lead."""
import numpy as np
import soundfile as sf

from app import config, guitar_split, separation

SR = 44100


def _wav(path, data):
    sf.write(str(path), data.astype(np.float32), SR, subtype="FLOAT")
    return path, float(np.abs(data).max())


def test_full6_is_the_only_offered_and_default():
    assert config.OFFERED_MODELS == ["full6_sw"] and config.DEFAULT_MODEL == "full6_sw"
    assert config.MODELS["full6_sw"]["stems"] == config.MODELS["full6"]["stems"]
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


def test_full6_sw_runs_sw_for_guitar_and_cleans_memmap(tmp_path, monkeypatch):
    """The SW pass writes only the requested stems and leaves no temp files behind."""
    from app import roformer_sep

    mix = np.random.default_rng(2).normal(0, .05, (SR * 2, 2)).astype(np.float32)
    src = tmp_path / "mix.wav"
    sf.write(str(src), mix, SR, subtype="FLOAT")

    def fake_sw(m, device, progress=None, workdir=None):
        acc = np.lib.format.open_memmap(workdir / "acc.npy", mode="w+", dtype=np.float32, shape=(6, len(m), 2))
        for i in range(6):
            acc[i] = m / 6
        return {name: acc[i] for i, name in enumerate(roformer_sep.SW_STEMS)}

    monkeypatch.setattr(roformer_sep, "separate_sw", fake_sw)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    device, parts = separation._run_sw(src, ["guitar", "piano", "other"], out_dir, SR, "cpu", lambda f: None)
    assert set(parts) == {"guitar", "piano", "other"}
    got, _ = sf.read(str(parts["guitar"][0]), dtype="float32", always_2d=True)
    assert np.allclose(got, mix / 6, atol=1e-6)
    assert not any(p.name.startswith(".roformer-") for p in out_dir.iterdir())


def test_refine_keeps_sum_and_stereo(tmp_path):
    rng = np.random.default_rng(3)
    g = rng.normal(0, .1, (SR, 2)).astype(np.float32)
    lead = (g * .4).astype(np.float32)
    l2, r2 = guitar_split.refine(g, lead, 2.0)
    assert l2.shape == g.shape and np.allclose(l2 + r2, g, atol=1e-5)
