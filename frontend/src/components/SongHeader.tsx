import { useState, type ReactNode } from "react";
import { api } from "../api";
import type { Folder, Song } from "../types";
import { Cover, Icon, Popover } from "./ui";

interface Props {
  song: Song;
  folders: Folder[];
  onChanged: () => void;
  /** Extra content at the bottom of the edit popover (e.g. reprocessing). */
  children?: ReactNode;
}

/** Project title in the workspace toolbar, with an edit popover (title, artist, album). */
export default function SongHeader({ song, folders, onChanged, children }: Props) {
  const [form, setForm] = useState({ title: "", artist: "", album: "" });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const inPlaylists = folders.filter((f) => f.song_ids.includes(song.id));
  const sub = [song.artist, song.album].filter(Boolean).join(" · ");

  const save = async (close: () => void) => {
    if (!form.title.trim()) return setError("O título não pode ficar vazio.");
    setSaving(true);
    setError(null);
    try {
      await api.updateSong(song.id, { title: form.title, artist: form.artist, album: form.album });
      onChanged();
      close();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="ws-title">
      <Cover song={song} size={30} className="ws-cover" />
      <h1 title={song.original_name}>{song.title}</h1>
      {sub && <span className="sub">{sub}</span>}
      {inPlaylists.map((f) => <span key={f.id} className="chip">{f.name}</span>)}
      <Popover placement="below" align="left" width={420} trigger={(open, toggle) => (
        <button className={`ghost icon-btn ${open ? "active" : ""}`} title="Editar detalhes" onClick={() => {
          if (!open) {
            setForm({ title: song.title, artist: song.artist ?? "", album: song.album ?? "" });
            setError(null);
          }
          toggle();
        }}>
          <Icon name="edit" size={14} />
        </button>
      )}>
        <EditForm form={form} setForm={setForm} error={error} saving={saving} onSave={save} />
        <CoverTools song={song} onChanged={onChanged} />
        {children}
      </Popover>
    </div>
  );
}

interface FormProps {
  form: { title: string; artist: string; album: string };
  setForm: (f: FormProps["form"]) => void;
  error: string | null;
  saving: boolean;
  onSave: (close: () => void) => void;
}

function EditForm({ form, setForm, error, saving, onSave }: FormProps) {
  // The popover closes on outside click; after saving we simulate one to close it.
  const close = () => document.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
  return (
    <form className="details-form" onSubmit={(e) => { e.preventDefault(); onSave(close); }}>
      <label style={{ gridColumn: "1 / -1" }}><span>Título</span>
        <input value={form.title} maxLength={200} autoFocus onChange={(e) => setForm({ ...form, title: e.target.value })} />
      </label>
      <label><span>Artista</span><input value={form.artist} maxLength={200} onChange={(e) => setForm({ ...form, artist: e.target.value })} /></label>
      <label><span>Álbum</span><input value={form.album} maxLength={200} onChange={(e) => setForm({ ...form, album: e.target.value })} /></label>
      {error && <div className="banner error">{error}</div>}
      <div className="row"><button type="submit" className="primary" disabled={saving}>{saving ? "Salvando…" : "Salvar"}</button></div>
    </form>
  );
}

/** Cover actions in the edit popover: search again online, or pick an image. */
function CoverTools({ song, onChanged }: { song: Song; onChanged: () => void }) {
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (fn: () => Promise<string>) => {
    setBusy(true);
    setMsg(null);
    try {
      setMsg(await fn());
      onChanged();
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const refresh = () => act(async () => {
    const r = await api.refreshCover(song.id);
    return r.result === "embedded" ? "Capa encontrada dentro do arquivo."
      : r.result === "online" ? "Capa encontrada no Cover Art Archive."
      : r.result === "kept" ? "Nenhuma capa nova encontrada; mantive a atual."
      : song.artist ? "Nenhuma capa encontrada. Confira título, artista e álbum (e o contato do MusicBrainz em Pesquisar)."
      : "Preencha o artista para buscar a capa na internet.";
  });
  return (
    <div className="cover-tools">
      <Cover song={song} size={56} />
      <div className="col">
        <div className="small">Capa do álbum</div>
        <div className="row" style={{ gap: 6 }}>
          <button className="small-btn" disabled={busy} onClick={() => void refresh()}>{busy ? "Buscando…" : "Buscar capa"}</button>
          <label className="small-btn file-btn">
            Escolher imagem…
            <input type="file" accept="image/*" hidden onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) void act(async () => { await api.uploadCover(song.id, f); return "Capa atualizada."; });
            }} />
          </label>
        </div>
        {msg && <div className="muted small">{msg}</div>}
      </div>
    </div>
  );
}
