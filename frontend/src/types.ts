export type SongStatus = "queued" | "processing" | "done" | "error";
export type Stage = "prepare" | "separate" | "analyze" | "retry" | null;

export interface Analysis {
  key: string;
  key_confidence: number;
  key_alternatives: { key: string; score: number }[];
  tuning_cents: number;
  bpm: number;
  bpm_confidence: number;
  bpm_alternatives: number[];
  first_beat: number;
  /** Detected beat positions in song seconds (older projects may lack them). */
  beats?: number[];
  source: "stems" | "mix";
}

export interface MixerState {
  volumes: Record<string, number>;
  muted: Record<string, boolean>;
  solo: Record<string, boolean>;
  master: number;
  metronome_bpm: number | null;
  metronome_volume: number;
  position: number;
  loop_start: number | null;
  loop_end: number | null;
  loop_enabled: boolean;
  /** Timeline zoom in pixels per second (null = fit to width). */
  zoom: number | null;
  /** Timeline auto-scrolls to keep the playhead visible. */
  follow: boolean;
  /** Playback speed (0.5–1.5), key preserved. */
  speed: number;
  /** Playback transposition in semitones (−12…+12), tempo preserved. */
  transpose: number;
  /** Metronome follows the song beat grid (true) or runs free. */
  metronome_sync: boolean;
}

export interface Loop {
  id: string;
  song_id: string;
  name: string;
  start: number;
  end: number;
  created_at: number;
}

/** Waveform overview: interleaved int8 [min, max] pairs at `rate` bins per second. */
export interface Peaks {
  rate: number;
  data: Int8Array;
}

export interface Song {
  id: string;
  title: string;
  original_name: string;
  status: SongStatus;
  stage: Stage;
  progress: number;
  error: string | null;
  model: string;
  device: string | null;
  duration: number | null;
  stems: string[];
  analysis: Analysis | null;
  mixer_state: MixerState | null;
  created_at: number;
  updated_at: number;
  queue_position: number | null;
  folder_id: string | null;
  artist: string | null;
  album: string | null;
  pinned: boolean;
  /** Cover version token (cache-buster), or null when the song has no cover. */
  cover: number | null;
}

export interface Folder {
  id: string;
  name: string;
  created_at: number;
  /** Songs in this playlist, in playlist order. */
  song_ids: string[];
}

/** Fields accepted by PATCH /api/songs/{id}; omitted fields are unchanged. */
export interface SongPatch {
  title?: string;
  artist?: string | null;
  album?: string | null;
  folder_id?: string | null;
  pinned?: boolean;
}

export interface ModelInfo {
  label: string;
  description: string;
  stems: string[];
}

export interface SystemInfo {
  hardware: {
    cuda_available?: boolean;
    gpu_name?: string | null;
    vram_total_gb?: number | null;
    ram_total_gb?: number;
    recommended_device?: string;
  };
  device: string;
  models: Record<string, ModelInfo>;
  default_model: string;
  accepted_extensions: string[];
}

export interface Recording {
  id: string;
  title: string;
  artist: string;
  album: string | null;
  year: string | null;
  duration: number | null;
  score: number | null;
  url: string;
}

export interface Provider {
  id: string;
  name: string;
  url: string | null;
  about: string;
  terms: string;
  how: string;
}

export interface Settings {
  musicbrainz_contact: string;
}

export type StemGroup = "vocals" | "drums" | "bass" | "guitar" | "piano" | "other";

export interface OriginalTrack {
  file: string;
  name: string;
  group: StemGroup;
  duration: number;
}

/** Metadata carried from a search result into an import. */
export interface PresetMeta {
  title: string;
  artist?: string;
  album?: string;
}
