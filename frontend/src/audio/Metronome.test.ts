import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Metronome, type SongClock } from "./Metronome";

/** Minimal AudioContext stand-in that records scheduled click times. */
function fakeCtx() {
  const clicks: number[] = [];
  const param = () => ({ value: 0, setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {}, setTargetAtTime() {} });
  const node = () => ({ gain: param(), connect: (n: unknown) => n, disconnect() {} });
  const ctx = {
    currentTime: 0,
    state: "running",
    resume: async () => {},
    createGain: node,
    createOscillator: () => ({ frequency: param(), connect: (n: unknown) => n, start: (t: number) => clicks.push(t), stop() {} }),
  };
  return { ctx, clicks };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

async function run(clock: (now: number) => SongClock, bpm: number, seconds: number) {
  const { ctx, clicks } = fakeCtx();
  const m = new Metronome(ctx as unknown as AudioContext, {} as AudioNode);
  m.bpm = bpm;
  await m.start(() => clock(ctx.currentTime));
  for (let t = 0; t < seconds; t += 0.025) {
    ctx.currentTime = t;
    vi.advanceTimersByTime(25);
  }
  m.stop();
  return clicks;
}

describe("Metronome follow mode", () => {
  it("clicks on the song's beat grid at normal speed", async () => {
    // 120 BPM, first beat at 0.25 s, song playing from 0.
    const clicks = await run((now) => ({ playing: true, songTime: now, ctxNow: now, rate: 1, loop: null, latency: 0, firstBeat: 0.25 }), 120, 3);
    expect(clicks.slice(0, 5).map((c) => +c.toFixed(3))).toEqual([0.25, 0.75, 1.25, 1.75, 2.25]);
  });

  it("stretches the click spacing with playback speed", async () => {
    // At 50% speed a 120 BPM song is heard at 60 BPM: one click per second.
    const clicks = await run((now) => ({ playing: true, songTime: now * 0.5, ctxNow: now, rate: 0.5, loop: null, latency: 0, firstBeat: 0 }), 120, 4);
    const gaps = clicks.slice(1).map((c, i) => +(c - clicks[i]).toFixed(3));
    expect(gaps.every((g) => g === 1)).toBe(true);
  });

  it("stays on the grid across a loop wrap that is not a whole number of beats", async () => {
    // Loop 1.0–2.3 s (2.6 beats at 120 BPM): after the wrap, clicks must land
    // on song beats 1.0, 1.5, 2.0 again, not continue the old phase.
    const loop = { start: 1, end: 2.3 };
    const songAt = (now: number) => {
      const t = 1 + now; // started at loop start
      return loop.start + ((t - loop.start) % (loop.end - loop.start));
    };
    const clicks = await run((now) => ({ playing: true, songTime: songAt(now), ctxNow: now, rate: 1, loop, latency: 0, firstBeat: 0 }), 120, 2.6);
    // Real-time click times: song beats 1.0, 1.5, 2.0 at t=0, .5, 1.0; wrap at t=1.3 → 1.3, 1.8, 2.3; second wrap at t=2.6
    expect(clicks.map((c) => +c.toFixed(3))).toEqual([0, 0.5, 1, 1.3, 1.8, 2.3, 2.6]);
  });

  it("adds the output latency and stays silent while paused", async () => {
    const lat = await run((now) => ({ playing: true, songTime: now, ctxNow: now, rate: 1, loop: null, latency: 0.12, firstBeat: 0 }), 60, 2.1);
    expect(+lat[0].toFixed(3)).toBe(0.12);
    const paused = await run((now) => ({ playing: false, songTime: 5, ctxNow: now, rate: 1, loop: null, latency: 0, firstBeat: 0 }), 120, 1);
    expect(paused).toEqual([]);
  });

  it("clicks on detected beats (tempo drift) and comes in on the next beat when enabled mid-song", async () => {
    const beats = [0.5, 1.0, 1.52, 2.06, 2.62, 3.2];
    // Enabled while the song is already at 1.1 s: first click must be the song's next beat (1.52), not "now".
    const clicks = await run((now) => ({ playing: true, songTime: 1.1 + now, ctxNow: now, rate: 1, loop: null, latency: 0, firstBeat: 0.5, beats }), 120, 2.3);
    expect(clicks.map((c) => +c.toFixed(3))).toEqual([0.42, 0.96, 1.52, 2.1]);
  });
});
