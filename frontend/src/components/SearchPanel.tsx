import { useEffect, useState } from "react";
import { api } from "../api";
import { formatTime } from "../labels";
import type { PresetMeta, Provider, Recording, Settings, Song } from "../types";
import type { ImportTab } from "./ImportPanel";

interface Props {
  library: Song[];
  onOpenSong: (id: string) => void;
  onImport: (preset: PresetMeta, tab: ImportTab) => void;
}

const norm = (s: string) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, " ").trim();

/**
 * Search tab: song/artist/album lookup (MusicBrainz, CC0 metadata), matches
 * already in the library, and where to obtain legally distributed multitracks.
 * Nothing here claims a multitrack exists: availability must be checked at
 * each source, whose terms apply.
 */
export default function SearchPanel({ library, onOpenSong, onImport }: Props) {
  const [q, setQ] = useState({ title: "", artist: "", album: "" });
  const [results, setResults] = useState<Recording[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [contact, setContact] = useState("");
  const [providers, setProviders] = useState<Provider[]>([]);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    api.settings().then((s) => { setSettings(s); setContact(s.musicbrainz_contact); }).catch(() => undefined);
    api.providers().then(setProviders).catch(() => undefined);
  }, []);

  const configured = !!settings?.musicbrainz_contact;

  const search = async () => {
    setError(null);
    setLoading(true);
    try {
      setResults(await api.searchRecordings(q));
    } catch (e) {
      setError((e as Error).message);
      setResults(null);
    } finally {
      setLoading(false);
    }
  };

  const saveContact = async () => {
    setError(null);
    try {
      const s = await api.saveSettings({ musicbrainz_contact: contact });
      setSettings(s);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  /** Songs already in the library matching a result (title + artist when known). */
  const inLibrary = (r: Recording) =>
    library.filter((s) => {
      const t = norm(s.title);
      const okTitle = t === norm(r.title) || t.includes(norm(r.title));
      const okArtist = !s.artist || norm(s.artist) === norm(r.artist);
      return okTitle && okArtist;
    });

  const localOnly = library.filter((s) => {
    const words = [q.title, q.artist, q.album].map(norm).filter(Boolean);
    const hay = norm([s.title, s.artist, s.album, s.original_name].filter(Boolean).join(" "));
    return words.length > 0 && words.every((w) => hay.includes(w));
  });

  return (
    <div className="search-panel">
      <h1>Pesquisar músicas e multitracks</h1>

      <form className="search-form" onSubmit={(e) => { e.preventDefault(); void search(); }}>
        <label><span>Música</span><input value={q.title} onChange={(e) => setQ({ ...q, title: e.target.value })} placeholder="ex.: Even Flow" /></label>
        <label><span>Artista</span><input value={q.artist} onChange={(e) => setQ({ ...q, artist: e.target.value })} placeholder="ex.: Pearl Jam" /></label>
        <label><span>Álbum</span><input value={q.album} onChange={(e) => setQ({ ...q, album: e.target.value })} placeholder="ex.: Ten" /></label>
        <button className="primary" type="submit" disabled={loading || !configured || !(q.title || q.artist || q.album)}>
          {loading ? "Pesquisando…" : "Pesquisar"}
        </button>
      </form>

      {settings && !configured && (
        <div className="panel setup">
          <h2>Ativar a pesquisa no MusicBrainz</h2>
          <p className="muted small">
            A pesquisa por música, artista e álbum usa o MusicBrainz, uma base aberta e gratuita (dados em domínio público, CC0).
            O serviço exige que cada aplicativo informe um <strong>contato</strong> (e-mail ou site) nas requisições, para ser avisado
            em caso de abuso. Esse contato é enviado só ao MusicBrainz e fica salvo apenas neste computador.
          </p>
          <div className="row">
            <input className="contact" value={contact} onChange={(e) => setContact(e.target.value)} placeholder="seu e-mail ou https://seu-site" />
            <button className="primary" onClick={saveContact} disabled={!contact.trim()}>Salvar e ativar</button>
          </div>
        </div>
      )}

      {error && <div className="banner error">{error}</div>}

      {localOnly.length > 0 && (
        <div className="panel">
          <h2>Na sua biblioteca</h2>
          <ul className="result-list">
            {localOnly.map((s) => (
              <li key={s.id}>
                <span className="r-main"><strong>{s.title}</strong> {s.artist && <span className="muted">— {s.artist}</span>}</span>
                <button className="small-btn" onClick={() => onOpenSong(s.id)}>Abrir projeto</button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {results && (
        <div className="panel">
          <h2>Resultados do MusicBrainz {results.length === 0 && <span className="muted small">— nada encontrado</span>}</h2>
          <ul className="result-list">
            {results.map((r) => {
              const owned = inLibrary(r);
              const preset: PresetMeta = { title: r.title, artist: r.artist, album: r.album ?? undefined };
              return (
                <li key={r.id} className="result">
                  <div className="r-row">
                    <span className="r-main">
                      <strong>{r.title}</strong> <span className="muted">— {r.artist}</span>
                      <span className="muted small">
                        {r.album ? ` · ${r.album}` : ""}{r.year ? ` (${r.year})` : ""}{r.duration ? ` · ${formatTime(r.duration)}` : ""}
                      </span>
                    </span>
                    <a className="small muted" href={r.url} target="_blank" rel="noreferrer">MusicBrainz ↗</a>
                  </div>
                  <div className="row">
                    {owned.length > 0 ? (
                      <button className="small-btn" onClick={() => onOpenSong(owned[0].id)}>✓ Na biblioteca: abrir</button>
                    ) : (
                      <>
                        <button className="small-btn primary" onClick={() => onImport(preset, "audio")}>Importar áudio e separar com IA</button>
                        <button className="small-btn" onClick={() => onImport(preset, "youtube")}>Importar de um link do YouTube</button>
                        <button className="small-btn" onClick={() => setOpen(open === r.id ? null : r.id)}>
                          {open === r.id ? "Fechar" : "Procurar multitrack"}
                        </button>
                      </>
                    )}
                  </div>
                  {open === r.id && (
                    <div className="providers">
                      <p className="muted small">
                        Nenhum serviço oferece uma API pública para consultar multitracks, então o TRACK ROOM não sabe se esta música está
                        disponível. Verifique em cada fonte abaixo. Se encontrar e tiver direito de uso, baixe pelo site e importe as faixas.
                      </p>
                      {providers.map((p) => (
                        <div key={p.id} className="provider">
                          <div><strong>{p.name}</strong> {p.url && <a href={p.url} target="_blank" rel="noreferrer">abrir site ↗</a>}</div>
                          <div className="muted small">{p.about}</div>
                          <div className="small">Termos: {p.terms}</div>
                          <div className="small">Como: {p.how}</div>
                        </div>
                      ))}
                      <button className="small-btn primary" onClick={() => onImport(preset, "multitrack")}>Já tenho as faixas: importar multitrack</button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          <p className="muted small">Dados: MusicBrainz (CC0).</p>
        </div>
      )}
    </div>
  );
}
