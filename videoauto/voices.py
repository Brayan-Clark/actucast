"""Catalogue des voix (voices.json) et choix aléatoire avec repli automatique entre moteurs."""
import json
import os
import random

from . import paths, reuse, tts, voice_store, voice_sources
from .paths import STATE_FILE, VOICES_FILE

DEFAULT_ENGINES = ["mgvoca", "elevenlabs", "melo", "piper", "mms"]


def load_voices():
    with open(VOICES_FILE, encoding="utf-8") as file:
        data = json.load(file)["voices"]
    for v in data:
        v.setdefault("engine", "piper")
        v.setdefault("enabled", True)
        v.setdefault("lang", "multi" if v["engine"] == "elevenlabs" else "fr")
    # Conserver les noms personnalisés, compléter les autres modèles présents sur disque.
    existing = {(v.get("model"), v.get("speaker")) for v in data}
    known = {v.get("model") for v in data}
    folder = paths.voices_dir()
    disabled = paths._local().get("disabled_models", [])
    for key, info in voice_store.MODELS.items():
        if voice_store.state(key, folder) != "installed":
            continue
        if key == voice_store.MG:
            for i, name in enumerate(("MG-Voca (femme)", "MG-Voca (homme)")):
                data.append(dict(engine="mgvoca", model=key, lang="mg", speaker=i, gender="fh"[i],
                                 name=name, enabled=True))
            continue
        for i in range(info["speakers"]):
            if (key, i if info["speakers"] > 1 else None) in existing:
                continue
            suffix = f" · #{i + 1}" if info["speakers"] > 1 else ""
            data.append(dict(engine="piper", model=key, lang=key.split("_")[0], name=key + suffix,
                             speaker=i if suffix else None, enabled=True, manual=key in known))
    for item in voice_sources.installed():
        for i in range(item["speakers"]):
            suffix = f" · #{i + 1}" if item["speakers"] > 1 else ""
            data.append(dict(engine=item["engine"], lang=item["lang"], model=item["id"],
                             name=f"{item['label']} · {item['repo'].split('/')[0]}{suffix}",
                             speaker=i if suffix else None, enabled=True, community=True,
                             manual=True, restricted=item["engine"] == "mms" or "nc" in item["license"].lower()))
    for v in data:
        if v.get("model") in disabled:
            v["enabled"] = False
    return data


def usable(voices, engine, lang=None, explicit=None):
    return [v for v in voices if v["engine"] == engine.name and v["enabled"]
            and (not v.get("manual") or explicit == v["name"])
            and (not lang or v["lang"] == lang or (v["lang"] == "multi" and lang in ("fr","en","es","it","pt","de")))
            and engine.voice_ok(v)]


def catalog(engines):
    """Pour l'interface : moteurs + voix + disponibilité."""
    voices = load_voices()
    out = []
    for name, engine in engines.items():
        ok, why = engine.available()
        out.append({"engine": name, "label": engine.label, "available": ok, "reason": why,
                    "voices": [{"name": v["name"], "enabled": v["enabled"], "ready": engine.voice_ok(v), "lang": v["lang"], "model": v.get("model"), "manual": bool(v.get("manual")),
                                "restricted": bool(v.get("restricted"))}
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
        choices = []
        for _ in range(n):
            choices.append(random.choice([v for v in pool if not choices or v != choices[-1]] or pool))
        return choices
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
    requested = {i: want.strip() for i, want in enumerate(slide_voices or []) if want and texts[i]}
    explicit = []
    pools = {}  # moteurs disponibles -> voix utilisables, dans l'ordre d'essai
    for name in order:
        engine = engines[name]
        ok, why = engine.available()
        pool = usable(voices, engine, lang, opts.get("voice")) if ok else []
        if ok:
            explicit.extend(pool)
            for v in voices:
                if v.get("manual") and v["engine"] == name and v["name"] in requested.values():
                    explicit.extend(usable([v], engine, lang, v["name"]))
        if pool:
            pools[name] = pool
        elif not opts.get("voice"):
            log(f"   ⏭  {name} ignoré : {why or f'aucune voix activée en « {lang} »'}")

    fixed = {}
    for i, want in requested.items():
        exact = [v for v in explicit if v["name"] == want]
        matches = exact or [v for v in explicit if not v.get("manual") and want.casefold() in v["name"].casefold()]
        if not matches:
            raise ValueError(f"Slide {i+1} · voix « {want} » indisponible en {lang}.")
        fixed[i] = matches[0]
    plans = []
    if fixed and all(not text or i in fixed for i, text in enumerate(texts)):
        fallback = next(iter(fixed.values()))
        plans.append([fixed.get(i, fallback) for i in range(n)])
    elif not pools:
        raise ValueError(f"Aucune voix disponible pour {lang}. Ouvre Réglages → Voix.")
    elif opts.get("voice"):
        available = [v for pool in pools.values() for v in pool]
        match = [v for v in available if opts["voice"] == v["name"]] or [
            v for v in available if opts["voice"].lower() in v["name"].lower()]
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
        for i, voice in fixed.items():
            chosen[i] = voice
    if mode == "alternate" and plans and len({v["name"] for v in plans[0]}) < 2 and n > 1:
        log("   ⚠️  dialogue impossible : une seule voix disponible dans cette langue → une seule voix")

    originals = texts
    texts = [tts.pronounce(t, opts.get("pronunciation")) if t else None for t in texts]
    for chosen in plans:
        total_chars = sum(len(t) for t, v in zip(texts, chosen) if t and v["engine"] == "elevenlabs")
        used = list(dict.fromkeys(v["engine"] for v,t in zip(chosen,texts) if t))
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
                recording = reuse.speak(engines[chosen[i]["engine"]], chosen[i], text) if text else None
                recording = tts.tempo(recording, opts.get("speed", 1), opts.get("pitch",0))
                if recording and originals[i] != text:
                    pcm, words = recording
                    if words:
                        recording = pcm, tts.spread_words(tts.clean(originals[i]).split(), words[0].start, words[-1].end)
                results.append(recording)
            return " + ".join(used), chosen, results
        except (tts.EngineError, OSError, RuntimeError) as e:
            log(f"   ⚠️  {' + '.join(used)} a échoué : {e} → moteur suivant")
    raise RuntimeError("Aucun moteur de voix n'a fonctionné.")


def remember(voice_name):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w") as f:
        f.write(voice_name)


def preview_text(voice, default):
    return {
        "fr": "Bonjour et bienvenue. Voici les dernières nouvelles du jour.",
        "mg": "Manao ahoana daholo! Ireto ny vaovao farany eto Madagasikara.",
        "en": "Hello and welcome. Here are today's top stories.",
        "es": "Hola y bienvenidos. Estas son las noticias más importantes de hoy.",
        "de": "Hallo und herzlich willkommen. Hier sind die Nachrichten des Tages.",
        "pt": "Olá, sejam bem-vindos. Aqui estão as notícias de hoje.",
        "it": "Buongiorno a tutti. Ecco le notizie di oggi.",
        "ar": "مرحباً بكم. إليكم آخر الأخبار.",
        "zh": "大家好，欢迎收听今天的新闻。",
        "ru": "Здравствуйте! Вот последние новости дня.",
        "nl": "Hallo en welkom. Hier is het nieuws van vandaag.",
        "ja": "こんにちは。今日のニュースです。",
        "ko": "안녕하세요. 오늘의 뉴스입니다.",
        "hi": "नमस्ते, आज की मुख्य खबरें सुनिए।",
        "pl": "Dzień dobry. Oto najnowsze wiadomości.",
        "tr": "Merhaba, günün haberlerine hoş geldiniz.",
    }.get(voice.get("lang"), default)
