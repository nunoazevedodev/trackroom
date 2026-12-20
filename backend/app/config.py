"""Central configuration: paths, limits and supported formats."""
from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("TRACKROOM_DATA", ROOT_DIR / "data"))
SONGS_DIR = DATA_DIR / "songs"
DB_PATH = DATA_DIR / "library.sqlite3"
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"

# Audio and video containers that FFmpeg can decode. Validation is done by
# extension first and then by actually probing the file with FFmpeg.
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".aif", ".aiff", ".wma"}
VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".wmv", ".flv"}
ALLOWED_EXTS = AUDIO_EXTS | VIDEO_EXTS

MAX_UPLOAD_BYTES = 2 * 1024**3  # 2 GB
MAX_DURATION_SECONDS = 60 * 60  # 1 hour

# Internal processing format (Demucs models are trained at 44.1 kHz stereo).
PROC_SAMPLE_RATE = 44100

# Separation models offered to the user. All are Demucs v4 (MIT licensed).
MODELS: dict[str, dict] = {
    "htdemucs_ft": {
        "label": "Alta qualidade (4 faixas)",
        "description": "Hybrid Transformer Demucs fine-tuned (4 modelos especialistas). Melhor qualidade, um pouco mais lento.",
        "stems": ["vocals", "drums", "bass", "other"],
    },
    "htdemucs": {
        "label": "Rápido (4 faixas)",
        "description": "Hybrid Transformer Demucs. Boa qualidade, mais rápido.",
        "stems": ["vocals", "drums", "bass", "other"],
    },
    "htdemucs_6s": {
        "label": "6 faixas (guitarra e piano)",
        "description": "Demucs 6 fontes: adiciona guitarra e piano. Piano tem qualidade limitada.",
        "stems": ["vocals", "drums", "bass", "guitar", "piano", "other"],
    },
}
# Composite: every stem comes from the model that separates it best.
MODELS["guitar_hq"] = {
    "label": "Com guitarra, alta qualidade (6 faixas)",
    "description": (
        "Vocal, bateria e baixo do htdemucs_ft; guitarra, piano e outros do htdemucs_6s. "
        "Mais lento (5 redes). Guitarra base e solo saem na mesma faixa: não há modelo aberto confiável para separá-las."
    ),
    "stems": ["vocals", "drums", "bass", "guitar", "piano", "other"],
    "parts": [("htdemucs_ft", ["vocals", "drums", "bass"]), ("htdemucs_6s", ["guitar", "piano", "other"])],
}

# The one pipeline offered for new imports: best network per stem, guitar split into
# rhythm and lead (app/guitar_split.py), piano folded into "other". The models above
# stay valid for songs that were separated with them.
MODELS["full6"] = {
    "label": "Máxima qualidade (6 faixas)",
    "description": (
        "Guitarra base, guitarra solo, vocal, bateria, baixo e outros. Vocal, bateria e baixo do htdemucs_ft; "
        "guitarra do htdemucs_6s, dividida em base e solo por um modelo Mel-Band RoFormer."
    ),
    "stems": ["guitar_rhythm", "guitar_lead", "vocals", "drums", "bass", "other"],
    "parts": [("htdemucs_ft", ["vocals", "drums", "bass"]), ("htdemucs_6s", ["guitar", "piano", "other"])],
    "post": ["merge_piano_into_other", "split_guitar"],
}
# New engine (validated against full6 in tools/eval_separation.py): guitar, piano and
# "other" from BS-RoFormer SW (guitar SDR 9.05 on MVSep vs. the weaker htdemucs_6s guitar),
# vocals/drums/bass still from htdemucs_ft, and the lead/rhythm split refined with joint masks.
MODELS["full6_sw"] = {
    "label": "Máxima qualidade (6 faixas)",
    "description": (
        "Guitarra base, guitarra solo, vocal, bateria, baixo e outros. Vocal, bateria e baixo do htdemucs_ft; "
        "guitarra, piano e outros do BS-RoFormer SW; guitarra dividida em base e solo (Mel-Band RoFormer) "
        "com refinamento conjunto por máscaras."
    ),
    "stems": ["guitar_rhythm", "guitar_lead", "vocals", "drums", "bass", "other"],
    "parts": [("htdemucs_ft", ["vocals", "drums", "bass"])],
    "roformer_sw": ["guitar", "piano", "other"],
    "post": ["merge_piano_into_other", "split_guitar_refined"],
}
OFFERED_MODELS = ["full6_sw"]
DEFAULT_MODEL = "full6_sw"

for d in (DATA_DIR, SONGS_DIR):
    d.mkdir(parents=True, exist_ok=True)
