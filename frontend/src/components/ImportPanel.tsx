import { useRef, useState } from "react";
import { api } from "../api";
import type { PresetMeta, Song, SystemInfo } from "../types";
import MultitrackImport from "./MultitrackImport";

export type ImportTab = "audio" | "youtube" | "multitrack";

interface Props {
  system: SystemInfo | null;
  onImported: (s: Song) => void;
  /** Title/artist/album carried from the search tab. */
  preset?: PresetMeta | null;
  initialTab?: ImportTab;
}

/** File picker + drag-and-drop import with model choice and upload progress. */
export default function ImportPanel({ system, onImported, preset = null, initialTab = "audio" }: Props) {
  const [tab, setTab] = useState<ImportTab>(initialTab);
  const [model, setModel] = useState<string>(() => localStorage.getItem("model") ?? "");
  const [drag, setDrag] = useState(false);
  const [uploading, setUploading] = useState<{ name: string; progress: number } | null>(null);
  const [messages, setMessages] = useState<{ text: string; kind: "error" | "info" }[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const [yt, setYt] = useState({ title: preset?.title ?? "", artist: preset?.artist ?? "", url: "" });
  const [ytBusy, setYtBusy] = useState(false);

  const importYouTube = async () => {
    if (!yt.url.trim()) return setMessages([{ kind: "error", text: "Cole o link do vídeo do YouTube." }]);
    setYtBusy(true);
    setMessages([]);
    try {
      const res = await api.importYouTube({ url: yt.url.trim(), title: yt.title.trim() || undefined, artist: yt.artist.trim() || undefined, model: chosenModel });
      if (res.duplicate) setMessages([{ kind: "info", text: `Esse áudio já está na biblioteca como "${res.song.title}". Abrindo o projeto existente.` }]);
      else if (preset?.album) {
        const patched = await api.updateSong(res.song.id, { album: preset.album }).catch(() => null);
        if (patched) res.song = patched;
      }
      setYt({ title: "", artist: "", url: "" });
      onImported(res.song);
    } catch (e) {
      setMessages([{ kind: "error", text: (e as Error).message }]);
    } finally {
      setYtBusy(false);
    }
  };

  const exts = system?.accepted_extensions ?? [];
  const chosenModel = model && system?.models[model] ? model : system?.default_model ?? "htdemucs_ft";

  const handleFiles = async (files: FileList | File[]) => {
    const msgs: typeof messages = [];
    for (const file of Array.from(files)) {
      const ext = "." + (file.name.split(".").pop() ?? "").toLowerCase();
      if (exts.length && !exts.includes(ext)) {
        msgs.push({ kind: "error", text: `${file.name}: formato ${ext} não suportado.` });
        continue;
      }
      setUploading({ name: file.name, progress: 0 });
      try {
        const res = await api.importSong(file, chosenModel, (p) => setUploading({ name: file.name, progress: p }));
        if (res.duplicate) msgs.push({ kind: "info", text: `${file.name} já está na biblioteca como "${res.song.title}". Abrindo o projeto existente.` });
        else if (preset) {
          // Metadata chosen in the search tab (best effort: the import itself already succeeded).
          const patched = await api
            .updateSong(res.song.id, { title: preset.title, artist: preset.artist ?? null, album: preset.album ?? null })
            .catch(() => null);
          if (patched) res.song = patched;
        }
        onImported(res.song);
      } catch (e) {
        msgs.push({ kind: "error", text: `${file.name}: ${(e as Error).message}` });
      }
    }
    setUploading(null);
    setMessages(msgs);
  };

  return (
    <div className="import">
      <h1>Importar música</h1>
      {preset && (
        <div className="banner info">
          Importando “{preset.title}”{preset.artist ? ` — ${preset.artist}` : ""}: o projeto já recebe esses dados.
        </div>
      )}
      <div className="tabs">
        <button className={tab === "audio" ? "active" : ""} onClick={() => setTab("audio")}>Áudio → separar com IA</button>
        <button className={tab === "youtube" ? "active" : ""} onClick={() => setTab("youtube")}>Link do YouTube</button>
        <button className={tab === "multitrack" ? "active" : ""} onClick={() => setTab("multitrack")}>Multitrack (faixas já separadas)</button>
      </div>
      {tab === "multitrack" ? (
        <MultitrackImport
          system={system}
          preset={preset}
          onImported={(song, duplicate) => {
            if (duplicate) alert(`Esse multitrack já está na biblioteca como "${song.title}". Abrindo o projeto existente.`);
            onImported(song);
          }}
        />
      ) : (
      <>
      {tab === "youtube" ? (
        <form className="yt-form" onSubmit={(e) => { e.preventDefault(); void importYouTube(); }}>
          <label><span>Música</span>
            <input value={yt.title} maxLength={200} placeholder="ex.: Plush" disabled={ytBusy} onChange={(e) => setYt({ ...yt, title: e.target.value })} />
          </label>
          <label><span>Banda / artista</span>
            <input value={yt.artist} maxLength={200} placeholder="ex.: Stone Temple Pilots" disabled={ytBusy} onChange={(e) => setYt({ ...yt, artist: e.target.value })} />
          </label>
          <label className="full"><span>Link do YouTube</span>
            <input value={yt.url} maxLength={500} placeholder="https://www.youtube.com/watch?v=…" disabled={ytBusy} autoFocus
              onChange={(e) => setYt({ ...yt, url: e.target.value })} />
          </label>
          <div className="full row">
            <button type="submit" className="primary" disabled={ytBusy || !yt.url.trim()}>{ytBusy ? "Baixando o áudio…" : "Baixar e separar"}</button>
            <span className="muted small">
              {ytBusy ? "Costuma levar poucos segundos; a separação começa logo em seguida." : "Baixa só o áudio do vídeo e já começa a separação. A capa vem pelo nome da música e da banda."}
            </span>
          </div>
        </form>
      ) : (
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
          void handleFiles(e.dataTransfer.files);
        }}
        onClick={() => !uploading && input.current?.click()}
      >
        {uploading ? (
          <div>
            <p>Enviando {uploading.name}…</p>
            <progress value={uploading.progress} max={1} />
          </div>
        ) : (
          <>
            <p><strong>Arraste arquivos aqui</strong> ou clique para escolher</p>
            <p className="muted small">{exts.join(" ")}</p>
          </>
        )}
        <input
          ref={input}
          type="file"
          multiple
          hidden
          accept={exts.join(",")}
          onChange={(e) => {
            if (e.target.files) void handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>
      )}

      {system && (
        <fieldset className="models">
          <legend>Modelo de separação</legend>
          {Object.entries(system.models).map(([id, m]) => (
            <label key={id} className="model-opt">
              <input
                type="radio"
                name="model"
                checked={chosenModel === id}
                onChange={() => {
                  setModel(id);
                  localStorage.setItem("model", id);
                }}
              />
              <span>
                <strong>{m.label}</strong>
                <span className="muted small"> — {m.description}</span>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      {messages.map((m, i) => (
        <div key={i} className={`banner ${m.kind}`}>{m.text}</div>
      ))}
      </>
      )}
    </div>
  );
}
