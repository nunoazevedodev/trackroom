import { useState } from "react";
import { confidenceLabel, formatSemitones, transposeKey } from "../labels";
import type { Analysis } from "../types";

interface Props {
  analysis: Analysis;
  bpm: number;
  bpmEdited: boolean;
  onBpm: (bpm: number | null) => void;
  speed: number;
  transpose: number;
}

const fmt = (v: number) => v.toFixed(Math.abs(v - Math.round(v)) < 0.05 ? 0 : 1);

/** Key and tempo analysis, shown in the side drawer. */
export default function AnalysisPanel({ analysis: a, bpm, bpmEdited, onBpm, speed, transpose }: Props) {
  const [draft, setDraft] = useState<string | null>(null);
  const kc = confidenceLabel(a.key_confidence);
  const bc = confidenceLabel(a.bpm_confidence);
  const commit = () => {
    const v = Number((draft ?? "").replace(",", "."));
    setDraft(null);
    if (Number.isFinite(v) && v >= 20 && v <= 300) onBpm(Math.round(v * 10) / 10);
  };
  return (
    <>
      <section>
        <div className="section-label">Tonalidade (estimada)</div>
        <div className="stat-big">{a.key_confidence < 0.3 ? `${a.key}?` : a.key}</div>
        <div className={`conf ${kc.level}`}>confiança {kc.text} · {Math.round(a.key_confidence * 100)}%</div>
        <div className="confbar"><div style={{ width: `${a.key_confidence * 100}%` }} /></div>
        <div className="alts">
          <span className="muted small">Alternativas:</span>
          {a.key_alternatives.filter((k) => k.key !== a.key).slice(0, 3).map((k) => <span key={k.key} className="chip">{k.key}</span>)}
        </div>
        {Math.abs(a.tuning_cents) > 15 && (
          <div className="muted small" style={{ marginTop: 6 }}>
            Afinação desviada {a.tuning_cents > 0 ? "+" : ""}{a.tuning_cents} cents de A440
          </div>
        )}
        {transpose !== 0 && (
          <div className="playing-as">Tocando em {transposeKey(a.key, transpose)} ({formatSemitones(transpose)} semitons)</div>
        )}
      </section>

      <section>
        <div className="section-label">Andamento</div>
        {draft !== null ? (
          <input className="bpm-edit" autoFocus inputMode="decimal" value={draft}
            onChange={(e) => setDraft(e.target.value)} onBlur={commit}
            onKeyDown={(e) => { if (e.key === "Enter") commit(); if (e.key === "Escape") setDraft(null); }} />
        ) : (
          <div className="stat-big editable" title="Clique para corrigir o BPM" onClick={() => setDraft(fmt(bpm))}>
            {fmt(bpm)}<span className="unit">BPM</span>
          </div>
        )}
        {bpmEdited ? (
          <div className="conf mid">definido manualmente · detectado {fmt(a.bpm)} <button className="link-btn" onClick={() => onBpm(null)}>restaurar</button></div>
        ) : (
          <>
            <div className={`conf ${bc.level}`}>confiança {bc.text} · {Math.round(a.bpm_confidence * 100)}%</div>
            <div className="confbar"><div style={{ width: `${a.bpm_confidence * 100}%` }} /></div>
          </>
        )}
        <div className="alts">
          <span className="muted small">Também possível:</span>
          {a.bpm_alternatives.slice(0, 3).map((b, i) => (
            <button key={i} className="chip" title="Usar este andamento" onClick={() => onBpm(Math.round(b * 10) / 10)}>{Math.round(b)}</button>
          ))}
        </div>
        {speed !== 1 && <div className="playing-as">Tocando a {(bpm * speed).toFixed(1)} BPM ({Math.round(speed * 100)}%)</div>}
      </section>

      <section className="muted small">
        Estimativas automáticas: tonalidade por cromagrama com perfis de Krumhansl e Temperley; BPM por autocorrelação das batidas
        {a.source === "stems" ? " (usando as faixas separadas)." : "."}
      </section>
    </>
  );
}
