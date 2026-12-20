import { useEffect, useMemo, useRef, useState } from "react";
import { api, type TabData } from "../api";
import type { Song } from "../types";
import { Icon } from "./ui";

interface Props {
  song: Song;
  getTime: () => number;
  playing: boolean;
  onSeek: (t: number) => void;
  onClose: () => void;
}

const ROW_H = 104; // px per tab row (6 strings + bar numbers)
const TOP = 26; // first string y inside a row
const GAP = 13; // px between strings
const PAD_X = 14;

/**
 * Automatic tablature (transcribed from the separated guitar stems), drawn on a
 * canvas row by row (2 bars per row, from the song's beat grid) with a cursor that
 * follows playback. Click a note to jump there.
 */
export default function TabPanel({ song, getTime, playing, onSeek, onClose }: Props) {
  const [data, setData] = useState<TabData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [trackIdx, setTrackIdx] = useState(0);
  const [link, setLink] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [width, setWidth] = useState(400);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewH, setViewH] = useState(600);
  const lastRow = useRef(-1);

  // Load (and poll while the transcription runs on the server).
  useEffect(() => {
    let alive = true;
    let timer = 0;
    setData(null);
    setError(null);
    const poll = async () => {
      try {
        const r = await api.tabs(song.id);
        if (!alive) return;
        if (r.status === "done") setData(r);
        else if (r.status === "error") setError(r.error ?? "Erro ao gerar a tablatura.");
        else timer = window.setTimeout(poll, 1500);
      } catch (e) {
        if (alive) setError((e as Error).message);
      }
    };
    void poll();
    api.songsterr(song.id).then((r) => alive && setLink(r.url)).catch(() => {});
    return () => { alive = false; window.clearTimeout(timer); };
  }, [song.id]);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => { setWidth(el.clientWidth); setViewH(el.clientHeight); });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Rows = 1 bar of 4 beats (beat grid from the analysis; fixed 2 s rows if missing).
  const rows = useMemo(() => {
    const dur = song.duration ?? 0;
    const beats = song.analysis?.beats ?? [];
    const edges: number[] = [];
    if (beats.length > 8) {
      const step = (beats[beats.length - 1] - beats[0]) / (beats.length - 1);
            for (let i = 0; i < beats.length; i += 4) edges.push(beats[i]);
      let last = edges[edges.length - 1];
      while (last < dur) { last += step * 4; edges.push(last); }
      if (beats[0] > 0.05) edges.unshift(Math.max(0, beats[0] - step * 4));
    } else {
      for (let t = 0; t < dur + 2; t += 2) edges.push(t);
    }
    return edges.slice(0, -1).map((s, i) => ({ start: s, end: edges[i + 1] }));
  }, [song.duration, song.analysis]);

  const events = data?.tracks[trackIdx]?.events ?? [];
  const rowOf = (t: number) => {
    let lo = 0, hi = rows.length - 1;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if (rows[m].start <= t) lo = m; else hi = m - 1; }
    return lo;
  };
  const xOf = (row: { start: number; end: number }, t: number) =>
    PAD_X + ((t - row.start) / (row.end - row.start)) * (width - PAD_X * 2);

  // Events grouped per row, for fast drawing.
  const byRow = useMemo(() => {
    const m: (typeof events)[] = rows.map(() => []);
    for (const e of events) if (rows.length) m[rowOf(e.t)]?.push(e);
    return m;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [events, rows]);

  // Draw visible rows + cursor every frame while playing.
  useEffect(() => {
    let raf = 0;
    const draw = () => {
      const cv = canvasRef.current;
      if (!cv) return;
      const dpr = window.devicePixelRatio || 1;
      if (cv.width !== Math.round(width * dpr) || cv.height !== Math.round(viewH * dpr)) {
        cv.width = Math.round(width * dpr);
        cv.height = Math.round(viewH * dpr);
      }
      const ctx = cv.getContext("2d")!;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, viewH);
      const now = getTime();
      const cur = rows.length ? rowOf(now) : 0;
      // Keep the current row in view (second row from the top) as playback moves on.
      if (cur !== lastRow.current && scrollRef.current) {
        lastRow.current = cur;
        const target = Math.max(0, (cur - 1) * ROW_H);
        if (playing || Math.abs(scrollRef.current.scrollTop - target) > viewH) scrollRef.current.scrollTop = target;
      }
      const first = Math.floor(scrollTop / ROW_H), last = Math.min(rows.length - 1, Math.ceil((scrollTop + viewH) / ROW_H));
      ctx.font = '600 11px "Jost Variable", system-ui, sans-serif';
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      for (let r = first; r <= last; r++) {
        const row = rows[r];
        if (!row) continue;
        const y0 = r * ROW_H - scrollTop;
        if (r === cur) { ctx.fillStyle = "rgba(255,255,255,0.035)"; ctx.fillRect(0, y0 + TOP - 12, width, GAP * 5 + 24); }
        ctx.strokeStyle = "rgba(255,255,255,0.22)";
        ctx.lineWidth = 1;
        for (let s = 0; s < 6; s++) {
          const y = Math.round(y0 + TOP + s * GAP) + 0.5;
          ctx.beginPath(); ctx.moveTo(PAD_X, y); ctx.lineTo(width - PAD_X, y); ctx.stroke();
        }
        // bar lines + faint beat ticks
        ctx.strokeStyle = "rgba(255,255,255,0.4)";
        for (const f of [0, 1]) {
          const x = Math.round(PAD_X + f * (width - PAD_X * 2)) + 0.5;
          ctx.beginPath(); ctx.moveTo(x, y0 + TOP); ctx.lineTo(x, y0 + TOP + GAP * 5); ctx.stroke();
        }
        ctx.fillStyle = "rgba(255,255,255,0.18)";
        for (const f of [0.25, 0.5, 0.75]) ctx.fillRect(Math.round(PAD_X + f * (width - PAD_X * 2)), y0 + TOP + GAP * 5 + 4, 1, 4);
        ctx.fillStyle = "rgba(255,255,255,0.35)";
        ctx.textAlign = "left";
        ctx.fillText(String(r + 1), PAD_X, y0 + TOP - 12);
        ctx.textAlign = "center";
        for (const e of byRow[r] ?? []) {
          const x = xOf(row, e.t);
          const past = e.t <= now;
          for (const [string, fret] of e.n) {
            const y = y0 + TOP + (string - 1) * GAP;
            const label = String(fret);
            const w = ctx.measureText(label).width + 4;
            ctx.fillStyle = "#121212";
            ctx.fillRect(x - w / 2, y - 6, w, 12);
            ctx.fillStyle = past && r === cur ? "#ffffff" : "rgba(255,255,255,0.78)";
            ctx.fillText(label, x, y + 0.5);
          }
        }
        if (r === cur) {
          const x = Math.round(xOf(row, now)) + 0.5;
          ctx.strokeStyle = "#ffffff";
          ctx.lineWidth = 1.5;
          ctx.beginPath(); ctx.moveTo(x, y0 + TOP - 10); ctx.lineTo(x, y0 + TOP + GAP * 5 + 10); ctx.stroke();
        }
      }
      if (playing) raf = requestAnimationFrame(draw);
    };
    draw();
    if (!playing) {
      const id = window.setInterval(draw, 250); // seeks while paused
      return () => window.clearInterval(id);
    }
    return () => cancelAnimationFrame(raf);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [byRow, rows, width, viewH, scrollTop, playing]);

  const onClick = (e: React.MouseEvent) => {
    const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
    const y = e.clientY - rect.top + scrollTop;
    const row = rows[Math.floor(y / ROW_H)];
    if (!row) return;
    const f = (e.clientX - rect.left - PAD_X) / (width - PAD_X * 2);
    onSeek(Math.max(0, row.start + Math.min(1, Math.max(0, f)) * (row.end - row.start)));
  };

  return (
    <aside className="tab-panel">
      <div className="tab-head">
        <div className="tab-tracks">
          {(data?.tracks ?? []).map((t, i) => (
            <button key={t.stem} className={`ghost ${i === trackIdx ? "active" : ""}`} onClick={() => setTrackIdx(i)}>{t.name}</button>
          ))}
        </div>
        {link && (
          <button className="ghost icon-btn" title="Ver esta música no Songsterr (abre no navegador)" onClick={() => void api.openExternal(link)}>
            <Icon name="external" size={14} />
          </button>
        )}
        <button className="ghost icon-btn" title="Fechar tablatura" onClick={onClose}><Icon name="close" size={13} /></button>
      </div>
      <div className="tab-scroll" ref={scrollRef} onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}>
        {data ? (
          <div style={{ height: rows.length * ROW_H + 40, position: "relative" }} onClick={onClick}>
            <canvas ref={canvasRef} className="tab-canvas" style={{ top: scrollTop, width, height: viewH }} />
          </div>
        ) : (
          <div className="tab-wait">
            {error ? <span className="error-text">{error}</span> : <><div className="spinner" /><span>Transcrevendo as guitarras…</span></>}
          </div>
        )}
      </div>
      {data && <div className="tab-foot">Tablatura gerada automaticamente a partir da faixa separada · afinação padrão</div>}
    </aside>
  );
}
