import { useState, type ReactNode } from "react";
import { confidenceLabel, formatSemitones, formatTime, transposeKey } from "../labels";
import type { Song } from "../types";
import { Cover, Icon, Popover, Slider } from "./ui";

interface Props {
  song: Song;
  playing: boolean;
  time: number;
  duration: number;
  onTogglePlay: () => void;
  onSeek: (t: number) => void;
  onSeekBy: (d: number) => void;
  onToStart: () => void;
  // loop
  loopEnabled: boolean;
  canLoop: boolean;
  onToggleLoop: () => void;
  /** Saved sections UI, shown in a popover next to the loop button. */
  loopsPanel: ReactNode;
  loopCount: number;
  // speed & key
  speed: number;
  transpose: number;
  onSpeedPitch: (speed: number, transpose: number) => void;
  // tempo
  bpm: number;
  detectedBpm: number | null;
  onBpm: (bpm: number | null) => void;
  // metronome
  metroOn: boolean;
  metroSync: boolean;
  metroVolume: number;
  onMetroToggle: () => void;
  onMetroSync: (v: boolean) => void;
  onMetroVolume: (v: number) => void;
  // master
  master: number;
  onMaster: (v: number) => void;
}

const SPEEDS = [0.5, 0.75, 0.9, 1, 1.1, 1.25];
const fmtBpm = (b: number) => (Math.abs(b - Math.round(b)) < 0.05 ? String(Math.round(b)) : b.toFixed(1));

/** Fixed transport bar: song, transport + progress, and speed/key/tempo/metronome/volume. */
export default function BottomBar(p: Props) {
  const [bpmDraft, setBpmDraft] = useState<string | null>(null);
  const a = p.song.analysis;
  const key = a?.key ?? null;
  const playingKey = key ? transposeKey(key, p.transpose) : null;
  const effBpm = p.bpm * p.speed;
  const setSpeed = (v: number) => p.onSpeedPitch(Math.round(Math.min(1.5, Math.max(0.5, v)) * 100) / 100, p.transpose);
  const setTr = (n: number) => p.onSpeedPitch(p.speed, Math.max(-12, Math.min(12, n)));
  const commitBpm = () => {
    if (bpmDraft === null) return;
    const v = Number(bpmDraft.replace(",", "."));
    if (Number.isFinite(v) && v >= 20 && v <= 300) p.onBpm(Math.round(v * 10) / 10);
    setBpmDraft(null);
  };

  return (
    <footer className="bottombar">
      <div className="bb-song">
        <Cover song={p.song} size={44} className="bb-art" />
        <div style={{ minWidth: 0 }}>
          <div className="t" title={p.song.title}>{p.song.title}</div>
          <div className="a">{[p.song.artist, p.song.album].filter(Boolean).join(" · ") || p.song.original_name}</div>
        </div>
      </div>

      <div className="bb-center">
        <div className="bb-transport">
          <button title="Início (Home) — com loop ativo, início do loop" onClick={p.onToStart}><Icon name="toStart" /></button>
          <button className="skip" title="Voltar 5 s (←; Shift+← = 15 s)" onClick={() => p.onSeekBy(-5)}><Icon name="back" /></button>
          <button className="play" title="Play/Pause (espaço)" onClick={p.onTogglePlay}>
            <Icon name={p.playing ? "pause" : "play"} size={18} />
          </button>
          <button className="skip" title="Avançar 5 s (→; Shift+→ = 15 s)" onClick={() => p.onSeekBy(5)}><Icon name="fwd" /></button>
          <button
            className={`toggle ${p.loopEnabled ? "active" : ""}`}
            title={p.canLoop ? "Repetir trecho (L)" : "Selecione um trecho na timeline para criar um loop"}
            disabled={!p.canLoop}
            onClick={p.onToggleLoop}
          >
            <Icon name="loop" />
          </button>
          <Popover width={320} align="left" trigger={(open, toggle) => (
            <button className={`skip trechos-btn ${open ? "active" : ""}`} title="Trechos salvos" onClick={toggle}>
              Trechos{p.loopCount > 0 && <span className="muted"> {p.loopCount}</span>}
            </button>
          )}>
            <div className="pop-panel">{p.loopsPanel}</div>
          </Popover>
        </div>
        <div className="bb-progress">
          <span>{formatTime(p.time)}</span>
          <Slider value={p.time} min={0} max={p.duration || 1} step={0.01} onChange={p.onSeek} title="Posição" />
          <span>{formatTime(p.duration)}</span>
        </div>
      </div>

      <div className="bb-right">
        {/* Speed (tempo without pitch change) */}
        <Popover trigger={(_, toggle) => (
          <button className={`pill ${p.speed !== 1 ? "changed" : ""}`} title="Velocidade (mantém o tom)" onClick={toggle}>
            <Icon name="speed" size={14} /> {Math.round(p.speed * 100)}%
          </button>
        )}>
          <h3>Velocidade <span className="muted small">mantém o tom</span></h3>
          <div className="pop-row">
            <button className="small-btn" onClick={() => setSpeed(p.speed - 0.05)}>−</button>
            <Slider value={p.speed} min={0.5} max={1.5} onChange={setSpeed} onReset={() => setSpeed(1)} />
            <button className="small-btn" onClick={() => setSpeed(p.speed + 0.05)}>+</button>
            <span className={`pop-value ${p.speed !== 1 ? "changed" : ""}`}>{Math.round(p.speed * 100)}%</span>
          </div>
          <div className="presets">
            {SPEEDS.map((v) => (
              <button key={v} className={Math.abs(p.speed - v) < 1e-3 ? "active" : ""} onClick={() => setSpeed(v)}>{Math.round(v * 100)}%</button>
            ))}
          </div>
          <div className="muted small">Andamento ouvido: {fmtBpm(effBpm)} BPM</div>
        </Popover>

        {/* Key (pitch without tempo change) */}
        <Popover trigger={(_, toggle) => (
          <button className={`pill ${p.transpose !== 0 ? "changed" : ""}`} title="Tom (mantém o andamento)" onClick={toggle}>
            <span className="k">Tom</span> {playingKey ?? formatSemitones(p.transpose)}
            {p.transpose !== 0 && <span className="muted">({formatSemitones(p.transpose)})</span>}
          </button>
        )}>
          <h3>Tom <span className="muted small">mantém o andamento</span></h3>
          <div className="pop-row">
            <button onClick={() => setTr(p.transpose - 1)} disabled={p.transpose <= -12}>♭</button>
            <span className={`pop-value ${p.transpose !== 0 ? "changed" : ""}`}>{formatSemitones(p.transpose)}</span>
            <button onClick={() => setTr(p.transpose + 1)} disabled={p.transpose >= 12}>♯</button>
            <span className="muted small" style={{ flex: 1, textAlign: "right" }}>
              {key ? (p.transpose ? `${key} → ${playingKey}` : `original: ${key}`) : "semitons"}
            </span>
          </div>
          <div className="presets">
            {[-5, -3, -2, -1, 1, 2, 3, 5].map((n) => (
              <button key={n} className={p.transpose === n ? "active" : ""} onClick={() => setTr(n)}>{formatSemitones(n)}</button>
            ))}
          </div>
          <button disabled={p.transpose === 0 && p.speed === 1} onClick={() => p.onSpeedPitch(1, 0)}>Voltar ao original (100%, 0)</button>
          {a && (
            <div className="pop-analysis">
              <div className="small">Tonalidade estimada: <b>{a.key}</b> · confiança {confidenceLabel(a.key_confidence).text} ({Math.round(a.key_confidence * 100)}%)</div>
              <div className="confbar"><div style={{ width: `${a.key_confidence * 100}%` }} /></div>
              <div className="alts"><span className="muted small">Alternativas:</span>
                {a.key_alternatives.filter((k) => k.key !== a.key).slice(0, 3).map((k) => <span key={k.key} className="chip">{k.key}</span>)}
              </div>
              {Math.abs(a.tuning_cents) > 15 && (
                <div className="muted small">Afinação desviada {a.tuning_cents > 0 ? "+" : ""}{a.tuning_cents} cents de A440</div>
              )}
            </div>
          )}
        </Popover>

        {/* Tempo (song BPM, editable) */}
        <Popover trigger={(_, toggle) => (
          <button className="pill" title="BPM da música" onClick={toggle}>
            {fmtBpm(p.bpm)} <span className="k">bpm</span>
          </button>
        )}>
          <h3>Andamento da música</h3>
          <div className="pop-row">
            <input
              className="bpm-input"
              value={bpmDraft ?? fmtBpm(p.bpm)}
              onChange={(e) => setBpmDraft(e.target.value)}
              onBlur={commitBpm}
              onKeyDown={(e) => e.key === "Enter" && commitBpm()}
            />
            <span className="muted">BPM</span>
            <button className="small-btn" onClick={() => p.onBpm(Math.round(p.bpm / 2 * 10) / 10)}>½×</button>
            <button className="small-btn" onClick={() => p.onBpm(Math.round(p.bpm * 2 * 10) / 10)}>2×</button>
          </div>
          {p.detectedBpm != null && Math.abs(p.bpm - p.detectedBpm) > 0.05 && (
            <div className="small">
              Editado manualmente · detectado {fmtBpm(p.detectedBpm)}{" "}
              <button className="link-btn" onClick={() => p.onBpm(null)}>restaurar</button>
            </div>
          )}
          {p.speed !== 1 && <div className="muted small">Na velocidade atual: {fmtBpm(effBpm)} BPM</div>}
          {a && (
            <div className="pop-analysis">
              <div className="small">Detectado {fmtBpm(a.bpm)} · confiança {confidenceLabel(a.bpm_confidence).text} ({Math.round(a.bpm_confidence * 100)}%)</div>
              <div className="confbar"><div style={{ width: `${a.bpm_confidence * 100}%` }} /></div>
              <div className="alts"><span className="muted small">Também possível:</span>
                {a.bpm_alternatives.slice(0, 3).map((b, i) => (
                  <button key={i} className="chip" title="Usar este andamento" onClick={() => p.onBpm(Math.round(b * 10) / 10)}>{Math.round(b)}</button>
                ))}
              </div>
            </div>
          )}
        </Popover>

        {/* Metronome */}
        <Popover width={260} trigger={(_, toggle) => (
          <span className="row" style={{ gap: 0, flexWrap: "nowrap" }}>
            <button className={`pill ${p.metroOn ? "on" : ""}`} style={{ borderTopRightRadius: 0, borderBottomRightRadius: 0 }}
              title="Metrônomo liga/desliga" onClick={p.onMetroToggle}>
              <Icon name="metronome" size={14} />
            </button>
            <button className="pill" style={{ borderTopLeftRadius: 0, borderBottomLeftRadius: 0, borderLeft: "none", padding: "0 6px" }}
              title="Opções do metrônomo" onClick={toggle}>▾</button>
          </span>
        )}>
          <h3>Metrônomo</h3>
          <div className="pop-row">
            <button className={p.metroOn ? "primary" : ""} onClick={p.onMetroToggle}>{p.metroOn ? "Desligar" : "Ligar"}</button>
            <span className="muted small">{fmtBpm(effBpm)} BPM{p.speed !== 1 ? ` (${Math.round(p.speed * 100)}%)` : ""}</span>
          </div>
          <div className="pop-row">
            <span className="small muted" style={{ width: 52 }}>Volume</span>
            <Slider value={p.metroVolume} min={0} max={1} onChange={p.onMetroVolume} />
          </div>
          <label className="small row" title="Segue as batidas detectadas na música, inclusive com loops e velocidade alterada">
            <input type="checkbox" checked={p.metroSync} onChange={(e) => p.onMetroSync(e.target.checked)} />
            Alinhar às batidas da música
          </label>
        </Popover>

        <div className="bb-volume" title="Volume geral (duplo clique: 100%)">
          <Icon name="volume" size={15} />
          <Slider value={p.master} min={0} max={1.5} onChange={p.onMaster} onReset={() => p.onMaster(1)} />
        </div>
      </div>
    </footer>
  );
}
