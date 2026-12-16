"""Images générées par IA pour les slides sans image.

Plusieurs fournisseurs, essayés dans l'ordre (config.json → "image_gen") :
- pollinations : gratuit, sans inscription (1 image toutes les 45 s ; clé POLLINATIONS_API_KEY facultative) ;
- gemini       : via le CLI `gemini-api` (demande la facturation Google, l'offre gratuite donne 0 image) ;
- openai       : API Images (OPENAI_API_KEY, payant) ;
- xai          : Grok Imagine (XAI_API_KEY, payant).
Les images sont mises en cache : même prompt + même fournisseur = pas de nouvelle génération.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

from .paths import CACHE_DIR, CONFIG_FILE

AI_CACHE = os.path.join(CACHE_DIR, "ai_images")
USER_AGENT = "Actucast/1.0 (+https://github.com/Brayan-Clark/actucast)"

PROVIDERS = {
    "pollinations": {"label": "Pollinations (gratuit, sans inscription)", "key_env": "POLLINATIONS_API_KEY",
                     "key_optional": True, "model": "", "cost": "gratuit : 1 image toutes les 45 s, qualité moyenne, petit "
                     "filigrane (une clé gratuite l'enlève)", "signup": "https://enter.pollinations.ai"},
    "gemini": {"label": "Gemini (CLI gemini-api)", "key_env": None, "model": "",
               "cost": "payant : la clé gratuite de Google ne donne aucune image", "signup": "https://aistudio.google.com/spend"},
    "openai": {"label": "OpenAI (gpt-image)", "key_env": "OPENAI_API_KEY", "model": "gpt-image-1",
               "base_url": "https://api.openai.com/v1", "cost": "payant", "signup": "https://platform.openai.com/api-keys"},
    "xai": {"label": "Grok Imagine (xAI)", "key_env": "XAI_API_KEY", "model": "",
            "base_url": "https://api.x.ai/v1", "cost": "payant (crédits xAI)", "signup": "https://console.x.ai"},
}
DEFAULT_ORDER = ["pollinations", "gemini", "openai", "xai"]
SIZES = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1024, 1024)}


class QuotaError(RuntimeError):
    """Refus lié au compte (offre gratuite, crédit, limite) : on passe au fournisseur suivant."""


def _env():
    from .llm import _load_env
    _load_env()


def settings(cfg=None):
    if cfg is None:
        try:
            cfg = json.load(open(CONFIG_FILE, encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
    g = cfg.get("image_gen") or {}
    order = [n for n in g.get("order", []) if n in PROVIDERS] + [n for n in DEFAULT_ORDER if n not in g.get("order", [])]
    return {"order": order, "off": set(g.get("off", ["gemini", "openai", "xai"])), "models": g.get("models", {})}


def check(name):
    """(prêt ?, raison)"""
    p = PROVIDERS[name]
    if name == "gemini":
        return (True, "") if shutil.which("gemini-api") else (False, "CLI gemini-api absent")
    if p["key_env"] and not p.get("key_optional") and not os.environ.get(p["key_env"]):
        return False, f"pas de clé ({p['key_env']})"
    if name == "xai" and not settings()["models"].get("xai"):
        return False, "choisis un modèle"
    return True, ""


def status(cfg=None):
    _env()
    st = settings(cfg)
    out = []
    for n in st["order"]:
        p = PROVIDERS[n]
        ok, why = check(n)
        out.append({"name": n, "label": p["label"], "cost": p["cost"], "signup": p["signup"], "key_env": p["key_env"],
                    "key_optional": bool(p.get("key_optional")), "has_key": bool(p["key_env"] and os.environ.get(p["key_env"])),
                    "model": st["models"].get(n) or p["model"], "enabled": n not in st["off"], "available": ok,
                    "reason": why})
    return out


def available(cfg=None):
    return any(w["enabled"] and w["available"] for w in status(cfg))


def explain_gemini(err):
    if "limit: 0" in err or "Paid API key" in err:
        return ("ta clé Gemini est en offre gratuite, et Google n'y autorise aucune image. "
                "Active la facturation sur aistudio.google.com/spend")
    if "429" in err or "rate_limit" in err:
        return "quota d'images Gemini atteint pour aujourd'hui"
    if "auth" in err.lower() or "API key" in err:
        return "clé Gemini absente ou refusée (gemini-api configure --api-key …)"
    m = re.search(r"Error[^\n]*", err)
    return (m.group(0) if m else err.strip())[-300:]


def _gemini(prompt, aspect, model, dest):
    cmd = ["gemini-api", "image", prompt, "--aspect-ratio", aspect, "--out", dest]
    if model:
        cmd += ["-m", model]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    path = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    if r.returncode != 0 or not os.path.exists(path):
        err = (r.stderr or "") + (r.stdout or "")
        cls = QuotaError if ("429" in err or "limit: 0" in err or "Paid API key" in err) else RuntimeError
        raise cls(explain_gemini(err))
    return path


def _http(req, timeout=180):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            err = json.loads(body).get("error", body)
            msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
        except ValueError:
            msg = body
        cls = QuotaError if e.code in (401, 402, 403, 429) else RuntimeError
        raise cls(f"{e.code} : {msg[:250]}") from e


def _pollinations(prompt, aspect, model, dest, seed, log):
    W, H = SIZES.get(aspect, SIZES["16:9"])
    key = os.environ.get("POLLINATIONS_API_KEY")
    q = {"width": W, "height": H, "nologo": "true", "private": "true", "seed": seed, "referrer": "actucast"}
    if model:
        q["model"] = model
    path = urllib.parse.quote(prompt[:900], safe="")
    url = (f"https://gen.pollinations.ai/image/{path}?" if key else f"https://image.pollinations.ai/prompt/{path}?") \
        + urllib.parse.urlencode(q)
    headers = {"User-Agent": USER_AGENT, **({"Authorization": f"Bearer {key}"} if key else {})}
    for attempt in range(3):
        try:
            data, ctype = _http(urllib.request.Request(url, headers=headers))
        except QuotaError as e:
            m = re.search(r"Retry after (\d+)\s*s", str(e))
            if m and attempt < 2 and int(m.group(1)) <= 60:  # limite gratuite : on attend son tour
                log(f"   ⏳ Pollinations : attente {int(m.group(1)) + 1} s (offre gratuite, 1 image / 45 s)")
                time.sleep(int(m.group(1)) + 1)
                continue
            raise
        if not ctype.startswith("image/"):
            raise RuntimeError(f"réponse inattendue : {data[:200]!r}")
        open(dest, "wb").write(data)
        return dest
    raise QuotaError("limite gratuite de Pollinations")


def _openai_images(name, prompt, aspect, model, dest):
    p = PROVIDERS[name]
    body = {"model": model, "prompt": prompt, "n": 1}
    if name == "openai":
        body["size"] = {"16:9": "1536x1024", "9:16": "1024x1536"}.get(aspect, "1024x1024")
    else:
        body["response_format"] = "b64_json"
        body["aspect_ratio"] = aspect
    req = urllib.request.Request(p["base_url"] + "/images/generations", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                                          "Authorization": f"Bearer {os.environ.get(p['key_env'], '')}"})
    data, _ = _http(req, timeout=300)
    item = json.loads(data)["data"][0]
    if item.get("b64_json"):
        open(dest, "wb").write(base64.b64decode(item["b64_json"]))
    else:
        raw, _ = _http(urllib.request.Request(item["url"], headers={"User-Agent": USER_AGENT}))
        open(dest, "wb").write(raw)
    return dest


def generate(prompt, aspect="16:9", model=None, log=print, provider=None, seed=None, fresh=False):
    """Renvoie (chemin, nom du fournisseur). Essaie les fournisseurs actifs dans l'ordre (ou seulement `provider`)."""
    _env()
    st = settings()
    names = [provider] if provider else [n for n in st["order"] if n not in st["off"]]
    os.makedirs(AI_CACHE, exist_ok=True)
    errors = []
    for n in names:
        ok, why = check(n)
        if not ok:
            errors.append(f"{PROVIDERS[n]['label'].split(' (')[0]} : {why}")
            continue
        mdl = (model if n == "gemini" else None) or st["models"].get(n) or PROVIDERS[n]["model"]
        s = seed if seed is not None else 0
        key = hashlib.sha256(f"{n}|{mdl}|{aspect}|{s}|{prompt}".encode()).hexdigest()[:24]
        if not fresh:
            for f in os.listdir(AI_CACHE):
                if f.startswith(key):
                    return os.path.join(AI_CACHE, f), n
        dest = os.path.join(AI_CACHE, key + (".png" if n != "pollinations" else ".jpg"))
        log(f"   🖼  image IA ({PROVIDERS[n]['label'].split(' (')[0]}) : {prompt[:60]}…")
        try:
            if n == "gemini":
                return _gemini(prompt, aspect, mdl, dest), n
            if n == "pollinations":
                return _pollinations(prompt, aspect, mdl, dest, s, log), n
            return _openai_images(n, prompt, aspect, mdl, dest), n
        except (QuotaError, RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
            errors.append(f"{PROVIDERS[n]['label'].split(' (')[0]} : {e}")
    if not names:
        raise QuotaError("aucun fournisseur d'images activé (Réglages → Images)")
    raise QuotaError(" ; ".join(errors) or "aucun fournisseur d'images disponible")


def prompt_for(slide):
    """Prompt d'image d'un slide : sa description, sinon son titre et le début de son texte."""
    if slide.get("image_prompt"):
        return slide["image_prompt"]
    text = re.sub(r"\[[a-z ]+\]", "", slide.get("text") or "").strip()
    base = " — ".join(x for x in (slide.get("title"), text[:220]) if x)
    return f"Editorial illustration, photographic style, no text, no letters: {base}" if base else ""
