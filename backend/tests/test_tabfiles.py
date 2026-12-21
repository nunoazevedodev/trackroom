from fastapi.testclient import TestClient

from app import db, main, storage


def _song():
    db.insert_song(id="tabsong01", title="T", original_name="t.wav", original_file="t.wav",
                   file_hash="h-tabsong01", file_size=1, status="done", progress=1, model="full6_sw",
                   duration=10, sample_rate=44100, stems=["guitar_lead"])
    storage.song_dir("tabsong01").mkdir(parents=True, exist_ok=True)


def test_tabfile_roundtrip():
    with TestClient(main.app) as c:
        _song()
        bad = c.post("/api/songs/tabsong01/tabfiles", files={"file": ("x.pdf", b"123")})
        assert bad.status_code == 400
        r = c.post("/api/songs/tabsong01/tabfiles", files={"file": ("song.gp5", b"FICHIER GUITAR PRO")})
        assert r.status_code == 200
        fid = r.json()["id"]
        assert c.get("/api/songs/tabsong01/tabfiles").json()[0]["start_beat"] == 0
        assert c.get(f"/api/songs/tabsong01/tabfiles/{fid}").content == b"FICHIER GUITAR PRO"
        p = c.patch(f"/api/songs/tabsong01/tabfiles/{fid}", json={"start_beat": 4, "stem": "guitar_lead", "track": 1})
        assert p.json()["start_beat"] == 4 and p.json()["track"] == 1
        assert c.delete(f"/api/songs/tabsong01/tabfiles/{fid}").status_code == 200
        assert c.get("/api/songs/tabsong01/tabfiles").json() == []
