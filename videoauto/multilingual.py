"""Pistes MP4 et sous-titres externes sur une chronologie commune."""
import html
import os

from . import captions, tts, voice_store
from .media import FPS, ffmpeg

ISO = {**voice_store.PIPER["languages"], "mg": "mlg"}
DEFAULT_TEXT = {
    "en": ("Tech & AI roundup", "See you tomorrow!", "Subscribe so you don't miss a thing"),
    "es": ("Resumen de tecnología e IA", "¡Hasta mañana!", "Suscríbete para no perderte nada"),
    "de": ("Technik und KI im Überblick", "Bis morgen!", "Abonniere den Kanal, um nichts zu verpassen"),
    "it": ("Tecnologia e IA in breve", "A domani!", "Iscriviti per non perderti nulla"),
    "pt": ("Resumo de tecnologia e IA", "Até amanhã!", "Subscreve para não perderes nada"),
    "mg": ("Teknolojia sy IA", "Mandra-pihaona rahampitso!", "Araho ny fantsona mba tsy ho diso vaovao"),
}

LABELS = {
    "fr": ("Chapitres", "Sommaire", "Sources", "Images", "Partie"),
    "en": ("Chapters", "Summary", "Sources", "Images", "Part"),
    "es": ("Capítulos", "Resumen", "Fuentes", "Imágenes", "Parte"),
    "de": ("Kapitel", "Übersicht", "Quellen", "Bilder", "Teil"),
    "it": ("Capitoli", "Sommario", "Fonti", "Immagini", "Parte"),
    "pt": ("Capítulos", "Resumo", "Fontes", "Imagens", "Parte"),
    "mg": ("Toko", "Famintinana", "Loharano", "Sary", "Fizarana"),
}


def selection(source, options):
    main = options.get("translate") or source
    extra = options.get("languages", [])
    mode = options.get("language_mode", "separate")
    if not isinstance(extra, list) or len(extra) > len(ISO):
        raise ValueError("Liste de langues invalide")
    if any(not isinstance(code, str) or code not in ISO for code in [source, main, *extra]):
        raise ValueError("Langue non prise en charge")
    if mode not in ("separate", "audio", "subtitles"):
        raise ValueError("Mode de traduction inconnu")
    codes = list(dict.fromkeys([main, *extra]))
    if options.get("preview") or len(codes) == 1:
        return [main], "separate"
    return codes, mode


def write_tracks(projects, recordings, parts, starts, opts, folder):
    tracks = {}
    for lang, project in projects.items():
        cues = []
        for k, (kind, n, idx) in enumerate(parts):
            start, dur = starts[k], n / FPS
            if kind == "intro":
                text = project.get("hook") or project.get("title") or opts["title"]
            elif kind == "outro":
                settings = {**opts, **project.get("options", {})}
                text = " — ".join(filter(None, [settings["outro_title"], settings["outro_subtitle"]]))
            else:
                slide = project["slides"][idx]
                title = slide["title"] if opts["slide_titles"] or not slide["text"] else ""
                text = tts.clean(slide["text"])
                result = recordings[lang][idx] if lang in recordings else None
                words = result[1] if result else captions.reading_words(text, opts["reading_speed"])
                if words:
                    scale = 1 if result else dur / (words[-1].end + 0.15)
                    spans = captions.cue_spans(captions.group_words(words, 56), dur / scale)
                    for j, (a, b, group) in enumerate(spans):
                        line = " ".join(w.text for w in group)
                        if not j and title:
                            line = title + " · " + line
                        cues.append((start + a * scale, start + min(dur, b * scale), line))
                    continue
                text = text or title
            if text:
                cues.append((start, start + dur, text))
        if not cues:
            raise ValueError(f"Aucun sous-titre à produire en {lang}")
        prefix = os.path.join(folder, f"sous-titres-{lang}")
        cues = [(a, b, html.escape(" ".join(t.split()), quote=False)) for a, b, t in cues if b > a]
        captions.write_srt(prefix + ".srt", cues)
        with open(prefix + ".vtt", "w", encoding="utf-8") as out:
            out.write("WEBVTT\n\n")
            for a, b, line in cues:
                out.write(f"{captions.srt_time(a).replace(',', '.')} --> {captions.srt_time(b).replace(',', '.')}\n{line}\n\n")
        tracks[lang] = {"srt": prefix + ".srt", "vtt": prefix + ".vtt"}
    return tracks


def mux(path, tracks, mixes, tmp):
    """Conserve la vidéo et le premier mix AAC. Les autres mix sont déjà encodés."""
    args = ["-i", path]
    for src in [*mixes.values(), *(t["srt"] for t in tracks.values())]:
        args.extend(["-i", src])
    args.extend(["-map", "0:v:0", "-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text"])
    for i, lang in enumerate([next(iter(tracks)), *mixes]):
        args.extend(["-map", f"{i}:a:0", f"-metadata:s:a:{i}", f"language={ISO[lang]}",
                     f"-disposition:a:{i}", "default" if i == 0 else "0"])
    for i, lang in enumerate(tracks):
        args.extend(["-map", f"{len(mixes)+1+i}:s:0", f"-metadata:s:s:{i}", f"language={ISO[lang]}",
                     f"-disposition:s:{i}", "default" if i == 0 else "0"])
    dest = os.path.join(tmp, "multilingue.mp4")
    ffmpeg(*args, "-movflags", "+faststart", dest)
    os.replace(dest, path)
