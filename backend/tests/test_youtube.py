"""YouTube import: link validation and the import endpoint (download mocked: no network)."""
import shutil

import numpy as np
import pytest
import soundfile as sf

from app import main, youtube


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ?si=abc",
    "youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&index=2",
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ&feature=share",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ",
    "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
])
def test_video_id_accepts_video_links(url):
    assert youtube.video_id(url) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", [
    "https://vimeo.com/123", "https://www.youtube.com/playlist?list=PL123", "https://www.youtube.com/@canal",
    "https://evil.com/watch?v=dQw4w9WgXcQ", "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ", "nada",
])
def test_video_id_rejects_other_links(url):
    with pytest.raises(youtube.YouTubeError):
        youtube.video_id(url)


def test_import_youtube_queues_song_with_given_names(client, tmp_path, monkeypatch):
    wav = tmp_path / "a.wav"
    t = np.arange(44100 * 2) / 44100
    sf.write(wav, np.stack([np.sin(2 * np.pi * 333 * t)] * 2, 1) * 0.3, 44100)

    def fake_download(url, dest):
        out = dest / "original.wav"
        shutil.copy(wav, out)
        return out, {"id": "dQw4w9WgXcQ", "title": "Banda - Musica (Official Video)"}

    monkeypatch.setattr(main.youtube, "download", fake_download)
    r = client.post("/api/import/youtube", json={"url": "https://youtu.be/dQw4w9WgXcQ", "title": "Plush", "artist": "Stone Temple Pilots"})
    assert r.status_code == 201, r.text
    song = r.json()["song"]
    assert (song["title"], song["artist"], song["status"]) == ("Plush", "Stone Temple Pilots", "queued")
    assert song["id"] in client.queued
    # Same audio again -> duplicate, nothing new queued.
    again = client.post("/api/import/youtube", json={"url": "https://youtu.be/dQw4w9WgXcQ"})
    assert again.json()["duplicate"] is True
    bad = client.post("/api/import/youtube", json={"url": "https://vimeo.com/1"})
    assert bad.status_code == 422
