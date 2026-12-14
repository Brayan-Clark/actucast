"""Images générées par IA pour les slides sans image (option, via le CLI `gemini-api` déjà configuré).

Payant côté Google : n'est utilisé que si le slide a un "image_prompt" et que l'option ai_images est activée.
Les images sont mises en cache (même prompt = pas de nouvelle génération).
"""
import hashlib
import os
import shutil
import subprocess

from .paths import CACHE_DIR

AI_CACHE = os.path.join(CACHE_DIR, "ai_images")


def available():
    return shutil.which("gemini-api") is not None


def generate(prompt, aspect="16:9", model=None, log=print):
    key = hashlib.sha256(f"{model}|{aspect}|{prompt}".encode()).hexdigest()[:24]
    os.makedirs(AI_CACHE, exist_ok=True)
    for f in os.listdir(AI_CACHE):
        if f.startswith(key):
            return os.path.join(AI_CACHE, f)
    cmd = ["gemini-api", "image", prompt, "--aspect-ratio", aspect, "--out", os.path.join(AI_CACHE, key + ".png")]
    if model:
        cmd += ["-m", model]
    log(f"   🖼  image IA : {prompt[:60]}...")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    path = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    if r.returncode != 0 or not os.path.exists(path):
        raise RuntimeError(f"gemini-api : {(r.stderr or r.stdout).strip()[-300:]}")
    return path
