"""Covers: embedded picture first, online lookup ranking, API endpoints."""
import subprocess

from app import audio_io, covers


def _png(path):
    subprocess.run([audio_io.FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=300x300",
                    "-frames:v", "1", str(path)], check=True)


def test_extract_embedded_from_tagged_mp3(tmp_path):
    img = tmp_path / "c.png"
    _png(img)
    mp3 = tmp_path / "s.mp3"
    subprocess.run([audio_io.FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=d=1", "-i", str(img),
                    "-map", "0", "-map", "1", "-c:a", "libmp3lame", "-c:v", "mjpeg", "-id3v2_version", "3",
                    "-disposition:v", "attached_pic", str(mp3)], check=True)
    data = covers.extract_embedded(mp3)
    assert data and data[:2] == b"\xff\xd8"  # JPEG
    plain = tmp_path / "p.mp3"
    subprocess.run([audio_io.FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=d=1", str(plain)], check=True)
    assert covers.extract_embedded(plain) is None


def test_release_group_prefers_official_album(monkeypatch):
    payload = {"recordings": [{"score": 100, "releases": [
        {"status": "Official", "title": "Greatest Hits", "release-group": {"id": "comp", "primary-type": "Album", "secondary-types": ["Compilation"]}},
        {"status": "Official", "title": "Ten", "release-group": {"id": "ten", "primary-type": "Album"}},
        {"status": "Bootleg", "title": "Live", "release-group": {"id": "boot", "primary-type": "Album", "secondary-types": ["Live"]}},
    ]}, {"score": 40, "releases": [{"status": "Official", "release-group": {"id": "wrong", "primary-type": "Album"}}]}]}
    monkeypatch.setattr(covers.musicbrainz, "raw_recordings", lambda **k: payload)
    assert covers._release_group("Even Flow", "Pearl Jam", None) == "ten"


def test_cover_endpoints(client, wav_bytes, tmp_path, monkeypatch):
    monkeypatch.setattr(covers, "ensure_async", lambda *a, **k: None)
    song = client.post("/api/songs", files={"file": ("a.wav", wav_bytes(), "audio/wav")}).json()["song"]
    assert song["cover"] is None
    assert client.get(f"/api/songs/{song['id']}/cover").status_code == 404
    img = tmp_path / "c.png"
    _png(img)
    r = client.post(f"/api/songs/{song['id']}/cover", files={"file": ("c.png", img.read_bytes(), "image/png")})
    assert r.status_code == 200 and r.json()["cover"]
    assert client.get(f"/api/songs/{song['id']}/cover").content[:2] == b"\xff\xd8"
    bad = client.post(f"/api/songs/{song['id']}/cover", files={"file": ("x.png", b"not an image" * 200, "image/png")})
    assert bad.status_code == 422
    # A user-chosen cover is kept when the title changes.
    assert covers.ensure(song["id"]) == "kept"


def _r(track, coll, date, artist="Alice In Chains", **kw):
    return {"wrapperType": "track", "kind": "song", "artistName": artist, "trackName": track,
            "collectionName": coll, "releaseDate": date, "artworkUrl100": "x/100x100bb.jpg", **kw}


def test_pick_itunes_original_studio_album():
    results = [
        _r("It Ain't Like That (Live)", "Singles (Deluxe Version)", "2017-05-19"),
        _r("It Ain't Like That", "Music Bank", "1995-01-01"),
        _r("It Ain't Like That", "Facelift", "1990-08-21"),
        _r("It Ain't Like That", "The Ultimate Alice In Chains", "2019-02-25", artist="8-Bit Arcade"),
        _r("It Ain't Like That", "Greatest Hits", "1980-01-01"),
    ]
    # Curly apostrophe in the title and a wrong (live) album stored by the user.
    best = covers.pick_itunes(results, "It Ain’t Like That", "Alice in Chains", "At the Palladium, 1992 (Live)")
    assert best["collectionName"] == "Facelift"


def test_pick_itunes_respects_users_album_and_skips_covers():
    results = [_r("Slave", "Freak Show", "1996-01-01", artist="Silverchair"),
               _r("Slave", "Instrumental Covers of Silverchair", "1990-01-01", artist="White Knight Instrumental"),
               _r("Slave", "The Best Of Volume 1", "2000-01-01", artist="Silverchair")]
    assert covers.pick_itunes(results, "Slave", "Silverchair")["collectionName"] == "Freak Show"
    two = [_r("Rooster", "Dirt (Remastered)", "1992-09-29"), _r("Rooster", "Jar of Flies - EP", "1994-01-25")]
    assert covers.pick_itunes(two, "Rooster", "Alice in Chains", "Jar of Flies - EP")["collectionName"] == "Jar of Flies - EP"
    assert covers.pick_itunes(two, "Nope", "Alice in Chains") is None


def test_guess_from_filename():
    g = covers.guess_from_filename
    assert g("Stone Temple Pilots - Plush - BTLoffical.mp3") == ("Stone Temple Pilots", "Plush")
    assert g("Alice In Chains - It Ain't Like That (1080p HQ) - Eduardo Vieira (1).mp3") == ("Alice In Chains", "It Ain't Like That")
    assert g("Iron Maiden - The Wicker Man (Official Video) - Iron Maiden.mp3") == ("Iron Maiden", "The Wicker Man")
    assert g("minha gravacao.wav") is None


def test_lookup_reruns_when_names_change_mid_lookup(monkeypatch):
    import threading, time
    calls, gate = [], threading.Event()

    def fake(song_id, force=False):
        calls.append(song_id)
        if len(calls) == 1:
            gate.wait(2)  # first lookup still running when the artist is filled in

    monkeypatch.setattr(covers, "ensure", fake)
    covers.ensure_async("x")
    covers.ensure_async("x")  # the PATCH from the Pesquisar import
    gate.set()
    for _ in range(50):
        if len(calls) == 2 and "x" not in covers._busy:
            break
        time.sleep(0.02)
    assert calls == ["x", "x"]
