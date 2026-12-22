"""Automatic alignment of an imported tablature (score) to the song's recording.

Why: the score has its own tempo map; the recording drifts, has rubato, tempo/meter changes,
intros of different length. A single "bar 1 starts here" + beat grid can't follow that.

How:
1. Score features: the score's notes (pitched tracks, playback order, times in score ms,
   sent by the browser from alphaTab) rendered into a chroma (12 pitch classes) + onset
   curve on a fixed frame grid.
2. Recording features: the same from the separated instrument stems (guitars, bass, other;
   vocals and drums excluded, as they aren't in a guitar tab).
3. Subsequence DTW (librosa) finds the monotonic path that best matches the whole score
   to a stretch of the recording: start offset, tempo changes and rubato come out of it.
4. Refinement: path points at every quarter note are snapped to the nearest detected beat
   when close (beat tracker precision ~10 ms vs. DTW frame ~46 ms).

Result: anchors [(score_ms, audio_s), ...] used by the player-side sync map.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

log = logging.getLogger("trackroom.tab_align")

SR = 22050
HOP = 2048  # ~93 ms frames (DTW memory stays ~100 MB for 6 min); beats refine precision
STEMS = ["guitar_lead", "guitar_rhythm", "guitar", "bass", "other", "piano"]


def _audio_features(song_dir: Path, stems: list[str]) -> tuple[np.ndarray, np.ndarray]:
    import librosa
    import soundfile as sf

    y = None
    for s in STEMS:
        p = song_dir / "stems" / f"{s}.flac"
        if s in stems and p.exists():
            x, sr = sf.read(str(p), dtype="float32", always_2d=True)
            x = librosa.resample(x.mean(1), orig_sr=sr, target_sr=SR)
            y = x if y is None else y[: len(x)] + x[: len(y)]
    if y is None:
        raise ValueError("Esta música não tem faixas de instrumentos separadas para sincronizar.")
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=HOP, bins_per_octave=36)
    onset = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    return chroma, onset[: chroma.shape[1]]


def _score_features(notes: list[tuple[float, float, int]], n_frames: int) -> tuple[np.ndarray, np.ndarray]:
    """notes: (start_ms, end_ms, midi pitch) → chroma (12, n) and onset curve (n)."""
    chroma = np.zeros((12, n_frames), np.float32)
    onset = np.zeros(n_frames, np.float32)
    fr = SR / HOP / 1000.0  # frames per ms
    for start, end, pitch in notes:
        a = int(start * fr)
        b = max(a + 1, int(min(end, start + 4000) * fr))
        if a >= n_frames:
            continue
        b = min(b, n_frames)
        # decaying weight like a plucked string
        w = np.exp(-np.arange(b - a) / (SR / HOP * 1.2)).astype(np.float32)
        chroma[pitch % 12, a:b] += w
        onset[a] += 1.0
    from scipy.ndimage import gaussian_filter1d

    onset = gaussian_filter1d(onset, 1.0)
    return chroma, onset


def _norm_cols(m: np.ndarray) -> np.ndarray:
    return m / (np.linalg.norm(m, axis=0, keepdims=True) + 1e-6)


def align(song_dir: Path, stems: list[str], notes: list[tuple[float, float, int]],
          quarters_ms: list[float], beats: list[float] | None) -> list[tuple[float, float]]:
    """Return anchors (score_ms, audio_s) at every quarter note of the score."""
    import librosa

    if len(notes) < 16:
        raise ValueError("A tablatura tem poucas notas para sincronizar automaticamente.")
    a_chroma, a_onset = _audio_features(song_dir, stems)
    score_end = max(e for _, e, _ in notes)
    n_score = int(score_end * SR / HOP / 1000) + 2
    s_chroma, s_onset = _score_features(notes, n_score)

    # Features: normalized chroma + a scaled onset channel (rhythm), compared by cosine.
    def stack(ch, on):
        on = on / (np.percentile(on, 95) + 1e-6)
        return _norm_cols(np.vstack([_norm_cols(ch), 0.6 * np.clip(on, 0, 2)[None, :]]))

    X = stack(s_chroma, s_onset)          # score (query)
    Y = stack(a_chroma, a_onset)          # recording
    # Silent score frames (rests) carry no information: give them neutral cost.
    C = (1.0 - X.T @ Y).astype(np.float64)  # (n_score, n_audio)
    silent = s_chroma.sum(0) < 1e-3
    C[silent, :] = 0.5
    D, wp = librosa.sequence.dtw(C=C, subseq=True, step_sizes_sigma=np.array([[1, 1], [1, 2], [2, 1]]),
                                 weights_mul=np.array([1.0, 1.0, 1.0]))
    wp = wp[::-1]  # (score_frame, audio_frame) increasing
    s_ms = wp[:, 0] * HOP / SR * 1000
    a_s = wp[:, 1] * HOP / SR
    # Collapse duplicates: one audio time per score frame (median), monotonic.
    uniq_s = np.unique(s_ms)
    a_med = np.array([np.median(a_s[wp[:, 0] == f]) for f in np.unique(wp[:, 0])])
    a_med = np.maximum.accumulate(a_med)

    anchors_a = np.interp(quarters_ms, uniq_s, a_med)
    # Snap to detected beats when close (precision), keeping order.
    if beats and len(beats) > 8:
        b = np.asarray(beats)
        k = np.clip(np.searchsorted(b, anchors_a), 1, len(b) - 1)
        nearest = np.where(np.abs(b[k] - anchors_a) < np.abs(b[k - 1] - anchors_a), b[k], b[k - 1])
        close = np.abs(nearest - anchors_a) < 0.12
        anchors_a = np.where(close, nearest, anchors_a)
    out, last = [], -1.0
    for q, a in zip(quarters_ms, anchors_a):
        if a <= last:
            continue
        out.append((float(q), round(float(a), 4)))
        last = a
    cost = float(D[-1, :].min() / max(1, len(wp)))
    log.info("tab alignment: %d anchors, mean path cost %.3f", len(out), cost)
    return out


# ---------------------------------------------------------------------------
# Beat-level alignment (used): DTW between score quarter notes and detected beats.
# ---------------------------------------------------------------------------
SUB = 4  # rhythm pattern resolution per grid unit


BEAT_HOP = 256


def _audio_curves(song_dir: Path, stems: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Chroma and onset strength of the instrument stems (BEAT_HOP frames): computed once per song."""
    import librosa
    import soundfile as sf

    y = None
    for s in STEMS:
        p = song_dir / "stems" / f"{s}.flac"
        if s in stems and p.exists():
            x, sr = sf.read(str(p), dtype="float32", always_2d=True)
            x = librosa.resample(x.mean(1), orig_sr=sr, target_sr=SR)
            y = x if y is None else y[: len(x)] + x[: len(y)]
    if y is None:
        raise ValueError("Esta música não tem faixas de instrumentos separadas para sincronizar.")
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=BEAT_HOP, bins_per_octave=36)
    env = librosa.onset.onset_strength(y=y, sr=SR, hop_length=BEAT_HOP)
    return chroma, env / (np.percentile(env, 95) + 1e-6)


def _audio_beat_features(chroma: np.ndarray, env: np.ndarray, beats: np.ndarray) -> np.ndarray:
    fps = SR / BEAT_HOP
    n = len(beats) - 1
    feats = np.zeros((12 + SUB, n), np.float32)
    for i in range(n):
        a, b = int(beats[i] * fps), max(int(beats[i] * fps) + 1, int(beats[i + 1] * fps))
        feats[:12, i] = chroma[:, a:b].mean(1) if b <= chroma.shape[1] else 0
        for k in range(SUB):  # onset strength around each 16th position
            t = beats[i] + (beats[i + 1] - beats[i]) * k / SUB
            c = int(t * fps)
            feats[12 + k, i] = env[max(0, c - 2): c + 3].max() if c < len(env) else 0
    return feats


def _attacks_at(env: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Attack strength of the recording around each time (±25 ms)."""
    c = np.round(t * SR / BEAT_HOP).astype(int).clip(2, len(env) - 3)
    return np.max([env[c + k] for k in (-2, -1, 0, 1, 2)], axis=0)


def _opening_match(anchors: list[tuple[float, float]], notes: list[tuple[float, float, int]],
                   env: np.ndarray, seconds: float = 15.0) -> float:
    """Mean attack strength where the score's first notes are placed in the recording."""
    on = np.unique([n[0] for n in notes])
    t = np.interp(on, [a for a, _ in anchors], [t for _, t in anchors])
    t = t[(t > -0.05) & (t < seconds)]
    return float(_attacks_at(env, t).mean()) if len(t) >= 4 else 0.0


def _opening_notes(anchors: list[tuple[float, float]], notes: list[tuple[float, float, int]],
                   chroma: np.ndarray, env: np.ndarray, seconds: float = 15.0) -> float:
    """Like _opening_match, but each note also has to be heard at its pitch: with a steady rhythm,
    being a beat off still lands on attacks, just not on the right notes."""
    sm, au = [a for a, _ in anchors], [t for _, t in anchors]
    t = np.interp([n[0] for n in notes], sm, au)
    pc = np.array([n[2] % 12 for n in notes])
    ok = (t > -0.05) & (t < seconds)
    if ok.sum() < 4:
        return 0.0
    t, pc = t[ok], pc[ok]
    c = np.round((t + 0.08) * SR / BEAT_HOP).astype(int).clip(0, chroma.shape[1] - 1)  # just after the attack
    heard = chroma[pc, c] / (chroma[:, c].max(0) + 1e-6)
    return float((_attacks_at(env, t) * heard).mean())


def fit_intro(anchors: list[tuple[float, float]], notes: list[tuple[float, float, int]],
              env: np.ndarray, first_beat: float) -> list[tuple[float, float]]:
    """Before the first detected beat the grid is a guess at a constant tempo (guitar alone, no
    drums), so it slides away from the playing. Fit the tempo there: going back from the first
    detected beat, stretch the intro (as a whole, and in ~7 s pieces, since the tempo itself drifts)
    until the score's notes land on the recording's attacks. Kept only if the intro matches
    clearly better and its opening doesn't get worse."""
    sm = np.array([a for a, _ in anchors])
    au = np.array([t for _, t in anchors])
    on = np.unique([n[0] for n in notes if sm[0] <= n[0] <= sm[-1]])
    t = np.interp(on, sm, au)
    t = t[t < first_beat - 0.05]
    if len(t) < 6 or first_beat - t[0] < 2:
        return anchors
    grid = np.arange(0.94, 1.0601, 0.0025)

    def fit(piece: float) -> np.ndarray:
        """Knots (old time, new time) of the piecewise stretch, latest first."""
        old, new = [first_beat], [first_beat]
        while old[-1] > min(0.0, au[0]):
            r, r_new = old[-1], new[-1]
            left = max(r - piece, min(0.0, au[0]))
            if left - min(0.0, au[0]) < piece / 2:
                left = min(0.0, au[0])
            x = t[(t >= left) & (t < r)]
            k = len(grid) // 2
            if len(x) >= 5:
                v = np.array([_attacks_at(env, r_new + (x - r) * g).mean() for g in grid])
                # smoothed over neighbours: a broad peak is a tempo, a lone spike is a coincidence
                v = np.convolve(np.pad(v, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
                if v.max() > 1.08 * v[k]:
                    k = int(np.argmax(v))
            old.append(left)
            new.append(r_new + (left - r) * float(grid[k]))
        return np.array([old[::-1], new[::-1]])

    opening = _opening_match(anchors, notes, env)
    best, best_score = anchors, 1.08 * float(_attacks_at(env, t).mean())
    for piece in (first_beat - min(0.0, au[0]), 7.0):
        old, new = fit(piece)
        x = np.interp(t, old, new)
        x = x[x > -0.05]
        sc = float(_attacks_at(env, x).sum()) / len(t) if len(x) else 0.0
        cand = [(q, round(float(np.interp(a, old, new)), 4) if a < first_beat else a) for q, a in anchors]
        if sc > best_score and _opening_match(cand, notes, env) >= 0.97 * opening:
            best, best_score = cand, sc
            log.info("tab intro tempo fitted before %.2f s (%.1f s pieces)", first_beat, piece)
    return best


def _score_beat_features(notes, quarters_ms: np.ndarray) -> np.ndarray:
    n = len(quarters_ms) - 1
    feats = np.zeros((12 + SUB, n), np.float32)
    starts = np.array([s for s, _, _ in notes])
    for s, e, p in notes:
        i = int(np.searchsorted(quarters_ms, s, side="right")) - 1
        if not 0 <= i < n:
            continue
        q0, q1 = quarters_ms[i], quarters_ms[i + 1]
        # pitch class energy for the quarters the note sounds in (with decay)
        j = i
        while j < n and quarters_ms[j] < e and j < i + 4:
            feats[p % 12, j] += 0.6 ** (j - i)
            j += 1
        k = int(round((s - q0) / max(1.0, q1 - q0) * SUB))
        if k < SUB:
            feats[12 + k, i] = 1.0
        elif i + 1 < n:
            feats[12, i + 1] = 1.0
    del starts
    return feats


def _norm(f: np.ndarray, rhythm_w: float) -> np.ndarray:
    ch = f[:12] / (np.linalg.norm(f[:12], axis=0, keepdims=True) + 1e-6)
    rh = f[12:] / (np.linalg.norm(f[12:], axis=0, keepdims=True) + 1e-6)
    return np.vstack([ch, rhythm_w * rh]) / np.sqrt(1 + rhythm_w ** 2)


def extend_beats(b: np.ndarray, duration: float | None) -> np.ndarray:
    """The beat tracker often starts late (quiet intro) or stops early (fade-out). Extend the
    grid back to 0:00 and forward to the end at the local period, so the tab can be placed there."""
    if len(b) < 8:
        return b
    head = float(np.median(np.diff(b[:9])))
    tail = float(np.median(np.diff(b[-9:])))
    before = np.arange(b[0] - head, -1e-6, -head)[::-1] if head > 0 else np.array([])
    after = np.array([])
    if duration and tail > 0 and b[-1] + tail < duration:
        after = np.arange(b[-1] + tail, duration, tail)
    return np.concatenate([before, b, after])


def align_beats(song_dir: Path, stems: list[str], notes: list[tuple[float, float, int]],
                quarters_ms: list[float], beats: list[float], eighth: bool = False,
                duration: float | None = None) -> list[tuple[float, float]]:
    if len(notes) < 16:
        raise ValueError("A tablatura tem poucas notas para sincronizar automaticamente.")
    if not beats or len(beats) < 16:
        raise ValueError("As batidas da música não foram detectadas.")
    b0 = extend_beats(np.asarray(beats, float), duration)
    q = np.asarray(quarters_ms, float)
    sf_raw = _score_beat_features(notes, q)
    S = _norm(sf_raw, 0.8)
    empty = np.linalg.norm(sf_raw[:12], axis=0) < 1e-6
    chroma, env = _audio_curves(song_dir, stems)

    # Rests written before the first note, longer than what the recording has before its first
    # attack, can mean two things: they happen before 0:00 (the recording starts right on the
    # riff), or the recording opens with something the tab doesn't write (count-in, muted
    # strums). Try both and keep the second reading of the opening only if its notes land on
    # real attacks clearly better.
    plain, _ = _align_grid(q, S, empty, b0, chroma, env, eighth, lead_in=False)
    plain = fit_intro(plain, notes, env, float(beats[0]))
    early, has_lead = _align_grid(q, S, empty, b0, chroma, env, eighth, lead_in=True)
    if has_lead:
        early = fit_intro(early, notes, env, float(beats[0]))
        if _opening_notes(early, notes, chroma, env) > 1.1 * _opening_notes(plain, notes, chroma, env):
            log.info("tab starts before the recording: %.2f s of rests before 0:00", -early[0][1])
            return early
    return plain


def _align_grid(q: np.ndarray, S: np.ndarray, empty: np.ndarray, b0: np.ndarray, chroma: np.ndarray,
                env: np.ndarray, eighth: bool, lead_in: bool) -> tuple[list[tuple[float, float]], bool]:
    """Best DTW over the beat grids. lead_in: let the score's opening rests fall before 0:00.
    Returns the anchors and whether any beats before 0:00 were needed."""
    import librosa

    # Grid unit = eighth note. 1 score eighth = 1 audio grid step, with skips (intro,
    # extra/missing sections, fills) at a penalty. The detected beat is usually a quarter
    # (2 steps per beat), sometimes an eighth or a half note: try the 3 grids.
    steps = np.array([[1, 1], [1, 0], [0, 1]])
    has_lead = False
    best = None
    for ratio in ((2, 1, 4) if eighth else (1, 2, 0.5)):
        if ratio == 1:
            b = b0
        elif ratio == 0.5:
            b = b0[::2]
        else:
            frac = np.arange(ratio) / ratio
            b = np.concatenate([b0[:-1, None] + (b0[1:] - b0[:-1])[:, None] * frac[None, :]]).ravel()
            b = np.append(b, b0[-1])
        if len(b) < 16:
            continue
        A_raw = _audio_beat_features(chroma, env, b)
        # Prior: the tab plays from the start of the song in order. Expected beat for score unit i
        # is i + offset, where offset lines up the tab's first note with the recording's first
        # attack. Staying near that diagonal is free; drifting away costs more and more, so a
        # repeated riff (intro = chorus) can't pull the alignment to a later repetition.
        first_q = int(np.argmax(~empty)) if (~empty).any() else 0
        energy = A_raw[12:].sum(0)
        first_b = int(np.argmax(energy > 0.35 * np.percentile(energy, 90))) if len(energy) else 0
        lead = first_q - first_b if lead_in else 0
        if lead > 0:  # (silent) beats before the recording starts
            has_lead = True
            step = float(np.median(np.diff(b[:9])))
            b = np.concatenate([b[0] - step * np.arange(lead, 0, -1), b])
            A_raw = np.hstack([np.zeros((A_raw.shape[0], lead), np.float32), A_raw])
            first_b += lead
        C = 1.0 - S.T @ _norm(A_raw, 0.8)
        C[empty, :] = 0.55
        off = first_b - first_q
        ii, jj = np.meshgrid(np.arange(C.shape[0]), np.arange(C.shape[1]), indexing="ij")
        dev = np.abs(jj - ii - off)
        C = C + 0.35 * np.clip((dev - 6) / 24.0, 0, 1)
        # Global (not subsequence) DTW: the tab starts at the start of the song and ends at its
        # end. A subsequence search could lock onto a LATER repetition of a pattern that also
        # opens the song (intro riff = chorus riff). Intros/outros are covered by the skip steps.
        D, wp = librosa.sequence.dtw(C=C, subseq=False, step_sizes_sigma=steps,
                                     weights_add=np.array([0.0, 0.8, 0.8]), weights_mul=np.array([1.0, 1.0, 1.0]))
        cost = float(D[-1, -1]) / (len(q) + len(b))
        log.info("tab alignment grid x%s (%s): cost %.3f", ratio, "eighth" if eighth else "quarter", cost)
        if best is None or cost < best[0]:
            best = (cost, b, wp[::-1])
    if best is None:
        raise ValueError("As batidas da música não foram detectadas.")
    _, b, wp = best
    qi, bi = wp[:, 0], wp[:, 1]
    # first beat matched by each score quarter; quarters skipped ([1,0]) keep the next beat
    beat_idx = np.full(len(q), np.nan)
    for i, j in zip(qi, bi):
        if np.isnan(beat_idx[i]):
            beat_idx[i] = j
    # Quarter 0 waits through the recording's intro (audio beats skipped before the tab starts):
    # it belongs to the last of those beats, not to beat 0.
    beat_idx[0] = bi[qi == 0].max()
    valid = ~np.isnan(beat_idx)
    beat_idx = np.interp(np.arange(len(q)), np.flatnonzero(valid), beat_idx[valid])
    last_q = np.flatnonzero(valid).max()
    tail = np.arange(len(q)) > last_q
    beat_idx[tail] = beat_idx[last_q] + (np.arange(len(q))[tail] - last_q)

    def beat_time(x: float) -> float:
        if x >= len(b) - 1:
            return float(b[-1] + (x - (len(b) - 1)) * np.median(np.diff(b[-16:])))
        i = int(x)
        return float(b[i] + (x - i) * (b[i + 1] - b[i]))

    out, last = [], -np.inf  # times may be negative: score rests that fall before the recording starts
    for qm, x in zip(q, beat_idx):
        t = beat_time(x)
        if t <= last:
            continue
        out.append((float(qm), round(t, 4)))
        last = t
    log.info("tab beat alignment: %d anchors, cost %.3f", len(out), best[0])
    return out, has_lead


def refine_with_onsets(song_dir: Path, stems: list[str], notes: list[tuple[float, float, int]],
                       anchors: list[tuple[float, float]], group: int = 8) -> list[tuple[float, float]]:
    """Fine-tune the beat-level anchors bar by bar: shift each group of anchors (±150 ms, and a
    small stretch) so that the score's note onsets land on the recording's attacks.
    Fixes odd meters (7/8…) and beat-tracker jitter, where beat anchors alone are loose."""
    import librosa
    import soundfile as sf
    from scipy.ndimage import median_filter

    if len(anchors) < 2 * group:
        return anchors
    y = None
    for s in STEMS:
        p = song_dir / "stems" / f"{s}.flac"
        if s in stems and p.exists():
            x, sr = sf.read(str(p), dtype="float32", always_2d=True)
            x = librosa.resample(x.mean(1), orig_sr=sr, target_sr=SR)
            y = x if y is None else y[: len(x)] + x[: len(y)]
    if y is None:
        return anchors
    fps = 200.0
    env = librosa.onset.onset_strength(y=y, sr=SR, hop_length=int(SR / fps))
    env = env / (np.mean(env) + 1e-6)
    sm = np.asarray([a[0] for a in anchors])
    au = np.asarray([a[1] for a in anchors])
    onsets = np.unique(np.asarray([n[0] for n in notes], float))

    def score_at(times: np.ndarray) -> float:
        idx = np.round(times * fps).astype(int)
        idx = idx[(idx >= 2) & (idx < len(env) - 2)]
        if not len(idx):
            return 0.0
        win = np.max(np.stack([env[idx + k] for k in (-2, -1, 0, 1, 2)]), axis=0)  # ±10 ms
        return float(win.sum())

    shifts = np.arange(-0.15, 0.1501, 0.01)
    n_groups = int(np.ceil((len(sm) - 1) / group))
    best_shift = np.zeros(n_groups)
    gain = np.zeros(n_groups)
    for g in range(n_groups):
        a, b = g * group, min(len(sm) - 1, (g + 1) * group)
        sel = onsets[(onsets >= sm[a]) & (onsets < sm[b])]
        if len(sel) < 2:
            continue
        base_t = np.interp(sel, sm, au)
        vals = [score_at(base_t + s) for s in shifts]
        k = int(np.argmax(vals))
        base = vals[len(shifts) // 2]
        if vals[k] > base * 1.05:  # only move when clearly better
            best_shift[g] = shifts[k]
            gain[g] = vals[k] - base
    best_shift = median_filter(best_shift, size=3, mode="nearest") * 0.5 + best_shift * 0.5
    per_anchor = np.zeros(len(sm))
    for g in range(n_groups):
        a, b = g * group, min(len(sm), (g + 1) * group)
        per_anchor[a:b] = best_shift[g]
    per_anchor[-1] = best_shift[-1]
    new = au + per_anchor
    out, last = [], -1.0
    for s_ms, t in zip(sm, new):
        if t <= last + 0.02:
            continue
        out.append((float(s_ms), round(float(t), 4)))
        last = t
    log.info("onset refinement: moved %d/%d bars, mean |shift| %.0f ms",
             int((best_shift != 0).sum()), n_groups, float(np.abs(best_shift).mean() * 1000))
    return out
