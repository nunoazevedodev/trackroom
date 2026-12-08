"""Key/BPM estimators on synthetic signals with known ground truth."""
import numpy as np
import pytest

from app import analysis as A

SR = A.SR


def _chords(chords, reps=6):
    def tone(midis, dur=1.0):
        t = np.arange(int(SR * dur)) / SR
        return sum(np.sin(2 * np.pi * 440 * 2 ** ((m - 69) / 12) * t) * np.exp(-t * 1.5) for m in midis)

    return 0.2 * np.concatenate([tone(c) for _ in range(reps) for c in chords])


@pytest.mark.parametrize("progression,expected", [
    ([[60, 64, 67], [65, 69, 72], [67, 71, 74], [60, 64, 67]], "C"),
    ([[57, 60, 64], [62, 65, 69], [64, 68, 71], [57, 60, 64]], "Am"),
    ([[67, 71, 74], [60, 64, 67], [62, 66, 69], [67, 71, 74]], "G"),
])
def test_key(progression, expected):
    r = A.detect_key(_chords(progression))
    assert r["key"] == expected
    assert 0 <= r["key_confidence"] <= 1


@pytest.mark.parametrize("bpm", [90, 103, 128, 140])
def test_bpm(bpm):
    rng = np.random.default_rng(0)
    y = np.zeros(SR * 30)
    for i in range(int(30 * bpm / 60)):
        s = int(i * 60 / bpm * SR)
        y[s:s + 200] += rng.standard_normal(200) * (1 if i % 4 == 0 else 0.6)
    r = A.detect_bpm(y)
    assert abs(r["bpm"] - bpm) <= 1.0
    assert bpm / 2 in [pytest.approx(a, abs=1) for a in r["bpm_alternatives"]] or bpm / 2 < 50


def test_silence_rejected():
    with pytest.raises(ValueError):
        A.detect_bpm(np.zeros(SR * 5))


def test_beats_follow_tempo_change_and_skip_leading_silence():
    rng = np.random.default_rng(2)
    t, times, y = 2.0, [], np.zeros(SR * 40)
    while t < 38:  # 100 -> 106 BPM, music starts at 2.0 s
        times.append(t)
        s = int(t * SR)
        y[s:s + 300] += rng.standard_normal(300) * np.exp(-np.arange(300) / 80)
        t += 60 / (100 + 6 * (t - 2) / 36)
    beats = np.array(A.detect_bpm(y)["beats"])
    ref = np.array(times)
    assert abs(len(beats) - len(ref)) <= 1
    assert abs(beats[0] - 2.0) < 0.01
    errors = [np.min(np.abs(ref - b)) for b in beats]
    assert np.median(errors) < 0.005 and max(errors) < 0.015
