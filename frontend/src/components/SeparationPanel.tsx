import { useState } from "react";
import { orderStems, stemLabel } from "../labels";
import type { Song, SystemInfo } from "../types";
import OriginalTracks from "./OriginalTracks";

interface Props {
  song: Song;
  system: SystemInfo | null;
  onReprocess: (model: string) => void;
}

/** How the stems were produced, and reprocessing with another model. */
export default function SeparationPanel({ song, system, onReprocess }: Props) {
  const [model, setModel] = useState(song.model);
  const multitrack = song.model === "multitrack";
  const info = system?.models[song.model];
  return (
    <>
      <section>
        <div className="section-label">Origem das faixas</div>
        <div style={{ fontWeight: 600 }}>{multitrack ? "Multitrack importado" : info?.label ?? song.model}</div>
        <div className="muted small" style={{ marginTop: 4 }}>
          {multitrack
            ? "Faixas originais agrupadas por instrumento, alinhadas e somadas — sem IA."
            : `${info?.description ?? ""} Processado em ${song.device === "cuda" ? "GPU" : "CPU"}.`}
        </div>
        <div className="alts" style={{ marginTop: 10 }}>
          {orderStems(song.stems).map((s) => <span key={s} className="chip">{stemLabel(s, song.stems)}</span>)}
        </div>
        {!multitrack && song.stems.includes("guitar") && (
          <div className="muted small" style={{ marginTop: 10 }}>
            Esta música foi separada antes da divisão em guitarra base e solo. Processe de novo para separá-las.
          </div>
        )}
      </section>

      {multitrack ? (
        <section><OriginalTracks songId={song.id} /></section>
      ) : (
        <section>
          <div className="section-label">Processar novamente</div>
          <select value={model} onChange={(e) => setModel(e.target.value)} style={{ width: "100%" }}>
            {system && Object.entries(system.models).map(([id, m]) => <option key={id} value={id}>{m.label}</option>)}
          </select>
          {system?.models[model] && <div className="muted small" style={{ margin: "6px 0 10px" }}>{system.models[model].description}</div>}
          <button
            onClick={() => confirm("As faixas atuais serão substituídas (ajustes e trechos são mantidos). Continuar?") && onReprocess(model)}
          >
            Reprocessar com este modelo
          </button>
        </section>
      )}
    </>
  );
}
