export const STEM_LABELS: Record<string, string> = {
  guitar_rhythm: "Guitarra base",
  guitar_lead: "Guitarra solo",
  vocals: "Vocal",
  drums: "Bateria",
  bass: "Baixo",
  guitar: "Guitarra",
  piano: "Piano",
  other: "Outros instrumentos",
};

/** Name of a separated stem. In 4-stem separations the "other" stem is
 *  essentially the guitars, so it is called "Guitarras"; when the model also
 *  gave a dedicated guitar stem, "other" really is the rest of the instruments. */
export function stemLabel(stem: string, allStems?: string[]): string {
  const hasGuitar = !!allStems?.some((s) => s === "guitar" || s.startsWith("guitar_"));
  if (stem === "other" && !hasGuitar) return "Guitarras"; // 4-track separations: "other" is mostly guitars
  if (stem === "other" && allStems?.includes("guitar_lead")) return "Outros"; // keys, piano, flute…
  return STEM_LABELS[stem] ?? stem;
}

/** Display order of stems in the mixer and timeline (unknown names go last). */
/** Order requested for the 6-track separation: rhythm guitar, lead guitar, vocal, drums, bass, others. */
export const STEM_ORDER = ["guitar_rhythm", "guitar_lead", "vocals", "drums", "bass", "guitar", "piano", "other"];

/** Instrument groups a multitrack import can be sorted into (sums of original tracks). */
export const MULTITRACK_GROUPS = ["vocals", "drums", "bass", "guitar", "piano", "other"];

export function orderStems(stems: string[]): string[] {
  const rank = (s: string) => (STEM_ORDER.indexOf(s) + 1 || STEM_ORDER.length + 1);
  return [...stems].sort((a, b) => rank(a) - rank(b));
}

export const STAGE_LABELS: Record<string, string> = {
  prepare: "Preparando áudio",
  separate: "Separando instrumentos (IA)",
  analyze: "Analisando tonalidade e BPM",
  retry: "Falhou por falta de memória: tentando de novo em instantes",
};

export function formatTime(s: number): string {
  if (!isFinite(s) || s < 0) s = 0;
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}:${sec.toString().padStart(2, "0")}`;
}

const SHARP = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
const MINOR = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "Bb", "B"];
const PC: Record<string, number> = {
  C: 0, "C#": 1, Db: 1, D: 2, "D#": 3, Eb: 3, E: 4, F: 5, "F#": 6, Gb: 6, G: 7, "G#": 8, Ab: 8, A: 9, "A#": 10, Bb: 10, B: 11,
};

/** Transpose a key name such as "F#m" or "Bb" by n semitones ("Am" + 2 → "Bm"). */
export function transposeKey(key: string, n: number): string {
  const m = /^([A-G](?:#|b)?)(m?)$/.exec(key);
  if (!m || !(m[1] in PC)) return key;
  const pc = (((PC[m[1]] + n) % 12) + 12) % 12;
  return m[2] ? `${MINOR[pc]}m` : SHARP[pc];
}

export function formatSemitones(n: number): string {
  return n === 0 ? "0" : `${n > 0 ? "+" : "−"}${Math.abs(n)}`;
}

export function confidenceLabel(c: number): { text: string; level: "low" | "mid" | "high" } {
  if (c >= 0.7) return { text: "alta", level: "high" };
  if (c >= 0.45) return { text: "média", level: "mid" };
  return { text: "baixa", level: "low" };
}
