import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Folder, PresetMeta, Song, SystemInfo } from "./types";
import Sidebar from "./components/Sidebar";
import SongView from "./components/SongView";
import ImportPanel, { type ImportTab } from "./components/ImportPanel";
import SearchPanel from "./components/SearchPanel";
import { usePanelSize } from "./components/ui";
import type { CSSProperties } from "react";

/** Root: owns the library list (polled while jobs run) and the selection. */
export default function App() {
  const [songs, setSongs] = useState<Song[]>([]);
  const [system, setSystem] = useState<SystemInfo | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(() => localStorage.getItem("selectedSong"));
  const [sidebarWidth, setSidebarWidth] = usePanelSize("tr.sidebarWidth", 264);
  const [error, setError] = useState<string | null>(null);
  const [folders, setFolders] = useState<Folder[]>([]);
  // Main area when no song is selected: import (default) or search.
  const [view, setView] = useState<"import" | "search">("import");
  const [importPreset, setImportPreset] = useState<{ preset: PresetMeta | null; tab: ImportTab }>({ preset: null, tab: "audio" });
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Song[]>([]);
  const queryRef = useRef(query);
  queryRef.current = query;

  const refresh = useCallback(async () => {
    try {
      const q = queryRef.current.trim();
      const [all, fs, found] = await Promise.all([api.songs(), api.playlists(), q ? api.songs(q) : Promise.resolve([])]);
      setSongs(all);
      setFolders(fs);
      if (queryRef.current.trim() === q) setResults(found);
      setError(null);
    } catch {
      setError("Sem conexão com o servidor local. Ele está em execução?");
    }
  }, []);

  useEffect(() => {
    void refresh();
    api.system().then(setSystem).catch(() => undefined);
  }, [refresh]);

  // Server-side search, debounced.
  useEffect(() => {
    if (!query.trim()) return setResults([]);
    const id = window.setTimeout(() => void refresh(), 200);
    return () => window.clearTimeout(id);
  }, [query, refresh]);

  // Poll faster while something is being processed.
  const busy = songs.some((s) => s.status === "queued" || s.status === "processing");
  useEffect(() => {
    const id = window.setInterval(refresh, busy ? 1500 : 10000);
    return () => window.clearInterval(id);
  }, [busy, refresh]);

  useEffect(() => {
    if (selectedId) localStorage.setItem("selectedSong", selectedId);
    else localStorage.removeItem("selectedSong");
  }, [selectedId]);

  const selected = songs.find((s) => s.id === selectedId) ?? null;

  const onImported = (song: Song) => {
    setSongs((prev) => (prev.some((s) => s.id === song.id) ? prev : [song, ...prev]));
    setSelectedId(song.id);
  };

  // Optimistic reorder / playlist edits: update local state, persist, then resync.
  const persist = (fn: () => Promise<unknown>) =>
    fn().catch((e) => alert((e as Error).message)).finally(() => void refresh());
  const reorderLibrary = (ids: string[]) => {
    setSongs((prev) => ids.map((id) => prev.find((s) => s.id === id)).filter((s): s is Song => !!s));
    persist(() => api.setLibraryOrder(ids));
  };
  const setPlaylistItems = (pid: string, ids: string[]) => {
    setFolders((prev) => prev.map((f) => (f.id === pid ? { ...f, song_ids: ids } : f)));
    persist(() => api.setPlaylistItems(pid, ids));
  };

  const onDeleted = (id: string) => {
    setSongs((prev) => prev.filter((s) => s.id !== id));
    if (selectedId === id) setSelectedId(null);
  };

  return (
    <div className="app" style={{ "--sidebar-w": `${sidebarWidth}px` } as CSSProperties}>
      <Sidebar
        songs={query.trim() ? results : songs}
        folders={folders}
        query={query}
        onQuery={setQuery}
        selectedId={selectedId}
        onSelect={setSelectedId}
        onNew={() => {
          setSelectedId(null);
          setView("import");
          setImportPreset({ preset: null, tab: "audio" });
        }}
        onSearch={() => {
          setSelectedId(null);
          setView("search");
        }}
        searchActive={!selected && view === "search"}
        onReorderLibrary={reorderLibrary}
        onSetPlaylist={setPlaylistItems}
        width={sidebarWidth}
        onWidth={setSidebarWidth}
        onChanged={refresh}
        onDeleted={onDeleted}
        system={system}
      />
      <main className="main">
        {error && <div className="banner error">{error}</div>}
        {selected ? (
          <SongView key={selected.id} song={selected} folders={folders} system={system} onChanged={refresh} />
        ) : view === "search" ? (
          <div className="page"><SearchPanel
            library={songs}
            onOpenSong={setSelectedId}
            onImport={(preset, tab) => {
              setImportPreset({ preset, tab });
              setView("import");
            }}
          /></div>
        ) : (
          <div className="page"><div className="page-narrow"><ImportPanel
            key={`${importPreset.tab}:${importPreset.preset?.title ?? ""}`}
            system={system}
            onImported={onImported}
            preset={importPreset.preset}
            initialTab={importPreset.tab}
          /></div></div>
        )}
      </main>
    </div>
  );
}
