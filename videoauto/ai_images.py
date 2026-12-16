"""Images générées par IA pour les slides sans image (option, via le CLI `gemini-api` déjà configuré).

Payant côté Google : n'est utilisé que si le slide a un "image_prompt" et que l'option ai_images est activée.
Les images sont mises en cache (même prompt = pas de nouvelle génération).
"""
import hashlib
import re
import os
import shutil
import subprocess

from .paths import CACHE_DIR

AI_CACHE = os.path.join(CACHE_DIR, "ai_images")


class QuotaError(RuntimeError):
    """La clé n'a pas le droit de générer des images (offre gratuite, crédit épuisé) : inutile de réessayer."""


def explain(err):
    """Message clair à partir de la sortie de gemini-api."""
    if "limit: 0" in err or "Paid API key" in err:
        return ("ta clé Gemini est en offre gratuite, et Google n'y autorise aucune image (0 par jour). "
                "Active la facturation sur aistudio.google.com/spend")
    if "429" in err or "rate_limit" in err:
        return "quota d'images Gemini atteint pour aujourd'hui"
    if "auth" in err.lower() or "API key" in err:
        return "clé Gemini absente ou refusée (gemini-api configure --api-key …)"
    m = re.search(r"Error[^\n]*", err)
    return (m.group(0) if m else err.strip())[-300:]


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
        err = (r.stderr or "") + (r.stdout or "")
        cls = QuotaError if ("429" in err or "limit: 0" in err or "Paid API key" in err) else RuntimeError
        raise cls(explain(err))
    return path
