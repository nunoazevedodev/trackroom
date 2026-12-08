import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { MultitrackEngine } from "../audio/MultitrackEngine";
import { Metronome } from "../audio/Metronome";
import { formatTime, orderStems } from "../labels";
import type { Folder, Loop, MixerState, Peaks, Song, SystemInfo } from "../types";
import BottomBar from "./BottomBar";
import ChannelStrip from "./ChannelStrip";
import LoopsPanel from "./LoopsPanel";
import SeparationPanel from "./SeparationPanel";
import SongHeader from "./SongHeader";
import Timeline, { type Range } from "./Timeline";
import { Icon, usePanelSize } from "./ui";

interface Props {
  song: Song;
  system: SystemInfo | null;
  folders: Folder[];
  onChanged: () => void;
  onReprocess: (model: string) => void;
}

const defaultState = (song: Song): MixerState => ({
  volumes: Object.fromEntries(song.stems.map((s) => [s, 1])),
  muted: {},
  solo: {},
  master: 1,
  metronome_bpm: song.analysis?.bpm ?? 120,
  metronome_volume: 0.6,
  position: 0,
  loop_start: null,
  loop_end: null,
  loop_enabled: false,
  zoom: null,
  follow: true,
  speed: 1,
  transpose: 0,
  metronome_sync: true,
});

/** Effective gain of a stem given volume, mute and solo (any solo active → only soloed stems play). */
export function effectiveGain(st: MixerState, stem: string): number {
  const anySolo = Object.values(st.solo).some(Boolean);
  if (anySolo) return st.solo[stem] ? st.volumes[stem] ?? 1 : 0;
  return st.muted[stem] ? 0 : st.volumes[stem] ?? 1;
}

/**
 * The project workspace: owns the audio engine for one song, persists
 * mixer/playback state, and lays out toolbar, aligned channel strips +
 * waveform lanes, the tools drawer and the bottom transport bar.
 */
export default function Player({ song, system, folders, onChanged, onReprocess }: Props) {
  const engineRef = useRef<MultitrackEngine | null>(null);
  const metroRef = useRef<Metronome | null>(null);
  const [state, setState] = useState<MixerState>(() => ({ ...defaultState(song), ...(song.mixer_state ?? {}) }));
  const stateRef = useRef(state);
  stateRef.current = state;
  const [loading, setLoading] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(state.position);
  const [levels, setLevels] = useState<Record<string, number>>({});
  const [metroOn, setMetroOn] = useState(false);
  const metroSync = state.metronome_sync ?? true;
  const [peaks, setPeaks] = useState<Record<string, Peaks | undefined>>({});
  const [loops, setLoops] = useState<Loop[]>([]);
  const [selection, setSelection] = useState<Range | null>(null);
  const [loopName, setLoopName] = useState<string | null>(null);
  const [stripWidth, setStripWidth] = usePanelSize("tr.stripWidth", 230);

  // --- persistence (debounced) ---
  const saveTimer = useRef<number | null>(null);
  const persist = useCallback(
    (immediate = false) => {
      const doSave = () => {
        const e = engineRef.current;
        const st = { ...stateRef.current, position: e ? e.currentTime : stateRef.current.position };
        api.saveState(song.id, st).catch(() => undefined);
      };
      if (saveTimer.current) window.clearTimeout(saveTimer.current);
      if (immediate) doSave();
      else saveTimer.current = window.setTimeout(doSave, 600);
    },
    [song.id],
  );

  // --- engine lifecycle ---
  useEffect(() => {
    const engine = new MultitrackEngine();
    const metro = new Metronome(engine.ctx, engine.ctx.destination);
    engineRef.current = engine;
    metroRef.current = metro;
    const ctrl = new AbortController();
    engine.onEnded = () => {
      setPlaying(false);
      metro.stop();
      setMetroOn(false);
    };
    for (const s of song.stems) {
      api.peaks(song, s, ctrl.signal)
        .then((pk) => setPeaks((prev) => ({ ...prev, [s]: pk })))
        .catch(() => undefined); // the timeline simply shows an empty lane
    }
    api.loops(song.id).then(setLoops).catch(() => undefined);
    engine
      .load(song.stems.map((s) => ({ name: s, url: api.stemUrl(song, s) })), setLoading, ctrl.signal)
      .then(() => {
        if (ctrl.signal.aborted) return;
        const st = stateRef.current;
        for (const s of song.stems) engine.setStemGain(s, effectiveGain(st, s));
        engine.setMaster(st.master);
        metro.setVolume(st.metronome_volume);
        if (st.loop_enabled && st.loop_start != null && st.loop_end != null)
          engine.setLoop({ start: st.loop_start, end: st.loop_end });
        engine.seek(Math.min(st.position, engine.duration));
        void engine.setSpeedAndPitch(st.speed ?? 1, st.transpose ?? 0);
        setTime(engine.currentTime);
        setReady(true);
      })
      .catch((e: Error) => {
        if (!ctrl.signal.aborted) setLoadError(e.message);
      });
    const onUnload = () => persist(true);
    window.addEventListener("beforeunload", onUnload);
    return () => {
      window.removeEventListener("beforeunload", onUnload);
      persist(true);
      ctrl.abort();
      metro.dispose();
      engine.dispose();
      engineRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [song.id, song.stems.join(",")]);

  // --- UI clock + meters ---
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let lastSave = performance.now();
    const tick = () => {
      const e = engineRef.current;
      if (e) {
        setTime(e.audibleTime);
        setLevels(Object.fromEntries(e.levels().map((l) => [l.name, l.level])));
      }
      if (performance.now() - lastSave > 5000) {
        lastSave = performance.now();
        persist(true);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, persist]);

  const update = (fn: (s: MixerState) => MixerState) => {
    const next = fn(stateRef.current);
    stateRef.current = next;
    setState(next);
    const e = engineRef.current;
    if (e) {
      for (const s of song.stems) e.setStemGain(s, effectiveGain(next, s));
      e.setMaster(next.master);
    }
    metroRef.current?.setVolume(next.metronome_volume);
    persist();
  };

  // Song tempo: the user's value if edited, otherwise the detected one.
  const songBpm = state.metronome_bpm ?? song.analysis?.bpm ?? 120;

  // Metronome: in "align" mode it follows the song's beat grid through the
  // engine's clock (speed, seeks and loops included); otherwise free-running.
  const restartMetronome = useCallback(
    (on: boolean, sync: boolean) => {
      const m = metroRef.current;
      const e = engineRef.current;
      if (!m || !e) return;
      const st = stateRef.current;
      m.bpm = st.metronome_bpm ?? song.analysis?.bpm ?? 120;
      m.speed = st.speed ?? 1;
      if (!on) return m.stop();
      if (sync && song.analysis) {
        const analysis = song.analysis;
        const firstBeat = analysis.first_beat;
        void m.start(() => ({
          playing: e.isPlaying,
          songTime: e.currentTime,
          ctxNow: e.ctx.currentTime,
          rate: e.speed,
          loop: e.loopRegion,
          latency: e.outputLatency,
          firstBeat,
          // Detected beats unless the user overrode the tempo (then: fixed grid).
          beats: stateRef.current.metronome_bpm == null || Math.abs(stateRef.current.metronome_bpm - analysis.bpm) < 0.05 ? analysis.beats : null,
        }));
      } else void m.start();
    },
    [song.analysis],
  );

  const setBpm = (b: number | null) => {
    update((s) => ({ ...s, metronome_bpm: b }));
    if (metroRef.current) metroRef.current.bpm = b ?? song.analysis?.bpm ?? 120;
  };

  const setSpeedPitch = (speed: number, transpose: number) => {
    update((s) => ({ ...s, speed, transpose }));
    void engineRef.current?.setSpeedAndPitch(speed, transpose);
    if (metroRef.current) metroRef.current.speed = speed;
  };

  const togglePlay = async () => {
    const e = engineRef.current;
    if (!e) return;
    if (e.isPlaying) {
      e.pause();
      setPlaying(false);
      setLevels({});
      persist(true);
    } else {
      await e.play();
      setPlaying(true);
    }
  };

  const seek = (t: number) => {
    const e = engineRef.current;
    if (!e) return;
    e.seek(t);
    setTime(t);
    persist();
  };

  /** Relative jump (seconds); clamps to the song. */
  const seekBy = (delta: number) => {
    const e = engineRef.current;
    if (e) seek(Math.max(0, Math.min(e.duration, e.currentTime + delta)));
  };

  /** "Back to start": the loop start when a loop is active, otherwise 0:00. */
  const toStart = () => seek(state.loop_enabled && currentLoop ? currentLoop.start : 0);

  // --- loops ---
  const currentLoop: Range | null =
    state.loop_start != null && state.loop_end != null ? { start: state.loop_start, end: state.loop_end } : null;

  const applyLoop = (region: Range | null, enabled: boolean) => {
    update((s) => ({
      ...s,
      loop_start: region ? region.start : s.loop_start,
      loop_end: region ? region.end : s.loop_end,
      loop_enabled: enabled && !!(region ?? currentLoop),
    }));
    const r = region ?? currentLoop;
    engineRef.current?.setLoop(enabled && r ? r : null);
    setTime(engineRef.current?.currentTime ?? 0);
  };

  const toggleLoop = () => {
    if (selection && !state.loop_enabled) return applyLoop(selection, true);
    if (currentLoop) applyLoop(null, !state.loop_enabled);
  };

  const saveSelection = async () => {
    if (!selection) return;
    try {
      const created = await api.createLoop(song.id, { name: loopName?.trim() || `Trecho ${loops.length + 1}`, start: selection.start, end: selection.end });
      setLoops([...loops, created].sort((a, b) => a.start - b.start));
      setLoopName(null);
    } catch (e) {
      alert((e as Error).message);
    }
  };

  const playLoop = async (l: Loop) => {
    applyLoop({ start: l.start, end: l.end }, true);
    seek(l.start);
    const e = engineRef.current;
    if (e && !e.isPlaying) await togglePlay();
  };

  // Keyboard: space = play/pause, ←/→ = ±5 s, L = loop
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      const tag = (ev.target as HTMLElement).tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      const e = engineRef.current;
      if (!e) return;
      if (ev.code === "Space") {
        ev.preventDefault();
        void togglePlay();
      } else if (ev.code === "ArrowRight") {
        ev.preventDefault();
        seekBy(ev.shiftKey ? 15 : 5);
      } else if (ev.code === "ArrowLeft") {
        ev.preventDefault();
        seekBy(ev.shiftKey ? -15 : -5);
      } else if (ev.code === "Home") {
        ev.preventDefault();
        toStart();
      }
      else if (ev.code === "KeyL") toggleLoop();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // Stable, display-ordered stem list (a new array every render would force waveform redraws).
  const orderedStems = useMemo(
    () => orderStems(song.stems),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [song.stems.join(",")],
  );

  // Memoised so the waveform layer only redraws when mute/solo/volume actually change.
  const audible = useMemo(
    () => Object.fromEntries(song.stems.map((s) => [s, effectiveGain(state, s) > 0])),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [song.stems.join(","), state.volumes, state.muted, state.solo],
  );

  const duration = engineRef.current?.duration ?? song.duration ?? 0;
  const toolbar = (
    <div className="ws-toolbar">
      <SongHeader song={song} folders={folders} onChanged={onChanged}>
        <div className="pop-section"><SeparationPanel song={song} system={system} onReprocess={onReprocess} /></div>
      </SongHeader>
    </div>
  );

  if (loadError || !ready) {
    return (
      <div className="workspace">
        {toolbar}
        <div className="ws-empty">
          {loadError ? (
            <div className="panel error-card" style={{ maxWidth: 520 }}>
              <h2>Erro ao carregar as faixas</h2>
              <pre className="err-text">{loadError}</pre>
            </div>
          ) : (
            <div style={{ width: 360 }}>
              <div className="small" style={{ marginBottom: 8 }}>Carregando faixas…</div>
              <progress value={loading} max={1} />
              {song.duration && (
                <p className="muted small">
                  Cerca de {Math.round((song.duration * 44100 * 2 * 4 * song.stems.length) / 1024 ** 2)} MB de memória no navegador
                  enquanto o projeto estiver aberto (áudio sem compressão, para sincronia exata).
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="workspace">
        {toolbar}
        <div className="ws-body">
          <div className="ws-tracks">
            <Timeline
              stems={orderedStems}
              peaks={peaks}
              duration={duration}
              getTime={() => engineRef.current?.audibleTime ?? 0}
              playing={playing}
              audible={audible}
              zoom={state.zoom}
              onZoom={(z) => update((s) => ({ ...s, zoom: z }))}
              follow={state.follow}
              onFollow={(v) => update((s) => ({ ...s, follow: v }))}
              selection={selection}
              onSelection={setSelection}
              loop={currentLoop}
              loopEnabled={state.loop_enabled}
              savedLoops={loops}
              position={time}
              onSeek={seek}
              stripWidth={stripWidth}
              onStripWidth={setStripWidth}
              renderStrip={(stem, height) => (
                <ChannelStrip
                  stem={stem}
                  allStems={song.stems}
                  height={height}
                  volume={state.volumes[stem] ?? 1}
                  muted={!!state.muted[stem]}
                  solo={!!state.solo[stem]}
                  audible={audible[stem]}
                  level={levels[stem] ?? 0}
                  onVolume={(v) => update((s) => ({ ...s, volumes: { ...s.volumes, [stem]: v } }))}
                  onMute={() => update((s) => ({ ...s, muted: { ...s.muted, [stem]: !s.muted[stem] } }))}
                  onSolo={() => update((s) => ({ ...s, solo: { ...s.solo, [stem]: !s.solo[stem] } }))}
                />
              )}
            />
            {selection && (
              <div className="sel-bar">
                <span className="muted">
                  Seleção {formatTime(selection.start)}–{formatTime(selection.end)} ({(selection.end - selection.start).toFixed(1)} s)
                </span>
                <button className="primary" onClick={() => applyLoop(selection, true)}>Repetir</button>
                {loopName === null ? (
                  <button onClick={() => setLoopName("")}>Salvar trecho…</button>
                ) : (
                  <form className="row" style={{ gap: 6 }} onSubmit={(e) => { e.preventDefault(); void saveSelection(); }}>
                    <input autoFocus placeholder={`Trecho ${loops.length + 1}`} value={loopName} maxLength={100}
                      onChange={(e) => setLoopName(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setLoopName(null)} />
                    <button type="submit" className="primary">Salvar</button>
                  </form>
                )}
                <button className="ghost" title="Limpar seleção" onClick={() => setSelection(null)}><Icon name="close" size={12} /></button>
              </div>
            )}
          </div>
        </div>
      </div>

      <BottomBar
        song={song}
        playing={playing}
        time={time}
        duration={duration}
        onTogglePlay={() => void togglePlay()}
        onSeek={seek}
        onSeekBy={seekBy}
        onToStart={toStart}
        loopEnabled={state.loop_enabled}
        canLoop={!!selection || !!currentLoop}
        onToggleLoop={toggleLoop}
        loopCount={loops.length}
        loopsPanel={
          <LoopsPanel
            songId={song.id}
            loops={loops}
            setLoops={setLoops}
            selection={selection}
            loopEnabled={state.loop_enabled}
            currentLoop={currentLoop}
            onLoopSelection={() => selection && applyLoop(selection, true)}
            onPlay={playLoop}
          />
        }
        speed={state.speed}
        transpose={state.transpose}
        onSpeedPitch={setSpeedPitch}
        bpm={songBpm}
        detectedBpm={song.analysis?.bpm ?? null}
        onBpm={setBpm}
        metroOn={metroOn}
        metroSync={metroSync}
        metroVolume={state.metronome_volume}
        onMetroToggle={() => {
          restartMetronome(!metroOn, metroSync);
          setMetroOn(!metroOn);
        }}
        onMetroSync={(v) => {
          update((s) => ({ ...s, metronome_sync: v }));
          if (metroOn) restartMetronome(true, v);
        }}
        onMetroVolume={(v) => update((s) => ({ ...s, metronome_volume: v }))}
        master={state.master}
        onMaster={(v) => update((s) => ({ ...s, master: v }))}
      />
    </>
  );
}
