import { stemLabel } from "../labels";
import { Slider } from "./ui";

interface Props {
  stem: string;
  /** All stems of the song (to name "other" correctly). */
  allStems?: string[];
  volume: number;
  muted: boolean;
  solo: boolean;
  /** Whether the stem is currently audible (mute/solo/volume resolved). */
  audible: boolean;
  /** 0..1 live level (RMS) while playing. */
  level: number;
  height: number;
  onVolume: (v: number) => void;
  onMute: () => void;
  onSolo: () => void;
}

/** One mixer channel, rendered at the left of its waveform lane. */
export default function ChannelStrip(p: Props) {
  const lit = p.level > 0.02;
  return (
    <div className={`strip ${p.audible ? "" : "silent"}`} style={{ height: p.height }}>
      <span className="strip-name" title={stemLabel(p.stem, p.allStems)}>
        <span
          className="activity"
          title="Atividade"
          style={lit ? { background: "var(--accent)", boxShadow: `0 0 ${4 + p.level * 8}px var(--accent)` } : undefined}
        />
        {stemLabel(p.stem, p.allStems)}
      </span>
      <span className="strip-btns">
        <button className={`ms ${p.muted ? "on mute" : ""}`} title="Mudo" onClick={p.onMute}>M</button>
        <button className={`ms ${p.solo ? "on solo" : ""}`} title="Solo" onClick={p.onSolo}>S</button>
      </span>
      <span className="strip-vol">
        <Slider value={p.volume} min={0} max={1.5} onChange={p.onVolume} onReset={() => p.onVolume(1)}
          title="Volume (duplo clique: 100%)" neutral={!p.audible} />
        <span className="vol">{Math.round(p.volume * 100)}%</span>
      </span>
      <span className="meter" title="Nível"><div style={{ height: `${Math.round(p.level * 100)}%` }} /></span>
    </div>
  );
}
