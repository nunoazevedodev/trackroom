import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { STEM_LABELS, MULTITRACK_GROUPS } from "../labels";
import type { PresetMeta, Song, StemGroup, SystemInfo } from "../types";

interface Props {
  system: SystemInfo | null;
  preset: PresetMeta | null;
  onImported: (s: Song, duplicate: boolean) => void;
}

interface Row {
  file: File;
  group: StemGroup;
}

const AUDIO = /\.(wav|flac|aif|aiff|mp3|m4a|aac|ogg|opus|wma)$/i;

/** Import a folder (or a set) of individual tracks; each is assigned to an instrument group. */
export default function MultitrackImport({ preset, onImported }: Props) {
  const [rows, setRows] = useState<Row[]>([]);
  const [meta, setMeta] = useState({ title: preset?.title ?? "", artist: preset?.artist ?? "", album: preset?.album ?? "" });
  const [ignored, setIgnored] = useState<string[]>([]);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const folderInput = useRef<HTMLInputElement>(null);
  const filesInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    // webkitdirectory isn't in React's typings; set it on the element.
    folderInput.current?.setAttribute("webkitdirectory", "");
  }, []);

  const addFiles = async (list: FileList | File[]) => {
    setError(null);
    const all = Array.from(list);
    const audio = all.filter((f) => AUDIO.test(f.name));
    setIgnored(all.filter((f) => !AUDIO.test(f.name) && !f.name.startsWith(".")).map((f) => f.name));
    if (!audio.length) return setError("Nenhum arquivo de áudio encontrado. Se baixou um .zip, extraia-o primeiro.");
    audio.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    try {
      const groups = await api.classify(audio.map((f) => (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name));
      setRows(audio.map((file, i) => ({ file, group: groups[i].group })));
    } catch (e) {
      setError((e as Error).message);
    }
    // Default title: the folder name, when a folder was chosen.
    const rel = (audio[0] as File & { webkitRelativePath?: string }).webkitRelativePath;
    if (!meta.title && rel?.includes("/")) setMeta((m) => ({ ...m, title: rel.split("/")[0].replace(/[_-]+/g, " ") }));
  };

  const submit = async () => {
    if (!meta.title.trim()) return setError("Informe o título da música.");
    setError(null);
    setProgress(0);
    try {
      const res = await api.importMultitrack(rows.map((r) => r.file), rows.map((r) => r.group), meta, setProgress);
      onImported(res.song, res.duplicate);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setProgress(null);
    }
  };

  const totalMB = rows.reduce((n, r) => n + r.file.size, 0) / 1024 ** 2;
  const counts = MULTITRACK_GROUPS.map((g) => [g, rows.filter((r) => r.group === g).length] as const).filter(([, n]) => n);

  return (
    <div className="multitrack">
      <p className="muted">
        Para gravações multipista que você tem direito de usar (seus projetos, stems oficiais, bibliotecas como a Cambridge-MT).
        As faixas não passam pela IA: são agrupadas por instrumento, alinhadas pelo início e somadas.
      </p>
      <div
        className={`dropzone ${drag ? "drag" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          void addFiles(e.dataTransfer.files);
        }}
      >
        <p><strong>Arraste as faixas aqui</strong> ou</p>
        <div className="row center">
          <button onClick={() => folderInput.current?.click()}>Escolher pasta</button>
          <button onClick={() => filesInput.current?.click()}>Escolher arquivos</button>
        </div>
        <input ref={folderInput} type="file" hidden onChange={(e) => e.target.files && void addFiles(e.target.files)} />
        <input ref={filesInput} type="file" multiple hidden accept="audio/*,.wav,.flac,.aif,.aiff"
          onChange={(e) => e.target.files && void addFiles(e.target.files)} />
      </div>

      {ignored.length > 0 && (
        <p className="muted small">Ignorados (não são áudio): {ignored.slice(0, 6).join(", ")}{ignored.length > 6 ? "…" : ""}</p>
      )}

      {rows.length > 0 && (
        <>
          <div className="mt-meta">
            <label><span>Título *</span><input value={meta.title} onChange={(e) => setMeta({ ...meta, title: e.target.value })} /></label>
            <label><span>Artista</span><input value={meta.artist} onChange={(e) => setMeta({ ...meta, artist: e.target.value })} /></label>
            <label><span>Álbum</span><input value={meta.album} onChange={(e) => setMeta({ ...meta, album: e.target.value })} /></label>
          </div>
          <p className="muted small">
            {rows.length} faixas · {totalMB.toFixed(0)} MB · resultado: {counts.map(([g, n]) => `${STEM_LABELS[g]} (${n})`).join(", ")}
          </p>
          <table className="mt-table">
            <thead>
              <tr><th>Faixa</th><th>Instrumento</th><th></th></tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  <td title={r.file.name}>{r.file.name}</td>
                  <td>
                    <select value={r.group} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, group: e.target.value as StemGroup } : x)))}>
                      {MULTITRACK_GROUPS.map((g) => <option key={g} value={g}>{STEM_LABELS[g]}</option>)}
                    </select>
                  </td>
                  <td><button className="small-btn" title="Remover da importação" onClick={() => setRows(rows.filter((_, j) => j !== i))}>✕</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {progress !== null ? (
            <div><p>Enviando faixas…</p><progress value={progress} max={1} /></div>
          ) : (
            <div className="row">
              <button className="primary" onClick={submit}>Importar multitrack</button>
              <button onClick={() => setRows([])}>Limpar</button>
            </div>
          )}
        </>
      )}
      {error && <div className="banner error">{error}</div>}
    </div>
  );
}
