"""An existing StemStudio (schema v0, no user_version) database must upgrade without data loss."""
import sqlite3


def test_upgrade_from_unversioned_db(tmp_path, monkeypatch):
    from app import db

    path = tmp_path / "old.sqlite3"
    conn = sqlite3.connect(path)
    conn.executescript(db.MIGRATIONS[0])
    conn.execute(
        "INSERT INTO songs (id,title,original_name,original_file,file_hash,file_size,status,model,created_at,updated_at)"
        " VALUES ('s1','Old','o.mp3','original.mp3','h',1,'done','htdemucs',0,0)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(db, "DB_PATH", path)
    db.init()
    assert db.schema_version() == len(db.MIGRATIONS)
    song = db.get_song("s1")
    assert song["title"] == "Old" and song["pinned"] == 0 and song["folder_id"] is None
    assert (tmp_path / "old.v0.bak").exists()  # backup taken before upgrading
    db.init()  # idempotent
    assert db.schema_version() == len(db.MIGRATIONS)
