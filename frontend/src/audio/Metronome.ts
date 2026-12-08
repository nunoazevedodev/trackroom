/**
 * Look-ahead metronome ("A Tale of Two Clocks" pattern): a JS timer wakes
 * every 25 ms and schedules clicks on the AudioContext clock ~120 ms ahead,
 * so timing is sample-accurate even if the main thread stutters.
 *
 * Two modes:
 * - free:   clicks at `bpm × speed` on its own clock;
 * - follow: clicks on the song's beat grid (first beat + n × 60/bpm, in song
 *   time), mapped to the audio clock through the player. Because the grid is
 *   recomputed from the song position on every tick, it stays aligned through
 *   speed changes, seeks and loop wrap-arounds.
 */
export interface SongClock {
  playing: boolean;
  /** Song position (s) at AudioContext time `ctxNow`. */
  songTime: number;
  ctxNow: number;
  /** Song seconds per real second. */
  rate: number;
  loop: { start: number; end: number } | null;
  /** Extra output latency of the audio path (s), added to click times. */
  latency: number;
  firstBeat: number;
  /** Detected beat positions (song s). When present, clicks land on these
   *  instead of the fixed grid, so they follow tempo drift in the recording. */
  beats?: number[] | null;
}

/** Index of the first element >= x in a sorted array. */
function lowerBound(a: number[], x: number) {
  let lo = 0, hi = a.length;
  while (lo < hi) {
    const m = (lo + hi) >> 1;
    if (a[m] < x) lo = m + 1;
    else hi = m;
  }
  return lo;
}

const LOOKAHEAD = 0.12;
const BEATS_PER_BAR = 4;

export class Metronome {
  private timer: ReturnType<typeof setInterval> | null = null;
  private gain: GainNode;
  private clock: (() => SongClock) | null = null;
  private nextTime = 0; // free mode
  private beat = 0; // free mode
  private lastClick = -Infinity; // follow mode de-duplication (ctx time)
  bpm = 120;
  speed = 1;

  constructor(private ctx: AudioContext, destination: AudioNode) {
    this.gain = ctx.createGain();
    this.gain.gain.value = 0.6;
    this.gain.connect(destination);
  }

  get running() {
    return this.timer !== null;
  }

  setVolume(v: number) {
    this.gain.gain.setTargetAtTime(v, this.ctx.currentTime, 0.01);
  }

  /** Start in follow mode if a song clock is given, otherwise free-running. */
  async start(clock?: () => SongClock) {
    this.stop();
    if (this.ctx.state === "suspended") await this.ctx.resume();
    this.clock = clock ?? null;
    this.nextTime = this.ctx.currentTime + 0.05;
    this.beat = 0;
    this.lastClick = -Infinity;
    this.timer = setInterval(() => this.tick(), 25);
    this.tick();
  }

  stop() {
    if (this.timer !== null) clearInterval(this.timer);
    this.timer = null;
  }

  private tick() {
    if (this.clock) this.tickFollow(this.clock());
    else this.tickFree();
  }

  private tickFree() {
    const spb = 60 / (this.bpm * this.speed);
    while (this.nextTime < this.ctx.currentTime + LOOKAHEAD) {
      this.click(this.nextTime, this.beat === 0);
      this.nextTime += spb;
      this.beat = (this.beat + 1) % BEATS_PER_BAR;
    }
  }

  private tickFollow(c: SongClock) {
    if (!c.playing) {
      this.lastClick = -Infinity;
      return;
    }
    const spb = 60 / this.bpm; // song seconds per beat
    const minGap = (Math.min(spb, 0.25) / c.rate) * 0.5;
    const horizon = LOOKAHEAD * c.rate; // song seconds covered by the look-ahead window
    // Song-time segments that will play within the window: [now, end) plus, if
    // the loop wraps inside it, [loop.start, …) after the wrap.
    const segs: { from: number; to: number; ctxAt: number }[] = [];
    let from = c.songTime;
    let left = horizon;
    let ctxAt = c.ctxNow;
    for (let i = 0; i < 3 && left > 0; i++) {
      const end = c.loop && from < c.loop.end ? c.loop.end : Infinity;
      const to = Math.min(from + left, end);
      segs.push({ from, to, ctxAt });
      left -= to - from;
      ctxAt += (to - from) / c.rate;
      if (!c.loop || to < c.loop.end) break;
      from = c.loop.start;
    }
    const beats = c.beats && c.beats.length > 1 ? c.beats : null;
    for (const s of segs) {
      if (beats) {
        for (let k = lowerBound(beats, s.from - 1e-9); k < beats.length && beats[k] < s.to; k++) {
          const when = s.ctxAt + (beats[k] - s.from) / c.rate + c.latency;
          if (when <= this.lastClick + minGap || when < this.ctx.currentTime) continue;
          this.click(when, k % BEATS_PER_BAR === 0);
          this.lastClick = when;
        }
        continue;
      }
      let k = Math.ceil((s.from - c.firstBeat) / spb - 1e-9);
      for (let b = c.firstBeat + k * spb; b < s.to; k++, b = c.firstBeat + k * spb) {
        if (b < 0) continue;
        const when = s.ctxAt + (b - s.from) / c.rate + c.latency;
        if (when <= this.lastClick + minGap || when < this.ctx.currentTime) continue;
        this.click(when, ((k % BEATS_PER_BAR) + BEATS_PER_BAR) % BEATS_PER_BAR === 0);
        this.lastClick = when;
      }
    }
  }

  private click(time: number, accent: boolean) {
    const osc = this.ctx.createOscillator();
    const env = this.ctx.createGain();
    osc.frequency.value = accent ? 1600 : 1000;
    env.gain.setValueAtTime(0, time);
    env.gain.linearRampToValueAtTime(1, time + 0.001);
    env.gain.exponentialRampToValueAtTime(0.001, time + 0.05);
    osc.connect(env).connect(this.gain);
    osc.start(time);
    osc.stop(time + 0.06);
  }

  dispose() {
    this.stop();
    this.gain.disconnect();
  }
}
