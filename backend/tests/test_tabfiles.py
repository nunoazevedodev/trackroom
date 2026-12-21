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


def test_extend_beats_reaches_song_start_and_end():
    import numpy as np
    from app.tab_align import extend_beats
    b = 28.0 + np.arange(40) * 0.5
    e = extend_beats(b, 60.0)
    assert e[0] < 0.5 and e[0] >= 0 and abs(e[-1] - 59.5) < 0.51
    assert np.allclose(np.diff(e), 0.5)
