"""Automatic tab sync on synthetic songs: where the tab's opening rests go."""
import numpy as np
import soundfile as sf

from app import tab_align

SR = 44100
BEAT = 0.5
RIFF = [57, 57, 62, 55, 57, 64, 62, 55]  # one note per beat, not periodic within a bar


def _song(tmp_path, played, seconds):
    """played: (time s, midi pitch or None for a muted strum)."""
    y = np.zeros(int(SR * seconds), np.float32)
    rng = np.random.default_rng(1)
    for t, p in played:
        n = int(SR * 0.4)
        x = np.arange(n) / SR
        tone = rng.standard_normal(n) * np.exp(-x * 90) if p is None else sum(
            np.sin(2 * np.pi * 440 * 2 ** ((p - 69) / 12) * h * x) / h for h in (1, 2, 3)) * np.exp(-x * 7)
        a = int(t * SR)
        y[a:a + n] += 0.2 * tone[: len(y) - a].astype(np.float32)
    (tmp_path / "stems").mkdir()
    sf.write(str(tmp_path / "stems" / "guitar_rhythm.flac"), y, SR)


def _score(n_notes, rests):
    """Score at the same tempo: `rests` beats of silence, then one note per beat."""
    ms = BEAT * 1000
    notes = [((rests + i) * ms, (rests + i + 1) * ms, RIFF[i * 5 % 8] if i % 3 else RIFF[i % 8]) for i in range(n_notes)]
    return notes, [i * ms for i in range(rests + n_notes + 1)]


def _errors(anchors, notes, first_note_at):
    t = np.interp([n[0] for n in notes], [a for a, _ in anchors], [t for _, t in anchors])
    return np.abs(t - (first_note_at + BEAT * np.arange(len(notes))))


def test_rests_before_the_first_note_fall_before_the_recording(tmp_path):
    notes, quarters = _score(60, rests=6)
    _song(tmp_path, [(0.02 + i * BEAT, p) for i, (_, _, p) in enumerate(notes)], 32)
    beats = [0.02 + i * BEAT for i in range(18, 60)]  # tracker only locks when the band enters
    anchors = tab_align.align_beats(tmp_path, ["guitar_rhythm"], notes, quarters, beats, duration=32.0)
    assert anchors[0][1] < -2  # the opening rests are before 0:00 (their exact spacing is inaudible)
    assert _errors(anchors, notes, 0.02)[:50].max() < 0.1


def test_count_in_that_the_tab_does_not_write_stays_out(tmp_path):
    notes, quarters = _score(60, rests=4)
    count = [(0.02 + i * BEAT, None) for i in range(4)]
    _song(tmp_path, count + [(0.02 + (4 + i) * BEAT, p) for i, (_, _, p) in enumerate(notes)], 34)
    beats = [0.02 + i * BEAT for i in range(20, 64)]
    anchors = tab_align.align_beats(tmp_path, ["guitar_rhythm"], notes, quarters, beats, duration=34.0)
    assert _errors(anchors, notes, 0.02 + 4 * BEAT)[:50].max() < 0.1


def test_intro_tempo_is_fitted_before_the_first_detected_beat():
    fps = tab_align.SR / tab_align.BEAT_HOP
    env = np.zeros(int(40 * fps), np.float32)
    notes = [(i * 500.0, i * 500.0 + 400, 60) for i in range(60)]
    real = [20 + (i - 40) * 0.51 if i < 40 else 20 + (i - 40) * 0.5 for i in range(60)]  # intro 2% slower
    for t in real:
        if t > 0:
            env[int(round(t * fps))] = 5
    guess = [(i * 500.0, 20 + (i - 40) * 0.5) for i in range(60)]
    fitted = tab_align.fit_intro(guess, notes, env, first_beat=20.0)
    err = [abs(a[1] - r) for a, r in zip(fitted, real) if r > 0]
    assert max(err) < 0.06
    assert fitted[40:] == guess[40:]  # nothing after the first detected beat moves
