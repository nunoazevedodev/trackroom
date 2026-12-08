"""Waveform peaks and saved loops (timeline backend)."""
import numpy as np
import soundfile as sf

from app import waveform


def test_peaks_shape_and_values(tmp_path):
    sr = 44100
    t = np.arange(sr * 2) / sr
    left = 0.5 * np.sin(2 * np.pi * 220 * t)
    left[sr:] = 0  # second half silent
    p = tmp_path / "x.flac"
    sf.write(p, np.stack([left, left], 1), sr, subtype="PCM_24")
    data = np.frombuffer(waveform.compute_peaks(p), np.int8).reshape(-1, 2)
    assert len(data) == 2 * waveform.PEAKS_PER_SECOND
    first, second = data[: len(data) // 2], data[len(data) // 2 + 1 :]
    assert abs(first[:, 1].max() - 64) <= 2 and abs(first[:, 0].min() + 64) <= 2  # ±0.5 → ±64
    assert np.abs(second).max() == 0
    # cache is reused
    assert waveform.get_or_create(p) == waveform.get_or_create(p)
    assert waveform.peaks_path(p).exists()


def _song(client, wav_bytes):
    r = client.post("/api/songs", files={"file": ("l.wav", wav_bytes(seconds=10), "audio/wav")}, data={"model": "htdemucs"})
    return r.json()["song"]["id"]


def test_loops_crud_and_validation(client, wav_bytes):
    sid = _song(client, wav_bytes)
    r = client.post(f"/api/songs/{sid}/loops", json={"name": "Refrão", "start": 2.0, "end": 5.5})
    assert r.status_code == 201, r.text
    loop = r.json()
    assert (loop["name"], loop["start"], loop["end"]) == ("Refrão", 2.0, 5.5)
    client.post(f"/api/songs/{sid}/loops", json={"name": "Intro", "start": 0, "end": 1})
    assert [x["name"] for x in client.get(f"/api/songs/{sid}/loops").json()] == ["Intro", "Refrão"]  # ordered by start
    # invalid ranges
    assert client.post(f"/api/songs/{sid}/loops", json={"name": "x", "start": 3, "end": 2}).status_code == 422
    assert client.post(f"/api/songs/{sid}/loops", json={"name": "x", "start": 0, "end": 60}).status_code == 422
    # update
    upd = client.patch(f"/api/songs/{sid}/loops/{loop['id']}", json={"name": "Solo", "end": 6}).json()
    assert (upd["name"], upd["start"], upd["end"]) == ("Solo", 2.0, 6.0)
    assert client.patch(f"/api/songs/{sid}/loops/{loop['id']}", json={"start": 7}).status_code == 422
    # delete
    assert client.delete(f"/api/songs/{sid}/loops/{loop['id']}").status_code == 204
    assert len(client.get(f"/api/songs/{sid}/loops").json()) == 1
    # deleting the song removes its loops
    client.delete(f"/api/songs/{sid}")
    assert client.get(f"/api/songs/{sid}/loops").status_code == 404


def test_loop_state_persists(client, wav_bytes):
    sid = _song(client, wav_bytes)
    st = {"loop_start": 1.0, "loop_end": 3.0, "loop_enabled": True, "zoom": 120, "follow": False}
    assert client.put(f"/api/songs/{sid}/state", json=st).status_code == 200
    got = client.get(f"/api/songs/{sid}").json()["mixer_state"]
    assert got["loop_enabled"] is True and got["zoom"] == 120 and got["follow"] is False


def test_peaks_endpoint_requires_existing_stem(client, wav_bytes):
    sid = _song(client, wav_bytes)
    assert client.get(f"/api/songs/{sid}/peaks/vocals").status_code == 404


def test_speed_and_transpose_state(client, wav_bytes):
    sid = _song(client, wav_bytes)
    ok = client.put(f"/api/songs/{sid}/state", json={"speed": 0.75, "transpose": -3, "metronome_bpm": 92.5})
    assert ok.status_code == 200
    got = client.get(f"/api/songs/{sid}").json()["mixer_state"]
    assert (got["speed"], got["transpose"], got["metronome_bpm"]) == (0.75, -3, 92.5)
    for bad in ({"speed": 0.2}, {"speed": 2}, {"transpose": 13}, {"transpose": 1.5}):
        assert client.put(f"/api/songs/{sid}/state", json=bad).status_code == 422, bad


def test_composite_guitar_plan_takes_each_stem_from_one_network():
    """guitar_hq = vocals/drums/bass from htdemucs_ft specialists + guitar/piano/other from htdemucs_6s."""
    from app.config import MODELS
    from app.separation import model_plan

    plan = model_plan("guitar_hq")
    assert len(plan) == 5  # 4 ft specialists + 1 six-stem network
    ft, six = plan[:4], plan[4]
    assert all(allowed == {"vocals", "drums", "bass"} for _, _, allowed in ft)
    assert six[2] == {"guitar", "piano", "other"}
    assert set(MODELS["guitar_hq"]["stems"]) == {"vocals", "drums", "bass", "guitar", "piano", "other"}
    # plain models keep their own plan
    assert len(model_plan("htdemucs")) == 1 and model_plan("htdemucs")[0][2] is None
