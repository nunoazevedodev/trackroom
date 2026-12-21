/**
 * Mapping between the recording's time axis (seconds) and the score's time axis
 * (milliseconds at the score's own tempo), bar by bar.
 *
 * Each bar of the score, in playback order (repeats unrolled), is anchored to the
 * recording's detected beat grid: bar k starts at audio beat
 *     startBeat + beatRatio * (quarter notes before bar k)
 * so tempo drift in the recording is followed beat by beat. Between anchors, time is
 * interpolated linearly. offsetMs shifts everything for fine alignment.
 */
export interface ScoreBar {
  /** Score time at the start of the bar (ms). */
  startMs: number;
  endMs: number;
  /** Length of the bar in quarter notes (4 for 4/4, 3 for 6/8, …). */
  quarters: number;
}

export interface SyncSettings {
  start_beat: number;
  beat_ratio: number;
  offset_ms: number;
}

export interface SyncMap {
  /** audio seconds at each anchor (every quarter note + the end) */
  audio: number[];
  /** score ms at each anchor */
  score: number[];
}

/** Audio time of a (fractional, possibly out-of-range) beat index on the detected grid. */
export function beatTime(beats: number[], x: number): number {
  const n = beats.length;
  if (n < 2) return x * 0.5;
  const step = (beats[n - 1] - beats[0]) / (n - 1);
  if (x <= 0) return beats[0] + x * step;
  if (x >= n - 1) return beats[n - 1] + (x - (n - 1)) * step;
  const i = Math.floor(x);
  return beats[i] + (x - i) * (beats[i + 1] - beats[i]);
}

/** Fractional beat index of an audio time (inverse of beatTime). */
export function beatIndexAt(beats: number[], t: number): number {
  const n = beats.length;
  if (n < 2) return t / 0.5;
  const step = (beats[n - 1] - beats[0]) / (n - 1);
  if (t <= beats[0]) return (t - beats[0]) / step;
  if (t >= beats[n - 1]) return n - 1 + (t - beats[n - 1]) / step;
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (beats[m] <= t) lo = m; else hi = m; }
  return lo + (t - beats[lo]) / (beats[lo + 1] - beats[lo]);
}

export function buildSyncMap(bars: ScoreBar[], beats: number[] | undefined, s: SyncSettings): SyncMap {
  const score = bars.map((b) => b.startMs);
  score.push(bars.length ? bars[bars.length - 1].endMs : 0);
  const off = s.offset_ms / 1000;
  if (!beats || beats.length < 8) {
    // No beat grid: score time as is, shifted by the start position.
    const t0 = beatTime(beats ?? [], s.start_beat);
    return { audio: score.map((ms) => t0 + ms / 1000 + off), score };
  }
  // Anchor every quarter note (not only bar lines) so drift inside a bar is followed too.
  const audio: number[] = [];
  const scorePts: number[] = [];
  let q = 0;
  for (const bar of bars) {
    const per = (bar.endMs - bar.startMs) / (bar.quarters || 1);
    for (let j = 0; j < bar.quarters; j++) {
      scorePts.push(bar.startMs + j * per);
      audio.push(beatTime(beats, s.start_beat + s.beat_ratio * (q + j)) + off);
    }
    q += bar.quarters;
  }
  scorePts.push(score[score.length - 1]);
  audio.push(beatTime(beats, s.start_beat + s.beat_ratio * q) + off);
  // Guard: keep strictly increasing (degenerate grids).
  for (let k = 1; k < audio.length; k++) if (audio[k] <= audio[k - 1]) audio[k] = audio[k - 1] + 1e-3;
  return { audio, score: scorePts };
}

function interp(xs: number[], ys: number[], x: number): number {
  const n = xs.length;
  if (n === 0) return 0;
  if (n === 1) return ys[0];
  let lo = 0, hi = n - 1;
  if (x <= xs[0]) { lo = 0; hi = 1; } else if (x >= xs[n - 1]) { lo = n - 2; hi = n - 1; } else {
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (xs[m] <= x) lo = m; else hi = m; }
  }
  const f = (x - xs[lo]) / (xs[hi] - xs[lo] || 1);
  return ys[lo] + f * (ys[hi] - ys[lo]);
}

/** Recording time (s) → score time (ms), clamped to the score. */
export function audioToScore(m: SyncMap, t: number): number {
  const ms = interp(m.audio, m.score, t);
  return Math.max(m.score[0] ?? 0, Math.min(m.score[m.score.length - 1] ?? 0, ms));
}

/** Score time (ms) → recording time (s). */
export function scoreToAudio(m: SyncMap, ms: number): number {
  return Math.max(0, interp(m.score, m.audio, ms));
}

/** Score bars (playback order) from alphaTab's tick lookup: ticks → ms with tempo changes. */
export function barsFromTicks(
  lookups: { start: number; end: number; tempo: number; tempoChanges: { tick: number; tempo: number }[] }[],
  ticksPerQuarter = 960,
): ScoreBar[] {
  const out: ScoreBar[] = [];
  let ms = 0;
  for (const b of lookups) {
    const changes = [...b.tempoChanges].filter((c) => c.tick > b.start && c.tick < b.end).sort((a, c) => a.tick - c.tick);
    let tick = b.start;
    let tempo = b.tempo || 120;
    let dur = 0;
    for (const c of changes) {
      dur += ((c.tick - tick) / ticksPerQuarter) * (60000 / tempo);
      tick = c.tick;
      tempo = c.tempo || tempo;
    }
    dur += ((b.end - tick) / ticksPerQuarter) * (60000 / tempo);
    out.push({ startMs: ms, endMs: ms + dur, quarters: (b.end - b.start) / ticksPerQuarter });
    ms += dur;
  }
  return out;
}

/** Sync map from automatic-alignment anchors [(score ms, audio s)], plus a fine offset. */
export function mapFromAnchors(anchors: [number, number][], offsetMs: number): SyncMap {
  const off = offsetMs / 1000;
  return { score: anchors.map((a) => a[0]), audio: anchors.map((a) => a[1] + off) };
}

/** Score ms of every eighth-note boundary (the alignment grid), playback order.
 * Eighths (not quarters) so odd meters like 7/8 (3.5 quarters) fit the grid exactly. */
export function quarterTimes(bars: ScoreBar[]): number[] {
  return alignGrid(bars).times;
}

/** Alignment grid: quarter notes, or eighth notes when the score has odd meters (7/8, 5/8…). */
export function alignGrid(bars: ScoreBar[]): { unit: "quarter" | "eighth"; times: number[] } {
  const eighth = bars.some((b) => Math.abs(b.quarters - Math.round(b.quarters)) > 1e-6);
  const per_q = eighth ? 2 : 1;
  const out: number[] = [];
  for (const bar of bars) {
    const n = Math.max(1, Math.round(bar.quarters * per_q));
    const per = (bar.endMs - bar.startMs) / n;
    for (let j = 0; j < n; j++) out.push(bar.startMs + j * per);
  }
  if (bars.length) out.push(bars[bars.length - 1].endMs);
  return { unit: eighth ? "eighth" : "quarter", times: out };
}
