"""Search (MusicBrainz), settings, providers and multitrack import."""
import io
import json

import numpy as np
import pytest
import soundfile as sf

from app import multitrack, musicbrainz

SR = 44100


def _tone(seconds, freq, sr=SR, channels=2, offset=0.0):
    t = np.arange(int(sr * seconds)) / sr
    y = 0.2 * np.sin(2 * np.pi * freq * t)
    y[: int(offset * sr)] = 0
    return np.stack([y] * channels, 1) if channels == 2 else y


def _wav_bytes(data, sr=SR):
    buf = io.BytesIO()
    sf.write(buf, data, sr, format="WAV")
    return buf.getvalue()


# ---------- classification ----------

@pytest.mark.parametrize("name,group", [
    ("Kick In.wav", "drums"), ("Bass Drum.wav", "drums"), ("BassDI.wav", "bass"), ("Lead Vox.wav", "vocals"),
    ("BV 2.wav", "vocals"), ("Gtr Room.wav", "guitar"), ("OH L.wav", "drums"), ("Rhodes.wav", "piano"),
    ("Strings.wav", "other"), ("03_ElecGtrDI.wav", "guitar"), ("Synth Bass.wav", "bass"),
])
def test_classify(name, group):
    assert multitrack.classify(name) == group


# ---------- stem building ----------

def test_build_stems_aligns_pads_and_sums(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    # different lengths, a mono track and a 48 kHz track: all must line up at 0
    sf.write(src / "kick.wav", _tone(3.0, 60), SR)
    sf.write(src / "snare.wav", _tone(2.0, 200), SR)
    sf.write(src / "bass.wav", _tone(2.5, 80, channels=1), SR)
    sf.write(src / "vox.wav", _tone(3.0, 440, sr=48000), 48000)
    tracks = [(src / "kick.wav", "drums"), (src / "snare.wav", "drums"), (src / "bass.wav", "bass"), (src / "vox.wav", "vocals")]
    stems = multitrack.build_stems(tracks, tmp_path / "work", tmp_path / "stems", tmp_path / "mix.flac", lambda f: None)
    assert set(stems) == {"drums", "bass", "vocals"}
    lengths = {g: sf.info(str(p)).frames for g, p in stems.items()}
    assert set(lengths.values()) == {3 * SR}  # padded to the longest track
    drums, _ = sf.read(stems["drums"])
    expected = _tone(3.0, 60) + np.pad(_tone(2.0, 200), ((0, SR), (0, 0)))
    assert np.max(np.abs(drums - expected)) < 1e-3  # summed and aligned sample-exactly
    mix, _ = sf.read(tmp_path / "mix.flac")
    total = sum(sf.read(p)[0] for p in stems.values())
    assert np.max(np.abs(mix - total)) < 1e-4  # mix == sum of stems
    assert not any((tmp_path / "work").glob("*.wav"))  # temp files cleaned


# ---------- API ----------

def test_multitrack_import_api(client):
    files = [
        ("files", ("Kick.wav", _wav_bytes(_tone(2, 60)), "audio/wav")),
        ("files", ("Lead Vox.wav", _wav_bytes(_tone(2, 440)), "audio/wav")),
    ]
    r = client.post("/api/multitracks", files=files,
                    data={"groups": json.dumps(["drums", "vocals"]), "title": "Demo", "artist": "Banda"})
    assert r.status_code == 201, r.text
    song = r.json()["song"]
    assert song["model"] == "multitrack" and song["artist"] == "Banda" and song["status"] == "queued"
    tracks = client.get(f"/api/songs/{song['id']}/tracks").json()
    assert [(t["name"], t["group"]) for t in tracks] == [("Kick.wav", "drums"), ("Lead Vox.wav", "vocals")]
    # same files again (other order) = duplicate
    again = client.post("/api/multitracks", files=list(reversed(files)),
                        data={"groups": json.dumps(["vocals", "drums"]), "title": "X"})
    assert again.json()["duplicate"] is True and again.json()["song"]["id"] == song["id"]


def test_multitrack_import_validation(client):
    f = [("files", ("a.wav", _wav_bytes(_tone(1, 100)), "audio/wav"))]
    assert client.post("/api/multitracks", files=f, data={"groups": '["nope"]', "title": "t"}).status_code == 400
    assert client.post("/api/multitracks", files=f, data={"groups": '[]', "title": "t"}).status_code == 400
    assert client.post("/api/multitracks", files=f, data={"groups": '["drums"]', "title": " "}).status_code == 422
    vid = [("files", ("clip.mp4", b"x" * 100, "video/mp4"))]
    assert client.post("/api/multitracks", files=vid, data={"groups": '["drums"]', "title": "t"}).status_code == 415


def test_classify_endpoint(client):
    r = client.post("/api/multitracks/classify", json={"names": ["Snare.wav", "Piano.wav"]})
    assert [x["group"] for x in r.json()] == ["drums", "piano"]


def test_settings_and_search_requires_contact(client):
    assert client.put("/api/settings", json={"musicbrainz_contact": "not valid"}).status_code == 422
    assert client.put("/api/settings", json={"musicbrainz_contact": ""}).status_code == 200
    r = client.get("/api/search/recordings", params={"title": "Even Flow"})
    assert r.status_code == 503 and "contato" in r.json()["detail"]
    assert client.put("/api/settings", json={"musicbrainz_contact": "https://example.org"}).json()["musicbrainz_contact"] == "https://example.org"
    client.put("/api/settings", json={"musicbrainz_contact": ""})


def test_providers_listed(client):
    ids = [p["id"] for p in client.get("/api/providers").json()]
    assert "cambridge-mt" in ids and "own" in ids


# ---------- MusicBrainz parsing (no network) ----------

def test_query_building_escapes_lucene():
    q = musicbrainz.build_query(title='AC/DC "live"', artist="Guns N' Roses")
    assert q == 'recording:"AC\/DC \\"live\\"" AND artist:"Guns N\' Roses"'
    assert musicbrainz.build_query() == ""


def test_parse_recordings():
    payload = {"recordings": [
        {"id": "r1", "title": "Even Flow", "length": 293000, "score": 100,
         "artist-credit": [{"name": "Pearl Jam", "joinphrase": ""}],
         "releases": [
             {"title": "Greatest Hits", "status": "Official", "date": "2004", "release-group": {"primary-type": "Compilation"}},
             {"title": "Ten", "status": "Official", "date": "1991-08-27", "release-group": {"primary-type": "Album"}},
         ]},
        {"id": "r2", "title": "Even Flow", "artist-credit": [{"name": "Pearl Jam"}],
         "releases": [{"title": "Ten", "status": "Official", "date": "1991", "release-group": {"primary-type": "Album"}}]},
    ]}
    res = musicbrainz.parse(payload)
    assert len(res) == 1  # duplicate (title, artist, album) collapsed
    r = res[0]
    assert (r["title"], r["artist"], r["album"], r["year"], r["duration"]) == ("Even Flow", "Pearl Jam", "Ten", "1991", 293.0)
