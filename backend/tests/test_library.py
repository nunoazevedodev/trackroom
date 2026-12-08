"""API tests for the library: import validation, duplicates, metadata, folders, search, state."""


def _import(client, data: bytes, name="song.wav", model="htdemucs"):
    return client.post("/api/songs", files={"file": (name, data, "audio/wav")}, data={"model": model})


def test_import_creates_queued_project(client, wav_bytes):
    r = _import(client, wav_bytes(), "Minha Música.wav")
    assert r.status_code == 201, r.text
    song = r.json()["song"]
    assert song["status"] == "queued"
    assert song["title"] == "Minha Música"
    assert abs(song["duration"] - 2.0) < 0.1
    assert song["id"] in client.queued


def test_duplicate_returns_existing_project(client, wav_bytes):
    data = wav_bytes()
    first = _import(client, data, "a.wav").json()["song"]
    client.patch(f"/api/songs/{first['id']}", json={"title": "Renomeada"})
    again = _import(client, data, "copia.wav")
    assert again.json()["duplicate"] is True
    assert again.json()["song"]["id"] == first["id"]
    assert again.json()["song"]["title"] == "Renomeada"  # user edits preserved


def test_rejects_unsupported_extension(client):
    r = client.post("/api/songs", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 415


def test_rejects_corrupt_audio(client):
    r = client.post("/api/songs", files={"file": ("bad.mp3", b"not really audio" * 100, "audio/mpeg")})
    assert r.status_code == 422


def test_rejects_unknown_model(client, wav_bytes):
    assert _import(client, wav_bytes(), model="nope").status_code == 400


def test_metadata_patch_and_search(client, wav_bytes):
    sid = _import(client, wav_bytes(), "x.wav").json()["song"]["id"]
    r = client.patch(f"/api/songs/{sid}", json={"artist": "Pearl Jam", "album": "Ten", "pinned": True})
    assert r.status_code == 200
    s = r.json()
    assert (s["artist"], s["album"], s["pinned"]) == ("Pearl Jam", "Ten", True)
    assert any(x["id"] == sid for x in client.get("/api/songs", params={"q": "pearl"}).json())
    assert any(x["id"] == sid for x in client.get("/api/songs", params={"q": "TEN"}).json())
    assert not any(x["id"] == sid for x in client.get("/api/songs", params={"q": "zzz"}).json())
    # pinned songs come first
    assert client.get("/api/songs").json()[0]["id"] == sid
    # clearing a field
    assert client.patch(f"/api/songs/{sid}", json={"artist": ""}).json()["artist"] is None
    assert client.patch(f"/api/songs/{sid}", json={"title": "  "}).status_code == 422


def test_folders_lifecycle(client, wav_bytes):
    sid = _import(client, wav_bytes(), "f.wav").json()["song"]["id"]
    folder = client.post("/api/folders", json={"name": "Ensaios"}).json()
    assert client.patch(f"/api/songs/{sid}", json={"folder_id": folder["id"]}).json()["folder_id"] == folder["id"]
    inside = client.get("/api/songs", params={"folder": folder["id"]}).json()
    assert [s["id"] for s in inside] == [sid]
    assert client.patch(f"/api/folders/{folder['id']}", json={"name": "Show"}).json()["name"] == "Show"
    assert client.patch(f"/api/songs/{sid}", json={"folder_id": "missing"}).status_code == 404
    # deleting a folder keeps its songs
    assert client.delete(f"/api/folders/{folder['id']}").status_code == 204
    assert client.get(f"/api/songs/{sid}").json()["folder_id"] is None


def test_mixer_state_persists(client, wav_bytes):
    sid = _import(client, wav_bytes(), "m.wav").json()["song"]["id"]
    state = {"volumes": {"drums": 0.2}, "muted": {"bass": True}, "solo": {}, "master": 0.8,
             "metronome_bpm": 98.5, "metronome_volume": 0.4, "position": 12.5}
    assert client.put(f"/api/songs/{sid}/state", json=state).status_code == 200
    got = client.get(f"/api/songs/{sid}").json()["mixer_state"]
    assert got["volumes"]["drums"] == 0.2 and got["muted"]["bass"] is True and got["position"] == 12.5
    assert client.put(f"/api/songs/{sid}/state", json={**state, "master": 9}).status_code == 422


def test_delete_removes_files(client, wav_bytes):
    from app import storage

    sid = _import(client, wav_bytes(), "d.wav").json()["song"]["id"]
    assert storage.song_dir(sid).exists()
    assert client.delete(f"/api/songs/{sid}").status_code == 204
    assert not storage.song_dir(sid).exists()
    assert client.get(f"/api/songs/{sid}").status_code == 404


def test_frontend_cache_headers(client):
    from app import config

    if not (config.FRONTEND_DIST / "index.html").exists():
        import pytest
        pytest.skip("frontend not built")
    r = client.get("/")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    asset = next((config.FRONTEND_DIST / "assets").glob("*.js")).name
    assert "immutable" in client.get(f"/assets/{asset}").headers["cache-control"]


def test_playlists_membership_and_order(client, wav_bytes):
    a = _import(client, wav_bytes(), "a.wav").json()["song"]["id"]
    b = _import(client, wav_bytes(), "b.wav").json()["song"]["id"]
    pl = client.post("/api/playlists", json={"name": "Set"}).json()
    assert pl["song_ids"] == []
    # add both, then reorder (b above a)
    assert client.put(f"/api/playlists/{pl['id']}/items", json={"ids": [a, b]}).json()["song_ids"] == [a, b]
    assert client.put(f"/api/playlists/{pl['id']}/items", json={"ids": [b, a, b]}).json()["song_ids"] == [b, a]
    # a song can be in several playlists and stays in the library
    pl2 = client.post("/api/playlists", json={"name": "Outra"}).json()
    client.put(f"/api/playlists/{pl2['id']}/items", json={"ids": [a]})
    lists = {p["name"]: p["song_ids"] for p in client.get("/api/playlists").json()}
    assert lists["Set"] == [b, a] and lists["Outra"] == [a]
    assert {a, b} <= {s["id"] for s in client.get("/api/songs").json()}
    # unknown song rejected; deleting a song removes it from playlists
    assert client.put(f"/api/playlists/{pl['id']}/items", json={"ids": ["nope"]}).status_code == 404
    client.delete(f"/api/songs/{a}")
    assert {p["name"]: p["song_ids"] for p in client.get("/api/playlists").json()}["Set"] == [b]
    # deleting the playlist keeps the song
    assert client.delete(f"/api/playlists/{pl['id']}").status_code == 204
    assert client.get(f"/api/songs/{b}").status_code == 200


def test_library_manual_order(client, wav_bytes):
    a = _import(client, wav_bytes(), "o1.wav").json()["song"]["id"]
    b = _import(client, wav_bytes(), "o2.wav").json()["song"]["id"]
    ids = [s["id"] for s in client.get("/api/songs").json() if not s["pinned"]]
    assert ids.index(b) < ids.index(a)  # newest first by default
    rest = [i for i in ids if i not in (a, b)]
    client.put("/api/library/order", json={"ids": [a, b, *rest]})
    ids = [s["id"] for s in client.get("/api/songs").json() if not s["pinned"]]
    assert ids.index(a) < ids.index(b)
