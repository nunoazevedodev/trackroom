/**
 * Sample-accurate multitrack player built on the Web Audio API.
 *
 * Every stem is fully decoded into an AudioBuffer. On play, one
 * AudioBufferSourceNode per stem is created and all are started with the
 * *same* `when` timestamp and offset, so the stems are locked together at
 * sample level (no drift, unlike <audio> elements). Volume / mute / solo only
 * change GainNode values, so playback never stops or re-renders.
 *
 * Graph: source → stemGain → analyser → masterGain → [pitch shifter] → destination
 *
 * Speed and key (TRACK ROOM phase 3):
 * - Speed uses `playbackRate`, identical on every source, so stems stay
 *   sample-locked. Resampling alone would also raise/lower the pitch by
 *   12·log2(rate) semitones…
 * - …so ONE real-time pitch shifter (Signalsmith Stretch, MIT, WASM
 *   AudioWorklet) on the master bus cancels that shift and adds the user's
 *   transposition. At speed 1 and transpose 0 it is bypassed entirely, so the
 *   audio path is untouched and has no extra latency.
 */
import SignalsmithStretch, { type StretchNode } from "signalsmith-stretch";

export interface TrackLevel {
  name: string;
  level: number; // 0..1 RMS
}

interface Track {
  buffer: AudioBuffer;
  gain: GainNode;
  analyser: AnalyserNode;
  source: AudioBufferSourceNode | null;
  meterBuf: Float32Array<ArrayBuffer>;
}

export class MultitrackEngine {
  readonly ctx: AudioContext;
  readonly master: GainNode;
  private tracks = new Map<string, Track>();
  private startCtxTime = 0; // ctx time corresponding to song position `startOffset`
  private startOffset = 0;
  private playing = false;
  private disposed = false;
  private loop: { start: number; end: number } | null = null;
  private rate = 1;
  private semitones = 0;
  private shifter: StretchNode | null = null;
  private shifterLoading: Promise<StretchNode> | null = null;
  private shifterActive = false;
  private shifterLatency = 0; // seconds, measured once after the shifter loads
  duration = 0;
  onEnded: (() => void) | null = null;

  constructor() {
    // Same rate as the stems (44.1 kHz): decodeAudioData then needs no resampling,
    // which keeps the audio bit-exact and uses ~8% less memory than 48 kHz.
    try {
      this.ctx = new AudioContext({ latencyHint: "interactive", sampleRate: 44100 });
    } catch {
      this.ctx = new AudioContext({ latencyHint: "interactive" });
    }
    this.master = this.ctx.createGain();
    this.master.connect(this.ctx.destination);
  }

  get speed() {
    return this.rate;
  }

  get transpose() {
    return this.semitones;
  }

  /** Extra output delay of the pitch shifter (0 when bypassed). */
  get outputLatency(): number {
    return this.shifterActive ? this.shifterLatency : 0;
  }

  /** Song position actually being heard (compensates the shifter's latency). */
  get audibleTime(): number {
    const t = this.currentTime;
    if (!this.playing) return t;
    const d = this.outputLatency * this.rate;
    const l = this.loop;
    if (l && t - d < l.start && t >= l.start) return l.end - (l.start - (t - d));
    return Math.max(0, t - d);
  }

  /**
   * Change speed (0.5–1.5) and/or transposition (semitones) without
   * interrupting playback: the song clock is re-anchored at "now" and the
   * new rate is applied to every source at the same instant.
   */
  async setSpeedAndPitch(rate: number, semitones: number) {
    rate = Math.min(1.5, Math.max(0.5, rate));
    semitones = Math.max(-12, Math.min(12, Math.round(semitones)));
    const now = this.ctx.currentTime;
    if (this.playing && rate !== this.rate) {
      this.startOffset = this.currentTime;
      this.startCtxTime = now;
      for (const t of this.tracks.values()) t.source?.playbackRate.setValueAtTime(rate, now);
    }
    this.rate = rate;
    this.semitones = semitones;
    await this.updateShifter();
  }

  private async updateShifter() {
    const needed = Math.abs(this.rate - 1) > 1e-4 || this.semitones !== 0;
    if (needed) {
      if (!this.shifter) {
        this.shifterLoading ??= SignalsmithStretch(this.ctx, {
          numberOfInputs: 1,
          numberOfOutputs: 1,
          outputChannelCount: [2],
        }).then(async (node) => {
          node.start();
          const lat = Number(await node.latency());
          this.shifterLatency = Number.isFinite(lat) && lat >= 0 && lat < 1 ? lat : 0;
          return node;
        });
        this.shifter = await this.shifterLoading;
        if (this.disposed) return;
      }
      // Compensate the resampling pitch change, then apply the transposition.
      this.shifter.schedule({ semitones: this.semitones - 12 * Math.log2(this.rate), formantCompensation: false });
      if (!this.shifterActive) {
        this.master.disconnect();
        this.master.connect(this.shifter);
        this.shifter.connect(this.ctx.destination);
        this.shifterActive = true;
      }
    } else if (this.shifterActive && this.shifter) {
      this.master.disconnect();
      this.shifter.disconnect();
      this.master.connect(this.ctx.destination);
      this.shifterActive = false;
    }
  }

  /** Fetch and decode all stems sequentially (keeps peak memory lower). */
  async load(stems: { name: string; url: string }[], onProgress: (f: number) => void, signal: AbortSignal) {
    let i = 0;
    for (const { name, url } of stems) {
      const res = await fetch(url, { signal });
      if (!res.ok) throw new Error(`Falha ao carregar a faixa "${name}" (HTTP ${res.status}).`);
      const data = await res.arrayBuffer();
      if (this.disposed) return;
      const buffer = await this.ctx.decodeAudioData(data);
      const gain = this.ctx.createGain();
      const analyser = this.ctx.createAnalyser();
      analyser.fftSize = 1024;
      gain.connect(analyser).connect(this.master);
      this.tracks.set(name, { buffer, gain, analyser, source: null, meterBuf: new Float32Array(analyser.fftSize) });
      this.duration = Math.max(this.duration, buffer.duration);
      onProgress(++i / stems.length);
    }
  }

  get isPlaying() {
    return this.playing;
  }

  get currentTime(): number {
    if (!this.playing) return this.startOffset;
    const t = this.startOffset + Math.max(0, this.ctx.currentTime - this.startCtxTime) * this.rate;
    const l = this.loop;
    // Sources loop natively once they reach loopEnd; mirror that here.
    if (l && this.startOffset < l.end && t >= l.end) return l.start + ((t - l.start) % (l.end - l.start));
    return Math.min(this.duration, t);
  }

  get loopRegion() {
    return this.loop;
  }

  /**
   * Enable (region) or disable (null) looping. Every source gets identical
   * loopStart/loopEnd, so the loop wraps on the same sample for all stems.
   * Sources are restarted so the change is exact even mid-playback.
   */
  setLoop(region: { start: number; end: number } | null) {
    if (region) {
      const start = Math.max(0, Math.min(region.start, this.duration));
      const end = Math.max(start, Math.min(region.end, this.duration));
      region = end - start >= 0.05 ? { start, end } : null;
    }
    const wasPlaying = this.playing;
    const pos = this.currentTime;
    if (wasPlaying) this.pause();
    this.loop = region;
    this.startOffset = region && (pos < region.start || pos >= region.end) ? region.start : pos;
    if (wasPlaying) void this.play();
  }

  /** Convert a song position (s) to the AudioContext clock — used to lock the metronome to the song. */
  songTimeToCtx(t: number): number {
    return this.startCtxTime + (t - this.startOffset) / this.rate + this.outputLatency;
  }

  async play() {
    if (this.playing || this.tracks.size === 0) return;
    if (this.ctx.state === "suspended") await this.ctx.resume();
    if (this.startOffset >= this.duration - 0.05) this.startOffset = this.loop ? this.loop.start : 0;
    const when = this.ctx.currentTime + 0.06; // common start time for all stems
    for (const t of this.tracks.values()) {
      const src = this.ctx.createBufferSource();
      src.buffer = t.buffer;
      src.playbackRate.value = this.rate;
      if (this.loop) {
        src.loop = true;
        src.loopStart = this.loop.start;
        src.loopEnd = this.loop.end;
      }
      src.connect(t.gain);
      src.start(when, this.startOffset);
      t.source = src;
    }
    // Only one source signals the end, to avoid N callbacks.
    const first = this.tracks.values().next().value as Track;
    const mySource = first.source;
    first.source!.onended = () => {
      if (this.playing && first.source === mySource && this.currentTime >= this.duration - 0.1) {
        this.stopSources();
        this.playing = false;
        this.startOffset = 0;
        this.onEnded?.();
      }
    };
    this.startCtxTime = when;
    this.playing = true;
  }

  pause() {
    if (!this.playing) return;
    this.startOffset = this.currentTime;
    this.stopSources();
    this.playing = false;
  }

  seek(t: number) {
    const wasPlaying = this.playing;
    if (wasPlaying) this.pause();
    this.startOffset = Math.max(0, Math.min(t, this.duration));
    // Seeking past the loop end would play to the end of the song: wrap into the loop instead.
    if (this.loop && this.startOffset >= this.loop.end) this.startOffset = this.loop.start;
    if (wasPlaying) void this.play();
  }

  private stopSources() {
    for (const t of this.tracks.values()) {
      if (t.source) {
        t.source.onended = null;
        try {
          t.source.stop();
        } catch {
          /* already stopped */
        }
        t.source.disconnect();
        t.source = null;
      }
    }
  }

  /** Smoothly ramp a stem's gain (no clicks, no interruption). */
  setStemGain(name: string, value: number) {
    const t = this.tracks.get(name);
    if (t) t.gain.gain.setTargetAtTime(value, this.ctx.currentTime, 0.015);
  }

  setMaster(value: number) {
    this.master.gain.setTargetAtTime(value, this.ctx.currentTime, 0.015);
  }

  levels(): TrackLevel[] {
    const out: TrackLevel[] = [];
    for (const [name, t] of this.tracks) {
      t.analyser.getFloatTimeDomainData(t.meterBuf);
      let sum = 0;
      for (const v of t.meterBuf) sum += v * v;
      out.push({ name, level: this.playing ? Math.min(1, Math.sqrt(sum / t.meterBuf.length) * 3) : 0 });
    }
    return out;
  }

  dispose() {
    this.disposed = true;
    this.stopSources();
    this.tracks.clear();
    this.shifter?.disconnect();
    void this.ctx.close();
  }
}
