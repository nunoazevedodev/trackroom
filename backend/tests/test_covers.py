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
