"""Chargement d'un projet vidéo depuis :

1. un JSON « liste »   : [{"text": ..., "image": ...}, ...]              (ancien format)
2. un JSON « objet »   : {"title": ..., "slides": [...], "options": {...}}
3. un DOSSIER          : des images/vidéos + (optionnel) texte.txt, un paragraphe par image

Format de texte.txt :
    # Titre de la vidéo            <- optionnel, 1re ligne
    ## Titre du slide 1            <- optionnel, s'applique au paragraphe suivant
    Texte du slide 1...
    (ligne vide)
    Texte du slide 2...
Les images sont prises par ordre alphabétique « naturel » (2.png avant 10.png).
Paragraphes en trop -> slides texte (fond du thème) ; images en trop -> slides sans texte.
"""
import json
import os
import re

from .paths import CONFIG_FILE, MEDIA_EXT, VIDEO_EXT

EXTRA_KEYS = ("youtube_title", "hook", "sources", "lang", "topic", "generated")
TEXT_FILES = ("texte.txt", "texte.md", "text.txt", "script.txt", "textes.txt")
JSON_FILES = ("script.json", "projet.json", "project.json")


def natural_key(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def is_video(path):
    return bool(path) and path.lower().endswith(VIDEO_EXT)


def load_config():
    with open(CONFIG_FILE, encoding="utf-8") as f:
        return json.load(f)


def normalize_slide(raw, base_dir):
    if isinstance(raw, str):
        raw = {"text": raw}
    slide = {
        "motion": raw.get("motion", ""),
        "graphic": (raw.get("graphic") or "").strip(), "transition": raw.get("transition"),
        "text": (raw.get("text") or "").strip(),
        "title": (raw.get("title") or "").strip(),
        "image": None,
        "duration": raw.get("duration"),
        "image_prompt": (raw.get("image_prompt") or "").strip(),
        "highlight": (raw.get("highlight") or "").strip(),   # chiffre / mot-clé mis en avant
        "voice": (raw.get("voice") or "").strip() or None,    # voix imposée pour ce slide (dialogue)
        "image_credit": raw.get("image_credit"),
        "sources": raw.get("sources") or [],
        "cover": bool(raw.get("cover")),                      # slide d'ouverture : mosaïque / sommaire des sujets
    }
    media = raw.get("image") or raw.get("media") or raw.get("video")
    if media:
        slide["image"] = media if os.path.isabs(media) else os.path.normpath(os.path.join(base_dir, media))
    if raw.get("extras"):
        if not isinstance(raw["extras"],list) or len(raw["extras"])>5:
            raise ValueError("Liste de médias invalide")
        slide["extras"] = [os.path.normpath(os.path.join(base_dir,item)) for item in raw["extras"]]
        slide["extra_credits"] = raw.get("extra_credits") or []
    if raw.get("recording"):
        slide["recording"] = os.path.normpath(os.path.join(base_dir,raw["recording"]))
    if slide["duration"] is not None:
        slide["duration"] = float(slide["duration"])
    return slide


def parse_text_file(path):
    """Renvoie (titre vidéo, [(titre slide, texte), ...])."""
    title, blocks, cur_title, cur = "", [], "", []

    def flush():
        nonlocal cur, cur_title
        if cur or cur_title:
            blocks.append((cur_title, " ".join(cur).strip()))
        cur, cur_title = [], ""

    for line in open(path, encoding="utf-8").read().splitlines():
        s = line.strip()
        if s.startswith("## "):
            flush()
            cur_title = s[3:].strip()
        elif s.startswith("# ") and not title and not blocks and not cur:
            title = s[2:].strip()
        elif not s:
            if cur:
                flush()
        else:
            cur.append(s)
    flush()
    return title, blocks


def load_folder(folder):
    for name in JSON_FILES:
        if os.path.exists(os.path.join(folder, name)):
            return load_json(os.path.join(folder, name))
    media = sorted((f for f in os.listdir(folder) if f.lower().endswith(MEDIA_EXT) and not f.startswith(".")),
                   key=natural_key)
    text_file = next((os.path.join(folder, f) for f in TEXT_FILES if os.path.exists(os.path.join(folder, f))), None)
    title, blocks = parse_text_file(text_file) if text_file else ("", [])
    n = max(len(media), len(blocks))
    if n == 0:
        raise ValueError(f"Dossier vide : aucune image ni texte dans {folder}")
    slides = []
    for i in range(n):
        st, txt = blocks[i] if i < len(blocks) else ("", "")
        slides.append({"text": txt, "title": st, "image": os.path.join(folder, media[i]) if i < len(media) else None,
                       "duration": None, "image_prompt": "", "highlight": "", "voice": None,
                       "image_credit": None, "sources": []})
    return {"title": title, "slides": slides, "options": {}, "hashtags": [],
            "name": os.path.basename(os.path.abspath(folder))}


def load_json(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    if isinstance(data, list):
        data = {"slides": data}
    if not isinstance(data, dict) or not data.get("slides"):
        raise ValueError("Le JSON doit être une liste de slides ou un objet {\"slides\": [...]}")
    return {
        "title": data.get("title", ""),
        "slides": [normalize_slide(s, base) for s in data["slides"]],
        "options": data.get("options", {}),
        "hashtags": data.get("hashtags", []),
        "description": data.get("description", ""),
        "name": data.get("name") or os.path.splitext(os.path.basename(path))[0],
        **{k: data[k] for k in EXTRA_KEYS if data.get(k)},
    }


def load(path):
    if os.path.isdir(path):
        return load_folder(path)
    if path.lower().endswith(".json"):
        return load_json(path)
    if path.lower().endswith((".txt", ".md")):  # un texte seul -> slides texte
        title, blocks = parse_text_file(path)
        return {"title": title, "options": {}, "hashtags": [], "name": os.path.splitext(os.path.basename(path))[0],
                "slides": [{"text": t, "title": st, "image": None, "duration": None, "image_prompt": "", "highlight": "",
                            "voice": None, "image_credit": None, "sources": []}
                           for st, t in blocks]}
    raise ValueError(f"Format non reconnu : {path}")


def validate(project):
    errors = []
    for i, s in enumerate(project["slides"], 1):
        if s["image"] and not os.path.exists(s["image"]):
            errors.append(f"Slide {i} : fichier introuvable -> {s['image']}")
        if s.get("recording") and not os.path.isfile(s["recording"]):
            errors.append(f"Slide {i} : prise introuvable")
        if not s.get("recording") and not s["image"] and not s["text"] and not s["title"] and not s["image_prompt"]:
            errors.append(f"Slide {i} : vide (ni image, ni texte)")
    if errors:
        raise ValueError("\n".join(errors))
    return project
