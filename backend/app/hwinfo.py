"""Print hardware info as JSON (run as a subprocess so the API process never loads torch)."""
import json

from .hardware import detect

print(json.dumps(detect()))
