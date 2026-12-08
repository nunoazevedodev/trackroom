import { useState } from "react";
import { api } from "../api";
import { STAGE_LABELS } from "../labels";
import type { Folder, Song, SystemInfo } from "../types";
import Player from "./Player";

interface Props {
  song: Song;
  folders: Folder[];
  system: SystemInfo | null;
  onChanged: () => void;
}

const STAGES = ["prepare", "separate", "analyze"] as const;

/** A project: the full workspace when ready; otherwise its processing status. */
export default function SongView({ song, folders, system, onChanged }: Props) {
  const [retryModel, setRetryModel] = useState(song.model);
  const [busy, setBusy] = useState(false);
  const isMultitrack = song.model === "multitrack";

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
      onChanged();
    } catch (e) {
      alert((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (song.status === "done") {
    return (
      <Player
        song={song}
        system={system}
        folders={folders}
        onChanged={onChanged}
        onReprocess={(model) => void act(() => api.retry(song.id, model))}
      />
    );
  }

  const modelLabel = isMultitrack ? "multitrack importado" : system?.models[song.model]?.label ?? song.model;
  const stageIdx = STAGES.indexOf((song.stage ?? "prepare") as (typeof STAGES)[number]);

  return (
    <div className="page">
      <div className="page-narrow">
        <h1>{song.title}</h1>
        <div className="muted small" style={{ marginBottom: 20 }}>
          {[song.artist, song.album].filter(Boolean).join(" · ")}{song.artist ? " · " : ""}{song.original_name} · {modelLabel}
        </div>

        {(song.status === "queued" || song.status === "processing") && (
          <section className="panel processing">
            <h2>{song.status === "queued" ? "Na fila de processamento" : STAGE_LABELS[song.stage ?? ""] ?? "Processando"}</h2>
            {song.status === "queued" && song.queue_position && <div className="muted small">Posição na fila: {song.queue_position}</div>}
            <progress value={song.progress} max={1} />
            <div className="row" style={{ justifyContent: "space-between" }}>
              <span className="muted small">{Math.round(song.progress * 100)}% · continua mesmo com o navegador fechado</span>
              <button className="small-btn" disabled={busy} onClick={() => act(() => api.cancel(song.id))}>Cancelar</button>
            </div>
            {song.status === "processing" && song.stage !== "retry" && (
              <div className="stage-list">
                {STAGES.map((s, i) => (
                  <span key={s} className={i < stageIdx ? "done" : i === stageIdx ? "now" : ""}>
                    {i < stageIdx ? "✓ " : i === stageIdx ? "● " : "○ "}{STAGE_LABELS[s]}
                  </span>
                ))}
              </div>
            )}
          </section>
        )}

        {song.status === "error" && (
          <section className="panel error-card">
            <h2>Falha no processamento</h2>
            <pre className="err-text">{song.error}</pre>
            <div className="row">
              {!isMultitrack && (
                <select value={retryModel} onChange={(e) => setRetryModel(e.target.value)}>
                  {system && Object.entries(system.models).map(([id, m]) => <option key={id} value={id}>{m.label}</option>)}
                </select>
              )}
              <button className="primary" disabled={busy} onClick={() => act(() => api.retry(song.id, retryModel))}>
                Tentar novamente
              </button>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
