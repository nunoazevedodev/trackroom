import { useState } from "react";
import { api } from "../api";
import { formatTime } from "../labels";
import type { Loop } from "../types";
import type { Range } from "./Timeline";
import { Icon } from "./ui";

interface Props {
  songId: string;
  loops: Loop[];
  setLoops: (l: Loop[]) => void;
  selection: Range | null;
  currentLoop: Range | null;
  loopEnabled: boolean;
  onLoopSelection: () => void;
  onPlay: (l: Loop) => void;
}

const t = (s: number) => `${formatTime(s)}.${Math.floor((s % 1) * 10)}`;

/** Saved sections of the song, in the side drawer. */
export default function LoopsPanel(p: Props) {
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const source = p.selection ?? p.currentLoop;

  const guard = async (fn: () => Promise<void>) => {
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const save = () => guard(async () => {
    if (!source) return;
    const created = await api.createLoop(p.songId, { name: name.trim() || `Trecho ${p.loops.length + 1}`, start: source.start, end: source.end });
    p.setLoops([...p.loops, created].sort((a, b) => a.start - b.start));
    setName("");
  });
  const rename = (l: Loop) => guard(async () => {
    const v = draft.trim();
    setEditing(null);
    if (!v || v === l.name) return;
    const u = await api.updateLoop(p.songId, l.id, { name: v });
    p.setLoops(p.loops.map((x) => (x.id === l.id ? u : x)));
  });
  const remove = (l: Loop) => guard(async () => {
    if (!confirm(`Excluir o trecho "${l.name}"?`)) return;
    await api.deleteLoop(p.songId, l.id);
    p.setLoops(p.loops.filter((x) => x.id !== l.id));
  });
  const isActive = (l: Loop) =>
    p.loopEnabled && p.currentLoop && Math.abs(p.currentLoop.start - l.start) < 1e-3 && Math.abs(p.currentLoop.end - l.end) < 1e-3;

  return (
    <>
      <section>
        <div className="section-label">{p.selection ? "Seleção atual" : p.currentLoop ? "Loop atual" : "Novo trecho"}</div>
        {source ? (
          <>
            <div className="small" style={{ marginBottom: 8 }}>
              {t(source.start)} – {t(source.end)} <span className="muted">({(source.end - source.start).toFixed(1)} s)</span>
            </div>
            {p.selection && <button className="small-btn" style={{ marginBottom: 8 }} onClick={p.onLoopSelection}>Repetir seleção</button>}
            <form className="save-loop" onSubmit={(e) => { e.preventDefault(); void save(); }}>
              <input placeholder="Nome (ex.: Refrão)" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
              <button className="primary small-btn" type="submit">Salvar</button>
            </form>
          </>
        ) : (
          <div className="muted small">Arraste sobre as formas de onda para selecionar um trecho.</div>
        )}
        {error && <div className="banner error">{error}</div>}
      </section>

      <section>
        <div className="section-label">Trechos salvos ({p.loops.length})</div>
        {p.loops.length === 0 && <div className="muted small">Nenhum trecho salvo nesta música.</div>}
        <ul className="loop-list">
          {p.loops.map((l) => (
            <li key={l.id} className={isActive(l) ? "active" : ""}>
              <button className="loop-play" title="Tocar em loop" onClick={() => p.onPlay(l)}><Icon name="play" size={12} /></button>
              {editing === l.id ? (
                <input autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={() => void rename(l)}
                  onKeyDown={(e) => { if (e.key === "Enter") void rename(l); if (e.key === "Escape") setEditing(null); }} />
              ) : (
                <span className="loop-name" onDoubleClick={() => { setDraft(l.name); setEditing(l.id); }} title="Duplo clique para renomear">{l.name}</span>
              )}
              <span className="muted small">{formatTime(l.start)}–{formatTime(l.end)}</span>
              <span className="row-actions">
                <button title="Renomear" onClick={() => { setDraft(l.name); setEditing(l.id); }}><Icon name="edit" size={12} /></button>
                <button title="Excluir" onClick={() => void remove(l)}><Icon name="close" size={12} /></button>
              </span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
