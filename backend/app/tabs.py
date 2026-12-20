"""Automatic guitar tablature from the separated guitar stems.

Notes are transcribed with Spotify's Basic Pitch (Apache-2.0, bundled ONNX model, runs
locally), then placed on strings/frets in standard tuning. Times are the song's own
seconds, so the tab is in sync with playback by construction.

Lead guitar: one note at a time (strongest wins), so solos read as a single line.
Rhythm guitar: notes starting together are grouped into chords (max 6, one per string).
"""
from __future__ import annotations

import itertools
import json
import logging
from pathlib import Path

log = logging.getLogger("trackroom.tabs")

VERSION = 2
TUNING = [64, 59, 55, 50, 45, 40]  # string 1 (high E) … string 6 (low E), MIDI
MAX_FRET = 22
CHORD_WINDOW = 0.045  # s: onsets closer than this form one chord


def _positions(pitch: int) -> list[tuple[int, int]]:
    """(string index 0..5, fret) options for a MIDI pitch."""
    return [(s, pitch - open_) for s, open_ in enumerate(TUNING) if 0 <= pitch - open_ <= MAX_FRET]


def _transcribe(path: Path, lead: bool) -> list[tuple[float, float, int, float]]:
    from basic_pitch import FilenameSuffix, build_icassp_2022_model_path
    from basic_pitch.inference import Model, predict

    model = Model(build_icassp_2022_model_path(FilenameSuffix.onnx))
    _, _, events = predict(
        str(path), model,
        onset_threshold=0.55 if lead else 0.5, frame_threshold=0.3,
        minimum_note_length=90 if lead else 70,
        minimum_frequency=78, maximum_frequency=1320,  # guitar range (D#2 .. E6)
        melodia_trick=True,
    )
    notes = [(float(s), float(e), int(p), float(a)) for s, e, p, a, *_ in events
             if TUNING[-1] <= int(p) <= TUNING[0] + MAX_FRET]
    notes.sort()
    return _monophonic(notes) if lead else notes


def _monophonic(notes):
    """Keep one note at a time: among overlapping onsets the loudest wins."""
    out: list = []
    for n in notes:
        if out and n[0] < out[-1][0] + 0.06:
            if n[3] > out[-1][3]:
                out[-1] = n
            continue
        if out and out[-1][1] > n[0]:
            out[-1] = (out[-1][0], n[0], out[-1][2], out[-1][3])
        out.append(n)
    return [n for n in out if n[3] >= 0.45]


def _groups(notes):
    group: list = []
    for n in notes:
        if group and n[0] - group[0][0] > CHORD_WINDOW:
            yield group
            group = []
        group.append(n)
    if group:
        yield group


def _place_chord(pitches: list[int], hand: float) -> list[tuple[int, int]] | None:
    opts = [_positions(p) for p in pitches]
    if any(not o for o in opts):
        return None
    best, best_cost = None, 1e9
    for combo in itertools.product(*opts):
        strings = [s for s, _ in combo]
        if len(set(strings)) != len(strings):
            continue
        frets = [f for _, f in combo if f > 0] or [0]
        span = max(frets) - min(frets)
        if span > 4:
            continue
        center = sum(frets) / len(frets)
        cost = span * 1.5 + abs(center - hand) * 0.4 + center * 0.08
        if cost < best_cost:
            best, best_cost = list(combo), cost
    return best


def build_track(notes, lead: bool) -> list[dict]:
    """[{t, d, n: [[string 1-6, fret], ...]}] in time order."""
    events, hand = [], 5.0
    for group in _groups(notes):
        by_pitch = {}
        for s, e, p, a in group:
            if p not in by_pitch or a > by_pitch[p][3]:
                by_pitch[p] = (s, e, p, a)
        chosen = sorted(by_pitch.values(), key=lambda n: -n[3])[: (1 if lead else 6)]
        pitches = sorted(n[2] for n in chosen)
        placed = None
        while pitches and placed is None:
            placed = _place_chord(pitches, hand)
            if placed is None:
                pitches = pitches[1:]  # drop the lowest note that can't fit
        if not placed:
            continue
        frets = [f for _, f in placed if f > 0]
        if frets:
            hand = hand * 0.6 + (sum(frets) / len(frets)) * 0.4
        t = min(n[0] for n in chosen)
        d = max(n[1] for n in chosen) - t
        events.append({"t": round(t, 3), "d": round(d, 3),
                       "n": sorted([[s + 1, f] for s, f in placed])})
    return events


GUITAR_STEMS = ("guitar_lead", "guitar_rhythm", "guitar")


def stems_stamp(song_dir: Path, stems: list[str]) -> str:
    """Changes when the guitar stems are re-separated (cache invalidation)."""
    parts = []
    for s in GUITAR_STEMS:
        p = song_dir / "stems" / f"{s}.flac"
        if s in stems and p.exists():
            parts.append(f"{s}:{p.stat().st_mtime_ns}")
    return "|".join(parts)


def cached(song_dir: Path, stems: list[str]) -> dict | None:
    cache = song_dir / "tabs.json"
    if not cache.exists():
        return None
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
    except ValueError:
        return None
    ok = data.get("version") == VERSION and data.get("stamp") == stems_stamp(song_dir, stems)
    return data if ok else None


def generate(song_dir: Path, stems: list[str]) -> dict:
    """Transcribe the guitar stems of a song; cached in tabs.json."""
    cache = song_dir / "tabs.json"
    stamp = stems_stamp(song_dir, stems)
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data.get("version") == VERSION and data.get("stamp") == stamp:
            return data
    parts = [("guitar_lead", "Guitarra solo", True), ("guitar_rhythm", "Guitarra base", False),
             ("guitar", "Guitarra", False)]
    tracks = []
    for stem, name, lead in parts:
        if stem not in stems:
            continue
        path = song_dir / "stems" / f"{stem}.flac"
        if not path.exists():
            continue
        tracks.append({"stem": stem, "name": name, "events": build_track(_transcribe(path, lead), lead)})
    data = {"version": VERSION, "stamp": stamp, "tuning": "E A D G B E", "tracks": tracks}
    tmp = cache.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    tmp.replace(cache)
    return data
