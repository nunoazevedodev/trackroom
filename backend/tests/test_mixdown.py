import numpy as np
import soundfile as sf

from app import mixdown

SR = 44100


def _w(p, x):
    sf.write(str(p), x, SR, subtype="PCM_24")
    return p


def test_mix_applies_gains_and_mute(tmp_path):
    a = np.full((SR, 2), 0.2, np.float32)
    b = np.full((SR, 2), 0.1, np.float32)
    pa, pb = _w(tmp_path / "a.flac", a), _w(tmp_path / "b.flac", b)
    info = mixdown.mix({pa: 0.5, pb: 0.0}, tmp_path / "o.wav")
    out, sr = sf.read(str(tmp_path / "o.wav"))
    assert sr == SR and info["reduced_db"] == 0 and np.allclose(out, 0.1, atol=1e-4)
    assert sf.info(str(tmp_path / "o.wav")).subtype == "PCM_24"


def test_mix_never_clips(tmp_path):
    a = np.full((SR, 2), 0.8, np.float32)
    pa = _w(tmp_path / "a.flac", a)
    info = mixdown.mix({pa: 1.5}, tmp_path / "o.wav")
    out, _ = sf.read(str(tmp_path / "o.wav"))
    assert np.abs(out).max() < 1 and info["reduced_db"] > 0


def test_safe_and_unique(tmp_path):
    assert mixdown.safe_name('AC/DC - "Hell?"') == "ACDC - Hell"
    (tmp_path / "x.wav").touch()
    assert mixdown.unique_path(tmp_path, "x").name == "x (2).wav"
