import { useEffect, useMemo, useRef, useState } from "react";
import { api, type TabFile } from "../api";
import { stemLabel } from "../labels";
import { formatTime } from "../labels";
import { beatIndexAt, beatTime } from "../tabs/scoreSync";
import type { Song } from "../types";
import AlphaTabView, { type SyncStatus } from "./AlphaTabView";
import AutoTabView from "./AutoTabView";
import { Icon } from "./ui";

interface Props {
  song: Song;
  getTime: () => number;
  playing: boolean;
  onSeek: (t: number) => void;
  onClose: () => void;
  /** Solo state of the mixer, and a toggle to isolate a stem. */
  solo: Record<string, boolean>;
  onSoloStem: (stem: string) => void;
}

const LINKABLE = ["guitar_lead", "guitar_rhythm", "guitar", "bass"];
const AUTO = "auto";

/** Score track that most likely matches a separated stem (by its name in the file). */
function guessTrack(names: string[], stem: string): number | null {
  const rx: Record<string, RegExp> = {
    guitar_lead: /lead|solo|guitar\s*(1|i)\b|gtr\s*1/i,
    guitar_rhythm: /rhythm|rhy|base|guitar\s*(2|ii)\b|gtr\s*2/i,
    guitar: /guit|gtr/i,
    bass: /bass|baixo/i,
  };
  const i = names.findIndex((n) => rx[stem]?.test(n));
  if (i >= 0) return i;
  if (stem.startsWith("guitar")) {
    const g = names.findIndex((n) => /guit|gtr|violão|guitarra/i.test(n));
    return g >= 0 ? g : null;
  }
  return null;
}

/**
 * Tablature side panel (≈ 1/3 of the workspace): imported Guitar Pro / MusicXML files
 * rendered with alphaTab and synced to the app's player, plus the automatic tab.
 */
export default function TabPanel(p: Props) {
  const { song } = p;
  const [files, setFiles] = useState<TabFile[] | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [tracks, setTracks] = useState<string[]>([]);
  const [notation, setNotation] = useState<"tab" | "score-tab">(() => (localStorage.getItem("tr.tabNotation") as "tab" | "score-tab") || "tab");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [link, setLink] = useState<string | null>(null);
  const [syncStatus, setSyncStatus] = useState<SyncStatus>("aligning");
  const [realign, setRealign] = useState(0);
  const fileInput = useRef<HTMLInputElement>(null);
  const saveTimer = useRef(0);
  const hasAuto = song.stems.some((s) => s.startsWith("guitar"));
  const stems = LINKABLE.filter((s) => song.stems.includes(s));
  const beats = song.analysis?.beats;

  useEffect(() => {
    let alive = true;
    setFiles(null);
    api.tabFiles(song.id).then((f) => {
      if (!alive) return;
      setFiles(f);
      const last = localStorage.getItem(`tr.tab.${song.id}`);
      setActive(f.some((x) => x.id === last) ? last : f[0]?.id ?? (hasAuto ? AUTO : null));
    }).catch((e) => alive && setError((e as Error).message));
    api.songsterr(song.id).then((r) => alive && setLink(r.url)).catch(() => {});
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [song.id]);

  useEffect(() => { if (active) localStorage.setItem(`tr.tab.${song.id}`, active); setError(null); setTracks([]); }, [active, song.id]);
  useEffect(() => localStorage.setItem("tr.tabNotation", notation), [notation]);

  const file = files?.find((f) => f.id === active) ?? null;

  const patch = (change: Partial<TabFile>) => {
    if (!file) return;
    const next = { ...file, ...change };
    setFiles((fs) => fs?.map((f) => (f.id === file.id ? next : f)) ?? null);
    window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => {
      const { track, stem, start_beat, beat_ratio, offset_ms } = next;
      void api.patchTabFile(song.id, file.id, { track, stem, start_beat, beat_ratio, offset_ms }).catch((e) => setError((e as Error).message));
    }, 400);
  };

  const onTracks = (names: string[]) => {
    setTracks(names);
    // New file: if it's linked to a stem, show the matching track. Files already synced once keep
    // the saved track (track 0 is a valid choice, not "unset").
    if (file && !file.aligned && file.stem && file.track === 0) {
      const g = guessTrack(names, file.stem);
      if (g !== null && g !== file.track) patch({ track: g });
    }
  };

  const upload = async (f: File) => {
    setBusy(true);
    setError(null);
    try {
      const item = await api.uploadTabFile(song.id, f);
      const preferred = stems.find((s) => s === "guitar_lead") ?? stems[0] ?? null;
      const withStem = preferred ? { ...item, stem: preferred } : item;
      setFiles((fs) => [...(fs ?? []), withStem]);
      setActive(item.id);
      if (preferred) void api.patchTabFile(song.id, item.id, { stem: preferred });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!file || !window.confirm(`Remover a tablatura "${file.name}" desta música?`)) return;
    await api.deleteTabFile(song.id, file.id);
    const rest = (files ?? []).filter((f) => f.id !== file.id);
    setFiles(rest);
    setActive(rest[0]?.id ?? (hasAuto ? AUTO : null));
  };

  const chooseStem = (stem: string) => {
    const g = guessTrack(tracks, stem);
    patch(g !== null ? { stem, track: g } : { stem });
  };

  // Bar 1 starts at the current playback position (snapped to the nearest beat).
  const setStartHere = () => {
    if (!beats?.length) return patch({ start_beat: 0, offset_ms: Math.round(p.getTime() * 1000) });
    const x = beatIndexAt(beats, p.getTime());
    const r = Math.round(x);
    patch({ start_beat: Math.abs(x - r) < 0.2 ? r : Math.round(x * 100) / 100, offset_ms: 0 });
  };

  const startTime = useMemo(
    () => (file ? beatTime(beats ?? [], file.start_beat) + file.offset_ms / 1000 : 0),
    [file, beats],
  );

  return (
    <aside className="tab-panel">
      <div className="tab-head">
        <div className="tab-sources">
          {(files ?? []).map((f) => (
            <button key={f.id} className={`ghost ${f.id === active ? "active" : ""}`} title={f.name} onClick={() => setActive(f.id)}>
              {f.name.replace(/\.[^.]+$/, "")}
            </button>
          ))}
          {hasAuto && (
            <button className={`ghost ${active === AUTO ? "active" : ""}`} title="Tablatura gerada automaticamente das guitarras separadas" onClick={() => setActive(AUTO)}>
              Automática
            </button>
          )}
        </div>
        {file && (
          <button className="ghost icon-btn" title={`Remover "${file.name}" desta música`} onClick={() => void remove()}>
            <Icon name="trash" size={13} />
          </button>
        )}
        <button className="ghost icon-btn" disabled={busy} title="Importar tablatura (Guitar Pro .gp/.gp3/.gp4/.gp5/.gpx ou MusicXML)" onClick={() => fileInput.current?.click()}>
          <Icon name="plus" size={14} />
        </button>
        {link && (
          <button className="ghost icon-btn" title="Ver esta música no Songsterr (abre no navegador)" onClick={() => void api.openExternal(link)}>
            <Icon name="external" size={14} />
          </button>
        )}
        <button className="ghost icon-btn" title="Fechar tablatura" onClick={p.onClose}><Icon name="close" size={13} /></button>
        <input ref={fileInput} type="file" hidden accept=".gp,.gp3,.gp4,.gp5,.gpx,.musicxml,.xml,.mxl,.capx"
          onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void upload(f); }} />
      </div>

      {file && (
        <div className="tab-controls">
          <div className="tc-row">
            {stems.length > 0 && (
              <div className="seg" title="Faixa separada que esta tablatura acompanha">
                {stems.map((s) => (
                  <button key={s} className={file.stem === s ? "active" : ""} onClick={() => chooseStem(s)}>{stemLabel(s, song.stems)}</button>
                ))}
              </div>
            )}
            {file.stem && song.stems.includes(file.stem) && (
              <button className={`ghost small-btn ${p.solo[file.stem] ? "active" : ""}`} title="Ouvir só esta faixa (solo no mixer)" onClick={() => p.onSoloStem(file.stem!)}>
                Isolar
              </button>
            )}
          </div>
          <div className="tc-row">
            {tracks.length > 1 && (
              <select value={Math.min(file.track, tracks.length - 1)} title="Faixa do arquivo" onChange={(e) => patch({ track: Number(e.target.value) })}>
                {tracks.map((t, i) => <option key={i} value={i}>{t}</option>)}
              </select>
            )}
            <div className="seg" title="Notação">
              <button className={notation === "tab" ? "active" : ""} onClick={() => setNotation("tab")}>Tab</button>
              <button className={notation === "score-tab" ? "active" : ""} onClick={() => setNotation("score-tab")}>Partitura + tab</button>
            </div>
          </div>
          <div className="tc-row sync">
            {syncStatus === "manual" ? (
              <>
                <span className="muted" title="Em que ponto da gravação começa o compasso 1 do arquivo">Início</span>
                <button className="ghost small-btn" title="Uma batida antes" onClick={() => patch({ start_beat: file.start_beat - 1 })}>−</button>
                <span className="tc-time">{formatTime(Math.max(0, startTime))}</span>
                <button className="ghost small-btn" title="Uma batida depois" onClick={() => patch({ start_beat: file.start_beat + 1 })}>+</button>
                <button className="ghost small-btn" title="O compasso 1 começa na posição atual da música" onClick={setStartHere}>Aqui</button>
              </>
            ) : (
              <span className={`sync-badge ${syncStatus}`}>
                {syncStatus === "aligning" ? <><span className="spinner tiny" /> Sincronizando com a gravação…</> : "Sincronia automática"}
              </span>
            )}
            <span className="tc-spacer" />
            <button className="ghost small-btn" title="Tablatura um pouco adiantada: atrasa 20 ms" onClick={() => patch({ offset_ms: file.offset_ms - 20 })}>◂</button>
            <span className="tc-time" title="Ajuste fino da sincronia">{file.offset_ms > 0 ? "+" : ""}{file.offset_ms} ms</span>
            <button className="ghost small-btn" title="Tablatura um pouco atrasada: adianta 20 ms" onClick={() => patch({ offset_ms: file.offset_ms + 20 })}>▸</button>
            <button className="ghost small-btn" disabled={syncStatus === "aligning"} title="Refazer a sincronia automática" onClick={() => { patch({ offset_ms: 0 }); setRealign((n) => n + 1); }}>Refazer</button>
          </div>
        </div>
      )}

      {error && <div className="tab-error">{error}</div>}

      {active === AUTO ? (
        <AutoTabView song={song} getTime={p.getTime} playing={p.playing} onSeek={p.onSeek} />
      ) : file ? (
        <AlphaTabView
          key={file.id}
          url={`/api/songs/${song.id}/tabfiles/${file.id}`}
          track={file.track}
          notation={notation}
          beats={beats}
          sync={file}
          getTime={p.getTime}
          playing={p.playing}
          onSeek={p.onSeek}
          onTracks={onTracks}
          onError={setError}
          songId={song.id}
          fileId={file.id}
          realign={realign}
          onSyncStatus={setSyncStatus}
        />
      ) : files ? (
        <div className="tab-empty" onClick={() => fileInput.current?.click()}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) void upload(f); }}>
          <Icon name="tab" size={28} />
          <span>Importe uma tablatura</span>
          <span className="muted small">Guitar Pro (.gp, .gp3, .gp4, .gp5, .gpx) ou MusicXML · arraste ou clique</span>
        </div>
      ) : (
        <div className="tab-wait"><div className="spinner" /></div>
      )}
    </aside>
  );
}
