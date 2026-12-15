"""Modèles de langage (« rédacteurs ») pour écrire / traduire les scripts et chercher sur le web.

Ils sont essayés dans l'ordre de config.json -> "writers". Si l'un ne répond pas (pas installé, pas de clé,
saturé, quota épuisé...), le suivant prend le relais. Si aucun ne répond : script simple fait avec les résumés.

Trois familles :
  - CLI déjà connectés à ton compte : gemini (gemini-api), claude (Claude Code), codex (Codex / ChatGPT)
  - API « compatible OpenAI » avec une clé dans .env : openrouter, openai, mistral, deepseek, xai (Grok), groq
    (+ tout autre service compatible, à ajouter dans config.json -> "llm_providers")
  - local et gratuit, sans internet : ollama, lmstudio (le serveur doit être lancé)

Recherche web possible avec : gemini (Google, selon quota), claude (WebSearch), codex (--search),
openrouter (plugin « web », payant à l'usage).
"""
import copy
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

from .paths import CONFIG_FILE, ROOT

GEMINI_MODELS = ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
DEFAULT_WRITERS = ["gemini", "claude", "codex", "openrouter", "ollama", "lmstudio"]

# fournisseurs « compatibles OpenAI » prêts à l'emploi (config.json -> llm_providers peut les modifier / en ajouter)
PRESETS = {
    "openrouter": {"label": "OpenRouter (des centaines de modèles, 1 clé)", "base_url": "https://openrouter.ai/api/v1",
                   "key_env": "OPENROUTER_API_KEY", "model": "openrouter/auto", "search": True,
                   "signup": "https://openrouter.ai/keys"},
    "openai": {"label": "OpenAI (API)", "base_url": "https://api.openai.com/v1", "key_env": "OPENAI_API_KEY",
               "model": "", "signup": "https://platform.openai.com/api-keys"},
    "mistral": {"label": "Mistral (français)", "base_url": "https://api.mistral.ai/v1", "key_env": "MISTRAL_API_KEY",
                "model": "mistral-large-latest", "signup": "https://console.mistral.ai/api-keys"},
    "deepseek": {"label": "DeepSeek (pas cher)", "base_url": "https://api.deepseek.com/v1", "key_env": "DEEPSEEK_API_KEY",
                 "model": "deepseek-chat", "signup": "https://platform.deepseek.com/api_keys"},
    "xai": {"label": "Grok (xAI)", "base_url": "https://api.x.ai/v1", "key_env": "XAI_API_KEY",
            "model": "", "signup": "https://console.x.ai"},
    "groq": {"label": "Groq (très rapide)", "base_url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY",
             "model": "", "signup": "https://console.groq.com/keys"},
    "ollama": {"label": "Ollama (local, gratuit)", "base_url": "http://127.0.0.1:11434/v1", "key_env": None,
               "model": "", "local": True},
    "lmstudio": {"label": "LM Studio (local, gratuit)", "base_url": "http://127.0.0.1:1234/v1", "key_env": None,
                 "model": "", "local": True},
}
CLI = {
    "gemini": {"label": "Gemini (CLI gemini-api)", "bin": "gemini-api", "search": True},
    "claude": {"label": "Claude (Claude Code, ton abonnement)", "bin": "claude", "search": True, "model": "sonnet"},
    "codex": {"label": "Codex (ton compte ChatGPT)", "bin": "codex", "search": True},
}


class LLMError(RuntimeError):
    pass


# certains services (Groq, derrière Cloudflare) refusent l'identifiant par défaut « Python-urllib »
USER_AGENT = "Actucast/1.0 (+https://github.com/Brayan-Clark/actucast)"


def api_error(e):
    """Message lisible à partir d'une erreur HTTP d'une API (le champ « error » du JSON, sinon le texte)."""
    raw = e.read().decode(errors="replace") if hasattr(e, "read") else ""
    msg = raw.strip()
    try:
        data = json.loads(raw)
        err = data.get("error", data)
        msg = err.get("message") or json.dumps(err, ensure_ascii=False) if isinstance(err, dict) else str(err)
    except (ValueError, AttributeError):
        pass
    if "error code: 1010" in raw:
        msg = "accès refusé par le pare-feu du service (identifiant du client)"
    hint = {401: "clé refusée", 402: "crédit épuisé", 403: "accès refusé", 404: "adresse ou modèle introuvable",
            429: "quota ou limite de débit atteint"}.get(getattr(e, "code", 0), "")
    return f"{getattr(e, 'code', '')} {hint} : {msg[:300]}".strip(" :")


# ---------------------------------------------------------------- configuration

def _cfg():
    try:
        return json.load(open(CONFIG_FILE, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _load_env():
    path = os.path.join(ROOT, ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def providers(cfg=None):
    """Tous les fournisseurs connus : CLI + presets + ceux ajoutés dans config.json."""
    cfg = cfg if cfg is not None else _cfg()
    out = {k: dict(v, kind="cli") for k, v in CLI.items()}
    for k, v in PRESETS.items():
        out[k] = dict(v, kind="local" if v.get("local") else "api")
    for k, v in (cfg.get("llm_providers") or {}).items():
        base = out.get(k, {"kind": "api", "label": k})
        out[k] = dict(base, **v)
        if "base_url" in v and base["kind"] == "cli":
            out[k]["kind"] = "api"
    for k, m in (cfg.get("llm_models") or {}).items():
        if k in out and m:
            out[k]["model"] = m
    return out


def writers_order(cfg=None):
    cfg = cfg if cfg is not None else _cfg()
    return cfg.get("writers") or DEFAULT_WRITERS


def _local_up(base_url, timeout=1.5):
    try:
        with urllib.request.urlopen(base_url.rstrip("/") + "/models", timeout=timeout) as r:
            return [m["id"] for m in json.loads(r.read()).get("data", [])]
    except (OSError, ValueError, KeyError):
        return None


def check(name, p, probe_local=True):
    """(disponible, raison)."""
    if p["kind"] == "cli":
        return (True, "") if shutil.which(p["bin"]) else (False, f"{p['bin']} non installé")
    if p["kind"] == "local":
        if not probe_local:
            return True, ""
        return (True, "") if _local_up(p["base_url"]) is not None else (False, "serveur local éteint")
    _load_env()
    if p.get("key_env") and not os.environ.get(p["key_env"]):
        return False, f"pas de clé ({p['key_env']})"
    if not p.get("model"):
        return False, "choisis un modèle"
    return True, ""


def status(cfg=None):
    """Pour l'interface : chaque fournisseur, dans l'ordre d'essai, avec son état."""
    cfg = cfg if cfg is not None else _cfg()
    provs = providers(cfg)
    order = writers_order(cfg)
    names = order + [k for k in provs if k not in order]
    out = []
    for k in names:
        if k not in provs:
            continue
        p = provs[k]
        ok, why = check(k, p)
        _load_env()
        out.append({"name": k, "label": p.get("label", k), "kind": p["kind"], "enabled": k in order,
                    "available": ok, "reason": why, "model": p.get("model", ""), "search": bool(p.get("search")),
                    "key_env": p.get("key_env"), "has_key": bool(p.get("key_env") and os.environ.get(p["key_env"])),
                    "signup": p.get("signup", ""), "custom": bool(p.get("custom")), "base_url": p.get("base_url", "")})
    return out


def custom_id(label):
    slug = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:24] or "perso"
    return "custom_" + slug


def has(name):
    p = providers().get(name)
    return bool(p) and check(name, p, probe_local=False)[0]


def available(writers=None):
    provs = providers()
    return any(n in provs and check(n, provs[n], probe_local=False)[0] for n in (writers or writers_order()))


def list_models(name):
    """Modèles proposés par un fournisseur compatible OpenAI (pour choisir dans l'interface)."""
    p = providers().get(name)
    if not p or p["kind"] == "cli":
        return []
    _load_env()
    headers = {"User-Agent": USER_AGENT}
    if p.get("key_env"):
        if not os.environ.get(p["key_env"]):
            raise LLMError(f"{p.get('label', name)} : enregistre d'abord la clé ({p['key_env']})")
        headers["Authorization"] = f"Bearer {os.environ[p['key_env']]}"
    try:
        req = urllib.request.Request(p["base_url"].rstrip("/") + "/models", headers=headers)
        with urllib.request.urlopen(req, timeout=15) as r:
            return sorted(m["id"] for m in json.loads(r.read()).get("data", []))
    except urllib.error.HTTPError as e:
        raise LLMError(f"{p.get('label', name)} : {api_error(e)}") from e
    except (OSError, ValueError, KeyError) as e:
        raise LLMError(f"{name} : liste des modèles illisible ({e})") from e


# ---------------------------------------------------------------- outils

def parse_json(text):
    """Tolère un éventuel bloc ```json ... ``` ou du texte autour."""
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    raw = m.group(1) if m else text
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start != -1 and end > start:
            return json.loads(raw[start:end + 1])
        raise


def _first_json(*outs):
    for out in outs:
        try:
            d = json.loads(out or "")
            if isinstance(d, dict):
                return d
        except json.JSONDecodeError:
            pass
    return {}


def strict_schema(schema):
    """Schéma « strict » (OpenAI / Codex) : tous les champs requis, aucun champ en plus."""
    s = copy.deepcopy(schema)

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["required"] = list(node["properties"])
                node["additionalProperties"] = False
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(s)
    return s


def _links_in(text):
    return [{"url": u.rstrip(".,;"), "title": ""} for u in dict.fromkeys(re.findall(r"https?://[^\s)\]>\"'«»]+", text))]


def _schema_hint(schema):
    return ("\n\nRéponds UNIQUEMENT avec un objet JSON valide (sans texte autour) qui respecte ce schéma :\n"
            + json.dumps(schema, ensure_ascii=False))


# ---------------------------------------------------------------- Gemini (CLI)

def _gemini_text(resp):
    out = []
    for step in resp.get("steps") or []:
        if step.get("type") == "model_output":
            out += [c.get("text", "") for c in step.get("content") or [] if c.get("type") == "text"]
    return "".join(out).strip()


def _urls(obj, acc):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("url", "uri") and isinstance(v, str) and v.startswith("http"):
                acc.append({"url": v, "title": obj.get("title") or ""})
            else:
                _urls(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _urls(v, acc)
    return acc


def _gemini(p, prompt, schema, search, timeout, log):
    body = {"store": False}
    if schema:
        body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
    if search:
        body["tools"] = [{"type": "google_search"}]
    errors = []
    for m in list(dict.fromkeys(([p["model"]] if p.get("model") else []) + GEMINI_MODELS)):
        cmd = ["gemini-api", "generate", "-m", m, "--stdin", "--stream=false", "-o", "json", "--no-interactive",
               "--body", json.dumps(body)]
        err = ""
        for attempt in range(2):
            try:
                r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                err = "délai dépassé"
                break
            resp = _first_json(r.stdout, r.stderr)
            if r.returncode == 0 and resp.get("status", "completed") == "completed" and _gemini_text(resp):
                return _gemini_text(resp), _urls(resp.get("steps"), [])
            err = (resp.get("message") or (r.stderr or r.stdout).strip()[-200:] or "réponse vide").strip()
            if resp.get("exit_code") == 3:
                raise LLMError(f"authentification Gemini : {err}")
            if resp.get("status_code") != 503 or attempt:
                break
            log(f"   ⏳ {m} saturé, nouvel essai dans 10s")
            time.sleep(10)
        errors.append(f"{m} : {err[:110]}")
        if search:
            break
    raise LLMError(" | ".join(errors))


# ---------------------------------------------------------------- Claude Code (CLI)

def _claude(p, prompt, schema, search, timeout, log):
    cmd = ["claude", "-p", "--output-format", "json", "--model", p.get("model") or "sonnet", "--no-session-persistence"]
    cmd += ["--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch", "WebFetch"] if search else ["--tools", ""]
    if schema:
        cmd += ["--json-schema", json.dumps(schema)]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout * (3 if search else 1))
    except subprocess.TimeoutExpired as e:
        raise LLMError("Claude : délai dépassé") from e
    resp = _first_json(r.stdout)
    if r.returncode != 0 or resp.get("is_error"):
        raise LLMError(f"Claude : {(resp.get('result') or r.stderr or r.stdout).strip()[:200]}")
    if schema and isinstance(resp.get("structured_output"), dict):
        return json.dumps(resp["structured_output"], ensure_ascii=False), []
    text = (resp.get("result") or "").strip()
    if not text:
        raise LLMError("Claude : réponse vide")
    return text, _links_in(text)


# ---------------------------------------------------------------- Codex (CLI, compte ChatGPT)

def _codex(p, prompt, schema, search, timeout, log):
    with tempfile.TemporaryDirectory(prefix="videoauto_codex_") as tmp:
        out = os.path.join(tmp, "answer.txt")
        cmd = ["codex"] + (["--search"] if search else []) + [
            "exec", "--ephemeral", "--skip-git-repo-check", "--ignore-rules", "-s", "read-only", "-C", tmp, "-o", out]
        if schema:
            sp = os.path.join(tmp, "schema.json")
            json.dump(strict_schema(schema), open(sp, "w", encoding="utf-8"))
            cmd += ["--output-schema", sp]
        if p.get("model"):
            cmd += ["-m", p["model"]]
        cmd.append("-")
        try:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout * (2 if search else 1))
        except subprocess.TimeoutExpired as e:
            raise LLMError("Codex : délai dépassé") from e
        text = open(out, encoding="utf-8").read().strip() if os.path.exists(out) else ""
        if r.returncode != 0 or not text:
            raise LLMError(f"Codex : {(r.stderr or r.stdout).strip()[-200:] or 'réponse vide'}")
    return text, _links_in(text)


# ---------------------------------------------------------------- API compatibles OpenAI (+ local)

def _openai_compat(name, p, prompt, schema, search, timeout, log):
    _load_env()
    model = p.get("model")
    if not model and p["kind"] == "local":
        models = _local_up(p["base_url"]) or []
        if not models:
            raise LLMError(f"{name} : aucun modèle chargé")
        model = models[0]
    if not model:
        raise LLMError(f"{name} : choisis un modèle (Réglages > IA rédactrices)")
    headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    if p.get("key_env"):
        key = os.environ.get(p["key_env"])
        if not key:
            raise LLMError(f"{name} : clé {p['key_env']} manquante")
        headers["Authorization"] = f"Bearer {key}"
    if "openrouter.ai" in p["base_url"]:
        headers.update({"HTTP-Referer": "https://github.com/Brayan-Clark/actucast", "X-Title": "Actucast"})

    def post(body):
        req = urllib.request.Request(p["base_url"].rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                     headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout * (6 if p["kind"] == "local" else 1)) as r:  # local + CPU = lent
            return json.loads(r.read())

    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.7}
    if search and p.get("search") and "openrouter.ai" in p["base_url"]:
        body["plugins"] = [{"id": "web", "max_results": 8}]
    attempts = [body]
    if schema:
        strict = dict(body, response_format={"type": "json_schema", "json_schema": {
            "name": "reponse", "strict": True, "schema": strict_schema(schema)}})
        loose = dict(body, messages=[{"role": "user", "content": prompt + _schema_hint(schema)}])
        attempts = [strict, loose]  # certains modèles n'acceptent pas les schémas : on le met dans le texte
    last = ""
    for b in attempts:
        try:
            resp = post(b)
        except urllib.error.HTTPError as e:
            last = api_error(e)
            if e.code in (401, 402, 403, 429):
                break  # clé refusée, crédit ou quota épuisé : inutile d'insister
            continue
        except (OSError, ValueError) as e:
            last = str(e)
            break
        try:
            msg = resp["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            last = str(resp)[:200]
            continue
        text = re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S).strip()  # modèles « qui réfléchissent »
        if text:
            links = [{"url": a["url_citation"]["url"], "title": a["url_citation"].get("title", "")}
                     for a in msg.get("annotations") or [] if a.get("type") == "url_citation"]
            return text, links or _links_in(text)
        last = "réponse vide"
    raise LLMError(f"{name} ({model}) : {last}")


# ---------------------------------------------------------------- interface commune

def call(prompt, *, schema=None, search=False, writers=None, models=None, timeout=300, log=print):
    """Renvoie (texte, liens, fournisseur utilisé). Essaie chaque rédacteur dans l'ordre."""
    provs = providers()
    for k, m in (models or {}).items():
        if k in provs and m:
            provs[k]["model"] = m
    errors, tried = [], 0
    for name in writers or writers_order():
        p = provs.get(name)
        if not p:
            continue
        if search and not p.get("search"):
            continue
        ok, why = check(name, p, probe_local=True)
        if not ok:
            continue
        tried += 1
        try:
            if name == "gemini":
                text, links = _gemini(p, prompt, schema, search, timeout, log)
            elif name == "claude":
                text, links = _claude(p, prompt, schema, search, timeout, log)
            elif name == "codex":
                text, links = _codex(p, prompt, schema, search, timeout, log)
            else:
                text, links = _openai_compat(name, p, prompt, schema, search, timeout, log)
            if schema:
                parse_json(text)  # réponse illisible -> on passe au suivant
            return text, links, name
        except (LLMError, json.JSONDecodeError) as e:
            errors.append(f"{name} : {str(e)[:150]}")
            log(f"   ↪ {name} indisponible ({str(e)[:100]})")
    if not tried:
        raise LLMError("aucun rédacteur disponible (Réglages > IA rédactrices)")
    raise LLMError(" | ".join(errors))


def call_json(prompt, schema, **kw):
    text, _, who = call(prompt, schema=schema, **kw)
    return parse_json(text), who


def web_search(question, *, writers=None, models=None, log=print):
    """Recherche web avec le 1er fournisseur qui sait chercher. Renvoie (texte, [liens]) ou (None, [])."""
    try:
        text, links, who = call(question, search=True, writers=writers, models=models, timeout=180,
                                log=lambda *_: None)
    except LLMError as e:
        log(f"   ⏭  recherche web indisponible : {str(e)[:160]}")
        return None, []
    seen, out = set(), []
    for item in links:
        if item["url"] not in seen:
            seen.add(item["url"])
            out.append(item)
    log(f"   🌐 recherche web ({who}) : {len(out)} liens")
    return text, out
