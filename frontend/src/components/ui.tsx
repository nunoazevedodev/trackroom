/** Small shared UI primitives: slider with filled track, popover, resize handle, icons. */
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";

// ------------------------------------------------------------------ Slider

interface SliderProps {
  value: number;
  min: number;
  max: number;
  step?: number;
  onChange: (v: number) => void;
  onReset?: () => void;
  title?: string;
  neutral?: boolean;
  className?: string;
}

/** Range input whose track is filled up to the value (via the --fill CSS variable). */
export function Slider({ value, min, max, step = 0.01, onChange, onReset, title, neutral, className }: SliderProps) {
  const fill = `${((value - min) / (max - min || 1)) * 100}%`;
  return (
    <input
      type="range"
      className={`${neutral ? "neutral" : ""} ${className ?? ""}`}
      style={{ "--fill": fill } as CSSProperties}
      min={min}
      max={max}
      step={step}
      value={value}
      title={title}
      onChange={(e) => onChange(Number(e.target.value))}
      onDoubleClick={onReset}
    />
  );
}

// ------------------------------------------------------------------ Popover

interface PopoverProps {
  /** Renders the trigger; receives the open state and a toggle function. */
  trigger: (open: boolean, toggle: () => void) => ReactNode;
  children: ReactNode;
  width?: number;
  align?: "left" | "right";
  /** Open above the trigger (bottom bar) or below it (toolbars). */
  placement?: "above" | "below";
}

/** Anchored panel that opens above its trigger; closes on outside click or Escape. */
export function Popover({ trigger, children, width = 280, align = "right", placement = "above" }: PopoverProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return (
    <div className="pop-anchor" ref={ref}>
      {trigger(open, () => setOpen((o) => !o))}
      {open && (
        <div
          className="popover"
          style={{
            width,
            ...(align === "left" ? { left: 0, right: "auto" } : {}),
            ...(placement === "below" ? { top: "calc(100% + 8px)", bottom: "auto" } : {}),
          }}
        >
          {children}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ Resize handle

interface ResizeProps {
  value: number;
  min: number;
  max: number;
  onChange: (v: number) => void;
  storageKey?: string;
}

/** Vertical drag handle that resizes the panel to its left. */
export function ResizeHandle({ value, min, max, onChange, storageKey }: ResizeProps) {
  const [dragging, setDragging] = useState(false);
  const start = useRef({ x: 0, v: 0 });
  return (
    <div
      className={`resize-x ${dragging ? "dragging" : ""}`}
      title="Arraste para redimensionar · duplo clique para o tamanho padrão"
      onPointerDown={(e) => {
        (e.target as HTMLElement).setPointerCapture(e.pointerId);
        start.current = { x: e.clientX, v: value };
        setDragging(true);
      }}
      onPointerMove={(e) => {
        if (!dragging) return;
        onChange(Math.max(min, Math.min(max, start.current.v + e.clientX - start.current.x)));
      }}
      onPointerUp={() => {
        setDragging(false);
        if (storageKey) localStorage.setItem(storageKey, String(Math.round(value)));
      }}
      onDoubleClick={() => storageKey && localStorage.removeItem(storageKey)}
    />
  );
}

/** Persisted panel size (localStorage), with a default. */
export function usePanelSize(key: string, def: number): [number, (v: number) => void] {
  const [v, setV] = useState(() => Number(localStorage.getItem(key)) || def);
  return [v, setV];
}

// ------------------------------------------------------------------ Icons (inline SVG, 16px, currentColor)

const paths: Record<string, ReactNode> = {
  play: <path d="M5 3.5v9l8-4.5z" fill="currentColor" stroke="none" />,
  pause: <><rect x="4" y="3" width="3" height="10" rx="1" fill="currentColor" stroke="none" /><rect x="9" y="3" width="3" height="10" rx="1" fill="currentColor" stroke="none" /></>,
  toStart: <><path d="M4 3v10" /><path d="M13 3.5v9L6.5 8z" fill="currentColor" stroke="none" /></>,
  back: <><path d="M8 4.5v7L3 8z" fill="currentColor" stroke="none" /><path d="M14 4.5v7L9 8z" fill="currentColor" stroke="none" /></>,
  fwd: <><path d="M8 4.5v7L13 8z" fill="currentColor" stroke="none" /><path d="M2 4.5v7L7 8z" fill="currentColor" stroke="none" /></>,
  loop: <><path d="M3 7V6a2 2 0 0 1 2-2h7l-2-2M13 9v1a2 2 0 0 1-2 2H4l2 2" /></>,
  metronome: <><path d="M5.5 2.5h5l2.5 11h-10z" /><path d="M8 11l3.5-6" /></>,
  volume: <><path d="M2.5 6v4h2.5l3.5 3V3L5 6z" fill="currentColor" stroke="none" /><path d="M11 5.5a3.5 3.5 0 0 1 0 5M12.8 3.8a6 6 0 0 1 0 8.4" /></>,
  analysis: <><path d="M2 13V9M5.5 13V5M9 13V7.5M12.5 13V3" /></>,
  loops: <><path d="M2 4h12M2 8h8M2 12h10" /></>,
  layers: <><path d="M8 2l6 3-6 3-6-3z" /><path d="M2 8l6 3 6-3M2 11l6 3 6-3" /></>,
  close: <path d="M4 4l8 8M12 4l-8 8" />,
  plus: <path d="M8 3v10M3 8h10" />,
  search: <><circle cx="7" cy="7" r="4.5" /><path d="M10.5 10.5L14 14" /></>,
  note: <><path d="M6 12V3.5l7-1.5V10" /><circle cx="4.5" cy="12" r="1.8" fill="currentColor" stroke="none" /><circle cx="11.5" cy="10" r="1.8" fill="currentColor" stroke="none" /></>,
  edit: <path d="M10.5 3l2.5 2.5L6 12.5H3.5V10z" />,
  speed: <><path d="M2.5 11a5.5 5.5 0 1 1 11 0" /><path d="M8 11l3-3.5" /></>,
  key: <><path d="M4 13V5l8-2v8" /><circle cx="3" cy="13" r="1.5" /><circle cx="11" cy="11" r="1.5" /></>,
  external: <><path d="M9 2.5h4.5V7" /><path d="M13.5 2.5 7.5 8.5" /><path d="M11.5 9.5v3a1 1 0 0 1-1 1h-7a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1h3" /></>,
  tab: <><path d="M3 4.5h10" strokeWidth={2.2} /><path d="M3.5 4.5v9M6.5 4.5v9M9.5 4.5v9M12.5 4.5v9M3.5 7.5h9M3.5 10.5h9M3.5 13.5h9" strokeWidth={1} /><circle cx="8" cy="9" r="1.3" fill="currentColor" stroke="none" /><circle cx="11" cy="12" r="1.3" fill="currentColor" stroke="none" /></>,
  trash: <><path d="M3 4.5h10" /><path d="M6 4.5V3h4v1.5" /><path d="M4.5 4.5l.6 8.6a1 1 0 0 0 1 .9h3.8a1 1 0 0 0 1-.9l.6-8.6" /></>,
  export: <><path d="M8 2.5v8" /><path d="M4.5 7.5 8 11l3.5-3.5" /><path d="M2.5 11.5v1.5a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1v-1.5" /></>,
};

export function Icon({ name, size = 16, className }: { name: keyof typeof paths | string; size?: number; className?: string }) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      {paths[name]}
    </svg>
  );
}

/** Track Room mark: stacked waveform bars inside a rounded square. */
export function BrandMark() {
  return (
    <svg className="brand-mark" viewBox="0 0 24 24" aria-hidden>
      <rect x="0.5" y="0.5" width="23" height="23" rx="6" fill="#141414" stroke="#ffffff" strokeOpacity=".35" />
      {[5, 8.5, 12, 15.5, 19].map((x, i) => {
        const h = [6, 12, 16, 10, 7][i];
        return <rect key={x} x={x - 1} y={12 - h / 2} width="2" height={h} rx="1" fill="#eeeeee" />;
      })}
    </svg>
  );
}

/** Album cover of a song, or a neutral note icon when there is none. */
export function Cover({ song, size, className = "" }: { song: { id: string; cover: number | null }; size: number; className?: string }) {
  const [broken, setBroken] = useState(false);
  const url = song.cover && !broken ? `/api/songs/${song.id}/cover?v=${song.cover}` : null;
  return (
    <span className={`cover ${className}`} style={{ width: size, height: size }}>
      {url ? <img src={url} alt="" draggable={false} onError={() => setBroken(true)} /> : <Icon name="note" size={Math.round(size * 0.45)} />}
    </span>
  );
}
