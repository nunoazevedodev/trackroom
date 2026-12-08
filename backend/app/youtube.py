"""Download the audio track of a single YouTube video (yt-dlp) for import.

Only single videos on youtube.com / youtu.be / music.youtube.com are accepted
(no playlists, channels or other sites). The best audio stream is saved as-is
(m4a/webm/opus); ffmpeg decodes it later like any imported file.
"""
from __future__ import annotations

import re
import urllib.parse
from pathlib import Path

from . import audio_io, config

HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtu.be"}
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


class YouTubeError(Exception):
    """User-facing error message."""


def video_id(url: str) -> str:
    """Extract the 11-character video id, or raise YouTubeError."""
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    u = urllib.parse.urlparse(url)
    host = (u.hostname or "").lower()
    if host not in HOSTS:
        raise YouTubeError("Cole um link do YouTube (youtube.com ou youtu.be).")
    vid = None
    if host.endswith("youtu.be"):
        vid = u.path.strip("/").split("/")[0]
    elif u.path == "/watch":
        vid = urllib.parse.parse_qs(u.query).get("v", [None])[0]
    else:
        m = re.match(r"^/(shorts|embed|live|v)/([^/?#]+)", u.path)
        vid = m.group(2) if m else None
    if not vid or not VIDEO_ID.match(vid):
        raise YouTubeError("Esse link não é de um vídeo do YouTube (playlists e canais não são aceitos).")
    return vid


def download(url: str, dest_dir: Path) -> tuple[Path, dict]:
    """Download the best audio of the video into dest_dir. Returns (file, info)."""
    import yt_dlp  # heavy import, only when used

    vid = video_id(url)
    max_s = config.MAX_DURATION_SECONDS

    def too_long(info: dict, *, incomplete: bool) -> str | None:
        d = info.get("duration")
        if d and d > max_s:
            return "Vídeo com mais de 1 hora não é suportado."
        if info.get("is_live"):
            return "Transmissões ao vivo não são suportadas."
        return None

    opts = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(dest_dir / "original.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "match_filter": too_long,
        "ffmpeg_location": audio_io.FFMPEG,
        "max_filesize": config.MAX_UPLOAD_BYTES,
        "retries": 3,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=True)
    except yt_dlp.utils.DownloadError as exc:
        msg = str(exc)
        if "Private video" in msg or "Sign in" in msg:
            raise YouTubeError("O YouTube não permite baixar esse vídeo (privado, com restrição de idade ou login).") from exc
        if "unavailable" in msg.lower():
            raise YouTubeError("Vídeo indisponível.") from exc
        raise YouTubeError("Não consegui baixar o áudio desse vídeo. Confira o link e a internet.") from exc
    if not info:
        raise YouTubeError("Não consegui ler esse vídeo.")
    reason = too_long(info, incomplete=False)
    if reason:
        raise YouTubeError(reason)
    files = [p for p in dest_dir.glob("original.*") if p.suffix not in (".part", ".ytdl")]
    if not files:
        raise YouTubeError("O download terminou sem arquivo de áudio.")
    return files[0], info
