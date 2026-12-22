import type {
  Folder, Loop, MixerState, OriginalTrack, Peaks, Provider, Recording, Settings, Song, SongPatch, StemGroup, SystemInfo,
} from "./types";

/** Error carrying the backend's human-readable message. */
export class ApiError extends Error {}

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = `Erro ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") msg = body.detail;
      else if (Array.isArray(body.detail)) msg = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(msg);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

/** multipart POST with upload progress (fetch cannot report upload progress). */
function upload(url: string, form: FormData, onProgress: (f: number) => void) {
  return new Promise<{ duplicate: boolean; song: Song }>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => {
      let body: { detail?: unknown } & Record<string, unknown> = {};
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* non-JSON error body */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as unknown as { duplicate: boolean; song: Song });
      else reject(new ApiError(typeof body.detail === "string" ? body.detail : `Erro ${xhr.status}`));
    };
    xhr.onerror = () => reject(new ApiError("Falha de conexão com o servidor."));
    xhr.open("POST", url);
    xhr.send(form);
  });
}

export interface TabFile {
  id: string;
  name: string;
  ext: string;
  /** Track of the file shown. */
  track: number;
  /** Separated stem this tab follows (guitar_lead, guitar_rhythm, bass…). */
  stem: string | null;
  /** Detected beat (fractional index) where bar 1 starts. */
  start_beat: number;
  /** Detected beats per quarter note of the file. */
  beat_ratio: number;
  offset_ms: number;
  /** Synced to the recording at least once (from the file list). */
  aligned?: boolean;
}

export interface TabEvent { t: number; d: number; n: [number, number][] }
export interface TabData {
  status: "done" | "working" | "error";
  error?: string;
  tuning: string;
  tracks: { stem: string; name: string; events: TabEvent[] }[];
}

export const api = {
  tabFiles: (id: string) => req<TabFile[]>(`/api/songs/${id}/tabfiles`),
  uploadTabFile: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file, file.name);
    return req<TabFile>(`/api/songs/${id}/tabfiles`, { method: "POST", body: form });
  },
  patchTabFile: (id: string, fid: string, patch: Partial<TabFile>) =>
    req<TabFile>(`/api/songs/${id}/tabfiles/${fid}`, json("PATCH", patch)),
  deleteTabFile: (id: string, fid: string) => req<unknown>(`/api/songs/${id}/tabfiles/${fid}`, { method: "DELETE" }),
  tabSync: (id: string, fid: string) => req<{ anchors: [number, number][] | null }>(`/api/songs/${id}/tabfiles/${fid}/sync`),
  alignTab: (id: string, fid: string, notes: [number, number, number][], quarters_ms: number[], unit: "quarter" | "eighth") =>
    req<{ anchors: [number, number][] }>(`/api/songs/${id}/tabfiles/${fid}/align`, json("POST", { notes, quarters_ms, unit })),
  tabs: (id: string) => req<TabData>(`/api/songs/${id}/tabs`),
  songsterr: (id: string) => req<{ url: string | null }>(`/api/songs/${id}/songsterr`),
  openExternal: (url: string) => req<unknown>("/api/open-url", json("POST", { url })),
  system: () => req<SystemInfo>("/api/system"),
  songs: (q?: string) => req<Song[]>(q ? `/api/songs?q=${encodeURIComponent(q)}` : "/api/songs"),
  playlists: () => req<Folder[]>("/api/playlists"),
  createPlaylist: (name: string) => req<Folder>("/api/playlists", json("POST", { name })),
  renamePlaylist: (id: string, name: string) => req<Folder>(`/api/playlists/${id}`, json("PATCH", { name })),
  deletePlaylist: (id: string) => req<void>(`/api/playlists/${id}`, { method: "DELETE" }),
  setPlaylistItems: (id: string, ids: string[]) => req<Folder>(`/api/playlists/${id}/items`, json("PUT", { ids })),
  setLibraryOrder: (ids: string[]) => req<unknown>("/api/library/order", json("PUT", { ids })),
  updateSong: (id: string, patch: SongPatch) => req<Song>(`/api/songs/${id}`, json("PATCH", patch)),
  song: (id: string) => req<Song>(`/api/songs/${id}`),
  exportMix: (id: string, gains: Record<string, number>, speed = 1, transpose = 0) =>
    req<{ path: string; name: string; reduced_db: number }>(`/api/songs/${id}/export`, json("POST", { gains, speed, transpose })),
  revealExport: (name: string) => req<unknown>("/api/export/reveal", json("POST", { name })),
  /** Upload with progress callback (fetch has no upload progress, so use XHR). */
  importSong: (file: File, model: string, onProgress: (f: number) => void) => {
    const form = new FormData();
    form.append("file", file);
    form.append("model", model);
    return upload("/api/songs", form, onProgress);
  },
  importMultitrack: (
    files: File[], groups: StemGroup[], meta: { title: string; artist: string; album: string }, onProgress: (f: number) => void,
  ) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f, f.name));
    form.append("groups", JSON.stringify(groups));
    form.append("title", meta.title);
    form.append("artist", meta.artist);
    form.append("album", meta.album);
    return upload("/api/multitracks", form, onProgress);
  },
  classify: (names: string[]) => req<{ name: string; group: StemGroup }[]>("/api/multitracks/classify", json("POST", { names })),
  tracks: (id: string) => req<OriginalTrack[]>(`/api/songs/${id}/tracks`),
  settings: () => req<Settings>("/api/settings"),
  saveSettings: (s: Partial<Settings>) => req<Settings>("/api/settings", json("PUT", s)),
  providers: () => req<Provider[]>("/api/providers"),
  searchRecordings: (q: { title: string; artist: string; album: string }) =>
    req<Recording[]>(`/api/search/recordings?${new URLSearchParams(q)}`),
  saveState: (id: string, state: MixerState) => req<{ ok: boolean }>(`/api/songs/${id}/state`, json("PUT", state)),
  retry: (id: string, model?: string) => req<Song>(`/api/songs/${id}/retry`, json("POST", { model })),
  cancel: (id: string) => req<Song>(`/api/songs/${id}/cancel`, { method: "POST" }),
  coverUrl: (s: { id: string; cover: number | null }) => (s.cover ? `/api/songs/${s.id}/cover?v=${s.cover}` : null),
  refreshCover: (id: string) => req<{ result: string; song: Song }>(`/api/songs/${id}/cover/refresh`, { method: "POST" }),
  uploadCover: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return req<Song>(`/api/songs/${id}/cover`, { method: "POST", body: form });
  },
  importYouTube: (body: { url: string; title?: string; artist?: string; model: string }) =>
    req<{ duplicate: boolean; song: Song }>("/api/import/youtube", json("POST", body)),
  remove: (id: string) => req<void>(`/api/songs/${id}`, { method: "DELETE" }),
  peaks: async (s: Song, stem: string, signal?: AbortSignal): Promise<Peaks> => {
    const res = await fetch(`/api/songs/${s.id}/peaks/${stem}`, { signal });
    if (!res.ok) throw new ApiError(`Falha ao carregar a forma de onda de "${stem}" (HTTP ${res.status}).`);
    return { rate: Number(res.headers.get("X-Peaks-Rate") ?? 100), data: new Int8Array(await res.arrayBuffer()) };
  },
  loops: (songId: string) => req<Loop[]>(`/api/songs/${songId}/loops`),
  createLoop: (songId: string, body: { name: string; start: number; end: number }) =>
    req<Loop>(`/api/songs/${songId}/loops`, json("POST", body)),
  updateLoop: (songId: string, id: string, body: Partial<Pick<Loop, "name" | "start" | "end">>) =>
    req<Loop>(`/api/songs/${songId}/loops/${id}`, json("PATCH", body)),
  deleteLoop: (songId: string, id: string) => req<void>(`/api/songs/${songId}/loops/${id}`, { method: "DELETE" }),
  stemUrl: (s: Song, stem: string) => `/api/songs/${s.id}/stems/${stem}`,
};
