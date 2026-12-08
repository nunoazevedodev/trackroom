import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Folder, Song, SongPatch, SystemInfo } from "../types";
import { BrandMark, Cover, Icon, ResizeHandle } from "./ui";
import { placeAt } from "./order";

interface Props {
  songs: Song[];
  /** Playlists (stored as folders server-side), each with its ordered song ids. */
  folders: Folder[];
  query: string;
  onQuery: (q: string) => void;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onSearch: () => void;
  searchActive: boolean;
  onChanged: () => void;
  onDeleted: (id: string) => void;
  onReorderLibrary: (ids: string[]) => void;
  onSetPlaylist: (playlistId: string, ids: string[]) => void;
  system: SystemInfo | null;
  width: number;
  onWidth: (w: number) => void;
}

/** Where a dragged row came from: the library list ("lib") or a playlist id. */
interface DragSrc {
  id: string;
  list: string;
}
/** Drop target: insert position in a list, or onto a playlist header (append). */
interface DropAt {
  list: string;
  index: number;
  header?: boolean;
}

function statusBadge(s: Song) {
  if (s.status === "processing") return <span className="badge busy">{Math.round(s.progress * 100)}%</span>;
  if (s.status === "queued") return <span className="badge">na fila</span>;
  if (s.status === "error") return <span className="badge err">erro</span>;
  return null;
}

async function run(fn: () => Promise<unknown>, after: () => void) {
  try {
    await fn();
    after();
  } catch (e) {
    alert((e as Error).message);
  }
}

/** Band name for sorting: a leading "The " is ignored, so "The Beatles" sorts under B. */
const sortKey = (artist: string | null) => (artist ?? "").replace(/^the\s+/i, "").trim();

export function byArtist(a: Song, b: Song): number {
  const ka = sortKey(a.artist), kb = sortKey(b.artist);
  if (!ka !== !kb) return ka ? -1 : 1; // no artist -> last
  return ka.localeCompare(kb, "pt-BR", { sensitivity: "base" }) || a.title.localeCompare(b.title, "pt-BR", { sensitivity: "base" });
}

/** Library navigation: playlists on top, then the whole library; drag to add and reorder. */
export default function Sidebar(p: Props) {
  const [editing, setEditing] = useState<string | null>(null); // song id, "pl:<id>" or "new-pl"
  const [draft, setDraft] = useState("");
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>(() =>
    JSON.parse(localStorage.getItem("collapsedFolders") ?? "{}"),
  );
  const drag = useRef<DragSrc | null>(null);
  const [dropAt, setDropAt] = useState<DropAt | null>(null);
  // "+" menu next to a library song: list of playlists to add it to.
  const [menu, setMenu] = useState<{ songId: string; x: number; y: number } | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    const close = (e: Event) => {
      if (e.type === "keydown" && (e as KeyboardEvent).key !== "Escape") return;
      if (e.type === "mousedown" && menuRef.current?.contains(e.target as Node)) return;
      setMenu(null);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    window.addEventListener("resize", close);
    document.querySelector(".library")?.addEventListener("scroll", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
      window.removeEventListener("resize", close);
      document.querySelector(".library")?.removeEventListener("scroll", close);
    };
  }, [menu]);

  const toggle = (id: string) => {
    const next = { ...collapsed, [id]: !collapsed[id] };
    setCollapsed(next);
    localStorage.setItem("collapsedFolders", JSON.stringify(next));
  };

  const patch = (id: string, body: SongPatch) => run(() => api.updateSong(id, body), p.onChanged);

  const commitEdit = async () => {
    const value = draft.trim();
    const target = editing;
    setEditing(null);
    if (!value || !target) return;
    if (target === "new-pl") await run(() => api.createPlaylist(value), p.onChanged);
    else if (target.startsWith("pl:")) await run(() => api.renamePlaylist(target.slice(3), value), p.onChanged);
    else await patch(target, { title: value });
  };

  const removePlaylist = (f: Folder) => {
    if (confirm(`Excluir a playlist "${f.name}"? As músicas NÃO são apagadas: continuam na biblioteca.`))
      void run(() => api.deletePlaylist(f.id), p.onChanged);
  };

  const removeSong = async (s: Song) => {
    if (!confirm(`Excluir "${s.title}" e todos os seus arquivos (original e faixas separadas)? Esta ação não pode ser desfeita.`)) return;
    try {
      await api.remove(s.id);
      p.onDeleted(s.id);
    } catch (e) {
      alert((e as Error).message);
    }
  };

  // Library: alphabetical by band, then by song (songs without artist at the end).
  const library = [...p.songs].sort(byArtist);
  const libIds = library.map((s) => s.id);
  const listIds = (list: string) => (list === "lib" ? libIds : p.folders.find((f) => f.id === list)?.song_ids ?? []);

  // Reorder inside the same list; any song can also be dropped into a playlist.
  const accepts = (list: string) => {
    const src = drag.current;
    return !!src && list !== "lib"; // the library is alphabetical; playlists keep a manual order
  };

  const finishDrop = (at: DropAt) => {
    const src = drag.current;
    const ok = accepts(at.list);
    drag.current = null;
    setDropAt(null);
    if (!src || !ok) return;
    const ids = listIds(at.list);
    if (src.list !== at.list && ids.includes(src.id)) return; // already in that playlist
    const next = placeAt(ids, src.id, at.index);
    if (next.join() === ids.join()) return;
    if (at.list === "lib") p.onReorderLibrary(next);
    else p.onSetPlaylist(at.list, next);
  };

  const rowDrop = (list: string, index: number) => {
    const posOf = (e: React.DragEvent) => {
      const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
      return e.clientY < r.top + r.height / 2 ? index : index + 1;
    };
    return {
      onDragOver: (e: React.DragEvent) => {
        if (!accepts(list)) return;
        e.preventDefault();
        e.stopPropagation();
        const at = posOf(e);
        if (dropAt?.list !== list || dropAt.index !== at || dropAt.header) setDropAt({ list, index: at });
      },
      onDrop: (e: React.DragEvent) => {
        e.preventDefault();
        e.stopPropagation();
        finishDrop({ list, index: posOf(e) });
      },
    };
  };

  const editor = (
    <input
      autoFocus
      className="inline-edit"
      placeholder={editing === "new-pl" ? "Nome da playlist (Enter)" : undefined}
      value={draft}
      onClick={(e) => e.stopPropagation()}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commitEdit}
      onKeyDown={(e) => {
        if (e.key === "Enter") void commitEdit();
        if (e.key === "Escape") setEditing(null);
      }}
    />
  );

  const lineAt = (list: string, index: number) => !!dropAt && !dropAt.header && dropAt.list === list && dropAt.index === index;

  const songRow = (s: Song, list: string, index: number, reorderable: boolean) => (
    <li
      key={`${list}:${s.id}`}
      className={[
        s.id === p.selectedId ? "active" : "",
        lineAt(list, index) ? "drop-before" : "",
        lineAt(list, index + 1) ? "drop-after" : "",
      ].filter(Boolean).join(" ")}
      onClick={() => p.onSelect(s.id)}
      draggable={editing !== s.id}
      onDragStart={(e) => {
        drag.current = { id: s.id, list };
        e.dataTransfer.setData("text/plain", s.title);
        e.dataTransfer.effectAllowed = "copyMove";
      }}
      onDragEnd={() => {
        drag.current = null;
        setDropAt(null);
      }}
      {...(reorderable ? rowDrop(list, index) : {})}
      title={[s.title, s.artist, s.album].filter(Boolean).join(" — ")}
    >
      {editing === s.id ? (
        editor
      ) : (
        <>
          <Cover song={s} size={30} className="song-icon" />
          <span className="song-text">
            <span className="song-title">{s.title}</span>
            {s.artist && <span className="song-artist">{s.artist}</span>}
          </span>
          {statusBadge(s)}
          <span className="row-actions">
            {list === "lib" ? (
              <>
                <button title="Adicionar a uma playlist" className={menu?.songId === s.id ? "on" : ""} onClick={(e) => {
                  e.stopPropagation();
                  // Open beside the song row (just right of the sidebar), kept inside the window.
                  const row = (e.currentTarget as HTMLElement).closest("li")!.getBoundingClientRect();
                  const height = 48 + Math.max(1, p.folders.length) * 32;
                  const y = Math.max(8, Math.min(row.top, window.innerHeight - height - 8));
                  setMenu(menu?.songId === s.id ? null : { songId: s.id, x: row.right + 8, y });
                }}><Icon name="plus" size={12} /></button>
                <button title="Renomear" onClick={(e) => { e.stopPropagation(); setDraft(s.title); setEditing(s.id); }}><Icon name="edit" size={12} /></button>
                <button title="Excluir música" onClick={(e) => { e.stopPropagation(); void removeSong(s); }}><Icon name="close" size={12} /></button>
              </>
            ) : (
              <button title="Tirar da playlist (a música continua na biblioteca)" onClick={(e) => {
                e.stopPropagation();
                p.onSetPlaylist(list, listIds(list).filter((x) => x !== s.id));
              }}><Icon name="close" size={12} /></button>
            )}
          </span>
        </>
      )}
    </li>
  );

  const searching = p.query.trim().length > 0;
  const byId = new Map(p.songs.map((s) => [s.id, s]));
  const hw = p.system?.hardware;

  return (
    <aside className="sidebar">
      <div className="sidebar-head">
        <div className="brand"><BrandMark /> TRACK ROOM</div>
        <div className="head-btns">
          <button className="primary" onClick={p.onNew}>+ Importar</button>
          <button className={p.searchActive ? "active" : ""} onClick={p.onSearch}><Icon name="search" size={12} /> Pesquisar</button>
        </div>
        <input
          className="search"
          type="search"
          placeholder="Buscar: música, artista, álbum…"
          value={p.query}
          onChange={(e) => p.onQuery(e.target.value)}
        />
      </div>

      <div className="library">
        {searching ? (
          <ul className="song-list">
            {p.songs.map((s, i) => songRow(s, "lib", i, false))}
            {p.songs.length === 0 && <li className="empty">Nada encontrado para “{p.query}”.</li>}
          </ul>
        ) : (
          <>
            <div className="section-head">
              <span>Playlists</span>
              <button className="small-btn" onClick={() => { setDraft(""); setEditing("new-pl"); }} title="Criar playlist">+ Playlist</button>
            </div>
            {editing === "new-pl" && <div className="folder-head">{editor}</div>}
            {p.folders.length === 0 && editing !== "new-pl" && (
              <div className="hint-row">Crie uma playlist e arraste músicas da biblioteca para ela.</div>
            )}
            {p.folders.map((f) => {
              const key = `pl:${f.id}`;
              const items = f.song_ids.map((id) => byId.get(id)).filter((s): s is Song => !!s);
              const headerDrop = !!dropAt?.header && dropAt.list === f.id;
              return (
                <div key={f.id} className="folder">
                  <div
                    className={`folder-head ${headerDrop ? "drop" : ""}`}
                    onClick={() => toggle(f.id)}
                    onDragOver={(e) => {
                      if (!accepts(f.id)) return;
                      e.preventDefault();
                      if (!headerDrop) setDropAt({ list: f.id, index: f.song_ids.length, header: true });
                    }}
                    onDragLeave={() => setDropAt((d) => (d?.header && d.list === f.id ? null : d))}
                    onDrop={(e) => {
                      e.preventDefault();
                      finishDrop({ list: f.id, index: f.song_ids.length, header: true });
                    }}
                  >
                    {editing === key ? (
                      editor
                    ) : (
                      <>
                        <span className="caret">{collapsed[f.id] ? "▸" : "▾"}</span>
                        <span className="folder-name">{f.name}</span>
                        <span className="count">{items.length}</span>
                        <span className="row-actions">
                          <button title="Renomear playlist" onClick={(e) => { e.stopPropagation(); setDraft(f.name); setEditing(key); }}><Icon name="edit" size={12} /></button>
                          <button title="Excluir playlist" onClick={(e) => { e.stopPropagation(); removePlaylist(f); }}><Icon name="close" size={12} /></button>
                        </span>
                      </>
                    )}
                  </div>
                  {!collapsed[f.id] && (
                    <ul className="song-list nested">
                      {items.map((s, i) => songRow(s, f.id, i, true))}
                      {items.length === 0 && <li className="empty">Arraste músicas da biblioteca para cá.</li>}
                    </ul>
                  )}
                </div>
              );
            })}
            <div className="section-head"><span>Biblioteca</span></div>
            <ul className="song-list">
              {library.map((s, i) => songRow(s, "lib", i, false))}
              {p.songs.length === 0 && <li className="empty">Nenhuma música ainda.</li>}
            </ul>
          </>
        )}
      </div>

      {menu && (
        <div ref={menuRef} className="pl-menu" style={{ left: menu.x, top: menu.y }} role="menu">
          <div className="pl-menu-head">Adicionar à playlist</div>
          {p.folders.length === 0 && <div className="pl-menu-empty">Nenhuma playlist ainda. Crie uma em “+ Playlist”.</div>}
          {p.folders.map((f) => {
            const inside = f.song_ids.includes(menu.songId);
            return (
              <button key={f.id} role="menuitem" disabled={inside} onClick={() => {
                p.onSetPlaylist(f.id, [...f.song_ids, menu.songId]);
                setMenu(null);
              }}>
                <span>{f.name}</span>
                {inside ? <span className="muted small">já está</span> : <Icon name="plus" size={11} />}
              </button>
            );
          })}
        </div>
      )}
      {hw && (
        <div className="hw" title="Dispositivo usado para separação">
          <span className="dot" />
          {p.system?.device === "cuda" ? `${hw.gpu_name} · ${hw.vram_total_gb} GB` : "CPU (sem GPU compatível)"}
        </div>
      )}
      <ResizeHandle value={p.width} min={200} max={420} onChange={p.onWidth} storageKey="tr.sidebarWidth" />
    </aside>
  );
}
