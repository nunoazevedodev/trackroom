// Minimal typings for the parts of signalsmith-stretch (MIT) used by TRACK ROOM.
declare module "signalsmith-stretch" {
  export interface StretchSchedule {
    output?: number;
    active?: boolean;
    rate?: number;
    semitones?: number;
    tonalityHz?: number;
    formantCompensation?: boolean;
  }
  export interface StretchNode extends AudioWorkletNode {
    schedule(s: StretchSchedule): void;
    start(when?: number): void;
    stop(when?: number): void;
    /** Remote call into the AudioWorklet: resolves to seconds. */
    latency(): Promise<number>;
    configure(c: { blockMs?: number; intervalMs?: number; splitComputation?: boolean; preset?: string }): void;
  }
  export default function SignalsmithStretch(
    ctx: BaseAudioContext,
    options?: AudioWorkletNodeOptions,
  ): Promise<StretchNode>;
}
