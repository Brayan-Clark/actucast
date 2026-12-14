"""Worker MeloTTS : tourne dans .venv-melo (Python 3.10), piloté par main.py via stdin/stdout.

Protocole : une requête JSON par ligne {"text": ..., "out": "/chemin.wav", "speed": 1.0}
            réponse "OK" ou "ERR <message>" sur une ligne.
"""
import json
import os
import sys
import warnings

warnings.filterwarnings("ignore")
proto = os.fdopen(os.dup(sys.stdout.fileno()), "w", buffering=1)
os.dup2(sys.stderr.fileno(), sys.stdout.fileno())  # tout le bruit des librairies part sur stderr

from melo.api import TTS  # noqa: E402

model = TTS(language="FR", device="cpu")
speaker = model.hps.data.spk2id["FR"]
proto.write("READY\n")

for line in sys.stdin:
    try:
        req = json.loads(line)
        model.tts_to_file(req["text"], speaker, req["out"], speed=req.get("speed", 1.0), quiet=True)
        proto.write("OK\n")
    except Exception as e:  # noqa: BLE001
        proto.write(f"ERR {e!r}\n".replace("\n", " ").strip() + "\n")
