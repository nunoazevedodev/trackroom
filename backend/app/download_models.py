"""Download all separation model weights (run once during setup)."""
from demucs.pretrained import get_model

from .config import MODELS

for name, spec in MODELS.items():
    if spec.get("parts"):  # composite: built from the models below
        continue
    print(f"Baixando/verificando modelo {name}...", flush=True)
    get_model(name)
print("Modelos prontos.")
