"""Actucast — ligne de commande.

Exemples :
    ./run.sh                                   # script.json -> vidéo (voix aléatoire)
    ./run.sh mon_dossier/                      # dossier d'images + texte.txt
    ./run.sh mon_dossier/ --mode read          # sans voix : texte à lire + musique
    ./run.sh --format all                      # 16:9 + 9:16 (TikTok/Reels/Shorts) + 1:1
    ./run.sh --web                             # interface web locale
    ./run.sh --watch                           # surveille inbox/ et génère automatiquement
    ./run.sh --history / --redo 1 --voice Tom  # historique / refaire une vidéo
    ./run.sh --news tech_ia                    # cherche l'actu du jour, écrit le script, fait la vidéo
    ./run.sh --news tech_ia --renderer hyperframes --format all --publish
"""
import argparse
import os
import re
import shutil
import sys
import time

from videoauto import history, news, project as proj, publish, render, theme, tts, voices
from videoauto.audio import write_wav
from videoauto.paths import INBOX_DIR, OUTPUT_DIR, ROOT


def cli_progress():
    state = {"msg": None}

    def cb(frac, msg):
        if msg != state["msg"]:
            state["msg"] = msg
            print(f"   [{frac * 100:3.0f}%] {msg}", flush=True)
    return cb


def overrides_from(args):
    o = {
        "mode": args.mode, "theme": args.theme, "resolution": args.res, "voice": args.voice,
        "engine": args.engine, "seed": args.seed, "transitions": args.transitions, "title": args.title,
        "text_style": args.text_style, "renderer": args.renderer, "voice_mode": args.voice_mode,
        "cover": args.cover,
    }
    if args.preview:
        o["preview"] = True
    if args.no_hook:
        o["hook"] = False
    if args.format:
        o["formats"] = args.format
    for flag, key, val in ((args.no_music, "music", False), (args.no_subs, "subtitles", False),
                           (args.no_karaoke, "karaoke", False), (args.no_intro, "intro", False),
                           (args.no_outro, "outro", False), (args.progress_bar, "progress_bar", True),
                           (args.ai_images, "ai_images", True), (args.no_ken_burns, "ken_burns", False)):
        if flag:
            o[key] = val
    return o


# ---------------------------------------------------------------- commandes

def cmd_list_voices():
    engines = tts.make_engines(proj.load_config(), os.path.join(ROOT, "temp"))
    print("Voix (voices.json) — ✅ activée, ⏸  désactivée")
    for e in voices.catalog(engines):
        print(f"\n  [{e['engine']}] {e['label']}" + ("" if e["available"] else f"  ❌ {e['reason']}"))
        for v in e["voices"]:
            print(f"     {'✅' if v['enabled'] and v['ready'] else '⏸ '} {v['name']}")


def cmd_list_elevenlabs():
    engine = tts.ElevenLabsEngine(proj.load_config().get("elevenlabs", {}))
    ok, why = engine.available()
    if not ok:
        sys.exit(f"❌ {why}")
    print("Tes voix ElevenLabs (copie le voice_id dans voices.json) :\n")
    for v in engine.list_voices():
        labels = ", ".join(f"{k}: {x}" for k, x in (v.get("labels") or {}).items())
        print(f"  {v['voice_id']}  {v['name']:<28} {labels}")


def cmd_preview(which):
    out_dir = os.path.join(OUTPUT_DIR, "voix")
    os.makedirs(out_dir, exist_ok=True)
    engines = tts.make_engines(proj.load_config(), os.path.join(ROOT, "temp"))
    try:
        for name in (["elevenlabs"] if which == "elevenlabs" else ["melo", "piper", "mgvoca"]):
            engine = engines[name]
            ok, why = engine.available()
            if not ok:
                print(f"⏭  {name} : {why}")
                continue
            for v in (v for v in voices.load_voices() if v["engine"] == name and v["enabled"] and not v.get("manual") and engine.voice_ok(v)):
                who = v["name"].split(" (")[0]
                text = (f"[excited] Bonjour, je suis {who} ! [laughs] Voici votre résumé tech et IA du jour."
                        if name == "elevenlabs" else f"Bonjour, je suis {who}. Voici votre résumé tech et IA du jour.")
                pcm, _ = engine.synth(v, voices.preview_text(v, text))
                path = os.path.join(out_dir, f"{name}_" + re.sub(r"[^\w]+", "_", v["name"]).strip("_") + ".wav")
                write_wav(path, pcm)
                print("🔊", path)
    finally:
        for e in engines.values():
            e.close()


def cmd_history():
    items = history.load()
    if not items:
        return print("Historique vide.")
    for i, e in enumerate(items, 1):
        voice = f"{e['engine']} / {', '.join(e['voices'])}" if e.get("engine") else "lecture"
        print(f"  {i:>2}. {e['date'][:16].replace('T', ' ')}  {e['title'][:34]:<34} {e['duration']:>6.1f}s  "
              f"{','.join(e['videos'])}  [{voice}]  seed {e['seed']}")
    print("\nRefaire : ./run.sh --redo <n°> [options, ex. --voice Tom --format 9:16]")


def run_project(source, overrides, lang=None):
    project = proj.load(source)
    if lang and lang != (project.get("lang") or "fr"):
        cfg = proj.load_config()
        project = news.translate_project(project, lang, (cfg.get("outro_title", "À demain !"),
                                                         cfg.get("outro_subtitle", "Abonne-toi pour ne rien rater")),
                                         writers=cfg.get("writers"), models=cfg.get("llm_models"))
        overrides = dict(overrides, lang=lang)
    return render.render(project, overrides, progress=cli_progress())


def show_result(entry):
    if entry.get("preview"):
        return print(f"\n👀 Aperçu : output/{next(iter(entry['videos'].values()))}")
    print("\n📁 Fichiers :")
    for f, v in entry["videos"].items():
        print(f"   🎬 {f:<5} output/{v}")
    print(f"   🖼  miniature  output/{next(iter(entry['thumbnails'].values()))}")
    print(f"   💬 output/{entry['srt']}   📝 output/{entry['description']}")
    print("   (copie : output/video_finale.mp4) — refaire : ./run.sh --redo 1")


def cmd_news(args, overrides):
    cfg = proj.load_config()
    ncfg = cfg.get("news", {})
    path = news.build(args.news if not args.subject else None, subject=args.subject,
                      hours=args.hours or ncfg.get("hours", 48), stories=args.stories,
                      lang=args.lang or "fr", images=args.images or ncfg.get("images", "source"),
                      emotions="elevenlabs" in (cfg.get("engines") or [])[:1],
                      search="off" if args.no_search else ncfg.get("search", "auto"),
                      writers=cfg.get("writers"), models=cfg.get("llm_models"))
    if args.script_only:
        print(f"\n📝 Script prêt : {os.path.relpath(path, ROOT)}\n   Vérifie-le puis : ./run.sh {os.path.relpath(path, ROOT)}")
        return None
    return run_project(path, overrides)


def cmd_publish(ref, args):
    cfg = proj.load_config().get("publish", {})
    publish.publish_entry(ref, privacy=args.privacy or cfg.get("privacy", "unlisted"),
                          shorts=cfg.get("shorts", True))


def cmd_redo(ref, overrides):
    entry = history.find(ref)
    if not entry:
        sys.exit(f"❌ Vidéo introuvable dans l'historique : {ref}")
    src = os.path.join(OUTPUT_DIR, entry["id"], "sources", "project.json")
    base = dict(entry.get("options", {}))
    base["seed"] = entry["seed"]  # mêmes musique et couleurs ; on peut changer voix, format, thème...
    base.update({k: v for k, v in overrides.items() if v is not None})
    return run_project(src, base)


def tree_mtime(path):
    if os.path.isfile(path):
        return os.path.getmtime(path)
    return max([os.path.getmtime(os.path.join(r, f)) for r, _, fs in os.walk(path) for f in fs] or [0])


def cmd_watch(folder, overrides, settle=8):
    done_dir, fail_dir = os.path.join(folder, "done"), os.path.join(folder, "failed")
    os.makedirs(done_dir, exist_ok=True)
    os.makedirs(fail_dir, exist_ok=True)
    print(f"👀 Surveillance de {folder} (Ctrl+C pour arrêter)")
    print("   Dépose un dossier (images + texte.txt ou script.json) ou un fichier .json / .txt")
    while True:
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if name in ("done", "failed") or name.startswith(".") or \
                    (os.path.isfile(path) and not name.endswith((".json", ".txt", ".md"))):
                continue
            if time.time() - tree_mtime(path) < settle:  # encore en cours de copie
                continue
            print(f"\n📥 Nouveau projet : {name}")
            stamp = time.strftime("%Y%m%d-%H%M%S")
            try:
                run_project(path, overrides)
                shutil.move(path, os.path.join(done_dir, f"{stamp}_{name}"))
            except Exception as e:  # noqa: BLE001 - on continue de surveiller
                print(f"❌ Échec : {e}")
                dest = os.path.join(fail_dir, f"{stamp}_{name}")
                shutil.move(path, dest)
                err = os.path.join(dest, "erreur.txt") if os.path.isdir(dest) else dest + ".erreur.txt"
                open(err, "w", encoding="utf-8").write(str(e))
        time.sleep(5)


# ---------------------------------------------------------------- main

def main():
    p = argparse.ArgumentParser(description="Actucast : images + textes -> vidéo", formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("source", nargs="?", default=os.path.join(ROOT, "script.json"),
                   help="script.json, projet .json, dossier (images + texte.txt) ou fichier .txt")
    g = p.add_argument_group("rendu")
    g.add_argument("--mode", choices=["voice", "read"], help="voice = narration ; read = texte à lire, sans voix")
    g.add_argument("--format", help="16:9, 9:16, 1:1, plusieurs séparés par des virgules, ou all")
    g.add_argument("--res", type=int, choices=[720, 1080], help="résolution (côté court)")
    g.add_argument("--theme", help="thème visuel (--list-themes)")
    g.add_argument("--title", help="titre de l'intro")
    g.add_argument("--text-style", choices=["auto", "subtitle", "center"])
    g.add_argument("--transitions", help="random, none, ou un nom (fade, slideleft, circleopen...)")
    g.add_argument("--voice", help="force une voix (nom ou partie du nom)")
    g.add_argument("--engine", choices=voices.DEFAULT_ENGINES, help="force un moteur de voix")
    g.add_argument("--seed", type=int, help="refaire exactement les mêmes choix aléatoires")
    g.add_argument("--renderer", choices=["ffmpeg", "hyperframes"], help="ffmpeg = rapide ; hyperframes = motion design")
    g.add_argument("--cover", choices=["mosaic", "summary", "first", "ai", "none"],
                   help="slide d'ouverture de l'actu : mosaïque, sommaire, image du 1er sujet, image IA, fond du thème")
    g.add_argument("--voice-mode", choices=["per_video", "per_slide", "alternate"],
                   help="une voix / une par slide / deux voix en alternance (dialogue)")
    g.add_argument("--lang", help="langue de la vidéo (fr, en, es...) : traduit le projet si besoin")
    g.add_argument("--preview", action="store_true", help="aperçu rapide (360p, 1er format, pas d'historique)")
    for flag in ("--no-music", "--no-subs", "--no-karaoke", "--no-intro", "--no-outro", "--no-ken-burns",
                 "--progress-bar", "--ai-images", "--no-hook"):
        g.add_argument(flag, action="store_true")
    n = p.add_argument_group("actu automatique")
    n.add_argument("--news", metavar="THEME", help="cherche l'actu du thème (--list-topics), écrit le script, fait la vidéo")
    n.add_argument("--subject", help="sujet libre au lieu d'un thème, ex. --subject \"Formule 1\"")
    n.add_argument("--hours", type=int, help="ancienneté max des articles (défaut 48)")
    n.add_argument("--stories", type=int, help="nombre de sujets (défaut : selon le thème, 3)")
    n.add_argument("--images", choices=["source", "ai", "none"], help="images des articles / générées par IA / aucune")
    n.add_argument("--no-search", action="store_true", help="sans recherche web en plus des flux RSS")
    n.add_argument("--script-only", action="store_true", help="s'arrête au script.json (pour le relire)")
    n.add_argument("--list-topics", action="store_true")
    y = p.add_argument_group("publication")
    y.add_argument("--publish", action="store_true", help="publie la vidéo sur YouTube après le rendu")
    y.add_argument("--publish-only", metavar="N", help="publie une vidéo de l'historique (n° ou id)")
    y.add_argument("--privacy", choices=["private", "unlisted", "public"], help="défaut : unlisted (non répertorié)")
    y.add_argument("--youtube-login", action="store_true", help="connecte ta chaîne YouTube (une seule fois)")
    c = p.add_argument_group("commandes")
    c.add_argument("--web", action="store_true", help="lance l'interface web locale")
    c.add_argument("--port", type=int, default=7860)
    c.add_argument("--watch", nargs="?", const=INBOX_DIR, help="surveille un dossier (défaut : inbox/)")
    c.add_argument("--history", action="store_true")
    c.add_argument("--redo", help="refait une vidéo de l'historique (n° ou id)")
    c.add_argument("--list-voices", action="store_true")
    c.add_argument("--list-themes", action="store_true")
    c.add_argument("--list-elevenlabs-voices", action="store_true")
    c.add_argument("--preview-voices", nargs="?", const="local", choices=["local", "elevenlabs"])
    args = p.parse_args()

    if shutil.which("ffmpeg") is None:
        sys.exit("❌ ffmpeg introuvable. Installe-le : sudo apt install ffmpeg")
    ov = overrides_from(args)
    try:
        if args.web:
            from web.server import serve
            return serve(args.port)
        if args.list_voices:
            return cmd_list_voices()
        if args.list_themes:
            return print("Thèmes :", ", ".join(theme.list_themes()))
        if args.list_elevenlabs_voices:
            return cmd_list_elevenlabs()
        if args.preview_voices:
            return cmd_preview(args.preview_voices)
        if args.history:
            return cmd_history()
        if args.list_topics:
            for t in news.list_topics():
                print(f"  {t['key']:<12} {t['name']:<20} {t['feeds']} sources — {t['description'][:70]}")
            return print("\nAjoute le tien : copie un fichier de topics/ et change les flux RSS / mots-clés.")
        if args.youtube_login:
            return publish.login()
        if args.publish_only:
            return cmd_publish(args.publish_only, args)
        if args.redo:
            entry = cmd_redo(args.redo, ov)
        elif args.watch:
            return cmd_watch(args.watch, ov)
        elif args.news or args.subject:
            entry = cmd_news(args, ov)
        else:
            entry = run_project(args.source, ov, lang=args.lang)
        if entry:
            show_result(entry)
            if args.publish and not entry.get("preview"):
                cmd_publish(entry["id"], args)
    except (ValueError, RuntimeError, FileNotFoundError) as e:
        sys.exit(f"❌ {e}")
    except KeyboardInterrupt:
        print("\nArrêté.")


if __name__ == "__main__":
    main()
