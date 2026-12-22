import { useEffect, useRef, useState } from "react";
import * as alphaTab from "@coderline/alphatab";
import { api as server } from "../api";
import { audioToScore, barsFromTicks, buildSyncMap, mapFromAnchors, alignGrid, scoreToAudio, type SyncMap, type SyncSettings } from "../tabs/scoreSync";

interface Props {
  /** URL of the Guitar Pro / MusicXML file. */
  url: string;
  track: number;
  notation: "tab" | "score-tab";
  beats: number[] | undefined;
  sync: SyncSettings;
  /** Audible time of the app's own player (seconds, speed/seeks/loops included). */
  getTime: () => number;
  playing: boolean;
  onSeek: (t: number) => void;
  onTracks: (names: string[]) => void;
  onError: (msg: string | null) => void;
  songId: string;
  fileId: string;
  /** Re-run the automatic alignment when this number changes. */
  realign: number;
  onSyncStatus: (s: SyncStatus) => void;
}

export type SyncStatus = "aligning" | "auto" | "manual";

/** Notes of the pitched tracks in playback order: [start ms, end ms, MIDI pitch]. */
function scoreNotes(api: alphaTab.AlphaTabApi, bars: ReturnType<typeof barsFromTicks>): [number, number, number][] {
  const score = api.score;
  const lookups = api.tickCache?.masterBars ?? [];
  if (!score) return [];
  const out: [number, number, number][] = [];
  lookups.forEach((lk, k) => {
    const bar = bars[k];
    if (!bar) return;
    const toMs = (tick: number) => bar.startMs + ((tick - lk.start) / Math.max(1, lk.end - lk.start)) * (bar.endMs - bar.startMs);
    const mi = lk.masterBar.index;
    for (const track of score.tracks) {
      if (/voc|voice|voz|lyric/i.test(track.name)) continue;
      for (const staff of track.staves) {
        if (staff.isPercussion) continue;
        const b = staff.bars[mi];
        if (!b) continue;
        for (const voice of b.voices) {
          for (const beat of voice.beats) {
            if (beat.isRest) continue;
            const t0 = lk.start + beat.playbackStart;
            const t1 = t0 + beat.playbackDuration;
            for (const n of beat.notes) {
              if (n.isDead || n.isTieDestination) continue;
              out.push([Math.round(toMs(t0)), Math.round(toMs(t1)), n.realValue]);
            }
          }
        }
      }
    }
  });
  return out;
}

/**
 * Renders a tablature file with alphaTab and keeps its cursor on the app's player.
 *
 * alphaTab runs in "external media" mode: it never plays audio itself. Every frame the
 * recording's time is converted to score time (tabs/scoreSync: anchored on the detected
 * beat grid) and pushed with output.updatePosition(); alphaTab then moves the cursor,
 * highlights the notes being played and scrolls. Clicking a note in the tab goes the
 * other way (handler.seekTo → score ms → recording seconds → the app's seek).
 */
export default function AlphaTabView(p: Props) {
  const hostRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const apiRef = useRef<alphaTab.AlphaTabApi | null>(null);
  const scoreRef = useRef<alphaTab.model.Score | null>(null);
  const mapRef = useRef<SyncMap | null>(null);
  const barsRef = useRef<ReturnType<typeof barsFromTicks>>([]);
  const anchorsRef = useRef<[number, number][] | null>(null);
  const autoSyncRef = useRef<(force: boolean) => Promise<void>>(async () => {});
  const lastMs = useRef(-1);
  const [ready, setReady] = useState(false);
  const [loading, setLoading] = useState(true);
  const props = useRef(p);
  props.current = p;

  // Create the alphaTab instance once per file.
  useEffect(() => {
    const host = hostRef.current!;
    let lastPointer = -Infinity;
    const onPointer = () => { lastPointer = performance.now(); };
    host.addEventListener("pointerdown", onPointer, true);
    host.addEventListener("pointerup", onPointer, true);
    const settings = new alphaTab.Settings();
    settings.fillFromJson({
      core: { logLevel: "warning", includeNoteBounds: true, fontDirectory: "/font/" },
      display: {
        staveProfile: p.notation === "tab" ? "Tab" : "ScoreTab", layoutMode: "Page", scale: 0.92,
        // dark theme, app palette: light grey ink on black
        resources: {
          staffLineColor: "#4a4a4a", barSeparatorColor: "#6a6a6a", barNumberColor: "#777777",
          mainGlyphColor: "#d4d4d4", secondaryGlyphColor: "rgba(212,212,212,0.45)", scoreInfoColor: "#d4d4d4",
        },
      },
      notation: { elements: new Map<string, boolean>([["ScoreTitle", false], ["ScoreSubTitle", false], ["ScoreArtist", false], ["ScoreAlbum", false], ["ScoreWords", false], ["ScoreMusic", false], ["ScoreWordsAndMusic", false], ["ScoreCopyright", false]]) as never },
      player: {
        playerMode: alphaTab.PlayerMode.EnabledExternalMedia,
        enableCursor: true,
        enableAnimatedBeatCursor: true,
        enableElementHighlighting: true,
        enableUserInteraction: true,
        scrollElement: scrollRef.current!,
        scrollOffsetY: -60,
        scrollMode: alphaTab.ScrollMode.Continuous,
      },
    });
    const api = new alphaTab.AlphaTabApi(host, settings);
    apiRef.current = api;
    // Inspection hook (used by the sync test): window.__trackroomTab.api / .map()
    (window as unknown as Record<string, unknown>).__trackroomTab = { api, map: () => mapRef.current, notes: () => scoreNotes(api, barsRef.current) };
    setReady(false);
    setLoading(true);
    lastMs.current = -1;

    api.error.on((e) => props.current.onError(`Não foi possível abrir este arquivo: ${e.message}`));
    api.scoreLoaded.on((score) => {
      scoreRef.current = score;
      props.current.onTracks(score.tracks.map((t, i) => t.name || `Faixa ${i + 1}`));
    });
    api.renderFinished.on(() => setLoading(false));
    api.midiLoaded.on(() => {
      const lookups = api.tickCache?.masterBars ?? [];
      barsRef.current = barsFromTicks(lookups.map((m) => ({
        start: m.start, end: m.end, tempo: m.tempo, tempoChanges: m.tempoChanges.map((c) => ({ tick: c.tick, tempo: c.tempo })),
      })));
      mapRef.current = buildSyncMap(barsRef.current, props.current.beats, props.current.sync);
      lastMs.current = -1;
      void autoSync(false);
    });
    api.playerReady.on(() => {
      const output = api.player?.output as unknown as alphaTab.synth.IExternalMediaSynthOutput | undefined;
      if (output) {
        output.handler = {
          get backingTrackDuration() {
            const b = barsRef.current;
            return b.length ? b[b.length - 1].endMs : 0;
          },
          playbackRate: 1,
          masterVolume: 1,
          // A click on a note in the tab: jump the app's player there.
          seekTo(ms: number) {
            // alphaTab also "seeks" by itself (to the start, when a score loads or the track changes):
            // only a real click in the tab may move the song.
            if (performance.now() - lastPointer > 600) return;
            if (mapRef.current) props.current.onSeek(scoreToAudio(mapRef.current, ms));
          },
          play() { /* the app's player is the master clock */ },
          pause() { /* idem */ },
        };
      }
      setReady(true);
    });

    // Automatic sync: reuse saved anchors, or align the score's notes to the recording.
    const autoSync = async (force: boolean) => {
      const { songId, fileId } = props.current;
      try {
        let anchors = force ? null : (await server.tabSync(songId, fileId)).anchors;
        if (!anchors) {
          props.current.onSyncStatus("aligning");
          const notes = scoreNotes(api, barsRef.current);
          const grid = alignGrid(barsRef.current);
          anchors = (await server.alignTab(songId, fileId, notes, grid.times, grid.unit)).anchors;
        }
        if (apiRef.current !== api) return;
        anchorsRef.current = anchors;
        mapRef.current = mapFromAnchors(anchors, props.current.sync.offset_ms);
        lastMs.current = -1;
        props.current.onSyncStatus("auto");
      } catch (e) {
        if (apiRef.current !== api) return;
        anchorsRef.current = null;
        props.current.onSyncStatus("manual");
        props.current.onError(`Sincronia automática indisponível (${(e as Error).message}). Usando o ajuste manual.`);
      }
    };
    autoSyncRef.current = autoSync;

    let alive = true;
    fetch(p.url)
      .then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.arrayBuffer(); })
      .then((buf) => { if (alive) api.load(new Uint8Array(buf), [p.track]); })
      .catch((e) => alive && props.current.onError(`Não foi possível carregar o arquivo: ${(e as Error).message}`));
    return () => {
      alive = false;
      host.removeEventListener("pointerdown", onPointer, true);
      host.removeEventListener("pointerup", onPointer, true);
      api.destroy();
      apiRef.current = null;
      scoreRef.current = null;
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.url]);

  // Track / notation changes: re-render only (same score, same instance).
  useEffect(() => {
    const api = apiRef.current;
    const score = scoreRef.current;
    if (!api || !score) return;
    const want = p.notation === "tab" ? alphaTab.StaveProfile.Tab : alphaTab.StaveProfile.ScoreTab;
    if (api.settings.display.staveProfile !== want) {
      api.settings.display.staveProfile = want;
      api.updateSettings();
    }
    const tr = score.tracks[Math.min(p.track, score.tracks.length - 1)];
    if (tr) {
      setLoading(true);
      api.renderTracks([tr]);
    }
    lastMs.current = -1;
  }, [p.track, p.notation]);

  // Sync settings or beat grid changed: rebuild the map (no reload needed).
  useEffect(() => {
    if (anchorsRef.current) mapRef.current = mapFromAnchors(anchorsRef.current, p.sync.offset_ms);
    else if (barsRef.current.length) mapRef.current = buildSyncMap(barsRef.current, p.beats, p.sync);
    lastMs.current = -1;
  }, [p.sync.start_beat, p.sync.beat_ratio, p.sync.offset_ms, p.beats]);

  useEffect(() => {
    if (p.realign > 0 && barsRef.current.length) void autoSyncRef.current(true);
  }, [p.realign]);

  // Mirror play/pause so alphaTab animates the cursor and auto-scrolls.
  useEffect(() => {
    const api = apiRef.current;
    if (!api || !ready) return;
    if (p.playing) api.play(); else api.pause();
  }, [p.playing, ready]);

  // Push the recording's position every frame (covers seeks, loops and speed changes).
  useEffect(() => {
    if (!ready) return;
    let raf = 0;
    const tick = () => {
      const api = apiRef.current;
      const map = mapRef.current;
      const output = api?.player?.output as unknown as alphaTab.synth.IExternalMediaSynthOutput | undefined;
      if (map && output) {
        const ms = audioToScore(map, props.current.getTime());
        if (Math.abs(ms - lastMs.current) > 1) {
          output.updatePosition(ms);
          lastMs.current = ms;
        }
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [ready]);

  return (
    <div className="at-scroll" ref={scrollRef}>
      {loading && <div className="at-loading"><div className="spinner" /></div>}
      <div className="at-host" ref={hostRef} />
    </div>
  );
}
