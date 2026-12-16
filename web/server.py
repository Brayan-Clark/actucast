"""Interface web locale de Actucast (http://127.0.0.1:7860), accessible uniquement depuis ta machine."""
import hashlib
import json
import os
import queue
import shutil
import tempfile
import threading
import time
import traceback
import uuid
import webbrowser

from flask import Flask, abort, jsonify, request, send_file, send_from_directory

from videoauto import (ai_images, history, image_search, hyper, llm, multilingual, news, paths, project as proj, publish, render, social, storage,
                       theme, tts, voices, voice_store, voice_sources)
from videoauto.audio import write_wav
from videoauto.media import TRANSITIONS, ffmpeg
from videoauto.paths import ASSETS_DIR, CACHE_DIR, MEDIA_EXT, MUSIC_DIR, OUTPUT_DIR, ROOT

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
UPLOADS = os.path.join(CACHE_DIR, "web_uploads")
MUSIC_EXT = (".mp3", ".wav", ".ogg", ".m4a", ".flac")
os.makedirs(UPLOADS, exist_ok=True)

app = Flask(__name__, static_folder=STATIC, static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024 * 1024  # 1 Go par envoi

# ---------------------------------------------------------------- file d'attente des rendus

JOBS, QUEUE = {}, queue.Queue()


def run_job(job_id):
    job = JOBS[job_id]
    job.update(status="running", started=time.time())

    def log(msg):
        job["log"].append(str(msg))

    def progress(frac, msg):
        job["progress"], job["message"] = frac, msg

    try:
        job["result"] = job.pop("fn")(log, progress)
        job["status"] = "done"
    except Exception as e:  # noqa: BLE001 - l'erreur est renvoyée à l'interface
        job.update(status="error", error=str(e))
        log(traceback.format_exc(limit=3))
    finally:
        job["finished"] = time.time()


def worker():
    while True:
        run_job(QUEUE.get())


threading.Thread(target=worker, daemon=True).start()


def submit(fn, parallel=False):
    """fn(log, progress) -> résultat. Les rendus passent un par un ; parallel=True = tâche légère à part."""
    job_id = uuid.uuid4().hex[:10]
    JOBS[job_id] = {"id": job_id, "status": "queued", "progress": 0.0, "message": "En attente", "log": [],
                    "fn": fn, "result": None, "error": None, "created": time.time()}
    if parallel:
        threading.Thread(target=run_job, args=(job_id,), daemon=True).start()
    else:
        QUEUE.put(job_id)
    return job_id


def check_voices(codes, opts):
    engines = tts.make_engines(opts, os.path.join(CACHE_DIR, "web_tmp"))
    try:
        catalog = voices.load_voices()
        order = [opts["engine"]] if opts.get("engine") else opts["engines"]
        missing = []
        chosen = opts.get("language_voices", {})
        for lang in codes:
            pool = [v for name in order if engines[name].available()[0]
                    for v in voices.usable(catalog, engines[name], lang, chosen.get(lang))]
            if not pool:
                missing.append(lang)
            elif chosen.get(lang) and not any(v["name"] == chosen[lang] for v in pool):
                raise ValueError(f"Voix indisponible ou incompatible avec la langue {lang}")
        if missing:
            raise ValueError("Aucune voix disponible pour " + ", ".join(missing) +
                             ". Télécharge une voix dans Réglages → Voix ou choisis les sous-titres seuls.")
    finally:
        for engine in engines.values():
            engine.close()


def render_fn(project, options, group=None):
    source = project.get("lang") or "fr"
    codes, mode = multilingual.selection(source, options)

    def fn(log, progress):
        start = time.monotonic()
        cfg = proj.load_config()
        opts = {k: v for k, v in options.items() if k not in ("translate", "languages", "language_mode", "translations")}
        settings = render.merge_options(cfg, project, dict(opts, lang=source))
        proj.validate(project)
        narrate = settings["mode"] == "voice" and any(tts.clean(s["text"]) for s in project["slides"])
        if len(codes) > 1 and mode == "audio" and not narrate:
            raise ValueError("Le doublage nécessite un texte à lire et le mode voix.")
        if opts.get("voice") and source in codes:
            opts["language_voices"] = {source: opts["voice"], **opts.get("language_voices", {})}
            settings["language_voices"] = opts["language_voices"]
        if narrate:
            check_voices(codes[:1] if mode == "subtitles" else codes, settings)
        scripts = {}
        for i, lang in enumerate(codes):
            if lang == source:
                scripts[lang] = dict(project, lang=lang, title=project.get("title") or settings["title"],
                                     options=dict(project.get("options") or {}, outro_title=settings["outro_title"],
                                                  outro_subtitle=settings["outro_subtitle"]))
                continue
            progress(0.12 * i / len(codes), f"Traduction · {lang.upper()}")
            original = dict(project, title=project.get("title") or settings["title"],
                            hashtags=project.get("hashtags") or settings["hashtags"])
            if lang in options.get("translations", {}):
                scripts[lang] = news.apply_translation(
                    original, lang, options["translations"][lang], (settings["outro_title"], settings["outro_subtitle"]))
                continue
            scripts[lang] = news.translate_project(
                original, lang, (settings["outro_title"], settings["outro_subtitle"]),
                writers=cfg.get("writers"), models=cfg.get("llm_models"), log=log)

        batch = group or (uuid.uuid4().hex if len(codes) > 1 else None)
        targets = codes if mode == "separate" else codes[:1]
        entries = []
        for i, lang in enumerate(targets):
            script = scripts[lang]
            local = dict(opts, lang=lang)
            explicit = opts.get("language_voices", {}).get(lang)
            if lang != source or explicit:
                local["voice"] = explicit or ""
            if i:
                # Réutiliser les médias générés une seule fois, sans nouvelle dépense IA.
                base = entries[0]
                saved = proj.load(os.path.join(OUTPUT_DIR, base["id"], "sources", "project.json"))
                local.update(seed=base["seed"], ai_images=False)
                if settings["cover"] == "ai":
                    local["cover"] = "mosaic"
                script = dict(script, slides=[dict(slide, image=prev["image"])
                                             for slide, prev in zip(script["slides"], saved["slides"])])
            entry = render.render(
                script, local, log=log, group=batch, tracks=scripts if mode != "separate" else None,
                dub=mode == "audio",
                progress=lambda f, msg: progress(0.12 + 0.88 * (i + f) / len(targets), f"{lang.upper()} · {msg}"))
            entries.append(entry)
        result = dict(entries[0], render_time=round(time.monotonic() - start, 1))
        if len(entries) > 1:
            result["versions"] = entries
            result["warnings"] = [w for e in entries for w in e.get("warnings", [])]
        return result
    return fn


def enqueue(project, options, group=None):
    return submit(render_fn(project, options, group))


# ---------------------------------------------------------------- références de médias

def ref_to_path(ref):
    """upload:<nom> -> .cache/web_uploads/<nom> ; output:<chemin> -> output/<chemin> (sans sortir du dossier)."""
    if not ref:
        return None
    kind, _, rel = ref.partition(":")
    base = {"upload": UPLOADS, "output": OUTPUT_DIR}.get(kind)
    if not base:
        return None
    path = os.path.realpath(os.path.join(base, rel))
    if not path.startswith(os.path.realpath(base) + os.sep) or not os.path.exists(path):
        return None
    return path


def ref_url(ref):
    kind, _, rel = ref.partition(":")
    return f"/media/{kind}/{rel}"


def store_upload(src_path=None, file=None, name=None):
    ext = os.path.splitext(name or (file.filename if file else src_path))[1].lower()
    fname = uuid.uuid4().hex[:12] + ext
    dest = os.path.join(UPLOADS, fname)
    if file:
        file.save(dest)
    else:
        shutil.copy2(src_path, dest)
    ref = f"upload:{fname}"
    return {"ref": ref, "url": ref_url(ref), "kind": "video" if proj.is_video(fname) else "image",
            "name": name or (file.filename if file else os.path.basename(src_path))}


def slides_to_ui(slides):
    out = []
    for s in slides:
        media = store_upload(s["image"]) if s.get("image") and os.path.exists(s["image"]) else None
        out.append({"text": s.get("text", ""), "title": s.get("title", ""), "duration": s.get("duration"),
                    "image_prompt": s.get("image_prompt", ""), "media": media, "highlight": s.get("highlight", ""),
                    "voice": s.get("voice") or "", "image_credit": s.get("image_credit"),
                    "sources": s.get("sources") or [], "cover": bool(s.get("cover"))})
    return out


def project_ui(p, **extra):
    return {"title": p.get("title", ""), "slides": slides_to_ui(p["slides"]), "hashtags": p.get("hashtags", []),
            "hook": p.get("hook", ""), "youtube_title": p.get("youtube_title", ""), "sources": p.get("sources", []),
            "description": p.get("description", ""), "lang": p.get("lang", ""), **extra}


# ---------------------------------------------------------------- pages & fichiers

@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/media/<kind>/<path:rel>")
def media(kind, rel):
    path = ref_to_path(f"{kind}:{rel}")
    if not path:
        abort(404)
    return send_file(path, conditional=True)


@app.get("/api/play/<run_id>/<fmt>/<lang>")
def play_language(run_id, fmt, lang):
    """Lecteurs sans sélection audio native. Remux local, sans réencodage ni copie permanente."""
    entry = history.find(run_id)
    if not entry or lang not in entry.get("audio_languages", []) or fmt not in entry["videos"]:
        abort(404)
    src = ref_to_path("output:" + entry["videos"][fmt])
    if not src:
        abort(404)
    index = entry["audio_languages"].index(lang)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "lecture.mp4")
        ffmpeg("-i", src, "-map", "0:v:0", "-map", f"0:a:{index}", "-c", "copy", "-movflags", "+faststart", path)
        return send_file(path, conditional=True, etag=False)


@app.get("/download/<path:rel>")
def download(rel):
    path = ref_to_path(f"output:{rel}")
    if not path:
        abort(404)
    return send_file(path, as_attachment=True, download_name=rel.replace("/", "_"))


# ---------------------------------------------------------------- API

@app.get("/api/meta")
def meta():
    cfg = proj.load_config()
    engines = tts.make_engines(cfg, os.path.join(CACHE_DIR, "web_tmp"))
    themes = []
    for t in theme.list_themes():
        d = json.load(open(os.path.join(ROOT, "themes", f"{t}.json"), encoding="utf-8"))
        themes.append({"key": t, "name": d["name"], "colors": [p[2] for p in d["palettes"]], "bg": d["palettes"][0][0]})
    defaults = {**render.DEFAULTS, **{k: v for k, v in cfg.items() if not k.startswith("_")}}
    return jsonify({
        "languages": sorted(multilingual.ISO), "defaults": defaults, "themes": themes, "transitions": TRANSITIONS, "voices": voices.catalog(engines),
        "ai_images": ai_images.available(cfg), "image_gen": ai_images.status(cfg), "logo": os.path.exists(os.path.join(ASSETS_DIR, "logo.png")),
        "elevenlabs_key": bool(engines["elevenlabs"].key),
        "hyperframes": dict(zip(("ok", "reason"), hyper.available())),
        "writers": llm.status(cfg),
        "topics": news.list_topics(), "youtube": publish.status(),
        "music": sorted(f for f in os.listdir(MUSIC_DIR) if f.lower().endswith(MUSIC_EXT))
        if os.path.isdir(MUSIC_DIR) else [],
    })


@app.post("/api/upload")
def upload():
    files = request.files.getlist("files")
    out = []
    for f in files:
        if f.filename and f.filename.lower().endswith(MEDIA_EXT):
            out.append(store_upload(file=f))
    return jsonify(out)


@app.post("/api/import")
def import_project():
    """Importe un script.json / texte.txt (collé ou envoyé). Les images citées sont cherchées dans le projet."""
    f = request.files.get("file")
    text = request.form.get("text", "")
    if f:
        text = f.read().decode("utf-8", errors="replace")
        name = f.filename
    else:
        name = "colle.json" if text.strip()[:1] in "[{" else "colle.txt"
    if not text.strip():
        return jsonify({"error": "Rien à importer"}), 400
    suffix = ".json" if name.lower().endswith(".json") else ".txt"
    with tempfile.NamedTemporaryFile("w", suffix=suffix, dir=ROOT, delete=False, encoding="utf-8") as tmp:
        tmp.write(text)
    try:
        p = proj.load(tmp.name)
    except (ValueError, json.JSONDecodeError) as e:
        return jsonify({"error": f"Fichier illisible : {e}"}), 400
    finally:
        os.unlink(tmp.name)
    missing = [s["image"] for s in p["slides"] if s.get("image") and not os.path.exists(s["image"])]
    return jsonify(project_ui(p, missing=[os.path.relpath(m, ROOT) for m in missing]))


# ---------------------------------------------------------------- images d'un slide

@app.post("/api/images/search")
def api_images_search():
    d = request.get_json(force=True) or {}
    q = (d.get("query") or "").strip()
    keyword_by = None
    if d.get("ai"):
        try:
            q, keyword_by = image_search.ai_keywords(d.get("slide") or {}, log=lambda m: None)
        except llm.LLMError as e:
            return jsonify({"error": f"Aucune IA n'a répondu : {e}"}), 502
    elif not q:
        q = image_search.keywords(d.get("slide") or {})
    results, q, errors = image_search.search(q, d.get("sources") or [])
    return jsonify({"query": q, "results": results, "errors": errors, "keywords_by": keyword_by})


@app.post("/api/images/pick")
def api_images_pick():
    """Télécharge l'image choisie dans les envois et renvoie le média + le crédit."""
    r = request.get_json(force=True) or {}
    if not str(r.get("url", "")).startswith(("http://", "https://")):
        return jsonify({"error": "adresse invalide"}), 400
    path = news.download_image(r["url"], os.path.join(CACHE_DIR, "picked"), min_width=300)
    if not path:
        return jsonify({"error": "Image illisible ou trop petite, choisis-en une autre"}), 400
    return jsonify({"media": store_upload(path, name=os.path.basename(path)), "credit": image_search.credit(r)})


@app.post("/api/images/generate")
def api_images_generate():
    d = request.get_json(force=True) or {}
    prompt = (d.get("prompt") or "").strip() or ai_images.prompt_for(d.get("slide") or {})
    if not prompt:
        return jsonify({"error": "Écris une description de l'image, ou un titre au slide"}), 400
    logs = []
    try:
        path, who = ai_images.generate(prompt, d.get("aspect") or "16:9", provider=d.get("provider") or None,
                                       seed=d.get("seed"), fresh=bool(d.get("seed")), log=logs.append)
    except ai_images.QuotaError as e:
        return jsonify({"error": str(e)}), 502
    label = ai_images.PROVIDERS[who]["label"].split(" (")[0]
    return jsonify({"media": store_upload(path, name=os.path.basename(path)), "credit": f"image générée par IA ({label})",
                    "prompt": prompt, "provider": who})


@app.post("/api/images/config")
def api_images_config():
    """Ordre, activation et modèles des fournisseurs d'images ; clés (vide = effacer)."""
    d = request.get_json(force=True) or {}
    cfg = proj.load_config()
    if "providers" in d:
        order = [w["name"] for w in d["providers"] if w.get("name") in ai_images.PROVIDERS]
        cfg["image_gen"] = {"order": order, "off": [w["name"] for w in d["providers"] if not w.get("enabled")],
                            "models": {w["name"]: w["model"] for w in d["providers"] if w.get("model")}}
        save_config(cfg)
    keys = {k: (v or "").strip() for k, v in (d.get("keys") or {}).items()
            if k in {p["key_env"] for p in ai_images.PROVIDERS.values() if p["key_env"]}}
    if keys:
        set_env(keys)
    return jsonify({"providers": ai_images.status(cfg)})


@app.get("/api/project-script")
def project_script():
    """Charge le script.json du dossier du projet (celui de ta tâche de 8h)."""
    path = os.path.join(ROOT, "script.json")
    if not os.path.exists(path):
        return jsonify({"error": "script.json introuvable"}), 404
    return jsonify(project_ui(proj.load(path)))


def build_project(data):
    slides = []
    for s in data.get("slides", []):
        media_path = ref_to_path((s.get("media") or {}).get("ref"))
        slides.append({"text": (s.get("text") or "").strip(), "title": (s.get("title") or "").strip(),
                       "image": media_path, "image_prompt": (s.get("image_prompt") or "").strip(),
                       "duration": float(s["duration"]) if s.get("duration") not in (None, "", 0) else None,
                       "highlight": (s.get("highlight") or "").strip(), "voice": (s.get("voice") or "").strip() or None,
                       "image_credit": s.get("image_credit") if media_path else None,
                       "sources": s.get("sources") or [], "cover": bool(s.get("cover")) and not media_path})
    if not slides:
        raise ValueError("Ajoute au moins un slide")
    tags = data.get("hashtags") or []
    if isinstance(tags, str):
        tags = [t if t.startswith("#") else "#" + t for t in tags.replace(",", " ").split()]
    return {"title": (data.get("title") or "").strip(), "slides": slides, "options": {}, "hashtags": tags,
            "description": data.get("description", ""), "name": data.get("name") or "web",
            **{k: data[k] for k in ("hook", "youtube_title", "sources", "lang") if data.get(k)}}


@app.post("/api/translate")
def api_translate():
    data = request.get_json(force=True)
    cfg = proj.load_config()
    try:
        project = proj.validate(build_project(data))
        lang = data.get("target")
        multilingual.selection(project.get("lang") or "fr", {"languages": [lang]})
        settings = render.merge_options(cfg, project, {})
        project["title"] = project["title"] or settings["title"]
        translated = news.translate_project(project, lang, (settings["outro_title"], settings["outro_subtitle"]),
                                            writers=cfg.get("writers"), models=cfg.get("llm_models"))
        fields = ("title", "youtube_title", "hook", "description", "hashtags")
        return jsonify({**{k: translated.get(k) for k in fields}, **translated["options"],
                        "slides": [{k: slide.get(k, "") for k in ("title", "text", "highlight")}
                                   for slide in translated["slides"]]})
    except (ValueError, llm.LLMError) as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/render")
def api_render():
    data = request.get_json(force=True)
    try:
        project = proj.validate(build_project(data))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return queue_web_render(project, data.get("options", {}))


def queue_web_render(project, options, group=None):
    if not isinstance(options, dict):
        return jsonify(error="Options invalides"), 400
    if not isinstance(options.get("translations", {}), dict):
        return jsonify(error="Traductions invalides"), 400
    if options.get("theme") and options["theme"] not in theme.list_themes():
        return jsonify(error="Thème inconnu"), 400
    # Seule la route dédiée peut écrire dans un rendu existant.
    options["add_to"] = ""
    selection = options.get("language_voices", {})
    if not isinstance(selection, dict) or any(k not in multilingual.ISO or not isinstance(v, str)
                                              for k, v in selection.items()):
        return jsonify(error="Sélection de voix invalide"), 400
    try:
        return jsonify(job=enqueue(project, options, group))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.get("/api/jobs/<job_id>")
def job_status(job_id):
    job = JOBS.get(job_id)
    if not job:
        abort(404)
    pos = list(QUEUE.queue).index(job_id) + 1 if job["status"] == "queued" and job_id in QUEUE.queue else 0
    return jsonify({k: job.get(k) for k in ("id", "status", "progress", "message", "error", "result")}
                   | {"log": job["log"][-40:], "queue_position": pos})


@app.get("/api/history")
def api_history():
    return jsonify(history.load())


@app.delete("/api/history/<run_id>")
def api_history_delete(run_id):
    return jsonify({"ok": history.remove(run_id)})


@app.get("/api/history/<run_id>/project")
def api_history_project(run_id):
    entry = history.find(run_id)
    src = os.path.join(OUTPUT_DIR, run_id, "sources", "project.json")
    if not entry or not os.path.exists(src):
        abort(404)
    return jsonify(project_ui(proj.load(src), options=entry.get("options", {})))


@app.post("/api/redo/<run_id>")
def api_redo(run_id):
    entry = history.find(run_id)
    src = os.path.join(OUTPUT_DIR, run_id, "sources", "project.json")
    if not entry or not os.path.exists(src):
        abort(404)
    opts = dict(entry.get("options", {}))
    opts["seed"] = entry["seed"]
    changes = request.get_json(silent=True) or {}
    if not isinstance(changes, dict):
        return jsonify(error="Options invalides"), 400
    allowed = {"voice", "voice_mode", "formats", "theme", "translate", "languages", "language_mode", "language_voices"}
    opts.update({k: v for k, v in changes.items() if k in allowed and v not in (None, "")})
    if changes.get("translate") or changes.get("languages"):
        opts["ai_images"] = False
        if opts.get("cover") == "ai":
            opts["cover"] = "first"
    return queue_web_render(proj.load(src), opts, entry.get("group") or entry["id"])


@app.post("/api/add-format/<run_id>")
def api_add_format(run_id):
    """Ajoute seulement les formats manquants à une vidéo : même voix, même musique, même dossier."""
    entry = history.find(run_id)
    src = os.path.join(OUTPUT_DIR, run_id, "sources", "project.json")
    if not entry or not os.path.exists(src):
        abort(404)
    if entry.get("tracks"):
        return jsonify(error="Choisis les formats dans Traduire pour recréer toutes les pistes."), 400
    formats = [f for f in (request.get_json(silent=True) or {}).get("formats", []) if f in ("16:9", "9:16", "1:1")]
    formats = [f for f in formats if f not in entry["videos"]]
    if not formats:
        return jsonify({"error": "Cette vidéo existe déjà dans ce format"}), 400
    opts = dict(entry.get("options", {}), seed=entry["seed"], add_to=run_id, formats=formats)
    if entry.get("voices") and opts.get("voice_mode", "per_video") == "per_video":
        opts["voice"] = entry["voices"][0]  # exactement la même voix
    return jsonify({"job": enqueue(proj.load(src), opts)})


# ---------------------------------------------------------------- actu automatique

@app.post("/api/news")
def api_news():
    d = request.get_json(force=True) or {}
    if not d.get("topic") and not (d.get("subject") or "").strip():
        return jsonify({"error": "Choisis un thème ou écris un sujet"}), 400
    cfg = proj.load_config()
    ncfg = cfg.get("news", {})
    options = dict(d.get("options") or {}, add_to="")

    def fn(log, progress):
        progress(0.02, "Recherche des dernières nouvelles")
        path = news.build(None if d.get("subject") else d["topic"], subject=(d.get("subject") or "").strip() or None,
                          simple=bool(d.get("simple")), hours=int(d.get("hours") or ncfg.get("hours", 48)), stories=d.get("stories") or None,
                          lang=d.get("lang") or "fr", images=d.get("images") or ncfg.get("images", "source"),
                          emotions="elevenlabs" in (cfg.get("engines") or [])[:1],
                          search=ncfg.get("search", "auto") if d.get("search", True) else "off",
                          writers=cfg.get("writers"), models=cfg.get("llm_models"), log=log)
        p = proj.load(path)
        notice = ""
        generated = p.get("generated", {})
        if generated.get("writer") == "simple":
            actual = len(p["slides"]) - 2
            requested = generated["requested_stories"]
            notice = f"Script sans IA · {actual}/{requested} sujets"
            if actual < requested:
                notice += " · Élargis la période pour en chercher davantage."
        if not d.get("auto") or p.get("lang") != (d.get("lang") or "fr"):
            return {"project": project_ui(p, notice=notice), "script": os.path.relpath(path, ROOT)}
        progress(0.1, "Script prêt, fabrication de la vidéo")
        entry = render.render(p, options, progress=lambda f, m: progress(0.1 + 0.85 * f, m), log=log)
        if notice:
            entry.setdefault("warnings", []).append(notice)
        if d.get("publish") and not entry.get("preview"):
            progress(0.96, "Publication YouTube")
            entry["published"] = publish.publish_entry(entry["id"], privacy=d.get("privacy") or
                                                       cfg.get("publish", {}).get("privacy", "unlisted"), log=log)
        return entry

    return jsonify({"job": submit(fn)})


# ---------------------------------------------------------------- kit de publication (réseaux sociaux)

@app.get("/api/social/<run_id>")
def api_social(run_id):
    try:
        return jsonify(social.kit(run_id) or {"platforms": None})
    except ValueError as e:
        return jsonify({"error": str(e)}), 404


@app.post("/api/social/<run_id>/generate")
def api_social_generate(run_id):
    cfg = proj.load_config()
    return jsonify({"job": submit(lambda log, progress: social.generate(
        run_id, writers=cfg.get("writers"), models=cfg.get("llm_models"), log=log), parallel=True)})


@app.put("/api/social/<run_id>")
def api_social_save(run_id):
    d = request.get_json(force=True) or {}
    try:
        return jsonify(social.kit(run_id, social.save(run_id, d.get("posts") or {})))
    except ValueError as e:
        return jsonify({"error": str(e)}), 404


# ---------------------------------------------------------------- YouTube

@app.get("/api/youtube")
def api_youtube():
    return jsonify(publish.status())


@app.post("/api/youtube/client")
def api_youtube_client():
    f = request.files.get("file")
    if not f:
        abort(400)
    try:
        publish.save_client(f.read().decode("utf-8", errors="replace"))
    except (ValueError, publish.PublishError) as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(publish.status())


@app.post("/api/youtube/login")
def api_youtube_login():
    return jsonify({"job": submit(lambda log, progress: publish.login(log=log), parallel=True)})


@app.post("/api/youtube/logout")
def api_youtube_logout():
    publish.logout()
    return jsonify(publish.status())


@app.post("/api/publish/<run_id>")
def api_publish(run_id):
    d = request.get_json(silent=True) or {}
    cfg = proj.load_config().get("publish", {})
    return jsonify({"job": submit(lambda log, progress: publish.publish_entry(
        run_id, privacy=d.get("privacy") or cfg.get("privacy", "unlisted"), shorts=cfg.get("shorts", True), log=log),
        parallel=True)})


# ---------------------------------------------------------------- IA rédactrices

@app.post("/api/llm")
def api_llm():
    """Enregistre l'ordre des rédacteurs, les modèles et les clés API (dans .env)."""
    d = request.get_json(force=True) or {}
    cfg = proj.load_config()
    known = llm.providers(cfg)
    if isinstance(d.get("writers"), list):
        cfg["writers"] = [w for w in d["writers"] if w in known]
    models = dict(cfg.get("llm_models") or {})
    for k, m in (d.get("models") or {}).items():
        if k in known:
            models[k] = (m or "").strip()
    cfg["llm_models"] = {k: v for k, v in models.items() if v}
    save_config(cfg)
    keys = {known[k]["key_env"]: (v or "").strip() for k, v in (d.get("keys") or {}).items()
            if k in known and known[k].get("key_env") and v is not None}
    if keys:
        set_env(keys)
    return jsonify(llm.status())


def save_config(cfg):
    with open(os.path.join(ROOT, "config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


@app.post("/api/llm/custom")
def api_llm_custom():
    """Ajoute (ou modifie) un fournisseur compatible OpenAI : nom, adresse, modèle, clé (optionnelle)."""
    d = request.get_json(force=True) or {}
    label, url = (d.get("label") or "").strip(), (d.get("base_url") or "").strip().rstrip("/")
    if not label or not url.startswith(("http://", "https://")):
        return jsonify({"error": "Donne un nom et une adresse qui commence par http:// ou https://"}), 400
    cfg = proj.load_config()
    pid = d.get("id") if str(d.get("id", "")).startswith("custom_") else llm.custom_id(label)
    key_env = pid.upper() + "_API_KEY"
    old = (cfg.get("llm_providers") or {}).get(pid, {})
    has_key = bool((d.get("key") or "").strip()) or (old.get("key_env") and os.environ.get(old["key_env"]))
    cfg.setdefault("llm_providers", {})[pid] = {"label": label, "base_url": url, "custom": True,
                                                "key_env": key_env if has_key else None}
    if (d.get("model") or "").strip():
        cfg.setdefault("llm_models", {})[pid] = d["model"].strip()
    writers = cfg.get("writers") or list(llm.DEFAULT_WRITERS)
    if pid not in writers:
        writers.append(pid)
    cfg["writers"] = writers
    save_config(cfg)
    if (d.get("key") or "").strip():
        set_env({key_env: d["key"].strip()})
    return jsonify(llm.status())


@app.delete("/api/llm/custom/<pid>")
def api_llm_custom_delete(pid):
    cfg = proj.load_config()
    p = (cfg.get("llm_providers") or {}).pop(pid, None)
    if not p or not pid.startswith("custom_"):
        return jsonify({"error": "fournisseur personnalisé introuvable"}), 404
    cfg["writers"] = [w for w in cfg.get("writers") or [] if w != pid]
    (cfg.get("llm_models") or {}).pop(pid, None)
    save_config(cfg)
    if p.get("key_env"):
        set_env({p["key_env"]: ""})
    return jsonify(llm.status())


@app.get("/api/llm/models/<name>")
def api_llm_models(name):
    try:
        return jsonify(llm.list_models(name))
    except llm.LLMError as e:
        return jsonify({"error": str(e)}), 400


def set_env(values):
    """Met à jour .env (droits 600) et l'environnement du serveur. Valeur vide = supprimer."""
    env = os.path.join(ROOT, ".env")
    lines = [ln for ln in open(env, encoding="utf-8").read().splitlines()
             if ln.split("=", 1)[0].strip() not in values] if os.path.exists(env) else []
    lines += [f"{k}={v}" for k, v in values.items() if v]
    with open(env, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(env, 0o600)
    for k, v in values.items():
        if v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)


PREVIEW_LOCK = threading.Lock()


@app.post("/api/preview-voice")
def preview_voice():
    name = (request.get_json(force=True) or {}).get("name", "")
    voice = next((v for v in voices.load_voices() if v["name"] == name), None)
    if not voice or not voice["enabled"]:
        abort(404)
    if voice["engine"] == "piper" and not tts.PiperEngine().voice_ok(voice):
        return jsonify(error="Voix à installer dans Réglages"), 400
    who = voice["name"].split(" (")[0]
    text = (f"[excited] Bonjour, je suis {who} ! [laughs] Voici votre résumé tech et IA du jour."
            if voice["engine"] == "elevenlabs" else f"Bonjour, je suis {who}. Voici votre résumé tech et IA du jour.")
    text = voices.preview_text(voice, text)
    digest = hashlib.md5(json.dumps([voice, text, 2], sort_keys=True).encode()).hexdigest()[:12]
    out = os.path.join(CACHE_DIR, "previews", f"{voice['engine']}_{digest}.wav")
    if not os.path.exists(out):
        with PREVIEW_LOCK:
            engines = tts.make_engines(proj.load_config(), os.path.join(CACHE_DIR, "web_tmp"))
            try:
                engine = engines[voice["engine"]]
                ok, why = engine.available()
                if not ok:
                    return jsonify({"error": why}), 400
                if not engine.voice_ok(voice):
                    return jsonify(error="Modèle à télécharger dans Réglages → Voix"), 400
                pcm, _ = engine.synth(voice, text)
            except Exception as e:  # noqa: BLE001
                return jsonify({"error": str(e)}), 500
            finally:
                for e in engines.values():
                    e.close()
            os.makedirs(os.path.dirname(out), exist_ok=True)
            write_wav(out, pcm)
    return send_file(out, mimetype="audio/wav")


@app.post("/api/logo")
def logo_upload():
    f = request.files.get("file")
    if not f:
        abort(400)
    from PIL import Image
    os.makedirs(ASSETS_DIR, exist_ok=True)
    Image.open(f.stream).convert("RGBA").save(os.path.join(ASSETS_DIR, "logo.png"))
    return jsonify({"ok": True})


@app.delete("/api/logo")
def logo_delete():
    path = os.path.join(ASSETS_DIR, "logo.png")
    if os.path.exists(path):
        os.remove(path)
    return jsonify({"ok": True})


@app.get("/api/logo")
def logo_get():
    path = os.path.join(ASSETS_DIR, "logo.png")
    if not os.path.exists(path):
        abort(404)
    return send_file(path, max_age=0)


@app.post("/api/music")
def music_upload():
    os.makedirs(MUSIC_DIR, exist_ok=True)
    for f in request.files.getlist("files"):
        name = os.path.basename(f.filename or "")
        if name.lower().endswith(MUSIC_EXT):
            f.save(os.path.join(MUSIC_DIR, name))
    return jsonify({"ok": True})


@app.delete("/api/music/<name>")
def music_delete(name):
    path = os.path.join(MUSIC_DIR, os.path.basename(name))
    if os.path.exists(path):
        os.remove(path)
    return jsonify({"ok": True})


@app.get("/api/music/<name>")
def music_get(name):
    path = os.path.join(MUSIC_DIR, os.path.basename(name))
    if not os.path.exists(path):
        abort(404)
    return send_file(path)


@app.post("/api/elevenlabs-key")
def elevenlabs_key():
    key = ((request.get_json(force=True) or {}).get("key") or "").strip()
    env = os.path.join(ROOT, ".env")
    lines = [ln for ln in open(env, encoding="utf-8").read().splitlines()
             if not ln.startswith("ELEVENLABS_API_KEY=")] if os.path.exists(env) else []
    lines.append(f"ELEVENLABS_API_KEY={key}")
    with open(env, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(env, 0o600)
    os.environ["ELEVENLABS_API_KEY"] = key
    if not key:
        os.environ.pop("ELEVENLABS_API_KEY", None)
    return jsonify({"ok": True})



# ---------------------------------------------------------------- dossier des voix

def voices_dir_info():
    d = paths.voices_dir()
    size, files = storage.folder_size(d) if os.path.isdir(d) else (0, 0)
    return {"path": d, "default": paths.VOICES_DIR, "custom": d != paths.VOICES_DIR,
            "exists": os.path.isdir(d), "bytes": size, "files": files}


@app.get("/api/voice-models")
def voice_models():
    with voice_store.LOCK:
        items = voice_store.catalog() + voice_sources.catalog()
        return jsonify(items=items, folder=paths.voices_dir(), shared=paths.voices_dir() != paths.VOICES_DIR,
                       checked=voice_store.LAST_CHECK)


@app.post("/api/voice-models/refresh")
def refresh_models():
    data = request.get_json() or {}
    repo = data.get("repo", "").strip()
    force = data.get("force") is True

    def refresh(log, progress):
        errors, added = [], 0
        if not repo:
            progress(.1, "Catalogue officiel Piper")
            try:
                added += voice_store.refresh(force)
            except (OSError, ValueError, KeyError, TypeError):
                errors.append("Piper officiel")
        progress(.4, "Dépôts communautaires")
        try:
            count, failures = voice_sources.refresh(force, repo)
            added += count
            errors.extend(failures)
        except (OSError, KeyError, ValueError, TypeError):
            if repo:
                raise ValueError("Dépôt introuvable ou sans nouveau modèle compatible.") from None
            errors.append("communauté")
        return {"added": added, "errors": errors}

    return jsonify(job=submit(refresh, parallel=True))


@app.post("/api/voice-models/<key>")
def change_model(key):
    data = request.get_json() or {}
    action = data.get("action")
    community = key.startswith("hf-")
    known = any(m["id"] == key for m in voice_sources.catalog()) if community else key in voice_store.MODELS
    if not known or action not in ("install", "delete", "enable", "disable"):
        return jsonify(error="Modèle ou action inconnue"), 400
    if action == "delete" and data.get("confirm") != key:
        return jsonify(error="Confirmation requise pour supprimer ce modèle."), 400
    folder = data.get("folder")

    def change(log, progress):
        progress(0, "Préparation")
        if key != voice_store.MG and not community and folder != paths.voices_dir():
            raise ValueError("Le dossier des voix a changé. Actualise le catalogue.")
        if action == "install":
            (voice_sources if community else voice_store).install(key, progress)
        else:
            with PREVIEW_LOCK:
                if action == "delete":
                    if community:
                        voice_sources.remove(key)
                    else:
                        voice_store.remove(key, str(voice_store.MG_DIR) if key == voice_store.MG else folder)
                else:
                    voice_store.set_enabled(key, action == "enable")
        return {"ok": True}
    # La file de rendu empêche la suppression pendant la synthèse d'une vidéo.
    return jsonify(job=submit(change))


@app.get("/api/voices-dir")
def voices_dir_get():
    return jsonify(voices_dir_info())


@app.post("/api/voices-dir")
def voices_dir_set():
    with voice_store.LOCK:
        return _set_voices_dir()


def _set_voices_dir():
    """{path, move} : move=True déplace les voix actuelles (sans doublon), sinon utilise le dossier tel quel.
    path vide = revenir au dossier voices/ du projet."""
    body = request.get_json(force=True) or {}
    current = paths.voices_dir()
    target = os.path.abspath(os.path.expanduser((body.get("path") or "").strip())) if body.get("path") else paths.VOICES_DIR
    err = storage.check_target(current, target)
    if err:
        return jsonify({"error": err}), 400
    report = {"moved": 0, "deduplicated": 0, "saved_bytes": 0, "conflicts": []}
    try:
        os.makedirs(target, exist_ok=True)
        if body.get("move"):
            report = storage.merge_into(current, target)
        paths.set_voices_dir(target)
    except OSError as e:
        return jsonify({"error": f"Impossible d'utiliser ce dossier : {e.strerror or e}"}), 400
    return jsonify({**voices_dir_info(), **report})


@app.post("/api/voices-dir/open")
def voices_dir_open():
    d = paths.voices_dir()
    os.makedirs(d, exist_ok=True)
    opener = "xdg-open" if os.name != "nt" and shutil.which("xdg-open") else ("open" if shutil.which("open") else None)
    if os.name == "nt":
        os.startfile(d)  # noqa: S606 - dossier local choisi par l'utilisateur
    elif opener:
        import subprocess
        subprocess.Popen([opener, d], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        return jsonify({"error": "Aucun gestionnaire de fichiers trouvé", "path": d}), 400
    return jsonify({"ok": True, "path": d})

def serve(port=7860, open_browser=True):
    url = f"http://127.0.0.1:{port}"
    print(f"🌐 Interface : {url}  (Ctrl+C pour arrêter)")
    if open_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
