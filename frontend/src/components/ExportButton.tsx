import { useEffect, useState } from "react";
import { api } from "../api";
import type { MixerState, Song } from "../types";
import { effectiveGain } from "./Player";
import { Icon } from "./ui";

interface Props {
  song: Song;
  state: MixerState;
}

type Result = { name: string; reduced_db: number };

/**
 * Exports the song exactly as the mixer is set now (volumes, mute, solo, master)
 * as a lossless 24-bit WAV, saved in the Downloads folder.
 */
export default function ExportButton({ song, state }: Props) {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<Result | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!done && !error) return;
    const t = window.setTimeout(() => { setDone(null); setError(null); }, 12000);
    return () => window.clearTimeout(t);
  }, [done, error]);

  const run = async () => {
    setBusy(true);
    setDone(null);
    setError(null);
    try {
      const gains = Object.fromEntries(song.stems.map((s) => [s, effectiveGain(state, s) * (state.master ?? 1)]));
      setDone(await api.exportMix(song.id, gains));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const altered = (state.speed ?? 1) !== 1 || (state.transpose ?? 0) !== 0;
  return (
    <div className="export">
      {done && (
        <span className="export-msg">
          Salvo em Downloads{done.reduced_db > 0 ? ` (volume reduzido ${done.reduced_db} dB para não distorcer)` : ""}
          {" · "}<button className="link" onClick={() => void api.revealExport(done.name)}>Mostrar</button>
        </span>
      )}
      {error && <span className="export-msg error">{error}</span>}
      <button className="primary export-btn" disabled={busy} onClick={run} aria-label="Exportar"
        title={(busy ? "Exportando… " : "Exportar: ") + "baixa a música como está no mixer (volumes, mudo e solo), em WAV 24-bit sem perdas."
          + (altered ? "\nVelocidade e tom não entram no arquivo: ele sai na velocidade e no tom originais." : "")}>
        <Icon name="export" size={16} className={busy ? "spin-pulse" : undefined} />
      </button>
    </div>
  );
}
