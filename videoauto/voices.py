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


def _pick(pool, mode, n, avoid_last):
    last = open(STATE_FILE).read().strip() if avoid_last and os.path.exists(STATE_FILE) else ""
    if mode == "per_slide":
        return [random.choice(pool) for _ in range(n)]
    if mode == "alternate" and len(pool) >= 2:  # dialogue : deux voix (si possible homme + femme) en alternance
        a = random.choice([v for v in pool if v["name"] != last] or pool)
        def kind(v):
            low = v["name"].lower()
            return "f" if any(x in low for x in ("femme", "female", "woman")) else "h" if any(
                x in low for x in ("homme", "male", "man")) else "?"
        others = [v for v in pool if v is not a and kind(v) != kind(a)] or [v for v in pool if v is not a]
        b = random.choice(others)
        return [a if i % 2 == 0 else b for i in range(n)]
    fresh = [v for v in pool if v["name"] != last] or pool  # évite la même voix 2 fois de suite
    return [random.choice(fresh)] * n


def synthesize(texts, engines, opts, log=print, progress=None, slide_voices=None):
    """texts : liste de textes (None = slide muet). Renvoie (moteur, voix choisies, [(audio, mots) | None]).

    slide_voices : voix imposée par slide (nom ou partie du nom), prise dans le moteur retenu si elle y existe.
    """
    voices = load_voices()
    n = len(texts)
    lang = opts.get("lang") or "fr"
    if opts.get("voice"):
        match = [v for v in voices if opts["voice"].lower() in v["name"].lower()]
        if not match:
            raise ValueError(f"Aucune voix ne correspond à « {opts['voice']} »")
        plan = [(engines[match[0]["engine"]], [match[0]] * n)]
    else:
        order = [opts["engine"]] if opts.get("engine") else opts.get("engines", DEFAULT_ENGINES)
        plan = []
        for name in order:
            engine = engines[name]
            ok, why = engine.available()
            pool = usable(voices, engine, lang) if ok else []
            if not ok or not pool:
                log(f"   ⏭  {name} ignoré : {why or f'aucune voix activée en « {lang} »'}")
                continue
            chosen = _pick(pool, opts.get("voice_mode", "per_video"), n, avoid_last=opts.get("seed") is None)
            for i, want in enumerate(slide_voices or []):
                match = [v for v in pool if want and want.lower() in v["name"].lower()]
                if match:
                    chosen[i] = match[0]
            plan.append((engine, chosen))

    total_chars = sum(len(t) for t in texts if t)
    for engine, chosen in plan:
        if engine.name == "elevenlabs":
            left = engine.credits_left()
            if left is not None:
                log(f"   ElevenLabs : {left} caractères restants (besoin ≈ {total_chars})")
                if left < total_chars:
                    log("   ⏭  crédits ElevenLabs insuffisants")
                    continue
        log(f"🎙  Moteur : {engine.name} — voix : {', '.join(sorted({v['name'] for v in chosen}))}")
        try:
            results = []
            for i, text in enumerate(texts):
                if progress:
                    progress(i / max(1, n), f"Voix {i + 1}/{n}")
                results.append(engine.synth(chosen[i], text) if text else None)
            return engine.name, chosen, results
        except (tts.EngineError, OSError, RuntimeError) as e:
            log(f"   ⚠️  {engine.name} a échoué : {e} → moteur suivant")
    raise RuntimeError("Aucun moteur de voix n'a fonctionné.")


def remember(voice_name):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w") as f:
        f.write(voice_name)
