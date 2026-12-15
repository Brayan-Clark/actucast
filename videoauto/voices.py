"""Catalogue des voix (voices.json) et choix aléatoire avec repli automatique entre moteurs."""
import json
import os
import random

from . import tts
from .paths import STATE_FILE, VOICES_FILE

DEFAULT_ENGINES = ["elevenlabs", "melo", "piper"]


def load_voices():
    data = json.load(open(VOICES_FILE, encoding="utf-8"))["voices"]
    for v in data:
        v.setdefault("engine", "piper")
        v.setdefault("enabled", True)
        v.setdefault("lang", "multi" if v["engine"] == "elevenlabs" else "fr")  # ElevenLabs v3 parle toutes les langues
    return data


def usable(voices, engine, lang=None):
    return [v for v in voices if v["engine"] == engine.name and v["enabled"] and engine.voice_ok(v)
            and (not lang or v["lang"] in (lang, "multi"))]


def catalog(engines):
    """Pour l'interface : moteurs + voix + disponibilité."""
    voices = load_voices()
    out = []
    for name, engine in engines.items():
        ok, why = engine.available()
        out.append({"engine": name, "label": engine.label, "available": ok, "reason": why,
                    "voices": [{"name": v["name"], "enabled": v["enabled"], "ready": engine.voice_ok(v)}
                               for v in voices if v["engine"] == name]})
    return out


def kind(v):
    """f = femme, h = homme, ? = inconnu (champ « gender » de voices.json, sinon d'après le nom)."""
    g = (v.get("gender") or "").lower()
    if g:
        return "f" if g.startswith("f") else "h" if g[0] in "hm" else "?"
    low = v["name"].lower()
    if any(x in low for x in ("femme", "female", "woman")):
        return "f"
    return "h" if any(x in low for x in ("homme", "male", "man")) else "?"


def partner(a, pools):
    """Deuxième voix d'un dialogue : même moteur de préférence, sinon un autre ; genre opposé si possible."""
    same = [v for v in pools.get(a["engine"], []) if v["name"] != a["name"]]
    other = [v for name, pool in pools.items() if name != a["engine"] for v in pool]
    for group in (same, other):
        opposite = [v for v in group if kind(v) != kind(a) and "?" not in (kind(v), kind(a))]
        if opposite:
            return random.choice(opposite)
    return random.choice(same or other) if (same or other) else None


def _pick(pool, mode, n, avoid_last, pools=None):
    last = open(STATE_FILE).read().strip() if avoid_last and os.path.exists(STATE_FILE) else ""
    fresh = [v for v in pool if v["name"] != last] or pool  # évite la même voix 2 fois de suite
    if mode == "per_slide":
        return [random.choice(pool) for _ in range(n)]
    a = random.choice(fresh)
    if mode == "alternate":  # dialogue : deux voix en alternance
        b = partner(a, pools or {a["engine"]: pool})
        if b:
            return [a if i % 2 == 0 else b for i in range(n)]
    return [a] * n


def synthesize(texts, engines, opts, log=print, progress=None, slide_voices=None):
    """texts : liste de textes (None = slide muet). Renvoie (moteur(s), voix choisies, [(audio, mots) | None]).

    slide_voices : voix imposée par slide (nom ou partie du nom), prise dans les moteurs disponibles si elle y existe.
    Un dialogue (voice_mode « alternate ») peut mélanger deux moteurs si le premier n'a qu'une voix dans la langue.
    """
    voices = load_voices()
    n = len(texts)
    lang = opts.get("lang") or "fr"
    mode = opts.get("voice_mode", "per_video")
    order = [opts["engine"]] if opts.get("engine") else opts.get("engines", DEFAULT_ENGINES)
    pools = {}  # moteurs disponibles -> voix utilisables, dans l'ordre d'essai
    for name in order:
        engine = engines[name]
        ok, why = engine.available()
        pool = usable(voices, engine, lang) if ok else []
        if pool:
            pools[name] = pool
        elif not opts.get("voice"):
            log(f"   ⏭  {name} ignoré : {why or f'aucune voix activée en « {lang} »'}")

    plans = []
    if opts.get("voice"):
        match = [v for v in voices if opts["voice"].lower() in v["name"].lower()]
        if not match:
            raise ValueError(f"Aucune voix ne correspond à « {opts['voice']} »")
        a = match[0]
        b = partner(a, {**pools, a["engine"]: pools.get(a["engine"], [a])}) if mode == "alternate" else None
        plans.append([a if (i % 2 == 0 or not b) else b for i in range(n)])
    else:
        for name, pool in pools.items():
            later = {k: p for k, p in pools.items() if list(pools).index(k) >= list(pools).index(name)}
            plans.append(_pick(pool, mode, n, avoid_last=opts.get("seed") is None, pools=later))
    for chosen in plans:
        for i, want in enumerate(slide_voices or []):
            match = [v for p in pools.values() for v in p if want and want.lower() in v["name"].lower()]
            if match:
                chosen[i] = match[0]
    if mode == "alternate" and plans and len({v["name"] for v in plans[0]}) < 2 and n > 1:
        log("   ⚠️  dialogue impossible : une seule voix disponible dans cette langue → une seule voix")

    total_chars = sum(len(t) for t in texts if t)
    for chosen in plans:
        used = list(dict.fromkeys(v["engine"] for v in chosen))
        if "elevenlabs" in used:
            left = engines["elevenlabs"].credits_left()
            if left is not None:
                log(f"   ElevenLabs : {left} caractères restants (besoin ≈ {total_chars})")
                if left < total_chars:
                    log("   ⏭  crédits ElevenLabs insuffisants")
                    continue
        names = list(dict.fromkeys(v["name"] for v in chosen))
        what = "dialogue" if mode == "alternate" and len(names) == 2 else "voix"
        log(f"🎙  Moteur : {' + '.join(used)} — {what} : {', '.join(names)}")
        try:
            results = []
            for i, text in enumerate(texts):
                if progress:
                    progress(i / max(1, n), f"Voix {i + 1}/{n}")
                results.append(engines[chosen[i]["engine"]].synth(chosen[i], text) if text else None)
            return " + ".join(used), chosen, results
        except (tts.EngineError, OSError, RuntimeError) as e:
            log(f"   ⚠️  {' + '.join(used)} a échoué : {e} → moteur suivant")
    raise RuntimeError("Aucun moteur de voix n'a fonctionné.")


def remember(voice_name):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w") as f:
        f.write(voice_name)
