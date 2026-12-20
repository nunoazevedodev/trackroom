import { useEffect, useState } from "react";
import { api } from "../api";
import { STEM_LABELS, MULTITRACK_GROUPS, formatTime } from "../labels";
import type { OriginalTrack } from "../types";

/** For imported multitracks: which original files make up each instrument stem. */
export default function OriginalTracks({ songId }: { songId: string }) {
  const [tracks, setTracks] = useState<OriginalTrack[] | null>(null);
  useEffect(() => {
    api.tracks(songId).then(setTracks).catch(() => setTracks([]));
  }, [songId]);
  if (!tracks?.length) return null;
  return (
    <div>
      <div className="section-label">Faixas originais ({tracks.length})</div>
      <div className="orig-groups">
        {MULTITRACK_GROUPS.filter((g) => tracks.some((t) => t.group === g)).map((g) => (
          <div key={g}>
            <strong>{STEM_LABELS[g]}</strong>
            <ul>
              {tracks.filter((t) => t.group === g).map((t) => (
                <li key={t.file} className="small">{t.name} <span className="muted">({formatTime(t.duration)})</span></li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </div>
  );
}
