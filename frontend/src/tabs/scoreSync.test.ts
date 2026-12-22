import { describe, expect, it } from "vitest";
import { audioToScore, barsFromTicks, beatIndexAt, beatTime, buildSyncMap, mapFromAnchors, scoreToAudio } from "./scoreSync";

// Score: 4 bars of 4/4 at 120 BPM → 2000 ms per bar.
const bars = barsFromTicks([0, 1, 2, 3].map((i) => ({ start: i * 3840, end: (i + 1) * 3840, tempo: 120, tempoChanges: [] })));

describe("scoreSync", () => {
  it("converts ticks to ms with tempo changes", () => {
    expect(bars[1].startMs).toBeCloseTo(2000);
    const b = barsFromTicks([{ start: 0, end: 3840, tempo: 120, tempoChanges: [{ tick: 1920, tempo: 60 }] }]);
    expect(b[0].endMs).toBeCloseTo(1000 + 2000);
    expect(b[0].quarters).toBe(4);
  });

  it("follows a recording that drifts in tempo, beat by beat", () => {
    // Recording: starts at 1.0 s, beats get slower (0.5 s → 0.6 s).
    const beats: number[] = [];
    let t = 1.0;
    for (let i = 0; i < 24; i++) { beats.push(t); t += 0.5 + i * 0.005; }
    const m = buildSyncMap(bars, beats, { start_beat: 0, beat_ratio: 1, offset_ms: 0 });
    expect(m.audio[0]).toBeCloseTo(1.0);
    expect(m.audio[4]).toBeCloseTo(beats[4]);
    expect(m.audio[12]).toBeCloseTo(beats[12]);
    // Third beat of bar 3 (score 4000 + 1000 ms) ↔ audio beat 10.
    expect(audioToScore(m, beats[10])).toBeCloseTo(5000, 0);
    expect(scoreToAudio(m, 5000)).toBeCloseTo(beats[10], 3);
  });

  it("start beat, ratio and offset shift the anchors", () => {
    const beats = Array.from({ length: 64 }, (_, i) => i * 0.25);
    const m = buildSyncMap(bars, beats, { start_beat: 8, beat_ratio: 2, offset_ms: 100 });
    expect(m.audio[0]).toBeCloseTo(2.1);
    expect(m.audio[4]).toBeCloseTo(beatTime(beats, 16) + 0.1);
    expect(beatIndexAt(beats, 2.0)).toBeCloseTo(8);
  });

  it("clamps outside the score", () => {
    const beats = Array.from({ length: 32 }, (_, i) => 1 + i * 0.5);
    const m = buildSyncMap(bars, beats, { start_beat: 0, beat_ratio: 1, offset_ms: 0 });
    expect(audioToScore(m, 0)).toBe(0);
    expect(audioToScore(m, 999)).toBeCloseTo(8000);
  });

  it("starts mid-score when the opening rests fall before the recording", () => {
    const m = mapFromAnchors([[0, -3], [3000, 0], [6000, 3]], 0);
    expect(audioToScore(m, 0)).toBeCloseTo(3000);
    expect(audioToScore(m, 1.5)).toBeCloseTo(4500);
    expect(scoreToAudio(m, 1000)).toBe(0); // clicking a rest before 0:00 goes to the start
  });
});
