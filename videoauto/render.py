"""Pipeline complet : projet -> voix/lecture -> musique -> vidéos (plusieurs formats) -> extras -> historique."""
import concurrent.futures as cf
import datetime
import math
import os
import urllib.parse
import random
import re
import shutil
import time

import numpy as np

from . import reuse, ai_images, audio, captions, cards, history, hyper, multilingual, music, project as proj, tts, voices
from .media import FPS, TRANSITIONS, assemble, ffmpeg, probe_duration, render_card, render_slide
from .paths import ASSETS_DIR, MUSIC_DIR, OUTPUT_DIR, STUDIO_DIR
from .theme import Theme

FORMATS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1)}
FORMAT_SUFFIX = {"16:9": "16x9", "9:16": "9x16", "1:1": "1x1"}

DEFAULTS = {
    "mode": "voice",               # voice | read
    "formats": ["16:9"],
    "resolution": 720,             # côté court : 720 ou 1080
    "theme": "tech",
    "title": "Résumé Tech & IA",
    "intro": True, "outro": True,
    "outro_title": "À demain !", "outro_subtitle": "Abonne-toi pour ne rien rater",
    "subtitles": True, "karaoke": True,
    "text_style": "auto",          # auto | subtitle | center
    "slide_titles": True,          # bandeau titre animé si le slide a un "title"
    "ken_burns": True,
    "transitions": "random",       # random | none | fade | slideleft | ...
    "transition_duration": 0.5,
    "music": True, "music_volume": 0.35, "transition_whoosh": True,
    "progress_bar": False,
    "logo": True,                  # assets/logo.png s'il existe
    "loudness": -14,
    "reading_speed": 15,           # caractères / seconde en mode lecture
    "min_slide": 3.0,              # durée mini d'un slide en mode lecture / sans texte
    "logo_asset": "", "music_track": "", "music_asset": "", "pitch": 0,
    "slide_tail": 0.6, "speed": 1.0, "pronunciation": "", "ticker": "",
    "ai_images": False, "ai_image_model": None,
    "cover": "mosaic",             # slide d'ouverture (« cover ») : mosaic | summary | first | ai | none
    "voice": None, "engine": None, "voice_mode": "per_video",
    "engines": voices.DEFAULT_ENGINES,
    "hashtags": ["#tech", "#IA"],
    "workers": 4,
    "seed": None,
    "add_to": None,                # id d'une vidéo de l'historique : on lui ajoute seulement les formats manquants
    "renderer": "ffmpeg",          # ffmpeg (rapide) | hyperframes (motion design, plus lent)
    "hook": True,                  # 9:16 : l'intro affiche l'accroche du projet sur la 1re image
    "highlights": True, "typography": {},
    "preview": False,              # aperçu rapide : 360p, 1er format, pas d'historique
    "lang": None,                  # langue du projet (filtre les voix) ; défaut : celle du projet, sinon fr
}
INTRO_DUR, OUTRO_DUR = 4.0, 3.5


def dims(fmt, res):
    a, b = FORMATS[fmt]
    if a >= b:
        return int(round(res * a / b / 2) * 2), res
    return res, int(round(res * b / a / 2) * 2)


def merge_options(cfg, project, overrides):
    opts = dict(DEFAULTS)
    for src in (cfg, project.get("options") or {}, overrides or {}):
        opts.update({k: v for k, v in src.items() if v is not None and not k.startswith("_")})
    if project.get("title"):
        opts["title"] = project["title"]
    opts["lang"] = opts.get("lang") or project.get("lang") or "fr"
    if opts["lang"] in multilingual.DEFAULT_TEXT:
        for key, text in zip(("title", "outro_title", "outro_subtitle"), multilingual.DEFAULT_TEXT[opts["lang"]]):
            if opts[key] == DEFAULTS[key] and not (key == "title" and project.get("title")):
                opts[key] = text
    if isinstance(opts["formats"], str):
        opts["formats"] = ["16:9", "9:16", "1:1"] if opts["formats"] == "all" else opts["formats"].split(",")
    if not isinstance(opts["formats"], list) or not opts["formats"] or not all(isinstance(f, str) for f in opts["formats"]):
        raise ValueError("Choisis au moins un format valide")
    opts["formats"] = list(dict.fromkeys(opts["formats"]))
    bad = [f for f in opts["formats"] if f not in FORMATS]
    if bad:
        raise ValueError(f"Format inconnu : {bad} (choix : 16:9, 9:16, 1:1, all)")
    return opts


def slugify(text):
    s = re.sub(r"[^\w]+", "-", text.lower()).strip("-")
    return s[:40] or "video"


def frames(seconds):
    return max(1, math.ceil(seconds * FPS))


class Reporter:
    def __init__(self, progress, log):
        self.cb, self.log = progress, log
        self.t0 = time.time()

    def __call__(self, frac, msg):
        if self.cb:
            self.cb(max(0.0, min(1.0, frac)), msg)


def render(project, overrides=None, progress=None, log=print, *, tracks=None, dub=False, group=None):
    """Lance le rendu ; en cas d'échec, le dossier incomplet est supprimé."""
    holder = {}
    try:
        return _render(project, overrides, progress, log, holder, tracks, dub, group)
    except BaseException:
        if holder.get("run_dir"):
            shutil.rmtree(holder["run_dir"], ignore_errors=True)
        raise


def _render(project, overrides, progress, log, holder, tracks, dub, group):
    t0 = time.time()
    rep = Reporter(progress, log)
    cfg = proj.load_config()
    opts = merge_options(cfg, project, overrides)
    proj.validate(project)
    exact_transition = opts["transitions"] in ("fadeblack","smoothright","circleclose","radial","dissolve","hblur")
    if exact_transition or opts["ticker"] or any(
            s.get("extras") or s.get("graphic") or (s.get("transition") and opts["transitions"] != "none")
            for s in project["slides"]):
        opts.update(renderer="ffmpeg")
    if tracks:
        opts.update(renderer="ffmpeg")
        if opts["cover"] in ("summary", "mosaic"):
            opts["cover"] = "first"
    headings = multilingual.LABELS.get(opts["lang"], multilingual.LABELS["fr"])
    seed = opts["seed"] if opts["seed"] is not None else random.randrange(1_000_000)
    random.seed(seed)
    rnd = random.Random(seed)
    theme = Theme(opts["theme"], random.Random(seed), opts["typography"])
    voice_mode = opts["mode"] == "voice"

    preview = bool(opts["preview"])
    if preview:
        opts.update(resolution=360, formats=opts["formats"][:1], workers=max(4, int(opts["workers"])))
    if opts["renderer"] == "hyperframes":
        ok, why = hyper.available()
        if not ok:
            log(f"   ⚠️  {why} → rendu ffmpeg")
            opts["renderer"] = "ffmpeg"
    date_txt = cards.date_text(opts["lang"])

    base = history.find(opts["add_to"]) if opts.get("add_to") and not preview else None
    if base:  # ajout d'un format à une vidéo existante : même dossier, même entrée d'historique
        opts["formats"] = [f for f in opts["formats"] if f not in base["videos"]]
        if not opts["formats"]:
            raise ValueError("Cette vidéo existe déjà dans ce format")
        run_id = base["id"]
        run_dir = os.path.join(OUTPUT_DIR, run_id)
        tmp = holder["run_dir"] = os.path.join(run_dir, ".tmp")  # en cas d'échec, on ne supprime que le temporaire
    else:
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
        run_id = f"{stamp}_{slugify(project.get('name') or opts['title'])}"
        run_dir = os.path.join(OUTPUT_DIR, ".previews" if preview else "", run_id)
        os.makedirs(run_dir, exist_ok=False)
        holder["run_dir"] = run_dir
        tmp = os.path.join(run_dir, ".tmp")
    os.makedirs(tmp, exist_ok=True)
    log(f"🎲 Seed {seed} — mode {'voix' if voice_mode else 'lecture'} — thème {theme.name} — "
        f"formats {', '.join(opts['formats'])} — rendu {opts['renderer']}{' — APERÇU' if preview else ''}")

    slides = [dict(s) for s in project["slides"]]

    # ---------- 1. images IA (optionnel) et couverture
    warnings = []
    cover_idx, cover_style = None, opts.get("cover") or "none"
    if slides and slides[0].get("cover") and not slides[0]["image"] and cover_style != "none":
        cover_idx = 0
    topics = [(s["title"] or s["text"][:60], s["image"] if s["image"] and not proj.is_video(s["image"]) else None)
              for s in slides[1:] if (s["title"] or s["text"]) and not s.get("outro")]
    if topics and len(topics) > 2 and not topics[-1][1]:
        topics = topics[:-1]  # le dernier slide sans image est la conclusion
    wanted = [s for s in slides if not s["image"] and not s.get("cover") and ai_images.prompt_for(s)] \
        if opts["ai_images"] else []
    if cover_idx is not None and cover_style == "ai":
        wanted.insert(0, slides[0])
    for i, s in enumerate(wanted):
        prompt = ai_images.prompt_for(s) if not s.get("cover") else (s.get("image_prompt") or (
            "Editorial news collage, no text, no letters, illustrating: " + "; ".join(t for t, _ in topics[:5])))
        try:
            s["image"], _ = ai_images.generate(prompt, "16:9", opts["ai_image_model"], log)
        except ai_images.QuotaError as e:
            warnings.append(f"Images IA : {e}. {len(wanted) - i} image(s) non générée(s)")
            break  # même refus pour les suivantes
        except (RuntimeError, OSError) as e:
            warnings.append(f"Image IA du slide « {s['title'] or s['text'][:30]} » impossible : {e}")
    if cover_idx is not None:
        if slides[0]["image"]:  # image IA réussie
            cover_idx = None
        elif cover_style == "first":
            first = next((p for _, p in topics if p), None)
            slides[0]["image"], cover_idx = first, None
            if first:
                slides[0]["image_credit"] = next((s.get("image_credit") for s in slides[1:] if s["image"] == first), None)
        else:
            cover_style = "mosaic" if cover_style == "ai" else cover_style  # image IA impossible
            if cover_style == "mosaic" and sum(1 for _, p in topics if p) < 2:
                cover_style = "summary"
            slides[0]["_cover"] = cover_style
            log(f"   🧩 Couverture : {'mosaïque des sujets' if cover_style == 'mosaic' else 'sommaire'}")
    for w in warnings:
        log(f"   ⚠️  {w}")

    # ---------- 2. voix ou timings de lecture
    rep(0.02, "Préparation")
    engine_name, chosen = None, []
    spoken = [tts.clean(s["text"]) for s in slides]
    recordings = {}
    if voice_mode and (any(spoken) or any(s.get("recording") for s in slides)):
        engines = {}
        scripts = tracks if dub else {opts["lang"]: project}
        try:
            for number, (lang, script) in enumerate(scripts.items()):
                settings = dict(opts, lang=lang)
                if number:
                    settings["voice"] = opts.get("language_voices", {}).get(lang)
                overrides_by_slide = [s.get("voice") for s in script["slides"]]
                log(f"🎙 {lang.upper()}")
                texts = [None if s.get("recording") else s["text"] or None for s in script["slides"]]
                engine, selection = "micro", []
                if any(texts):
                    if not engines:
                        engines = tts.make_engines(opts, tmp)
                    engine, selection, recordings[lang] = voices.synthesize(
                        texts, engines, settings, log,
                        progress=lambda f, m: rep(0.02 + 0.28 * (number + f) / len(scripts), f"{lang} · {m}"),
                        slide_voices=overrides_by_slide)
                    selection = [v for v,t in zip(selection,texts) if t]
                    if any(s.get("recording") for s in script["slides"]):
                        engine += " + micro"
                else:
                    recordings[lang] = [None]*len(texts)
                for i, slide in enumerate(script["slides"]):
                    if not slide.get("recording"):
                        continue
                    pcm = audio.normalize_voice(tts.read_wav(slide["recording"]))
                    words = tts.spread_words(tts.clean(slide["text"]).split(), *tts.speech_bounds(pcm))
                    recordings[lang][i] = (pcm,words)
                    log(f"   Micro · slide {i+1} · {len(pcm)/tts.SR:.1f} s")
                if not number:
                    engine_name, chosen = engine, selection
        finally:
            for e in engines.values():
                e.close()
    results = recordings.get(opts["lang"], [None] * len(slides))

    # durée et contenu texte de chaque slide
    plan = []
    for i, s in enumerate(slides):
        text = spoken[i]
        has_media = bool(s["image"]) or bool(s.get("_cover"))
        res = results[i]
        if res:
            pcm, words = res
            length = len(pcm) / tts.SR + opts["slide_tail"]
        elif text and not voice_mode:
            pcm, words = None, captions.reading_words(text, opts["reading_speed"])
            length = max(opts["min_slide"], words[-1].end + 0.9)
        else:
            pcm, words = None, []
            length = opts["min_slide"]
            if has_media and proj.is_video(s["image"]) and not s["duration"]:
                length = min(60.0, probe_duration(s["image"]) or opts["min_slide"])
        if s["duration"]:
            length = max(length, s["duration"]) if pcm is not None else s["duration"]
        if tracks:
            if not voice_mode and not s["duration"]:
                for script in tracks.values():
                    words_read = captions.reading_words(tts.clean(script["slides"][i]["text"]), opts["reading_speed"])
                    if words_read:
                        length = max(length, words_read[-1].end + 0.9)
            for recording in recordings.values():
                if recording[i]:
                    length = max(length, len(recording[i][0]) / tts.SR + opts["slide_tail"])
        style = opts["text_style"]
        if style == "auto":
            style = "center" if (not voice_mode and len(text) <= 140 and not (not has_media and s["title"])) \
                else "subtitle"
        if style == "center" and s.get("_cover"):
            style = "subtitle"  # la couverture reste visible : texte en bas
        if tracks or not text or (voice_mode and not opts["subtitles"]):
            style = None
        if style == "center" and not voice_mode:  # le texte centré reste affiché pendant tout le slide
            length = max(length, opts["min_slide"])
        plan.append({"slide": s, "text": text, "pcm": pcm, "words": words, "frames": frames(length),
                     "style": style, "card": not has_media})

    # ---------- 3. timeline
    trans_frames = 0 if opts["transitions"] == "none" else round(opts["transition_duration"] * FPS)
    # Un fondu ne doit pas dépasser le clip qui le reçoit.
    trans_frames = min(trans_frames, *(p["frames"] for p in plan))
    parts = []  # (type, frames, index)
    if opts["intro"]:
        parts.append(("intro", frames(INTRO_DUR), None))
    parts += [("slide", p["frames"], i) for i, p in enumerate(plan)]
    if opts["outro"]:
        parts.append(("outro", frames(OUTRO_DUR), None))
    starts, t = [], 0
    for _, n, _ in parts:
        starts.append(t / FPS)
        t += n
    total = t / FPS
    names = TRANSITIONS if opts["transitions"] in ("random", "none") else [opts["transitions"]]
    trans = [rnd.choice(names) for _ in range(len(parts) - 1)]
    for i, (_, _, idx) in enumerate(parts[:-1]):
        if idx is not None and slides[idx].get("transition") in TRANSITIONS:
            trans[i] = slides[idx]["transition"]
    log(f"⏱  Durée totale : {total:.1f}s ({len(plan)} slides)")

    # ---------- 4. audio : voix + musique + mixage
    rep(0.32, "Musique")
    user_tracks = sorted(os.path.join(MUSIC_DIR, f) for f in os.listdir(MUSIC_DIR)
                         if f.lower().endswith((".mp3", ".wav", ".ogg", ".m4a", ".flac"))) \
        if os.path.isdir(MUSIC_DIR) else []
    user_track = rnd.choice(user_tracks) if (opts["music"] and user_tracks) else None
    if opts["music"] and opts["music_asset"]:
        if not re.fullmatch(r"[0-9a-f]{64}\.(mp3|wav|ogg|m4a|flac)",opts["music_asset"]):
            raise ValueError("Musique invalide")
        user_track = os.path.join(STUDIO_DIR,"music",opts["music_asset"])
        if not os.path.isfile(user_track) or os.path.islink(user_track):
            raise ValueError("Musique du projet introuvable")
    elif opts["music"] and opts["music_track"]:
        user_track = next((t for t in user_tracks if os.path.basename(t)==opts["music_track"]),None)
        if not user_track:
            raise ValueError("Musique absente. Importe-la dans Réglages ou sélectionne Automatique.")
    soundtrack = os.path.join(tmp, "soundtrack.wav")
    whoosh_times = [starts[k] + trans_frames / FPS / 2 for k in range(1, len(parts))]
    desc = music.make_soundtrack(
        soundtrack, total, intro_dur=INTRO_DUR if opts["intro"] else 0,
        outro_dur=OUTRO_DUR if opts["outro"] else 0,
        transitions=whoosh_times if trans_frames and opts["transition_whoosh"] else [],
        seed=seed, with_music=opts["music"] and not user_track)
    log(f"🎵 {os.path.basename(user_track) if user_track else desc if opts['music'] else 'sans musique'}")
    mixes = {}
    for number, (lang, recording) in enumerate((recordings or {opts["lang"]: None}).items()):
        voice_wav = None
        if recording:
            track = []
            for kind, n, idx in parts:
                target = int(round(n / FPS * tts.SR))
                pcm = recording[idx][0] if kind == "slide" and recording[idx] else None
                if pcm is None:
                    track.append(np.zeros(target, np.float32))
                else:
                    track.append(np.pad(pcm, (0, max(0, target - len(pcm))))[:target])
            voice_wav = os.path.join(tmp, "voice.wav")
            audio.write_wav(voice_wav, audio.normalize_voice(np.concatenate(track)))

        final_audio = os.path.join(tmp, "secondary.wav" if number else "primary.wav")
        audio.mix(final_audio, total, soundtrack, voice=voice_wav, user_track=user_track,
                  volume=opts["music_volume"], intro_end=INTRO_DUR if opts["intro"] else 0,
                  outro_start=total - (OUTRO_DUR if opts["outro"] else 0), loudness=opts["loudness"],
                  tmp_mix=os.path.join(tmp, "mix_raw.wav"))

        if number:
            mixes[lang] = os.path.join(tmp, f"mix-{lang}.m4a")
            ffmpeg("-i", final_audio, "-c:a", "aac", "-b:a", "192k", mixes[lang])
    final_audio = os.path.join(tmp, "primary.wav")
    subtitles = multilingual.write_tracks(tracks, recordings, parts, starts, opts, run_dir) if tracks else {}

    # ---------- 5. vidéo, pour chaque format
    logo = os.path.join(ASSETS_DIR, "logo.png")
    logo = logo if opts["logo"] and os.path.exists(logo) else None
    if opts["logo_asset"] == "none":
        logo = None
    elif opts["logo_asset"]:
        if not re.fullmatch(r"[0-9a-f]{64}\.png",opts["logo_asset"]):
            raise ValueError("Logo invalide")
        logo = os.path.join(STUDIO_DIR,"media",opts["logo_asset"])
        if not os.path.isfile(logo) or os.path.islink(logo):
            raise ValueError("Logo du projet introuvable")
    outputs = {}
    nf = len(opts["formats"])
    for fi, fmt in enumerate(opts["formats"]):
        W, H = dims(fmt, int(opts["resolution"]))
        L = captions.Layout(W, H)
        sfx = FORMAT_SUFFIX[fmt]
        base_p = 0.36 + 0.56 * fi / nf
        span_p = 0.56 / nf
        log(f"🎬 Format {fmt} ({W}x{H})")
        if cover_idx is not None:  # couverture dessinée à la taille de ce format
            plan[cover_idx]["slide"]["image"] = cards.cover(
                os.path.join(tmp, f"{sfx}_cover.png"), W, H, cover_style, topics, theme, seed=seed)
        out_file = os.path.join(run_dir, f"video_{sfx}.mp4")
        if opts["renderer"] == "hyperframes":
            rep(base_p, f"{fmt} : rendu HyperFrames")
            try:
                wd = hyper.build_project(
                    os.path.join(tmp, f"hf_{sfx}"), W=W, H=H, FPS=FPS, total=total, parts=parts, starts=starts,
                    plan=plan, opts=opts, theme=theme, trans=trans, trans_frames=trans_frames, logo=logo,
                    project=project, seed=seed, voice_mode=voice_mode, date_txt=date_txt)
                hyper.render(wd, out_file, final_audio, total, quality="draft" if preview else "looks", log=log)
                outputs[fmt] = out_file
                continue
            except (hyper.HyperError, OSError) as e:
                log(f"   ⚠️  HyperFrames a échoué ({str(e)[:300]}) → rendu ffmpeg pour ce format")

        jobs = []
        for k, (kind, n, idx) in enumerate(parts):
            extra = trans_frames if k < len(parts) - 1 else 0
            out = os.path.join(tmp, f"{sfx}_part_{k:03d}.mp4")
            if kind in ("intro", "outro"):
                title = opts["title"] if kind == "intro" else opts["outro_title"]
                sub = date_txt if kind == "intro" else opts["outro_subtitle"]
                if kind == "intro" and H > W and opts["hook"] and project.get("hook"):
                    title, sub = project["hook"], opts["title"]
                if tracks:
                    title, sub = "", ""
                bg, txt = cards.make_card(tmp, f"{sfx}_{kind}", W, H, title, sub, theme, seed=seed)
                jobs.append((render_card, (bg, txt, out, W, H, n + extra),
                             dict(text_in=min(1.4, INTRO_DUR * 0.4) if kind == "intro" else 0.0,
                                  fade_in=0.3 if kind == "intro" else 0.0,
                                  fade_out=1.0 if kind == "outro" else 0.0)))
            else:
                p = plan[idx]
                s = p["slide"]
                media = s["image"]
                if p["card"]:
                    media = cards.slide_card(os.path.join(tmp, f"{sfx}_card_{idx}.png"), W, H, s["title"] if not tracks and opts["slide_titles"] else "", theme,
                                             seed=seed + idx)
                if s.get("extras"):
                    media = [media,*s["extras"]]
                dur = n / FPS
                spans = None
                karaoke = bool(opts["karaoke"] and voice_mode and p["pcm"] is not None and p["words"])
                centered = p["style"] == "center" and karaoke
                if p["style"] == "subtitle" or centered:
                    limit = int(L.max_chars * (.65 if centered else 1) / theme.scale(p["style"]))
                    spans = captions.cue_spans(captions.group_words(p["words"], limit), dur - .1)
                ass = os.path.join(tmp, f"{sfx}_slide_{idx}.ass")
                captions.write_slide_ass(
                    ass, L, theme, spans=spans,
                    karaoke=karaoke, centered=centered,
                    highlight=s.get("highlight") if opts["highlights"] and not tracks else None,
                    center_text=p["text"] if p["style"] == "center" else None,
                    title=s["title"] if (not tracks and opts["slide_titles"] and s["title"] and not p["card"]) else None,
                    duration=dur, ticker=opts["ticker"], graphic=s.get("graphic"))
                motion = s.get("motion") or opts["ken_burns"]
                if motion=="fixed" or s.get("graphic") or s.get("extras"):
                    motion = False
                jobs.append((reuse.clip, (render_slide, media, out, W, H, n + extra, ass, motion,
                                            random.Random(seed * 31 + idx), tmp), {}))
            jobs[-1] = jobs[-1] + (out, n)

        done = 0
        with cf.ThreadPoolExecutor(max_workers=max(1, int(opts["workers"]))) as pool:
            futs = [pool.submit(fn, *a, **kw) for fn, a, kw, _, _ in jobs]
            for f in cf.as_completed(futs):
                f.result()
                done += 1
                rep(base_p + span_p * 0.75 * done / len(jobs), f"{fmt} : clip {done}/{len(jobs)}")

        rep(base_p + span_p * 0.8, f"{fmt} : assemblage")
        assemble([(j[3], j[4]) for j in jobs], out_file, W, H, final_audio, total,
                 transitions=trans, trans_frames=trans_frames, logo=logo,
                 progress_color=theme.accent_hex if opts["progress_bar"] else None)
        if tracks:
            multilingual.mux(out_file, subtitles, mixes, tmp)
        outputs[fmt] = out_file

    if preview:  # aperçu : juste la vidéo ; on ne garde que les 5 derniers aperçus
        shutil.rmtree(tmp, ignore_errors=True)
        prev_dir = os.path.dirname(run_dir)
        for old in sorted(os.listdir(prev_dir))[:-5]:
            shutil.rmtree(os.path.join(prev_dir, old), ignore_errors=True)
        rep(1.0, "Aperçu prêt")
        rel = lambda p: os.path.relpath(p, OUTPUT_DIR)  # noqa: E731
        log(f"✅ Aperçu en {round(time.time() - t0)}s")
        return {"timeline": [{"kind": kind, "duration": count / FPS, "index": idx,
                              "transition": trans[k] if trans_frames and k < len(trans) else "none"}
                             for k, (kind, count, idx) in enumerate(parts)],
                "id": run_id, "preview": True, "title": opts["title"], "duration": round(total, 1),
                "videos": {f: rel(p) for f, p in outputs.items()}, "render_time": round(time.time() - t0)}

    # ---------- 6. extras : miniatures, sous-titres .srt, description + chapitres
    rep(0.94, "Miniature, sous-titres, description")
    first_img = next((p["slide"]["image"] for p in plan if p["slide"]["image"] and not p["slide"].get("_cover")
                      and not proj.is_video(p["slide"]["image"])), None)
    head_title = opts["title"]
    thumbs = {}
    for fmt in dict.fromkeys(["16:9"] + opts["formats"]):  # la miniature 16:9 (YouTube) est toujours faite
        W, H = dims(fmt, 720)
        path = os.path.join(run_dir, f"miniature_{FORMAT_SUFFIX[fmt]}.png")
        cards.thumbnail(path, W, H, head_title, date_txt, theme, image=first_img, seed=seed)
        thumbs[fmt] = path

    L16 = captions.Layout(1280, 720)
    srt_cues, chapters = [], []
    slide_parts = [(k, p) for k, p in enumerate(parts) if p[0] == "slide"]
    for k, (_, n, idx) in slide_parts:
        p = plan[idx]
        off = starts[k]
        label = p["slide"]["title"] or (captions.short_label(p["text"]) if p["text"] else f"{headings[4]} {idx + 1}")
        chapters.append((off if chapters else 0.0, label))
        if p["style"] == "center":
            srt_cues.append((off + 0.2, off + n / FPS - 0.15, p["text"]))
        elif p["words"]:
            for s0, s1, ws in captions.cue_spans(captions.group_words(p["words"], L16.max_chars), n / FPS):
                srt_cues.append((off + s0, off + s1, " ".join(w.text for w in ws)))
    srt = os.path.join(run_dir, "sous-titres.srt")
    if tracks:
        srt = subtitles[opts["lang"]]["srt"]
    else:
        captions.write_srt(srt, srt_cues)

    hashtags = project.get("hashtags") or opts["hashtags"]
    lines = [project.get("youtube_title") or head_title, date_txt, ""]
    if project.get("description"):
        lines += [project["description"], ""]
    if len(chapters) >= 3 and all(chapters[i + 1][0] - chapters[i][0] >= 10 for i in range(len(chapters) - 1)):
        lines += [headings[0] + " :"] + [f"{captions.fmt_ts(t)} {lbl}" for t, lbl in chapters] + [""]
    else:
        lines += [headings[1] + " :"] + [f"{captions.fmt_ts(t)} {lbl}" for t, lbl in chapters] + [""]
    if project.get("sources"):
        def src_name(x):
            name = x.get("source") or ""
            return name if name and name != "recherche web" else urllib.parse.urlparse(x["url"]).netloc.replace("www.", "")
        lines += [headings[2] + " :"] + [f"- {src_name(x)} : {x.get('title', '')}\n  {x['url']}".replace(" : \n", "\n")
                                  for x in project["sources"] if x.get("url")] + [""]
    credits = sorted({p["slide"]["image_credit"] for p in plan if p["slide"].get("image_credit")})
    credits = sorted(set(credits).union(c for p in plan for c in p["slide"].get("extra_credits",[]) if c))
    if credits:
        lines += [headings[3] + " : " + ", ".join(credits), ""]
    lines.append(" ".join(hashtags))
    desc_file = os.path.join(run_dir, "description.txt")
    with open(desc_file, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")

    # ---------- 7. historique + copie « video_finale.mp4 »
    if not base:
        resolved = dict(project, slides=[dict(p["slide"], image=None) if p["slide"].get("_cover")
                                         else p["slide"] for p in plan])
        history.snapshot(resolved, run_dir)
        main_video = outputs[opts["formats"][0]]
        shutil.copy2(main_video, os.path.join(OUTPUT_DIR, "video_finale.mp4"))
    if chosen:
        voices.remember(chosen[0]["name"])
    shutil.rmtree(tmp, ignore_errors=True)

    rel = lambda p: os.path.relpath(p, OUTPUT_DIR)  # noqa: E731
    entry = {
        "id": run_id, "date": datetime.datetime.now().isoformat(timespec="seconds"), "title": head_title,
        "name": project.get("name", ""), "seed": seed, "mode": opts["mode"], "theme": opts["theme"],
        "engine": engine_name, "voices": sorted({v["name"] for v in chosen}), "duration": round(total, 1),
        "source_urls": [s["url"] for s in project.get("sources",[]) if s.get("url")],
        "slides": len(plan), "videos": {f: rel(p) for f, p in outputs.items()},
        "thumbnails": {f: rel(p) for f, p in thumbs.items()},
        "srt": rel(srt), "description": rel(desc_file), "render_time": round(time.time() - t0),
        "options": {k: opts[k] for k in ("mode", "formats", "theme", "typography", "karaoke", "transitions", "music",
                                         "progress_bar", "intro", "outro", "resolution", "text_style", "renderer",
                                         "lang", "voice", "voice_mode", "cover", "music_volume", "slide_titles",
                                         "subtitles", "ken_burns", "logo", "hook", "highlights", "ticker",
                                         "logo_asset", "music_track", "music_asset", "pitch", "speed", "slide_tail", "pronunciation","outro_title","outro_subtitle")},
        "youtube_title": project.get("youtube_title") or head_title, "lang": opts["lang"],
    }
    if group:
        entry["group"] = group
    if tracks:
        entry["tracks"] = {code: {key: rel(path) for key, path in files.items()}
                           for code, files in subtitles.items()}
        entry["audio_languages"] = list(recordings)
    if opts["ai_images"]:
        entry["options"]["ai_images"] = True
    if base:
        videos = {**base["videos"], **entry["videos"]}
        order = [f for f in ("16:9", "9:16", "1:1") if f in videos]
        history.update(run_id, videos={f: videos[f] for f in order},
                       thumbnails={**(base.get("thumbnails") or {}), **entry["thumbnails"]},
                       options={**base.get("options", {}), "formats": order})
        log(f"➕ Format(s) {', '.join(opts['formats'])} ajouté(s) à la vidéo existante")
        entry = history.find(run_id)
        entry["render_time"] = round(time.time() - t0)
    else:
        history.add(entry)
    if warnings:
        entry = dict(entry, warnings=warnings)  # affiché à la fin du rendu, pas gardé dans l'historique
    rep(1.0, "Terminé")
    log(f"✅ Terminé en {entry['render_time']}s — {run_dir}")
    return entry
