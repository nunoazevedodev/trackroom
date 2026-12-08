import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { Loop, Peaks } from "../types";
import { ResizeHandle } from "./ui";

export interface Range {
  start: number;
  end: number;
}

interface Props {
  stems: string[];
  peaks: Record<string, Peaks | undefined>;
  duration: number;
  /** Read every animation frame (not React state) so the playhead never lags. */
  getTime: () => number;
  playing: boolean;
  audible: Record<string, boolean>;
  zoom: number | null; // px per second, null = fit
  onZoom: (pps: number | null) => void;
  follow: boolean;
  onFollow: (v: boolean) => void;
  selection: Range | null;
  onSelection: (r: Range | null) => void;
  loop: Range | null;
  loopEnabled: boolean;
  savedLoops: Loop[];
  /** Current position as React state: redraws the playhead when paused. */
  position: number;
  onSeek: (t: number) => void;
  /** Channel strip rendered at the left of each lane (same height, always aligned). */
  renderStrip: (stem: string, height: number) => ReactNode;
  stripWidth: number;
  onStripWidth: (w: number) => void;
}

const RULER = 28;
const MIN_LANE = 72;
const MAX_LANE = 200;
const MAX_PPS = 1000;
const STEPS = [0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300];

/** CSS custom properties → canvas colours, so the theme stays in styles.css. */
function themeColors(el: HTMLElement) {
  const cs = getComputedStyle(el);
  const v = (n: string, d: string) => cs.getPropertyValue(n).trim() || d;
  return {
    wave: v("--tl-wave", "#4f8cff"),
    waveMuted: v("--tl-wave-muted", "#3a4250"),
    lane: v("--tl-lane", "#171a1f"),
    laneAlt: v("--tl-lane-alt", "#1b1e23"),
    grid: v("--tl-grid", "#262a31"),
    text: v("--tl-ruler-text", "#6f7a85"),
    ruler: v("--surface-1", "#101317"),
    playhead: v("--tl-playhead", "#ffffff"),
    selection: v("--tl-selection", "rgba(79,140,255,0.22)"),
    loop: v("--tl-loop", "rgba(224,168,58,0.16)"),
    loopEdge: v("--tl-loop-edge", "#e0a83a"),
    marker: v("--tl-marker", "#6b7280"),
  };
}

function fmt(t: number, step: number): string {
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  const sec = step < 1 ? s.toFixed(step < 0.1 ? 2 : 1).padStart(step < 0.1 ? 5 : 4, "0") : Math.round(s).toString().padStart(2, "0");
  return `${m}:${sec}`;
}

/**
 * Multitrack timeline: time ruler, one waveform lane per stem, playhead,
 * zoom (buttons or Ctrl+wheel around the cursor), horizontal scrolling,
 * click-to-seek and drag-to-select.
 */
export default function Timeline(p: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const waveRef = useRef<HTMLCanvasElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const [viewW, setViewW] = useState(800);
  // Lanes share the available height (clamped), so the tracks fill the workspace.
  const tracksRef = useRef<HTMLDivElement>(null);
  const [availH, setAvailH] = useState(600);
  useEffect(() => {
    const el = tracksRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setAvailH(el.clientHeight));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const LANE = Math.round(Math.max(MIN_LANE, Math.min(MAX_LANE, (availH - RULER - 16) / Math.max(1, p.stems.length))));
  const [scrollLeft, setScrollLeft] = useState(0);
  const pendingScroll = useRef<number | null>(null);
  const drag = useRef<{ x0: number; t0: number; moved: boolean } | null>(null);
  const propsRef = useRef(p);
  propsRef.current = p;

  const height = RULER + p.stems.length * LANE;
  const fitPps = p.duration > 0 ? viewW / p.duration : 1;
  const pps = Math.min(MAX_PPS, Math.max(fitPps, p.zoom ?? fitPps));
  const contentW = Math.max(viewW, Math.floor(p.duration * pps));
  const ppsRef = useRef(pps);
  ppsRef.current = pps;

  // Track viewport width.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setViewW(el.clientWidth));
    ro.observe(el);
    setViewW(el.clientWidth);
    return () => ro.disconnect();
  }, []);

  // On open (restored zoom), bring the restored playhead into view once.
  const didInitialScroll = useRef(false);
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (didInitialScroll.current || !el || p.duration <= 0 || viewW < 50) return;
    didInitialScroll.current = true;
    const x = p.getTime() * pps;
    if (x < el.scrollLeft || x > el.scrollLeft + viewW) {
      el.scrollLeft = Math.max(0, x - viewW * 0.1);
      setScrollLeft(el.scrollLeft);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.duration, viewW, pps]);

  // Apply a scroll position computed during zoom once the new width is laid out.
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (el && pendingScroll.current !== null) {
      el.scrollLeft = pendingScroll.current;
      pendingScroll.current = null;
      setScrollLeft(el.scrollLeft);
    }
  }, [pps]);

  const setupCanvas = (c: HTMLCanvasElement | null) => {
    if (!c) return null;
    const dpr = window.devicePixelRatio || 1;
    const w = Math.round(viewW * dpr);
    const h = Math.round(height * dpr);
    if (c.width !== w || c.height !== h) {
      c.width = w;
      c.height = h;
    }
    const ctx = c.getContext("2d")!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return ctx;
  };

  // ---- static layer: ruler + waveforms (redrawn on zoom/scroll/mute changes) ----
  useEffect(() => {
    const ctx = setupCanvas(waveRef.current);
    if (!ctx || !waveRef.current) return;
    const col = themeColors(waveRef.current);
    ctx.clearRect(0, 0, viewW, height);
    ctx.fillStyle = col.ruler;
    ctx.fillRect(0, 0, viewW, RULER);

    // Ruler ticks: smallest step whose labels are ≥ 70 px apart.
    const step = STEPS.find((s) => s * pps >= 70) ?? 600;
    const t0 = Math.floor(scrollLeft / pps / step) * step;
    ctx.font = "10.5px \"Space Grotesk Variable\", \"Segoe UI\", system-ui, sans-serif";
    ctx.textBaseline = "middle";
    for (let t = t0; t <= (scrollLeft + viewW) / pps; t += step) {
      const x = Math.round(t * pps - scrollLeft) + 0.5;
      ctx.fillStyle = col.grid;
      ctx.fillRect(x, RULER - 8, 1, height);
      ctx.fillStyle = col.text;
      ctx.fillText(fmt(t, step), x + 4, RULER / 2);
      for (let k = 1; k < 4; k++) {
        const xm = Math.round((t + (k * step) / 4) * pps - scrollLeft) + 0.5;
        ctx.fillStyle = col.grid;
        ctx.fillRect(xm, RULER - 4, 1, 4);
      }
    }

    // Lanes
    p.stems.forEach((stem, i) => {
      const top = RULER + i * LANE;
      ctx.fillStyle = i % 2 ? col.laneAlt : col.lane;
      ctx.fillRect(0, top, viewW, LANE - 1);
      ctx.fillStyle = col.grid;
      ctx.fillRect(0, top + LANE - 1, viewW, 1); // lane divider (aligned with the strip borders)
      const pk = p.peaks[stem];
      if (!pk) return;
      const mid = top + LANE / 2;
      const amp = (LANE - 18) / 2 / 127;
      const nBins = pk.data.length / 2;
      ctx.fillStyle = p.audible[stem] === false ? col.waveMuted : col.wave;
      for (let x = 0; x < viewW; x++) {
        const ta = (scrollLeft + x) / pps;
        if (ta > p.duration) break;
        const b0 = Math.floor(ta * pk.rate);
        const b1 = Math.min(nBins, Math.max(b0 + 1, Math.floor(((scrollLeft + x + 1) / pps) * pk.rate)));
        let lo = 0;
        let hi = 0;
        for (let b = b0; b < b1; b++) {
          const mn = pk.data[2 * b];
          const mx = pk.data[2 * b + 1];
          if (mn < lo) lo = mn;
          if (mx > hi) hi = mx;
        }
        const y1 = mid - hi * amp;
        const y2 = mid - lo * amp;
        ctx.fillRect(x, y1, 1, Math.max(1, y2 - y1));
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pps, scrollLeft, viewW, height, p.peaks, p.audible, p.stems, p.duration]);

  // ---- dynamic layer: loop, selection, markers, playhead (every frame) ----
  const drawOverlay = useCallback(() => {
    const c = overlayRef.current;
    const ctx = setupCanvas(c);
    if (!ctx || !c) return;
    const q = propsRef.current;
    const col = themeColors(c);
    const k = ppsRef.current;
    const sl = scrollRef.current?.scrollLeft ?? 0;
    const X = (t: number) => t * k - sl;
    ctx.clearRect(0, 0, viewW, height);

    for (const l of q.savedLoops) {
      ctx.fillStyle = col.marker;
      ctx.fillRect(X(l.start), RULER - 3, Math.max(2, X(l.end) - X(l.start)), 3);
    }
    if (q.loop) {
      const x1 = X(q.loop.start);
      const x2 = X(q.loop.end);
      if (q.loopEnabled) {
        // Active loop: tinted region with edges across all lanes.
        ctx.fillStyle = col.loop;
        ctx.fillRect(x1, 0, x2 - x1, height);
        ctx.fillStyle = col.loopEdge;
        ctx.fillRect(x1, 0, x2 - x1, 4);
        ctx.fillRect(x1, 0, 1, height);
        ctx.fillRect(x2 - 1, 0, 1, height);
      } else {
        // Inactive loop: only a marker on the ruler (L re-enables it).
        ctx.fillStyle = col.marker;
        ctx.fillRect(x1, 0, x2 - x1, 3);
      }
    }
    if (q.selection) {
      ctx.fillStyle = col.selection;
      ctx.fillRect(X(q.selection.start), RULER, X(q.selection.end) - X(q.selection.start), height - RULER);
    }
    const t = q.getTime();
    const x = Math.round(X(t)) + 0.5;
    ctx.fillStyle = col.playhead;
    ctx.fillRect(x - 0.5, 0, 1.5, height);
    ctx.beginPath();
    ctx.moveTo(x - 5, 0);
    ctx.lineTo(x + 5, 0);
    ctx.lineTo(x, 7);
    ctx.fill();

    // Follow playback: page the view when the playhead leaves it.
    const el = scrollRef.current;
    if (el && q.playing && q.follow && !drag.current && (x > viewW * 0.92 || x < 0)) {
      el.scrollLeft = Math.max(0, t * k - viewW * 0.08);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewW, height]);

  useEffect(() => {
    let raf = 0;
    const loop = () => {
      drawOverlay();
      if (propsRef.current.playing || drag.current) raf = requestAnimationFrame(loop);
    };
    loop();
    return () => cancelAnimationFrame(raf);
  }, [drawOverlay, p.playing, p.selection, p.loop, p.loopEnabled, p.savedLoops, pps, scrollLeft, p.position]);

  // ---- interaction ----
  const timeAt = (clientX: number) => {
    const rect = overlayRef.current!.getBoundingClientRect();
    const t = (clientX - rect.left + (scrollRef.current?.scrollLeft ?? 0)) / ppsRef.current;
    return Math.max(0, Math.min(p.duration, t));
  };

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = { x0: e.clientX, t0: timeAt(e.clientX), moved: false };
    drawOverlay();
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    if (!d.moved && Math.abs(e.clientX - d.x0) < 4) return;
    d.moved = true;
    const t = timeAt(e.clientX);
    p.onSelection({ start: Math.min(d.t0, t), end: Math.max(d.t0, t) });
  };
  const onPointerUp = (e: React.PointerEvent) => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (!d.moved) {
      p.onSelection(null);
      p.onSeek(d.t0);
    } else {
      const t = timeAt(e.clientX);
      const r = { start: Math.min(d.t0, t), end: Math.max(d.t0, t) };
      p.onSelection(r.end - r.start >= 0.05 ? r : null);
    }
  };

  const zoomAround = (factor: number, anchorX: number) => {
    const el = scrollRef.current;
    if (!el) return;
    const t = (el.scrollLeft + anchorX) / pps;
    const next = Math.min(MAX_PPS, Math.max(fitPps, pps * factor));
    pendingScroll.current = Math.max(0, t * next - anchorX);
    p.onZoom(next <= fitPps * 1.001 ? null : next);
  };

  // Ctrl+wheel zoom must be a non-passive listener to prevent browser zoom.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      zoomAround(e.deltaY < 0 ? 1.25 : 0.8, e.clientX - el.getBoundingClientRect().left);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  });

  const centerX = () => viewW / 2;
  const playheadX = () => p.getTime() * pps - (scrollRef.current?.scrollLeft ?? 0);

  return (
    <div className="tracks" ref={tracksRef}>
      <div className="strips" style={{ width: p.stripWidth }}>
        <div className="strip-head" style={{ height: RULER }}>
          <span>Instrumentos</span>
          <span>{p.stems.length}</span>
        </div>
        {p.stems.map((s) => (
          <div key={s} style={{ height: LANE }}>
            {p.renderStrip(s, LANE)}
          </div>
        ))}
        <ResizeHandle value={p.stripWidth} min={170} max={420} onChange={p.onStripWidth} storageKey="tr.stripWidth" />
      </div>
      <div className="lanes" style={{ height }}>
        <div className="tl-zoom">
          <button className="ghost" title="Afastar (Ctrl + roda do mouse)" onClick={() => zoomAround(0.5, centerX())}>−</button>
          <button className="ghost" title="Mostrar a música inteira" onClick={() => p.onZoom(null)}>Ajustar</button>
          <button className="ghost" title="Aproximar (Ctrl + roda do mouse)" onClick={() => {
            const x = playheadX();
            zoomAround(2, x >= 0 && x <= viewW ? x : centerX());
          }}>+</button>
          <span className="zoom-label">{pps >= 100 ? `${Math.round(pps)} px/s` : `${(viewW / pps).toFixed(0)} s`}</span>
          <button className={`ghost ${p.follow ? "active" : ""}`} title="Seguir a reprodução (a timeline rola junto com o cursor)"
            onClick={() => p.onFollow(!p.follow)}>Seguir</button>
        </div>
        <div className="tl-scroll" ref={scrollRef} onScroll={(e) => setScrollLeft(e.currentTarget.scrollLeft)}>
          <div style={{ width: contentW, height }}>
            <div className="tl-canvases" style={{ width: viewW, height }}>
              <canvas ref={waveRef} style={{ width: viewW, height }} />
              <canvas
                ref={overlayRef}
                style={{ width: viewW, height }}
                onPointerDown={onPointerDown}
                onPointerMove={onPointerMove}
                onPointerUp={onPointerUp}
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
