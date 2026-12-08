"""Musical analysis: key (chroma + key profiles) and tempo (tempogram + beat tracking).

Uses separated stems when available: drums for tempo (clean transients) and the
drum-free stems for key (no percussive noise in the chromagram).
"""
from __future__ import annotations

from pathlib import Path

import librosa
import numpy as np

SR = 22050
HOP = 512
PITCHES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MINOR_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]

# Krumhansl-Kessler (1982) and Temperley-Kostka-Payne (2007) key profiles.
KK_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
TKP_MAJ = np.array([0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400])
TKP_MIN = np.array([0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330])


def key_name(idx: int) -> str:
    """idx 0..11 major, 12..23 minor."""
    return PITCHES[idx] if idx < 12 else MINOR_NAMES[idx - 12] + "m"


def _key_scores(chroma_vec: np.ndarray) -> np.ndarray:
    """Pearson correlation of a 12-bin pitch-class distribution against 24 keys (avg of 2 profiles)."""
    scores = np.zeros(24)
    for maj, mnr in ((KK_MAJ, KK_MIN), (TKP_MAJ, TKP_MIN)):
        for t in range(12):
            scores[t] += np.corrcoef(chroma_vec, np.roll(maj, t))[0, 1]
            scores[12 + t] += np.corrcoef(chroma_vec, np.roll(mnr, t))[0, 1]
    return scores / 2


KEY_CHUNK_S = 60  # chroma is computed per chunk: memory stays constant for any song length
WINDOW_S = 20  # stability windows (must divide KEY_CHUNK_S)


def detect_key(y: np.ndarray) -> dict:
    if not np.any(y):
        raise ValueError("Áudio silencioso: não é possível estimar a tonalidade.")
    # Tuning from (up to) one minute in the middle of the song: cheap and representative.
    mid, half = len(y) // 2, 30 * SR
    tuning = float(librosa.estimate_tuning(y=y[max(0, mid - half): mid + half], sr=SR))

    # Loudness-weighted pitch-class profile per ~20 s window, computed in 60 s chunks.
    windows: list[tuple[np.ndarray, float]] = []
    chunk = KEY_CHUNK_S * SR
    for start in range(0, len(y), chunk):
        seg = y[start: start + chunk]
        if len(seg) < SR:  # under 1 s: not enough for a CQT
            continue
        chroma = librosa.feature.chroma_cqt(y=seg, sr=SR, hop_length=HOP, tuning=tuning, n_octaves=6)
        rms = librosa.feature.rms(y=seg, hop_length=HOP)[0]
        n = min(chroma.shape[1], rms.shape[0])
        chroma, rms = chroma[:, :n], rms[:n]
        win = int(WINDOW_S * SR / HOP)
        for w0 in range(0, n, win):
            c, r = chroma[:, w0: w0 + win], rms[w0: w0 + win]
            windows.append(((c * r).sum(axis=1), float(r.sum())))
        del chroma, rms
    if not windows:
        raise ValueError("Áudio curto demais para estimar a tonalidade.")
    peak = max(e for _, e in windows) or 1.0
    global_vec = sum(v for v, _ in windows)
    scores = _key_scores(global_vec)
    order = np.argsort(scores)[::-1]
    best = int(order[0])

    # Stability: share of (energy-weighted) windows whose own key agrees with the global key.
    votes = total = 0.0
    for vec, energy in windows:
        if energy / peak < 1e-3 or not np.any(vec):
            continue
        total += energy
        if int(np.argmax(_key_scores(vec))) == best:
            votes += energy
    agreement = votes / total if total else 0.0
    margin = float(scores[best] - scores[order[1]])
    confidence = float(np.clip(0.6 * agreement + 0.4 * np.clip(margin / 0.1, 0, 1), 0, 1))

    return {
        "key": key_name(best),
        "key_confidence": round(confidence, 3),
        "key_alternatives": [
            {"key": key_name(int(i)), "score": round(float(scores[i]), 3)} for i in order[:4]
        ],
        "tuning_cents": round(tuning * 100, 1),
    }


def detect_bpm(y: np.ndarray) -> dict:
    if not np.any(y):
        raise ValueError("Áudio silencioso: não é possível estimar o BPM.")
    onset = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP, aggregate=np.median)
    fps = SR / HOP
    centred = onset - onset.mean()
    ac = librosa.autocorrelate(centred, max_size=int(fps * 60 / 50 * 4) + 4)
    ac = ac / (ac[0] + 1e-9)

    # Metrical comb: a true beat period L shows periodicity at L, 2L, 3L, 4L *and*
    # a subdivision at L/2. This rejects 2/3-tempo and most half-tempo errors.
    bpm_grid = np.arange(50, 220.01, 0.25)
    comb = np.array([
        np.mean([ac[max(0, int(round(k * fps * 60 / b)) - 1): int(round(k * fps * 60 / b)) + 2].max()
                 for k in (0.5, 1, 2, 3, 4)])
        for b in bpm_grid
    ])
    # Log-normal prior centred on 120 BPM decides remaining octave ambiguity (70 vs 140).
    prior = np.exp(-0.5 * (np.log2(bpm_grid / 120.0) / 1.0) ** 2)
    score = np.clip(comb, 0, None) * prior
    peaks = [i for i in range(1, len(score) - 1) if score[i] >= score[i - 1] and score[i] >= score[i + 1]]
    peaks = peaks or [int(np.argmax(score))]
    scored = sorted(((float(score[i]), float(bpm_grid[i])) for i in peaks), reverse=True)
    best_bpm = scored[0][1]

    # Refine with dynamic-programming beat tracking seeded at the winning tempo.
    _, beats = librosa.beat.beat_track(onset_envelope=onset, sr=SR, hop_length=HOP, start_bpm=best_bpm, tightness=200)
    refined = best_bpm
    if len(beats) > 8:
        bt = librosa.frames_to_time(beats, sr=SR, hop_length=HOP)
        ibi = np.diff(bt)
        # Least-squares slope of beat time vs. beat index averages out frame quantisation.
        slope = float(np.polyfit(np.arange(len(bt)), bt, 1)[0])
        if slope > 0:
            cand = 60.0 / slope
            if abs(np.log2(cand / best_bpm)) < 0.15:  # same metrical level → trust the finer estimate
                refined = cand
        beat_times = librosa.frames_to_time(beats, sr=SR, hop_length=HOP)
        first_beat = float(beat_times[0])
        # Beat regularity: 1 - coefficient of variation of inter-beat intervals.
        regularity = float(np.clip(1 - np.std(ibi) / (np.mean(ibi) + 1e-9) * 4, 0, 1))
    else:
        first_beat, regularity = 0.0, 0.0

    beats_list = track_beats(y, refined)
    if beats_list:
        first_beat = beats_list[0]

    total = sum(sc for sc, _ in scored[:4]) or 1.0
    dominance = scored[0][0] / total
    confidence = float(np.clip(0.5 * dominance * 1.6 + 0.5 * regularity, 0, 1))
    alts = []
    for f in (0.5, 2.0, 2 / 3, 1.5):
        v = refined * f
        if 50 <= v <= 220:
            alts.append(round(v, 1))
    return {
        "bpm": round(refined, 1),
        "bpm_confidence": round(confidence, 3),
        "bpm_alternatives": alts,
        "first_beat": round(first_beat, 3),
        # Actual beat positions (s). The metronome clicks on these, so it follows
        # the small tempo variations of a real performance instead of drifting
        # away from a fixed grid.
        "beats": beats_list,
    }


ONSET_LAG_S = 0.0104
BEAT_HOP = 128  # ~5.8 ms resolution at 22.05 kHz (vs ~23 ms for the tempo estimate)


def track_beats(y: np.ndarray, bpm: float) -> list[float]:
    """Beat times following the performance (moderate tightness lets the tracker
    follow gradual tempo changes). Leading/trailing silence is skipped, so the
    first beat is where the music actually starts."""
    onset = librosa.onset.onset_strength(y=y, sr=SR, hop_length=BEAT_HOP, aggregate=np.median)
    _, frames = librosa.beat.beat_track(onset_envelope=onset, sr=SR, hop_length=BEAT_HOP,
                                        start_bpm=bpm, tightness=100, trim=True)
    # The onset envelope peaks ~10.4 ms after the actual attack (measured on
    # synthetic clicks at 90/120/140 BPM, sd 1.7 ms); compensate so clicks land on the hit.
    times = librosa.frames_to_time(frames, sr=SR, hop_length=BEAT_HOP) - ONSET_LAG_S
    return [round(float(max(0.0, t)), 3) for t in times]


def _load_sum(paths: list[Path]) -> np.ndarray:
    total: np.ndarray | None = None
    for p in paths:
        y, _ = librosa.load(p, sr=SR, mono=True, dtype=np.float32)
        if total is None:
            total = y
        else:
            n = min(len(total), len(y))
            total = total[:n]
            total += y[:n]
        del y
    assert total is not None
    return total


def analyze(stem_paths: dict[str, Path], mix_path: Path) -> dict:
    """Run key + BPM analysis. Prefers stems, falls back to the full mix (with HPSS)."""
    if "drums" in stem_paths:
        rhythm = _load_sum([stem_paths["drums"]])
        if np.sqrt(np.mean(rhythm**2)) < 1e-3:  # no drums in this song → use the mix
            rhythm = _load_sum([mix_path])
    else:
        rhythm = _load_sum([mix_path])
    bpm = detect_bpm(rhythm)
    del rhythm

    harmonic_stems = [p for n, p in stem_paths.items() if n not in ("drums",)]
    if harmonic_stems:
        harm = _load_sum(harmonic_stems)
    else:
        harm = librosa.effects.harmonic(_load_sum([mix_path]))
    key = detect_key(harm)
    return {**key, **bpm, "source": "stems" if stem_paths else "mix"}
