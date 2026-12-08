"""SQLite persistence layer (WAL mode, one connection per call: thread safe)."""
from __future__ import annotations

import json
import shutil
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Iterator

from .config import DB_PATH

# Versioned migrations. The DB's PRAGMA user_version records how many have been
# applied; each runs once, in order, inside a transaction. Never edit a released
# migration: append a new one instead.
MIGRATIONS: list[str] = [
    # 1 - initial schema (StemStudio)
    """
    CREATE TABLE IF NOT EXISTS songs (
        id            TEXT PRIMARY KEY,
        title         TEXT NOT NULL,
        original_name TEXT NOT NULL,
        original_file TEXT NOT NULL,
        file_hash     TEXT NOT NULL UNIQUE,
        file_size     INTEGER NOT NULL,
        status        TEXT NOT NULL,          -- queued | processing | done | error
        stage         TEXT,                   -- prepare | separate | analyze
        progress      REAL NOT NULL DEFAULT 0,
        error         TEXT,
        model         TEXT NOT NULL,
        device        TEXT,
        duration      REAL,
        sample_rate   INTEGER,
        stems         TEXT NOT NULL DEFAULT '[]',   -- JSON list of stem names
        analysis      TEXT,                          -- JSON (key, bpm, confidences, alternatives)
        mixer_state   TEXT,                          -- JSON (volumes, mute, solo, master, metronome, position)
        created_at    REAL NOT NULL,
        updated_at    REAL NOT NULL
    );
    """,
    # 2 - TRACK ROOM library organisation: folders, artist/album, pinning
    """
    CREATE TABLE folders (
        id         TEXT PRIMARY KEY,
        name       TEXT NOT NULL,
        created_at REAL NOT NULL
    );
    ALTER TABLE songs ADD COLUMN folder_id TEXT REFERENCES folders(id) ON DELETE SET NULL;
    ALTER TABLE songs ADD COLUMN artist TEXT;
    ALTER TABLE songs ADD COLUMN album TEXT;
    ALTER TABLE songs ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0;
    CREATE INDEX idx_songs_folder ON songs(folder_id);
    """,
    # 3 - saved sections/loops per song (timeline)
    """
    CREATE TABLE loops (
        id         TEXT PRIMARY KEY,
        song_id    TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
        name       TEXT NOT NULL,
        start      REAL NOT NULL,
        end        REAL NOT NULL,
        created_at REAL NOT NULL
    );
    CREATE INDEX idx_loops_song ON loops(song_id, start);
    """,
    # 4 - playlists: a song can be in several playlists (ordered); manual library order.
    #     The old single folder per song becomes the song's first playlist entry.
    """
    CREATE TABLE playlist_items (
        playlist_id TEXT NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
        song_id     TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
        position    REAL NOT NULL,
        PRIMARY KEY (playlist_id, song_id)
    );
    INSERT INTO playlist_items (playlist_id, song_id, position)
        SELECT folder_id, id, created_at FROM songs WHERE folder_id IS NOT NULL;
    ALTER TABLE songs ADD COLUMN sort_order REAL;
    UPDATE songs SET sort_order = -created_at;
    ALTER TABLE folders ADD COLUMN sort_order REAL;
    UPDATE folders SET sort_order = created_at;
    """,
]

JSON_FIELDS = ("stems", "analysis", "mixer_state")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def schema_version() -> int:
    with connect() as c:
        return c.execute("PRAGMA user_version").fetchone()[0]


def init() -> None:
    """Apply pending migrations. The DB file is backed up before upgrading."""
    current = schema_version()
    if current >= len(MIGRATIONS):
        return
    if DB_PATH.exists() and DB_PATH.stat().st_size > 0:
        shutil.copy2(DB_PATH, DB_PATH.with_name(f"{DB_PATH.stem}.v{current}.bak"))
    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    try:
        for version in range(current, len(MIGRATIONS)):
            conn.execute("BEGIN")
            try:
                for stmt in MIGRATIONS[version].split(";"):
                    if stmt.strip():
                        conn.execute(stmt)
                conn.execute(f"PRAGMA user_version = {version + 1}")
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
    finally:
        conn.close()


def _row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    if r is None:
        return None
    d = dict(r)
    for f in JSON_FIELDS:
        d[f] = json.loads(d[f]) if d.get(f) else None
    return d


def insert_song(**fields: Any) -> None:
    now = time.time()
    fields.setdefault("created_at", now)
    fields["updated_at"] = now
    for f in JSON_FIELDS:
        if f in fields and not isinstance(fields[f], (str, type(None))):
            fields[f] = json.dumps(fields[f])
    with connect() as c:
        if "sort_order" not in fields:  # new songs go to the top of the library
            top = c.execute("SELECT min(sort_order) FROM songs").fetchone()[0]
            fields["sort_order"] = (top if top is not None else 0) - 1
        cols = ", ".join(fields)
        qs = ", ".join("?" for _ in fields)
        c.execute(f"INSERT INTO songs ({cols}) VALUES ({qs})", tuple(fields.values()))


def update_song(song_id: str, **fields: Any) -> None:
    fields["updated_at"] = time.time()
    for f in JSON_FIELDS:
        if f in fields and not isinstance(fields[f], (str, type(None))):
            fields[f] = json.dumps(fields[f])
    sets = ", ".join(f"{k} = ?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE songs SET {sets} WHERE id = ?", (*fields.values(), song_id))


def get_song(song_id: str) -> dict | None:
    with connect() as c:
        return _row(c.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone())


def get_by_hash(file_hash: str) -> dict | None:
    with connect() as c:
        return _row(c.execute("SELECT * FROM songs WHERE file_hash = ?", (file_hash,)).fetchone())


def list_songs(query: str | None = None, folder_id: str | None = None) -> list[dict]:
    """Library listing: pinned first, then newest. `query` matches title, artist,
    album or original file name (case-insensitive)."""
    sql, args = "SELECT * FROM songs WHERE 1=1", []
    if query:
        like = f"%{query.strip().lower()}%"
        sql += (" AND (lower(title) LIKE ? OR lower(coalesce(artist,'')) LIKE ?"
                " OR lower(coalesce(album,'')) LIKE ? OR lower(original_name) LIKE ?)")
        args += [like] * 4
    if folder_id:
        sql += " AND folder_id = ?"
        args.append(folder_id)
    sql += " ORDER BY pinned DESC, coalesce(sort_order, -created_at), created_at DESC"
    with connect() as c:
        return [_row(r) for r in c.execute(sql, args)]  # type: ignore[misc]


# ---------- folders ----------

def list_folders() -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM folders ORDER BY coalesce(sort_order, created_at)")]


def get_folder(folder_id: str) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
        return dict(r) if r else None


def insert_folder(folder_id: str, name: str) -> None:
    now = time.time()
    with connect() as c:
        c.execute("INSERT INTO folders (id, name, created_at, sort_order) VALUES (?, ?, ?, ?)", (folder_id, name, now, now))


def rename_folder(folder_id: str, name: str) -> None:
    with connect() as c:
        c.execute("UPDATE folders SET name = ? WHERE id = ?", (name, folder_id))


def delete_folder(folder_id: str) -> None:
    """Delete a folder; its songs move back to the root (never deleted)."""
    with connect() as c:
        c.execute("UPDATE songs SET folder_id = NULL WHERE folder_id = ?", (folder_id,))
        c.execute("DELETE FROM playlist_items WHERE playlist_id = ?", (folder_id,))
        c.execute("DELETE FROM folders WHERE id = ?", (folder_id,))


# ---------- playlists (stored in `folders`; membership + order in playlist_items) ----------

def list_playlists() -> list[dict]:
    with connect() as c:
        pls = [dict(r) for r in c.execute("SELECT id, name, created_at FROM folders ORDER BY coalesce(sort_order, created_at)")]
        for pl in pls:
            pl["song_ids"] = [r[0] for r in c.execute(
                "SELECT song_id FROM playlist_items WHERE playlist_id = ? ORDER BY position", (pl["id"],))]
    return pls


def set_playlist_items(playlist_id: str, song_ids: list[str]) -> None:
    """Replace membership and order of a playlist in one transaction."""
    with connect() as c:
        c.execute("DELETE FROM playlist_items WHERE playlist_id = ?", (playlist_id,))
        c.executemany("INSERT INTO playlist_items (playlist_id, song_id, position) VALUES (?, ?, ?)",
                      [(playlist_id, sid, i) for i, sid in enumerate(song_ids)])


def set_library_order(song_ids: list[str]) -> None:
    with connect() as c:
        c.executemany("UPDATE songs SET sort_order = ? WHERE id = ?", [(i, sid) for i, sid in enumerate(song_ids)])


def set_playlist_order(ids: list[str]) -> None:
    with connect() as c:
        c.executemany("UPDATE folders SET sort_order = ? WHERE id = ?", [(i, pid) for i, pid in enumerate(ids)])


# ---------- loops (saved sections) ----------

def list_loops(song_id: str) -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM loops WHERE song_id = ? ORDER BY start", (song_id,))]


def get_loop(loop_id: str) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT * FROM loops WHERE id = ?", (loop_id,)).fetchone()
        return dict(r) if r else None


def insert_loop(loop_id: str, song_id: str, name: str, start: float, end: float) -> None:
    with connect() as c:
        c.execute("INSERT INTO loops (id, song_id, name, start, end, created_at) VALUES (?,?,?,?,?,?)",
                  (loop_id, song_id, name, start, end, time.time()))


def update_loop(loop_id: str, **fields: Any) -> None:
    sets = ", ".join(f"{k} = ?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE loops SET {sets} WHERE id = ?", (*fields.values(), loop_id))


def delete_loop(loop_id: str) -> None:
    with connect() as c:
        c.execute("DELETE FROM loops WHERE id = ?", (loop_id,))


def songs_with_status(*statuses: str) -> list[dict]:
    qs = ", ".join("?" for _ in statuses)
    with connect() as c:
        rows = c.execute(f"SELECT * FROM songs WHERE status IN ({qs}) ORDER BY created_at", statuses)
        return [_row(r) for r in rows]  # type: ignore[misc]


def delete_song(song_id: str) -> None:
    with connect() as c:
        c.execute("DELETE FROM loops WHERE song_id = ?", (song_id,))
        c.execute("DELETE FROM playlist_items WHERE song_id = ?", (song_id,))
        c.execute("DELETE FROM songs WHERE id = ?", (song_id,))
