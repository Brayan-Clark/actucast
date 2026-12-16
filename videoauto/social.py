"""Kit de publication : un texte adapté à chaque réseau (titre, légende, hashtags, 1er commentaire),
écrit par l'IA à partir du projet de la vidéo, ou par un modèle simple si aucune IA ne répond.
Résultat gardé dans output/<run>/social.json (modifiable depuis l'interface)."""
import json
import os
import re
from urllib.parse import urlparse

from . import history, llm
from .paths import OUTPUT_DIR

# Règles de chaque plateforme. limit = caractères max du texte ; tags = nombre conseillé de hashtags.
PLATFORMS = {
    "youtube": {
        "label": "YouTube", "formats": ["16:9"], "limit": 5000, "title_limit": 100, "tags": 3, "links": True,
        "tips": "Titre avec le mot-clé au début. Les 2 premières lignes de la description s'affichent sous la vidéo. "
                "Les 3 premiers hashtags s'affichent au-dessus du titre.",
        "brief": "Titre accrocheur mais honnête (moins de 70 caractères, mot-clé au début). Description : 2 lignes "
                 "d'accroche qui résument la vidéo, puis un paragraphe. 3 hashtags.",
    },
    "shorts": {
        "label": "YouTube Shorts", "formats": ["9:16"], "limit": 5000, "title_limit": 100, "tags": 3, "links": False,
        "tips": "Le titre fait tout : court et intrigant. La vidéo doit durer 3 min maximum.",
        "brief": "Titre très court et intrigant (moins de 50 caractères). Description d'une ou deux phrases. 3 hashtags.",
    },
    "instagram": {
        "label": "Instagram Reels", "formats": ["9:16", "1:1"], "limit": 2200, "tags": 5, "links": False,
        "tips": "Seules les ~125 premières lettres s'affichent avant « plus ». Les liens ne sont pas cliquables : "
                "mets-les en bio. Instagram limite à 5 hashtags.",
        "brief": "Légende : la 1re ligne (moins de 125 caractères) doit donner envie d'ouvrir. Puis 2 à 4 phrases "
                 "courtes, aérées (lignes séparées), 1 ou 2 emojis max. Termine par une question pour les "
                 "commentaires et « Sources en bio ». Pas d'URL. 5 hashtags maximum, précis.",
    },
    "tiktok": {
        "label": "TikTok", "formats": ["9:16"], "limit": 4000, "tags": 4, "links": False,
        "tips": "Légende courte, ton direct. Les liens ne sont pas cliquables. 3 à 5 hashtags.",
        "brief": "Légende très courte (moins de 150 caractères), ton direct et oral, une question ou un défi. "
                 "Pas d'URL. 4 hashtags dont un large (#actu) et des précis.",
    },
    "facebook": {
        "label": "Facebook", "formats": ["16:9", "9:16"], "limit": 63206, "tags": 2, "links": True,
        "tips": "Ton conversationnel. Un lien dans le texte réduit la portée : mets les sources en 1er commentaire.",
        "brief": "Texte conversationnel de 3 à 5 phrases : accroche, l'essentiel, une question au lecteur. "
                 "Pas d'URL dans le texte. 2 hashtags. 1er commentaire : « Les sources : » + les liens.",
    },
    "linkedin": {
        "label": "LinkedIn", "formats": ["1:1", "16:9"], "limit": 3000, "tags": 3, "links": True,
        "tips": "Les ~140 premiers caractères s'affichent avant « voir plus ». Paragraphes d'une phrase. "
                "Mets les liens en commentaire : LinkedIn montre moins les posts avec lien.",
        "brief": "Ton professionnel et posé, vouvoiement possible, pas de familiarité. 1re ligne forte (moins de "
                 "140 caractères), puis 3 à 5 paragraphes d'une phrase avec l'enjeu pour les professionnels, "
                 "une question ouverte à la fin. Pas d'URL. 3 hashtags. 1er commentaire : les sources avec liens.",
    },
    "x": {
        "label": "X (Twitter)", "formats": ["16:9", "1:1"], "limit": 280, "tags": 2, "links": True,
        "tips": "280 caractères au total, hashtags compris (un lien compte pour 23).",
        "brief": "Un seul post de moins de 230 caractères hashtags compris : le fait principal, percutant. "
                 "1 ou 2 hashtags. 1er commentaire (réponse) : la source principale avec son lien.",
    },
}

ITEM = {"type": "object", "properties": {
    "title": {"type": "string"}, "text": {"type": "string"},
    "hashtags": {"type": "array", "items": {"type": "string"}}, "comment": {"type": "string"}},
    "required": ["title", "text", "hashtags", "comment"]}
SCHEMA = {"type": "object", "properties": {k: ITEM for k in PLATFORMS}, "required": list(PLATFORMS)}

LANGS = {"fr": "français", "en": "anglais", "es": "espagnol", "de": "allemand", "it": "italien", "pt": "portugais", "mg": "malgache"}


def _path(entry):
    return os.path.join(OUTPUT_DIR, entry["id"], "social.json")


def project_of(entry):
    p = os.path.join(OUTPUT_DIR, entry["id"], "sources", "project.json")
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _tags(tags, n):
    out = []
    for t in tags or []:
        t = "#" + re.sub(r"[^\w]", "", str(t).lstrip("#"))
        if len(t) > 1 and t.lower() not in [x.lower() for x in out]:
            out.append(t)
    return out[:n]


def fallback(entry, project):
    """Textes sans IA, construits à partir du projet."""
    title = entry.get("youtube_title") or entry["title"]
    hook = project.get("hook") or ""
    summary = project.get("description") or ""
    points = [s.get("title") for s in project.get("slides", []) if s.get("title")][1:-1] or \
             [s.get("title") for s in project.get("slides", []) if s.get("title")]
    sources = [dict(s, source=s.get("source") if s.get("source") not in (None, "", "recherche web")
                    else urlparse(s["url"]).netloc.replace("www.", "")) for s in project.get("sources", []) if s.get("url")]
    src_names = ", ".join(dict.fromkeys(s.get("source", "") for s in sources if s.get("source")))
    src_links = "\n".join(f"{s.get('source', '')} : {s['url']}" for s in sources[:6])
    tags = project.get("hashtags") or []
    lead = hook or summary.split(". ")[0] or title
    bullets = "\n".join(f"• {p}" for p in points[:5])
    desc = ""
    try:
        desc = open(os.path.join(OUTPUT_DIR, entry["description"]), encoding="utf-8").read()
        desc = desc.split("\n", 1)[1].strip() if "\n" in desc else desc
    except (OSError, KeyError):
        pass
    out = {}
    for k, p in PLATFORMS.items():
        item = {"title": "", "text": "", "hashtags": _tags(tags, p["tags"]), "comment": ""}
        if k == "youtube":
            item.update(title=title[:100], text=desc or f"{summary}\n\n{bullets}")
        elif k == "shorts":
            item.update(title=(hook or title)[:90], text=(summary or lead)[:300])
        elif k == "x":
            item.update(text=(lead[:200]), comment=sources[0]["url"] if sources else "")
        elif k == "linkedin":
            item.update(text=f"{lead}\n\n{summary}\n\nCe qu'il faut retenir :\n{bullets}\n\nQu'en pensez-vous ?",
                        comment=f"Les sources :\n{src_links}" if src_links else "")
        elif k == "facebook":
            item.update(text=f"{lead}\n\n{summary}\n\nVous en pensez quoi ?",
                        comment=f"Les sources :\n{src_links}" if src_links else "")
        else:  # instagram, tiktok
            tail = f"\n\nSources en bio ({src_names})" if src_names and k == "instagram" else ""
            item.update(text=(f"{lead}\n\n{bullets}\n\nEt toi, t'en penses quoi ?{tail}" if k == "instagram"
                              else f"{lead} Tu en penses quoi ?"))
        out[k] = item
    return out


def youtube_extras(entry):
    """Chapitres (ou sommaire), sources et crédits images de description.txt, sans la ligne de hashtags."""
    try:
        lines = open(os.path.join(OUTPUT_DIR, entry["description"]), encoding="utf-8").read().rstrip().split("\n")
    except (OSError, KeyError):
        return ""
    start = next((i for i, l in enumerate(lines) if l.startswith(("Chapitres :", "Sommaire :"))), None)
    if start is None:
        return ""
    keep = lines[start:]
    if keep and keep[-1].startswith("#"):
        keep = keep[:-1]
    return "\n".join(keep).strip()


def build_prompt(entry, project):
    lang = LANGS.get(project.get("lang") or entry.get("lang") or "fr", "français")
    slides = "\n".join(f"- {s.get('title', '')} : {s.get('text', '')}" for s in project.get("slides", []))
    sources = "\n".join(f"- {s.get('source', '')} : {s.get('title', '')} ({s['url']})"
                        for s in project.get("sources", []) if s.get("url"))
    rules = "\n".join(f'- "{k}" ({p["label"]}) : {p["brief"]}' for k, p in PLATFORMS.items())
    return f"""Tu es community manager. Prépare la publication de cette vidéo sur chaque réseau social.
Écris en {lang}. Reste fidèle aux faits du script : n'invente rien, aucun chiffre qui n'y est pas.

Titre de la vidéo : {entry.get('youtube_title') or entry['title']}
Durée : {round(entry.get('duration', 0))} secondes
Accroche : {project.get('hook', '')}
Résumé : {project.get('description', '')}
Script :
{slides}
Sources :
{sources or '(aucune)'}
Hashtags déjà prévus : {' '.join(project.get('hashtags', []))}

Pour chaque réseau, donne "title" (vide si le réseau n'a pas de titre), "text" (la légende ou description,
sans les hashtags), "hashtags" (liste, avec #) et "comment" (1er commentaire à poster soi-même, vide si inutile).
Règles par réseau :
{rules}
"""


def load(run_id):
    entry = history.find(run_id)
    if not entry:
        raise ValueError("vidéo introuvable dans l'historique")
    try:
        return json.load(open(_path(entry), encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save(run_id, posts, writer=None):
    entry = history.find(run_id)
    if not entry:
        raise ValueError("vidéo introuvable dans l'historique")
    old = load(run_id) or {}
    data = {"writer": writer or old.get("writer", "manuel"), "posts": {
        k: {"title": str(v.get("title", "")), "text": str(v.get("text", "")), "comment": str(v.get("comment", "")),
            "hashtags": _tags(v.get("hashtags"), 30)}
        for k, v in posts.items() if k in PLATFORMS}}
    json.dump(data, open(_path(entry), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    if not entry.get("social"):
        history.update(entry["id"], social=True)
    return data


def generate(run_id, writers=None, models=None, log=print):
    """Écrit (ou réécrit) les textes de toutes les plateformes. Renvoie le kit complet."""
    entry = history.find(run_id)
    if not entry:
        raise ValueError("vidéo introuvable dans l'historique")
    project = project_of(entry)
    posts, writer = fallback(entry, project), "modèle simple"
    if llm.available(writers):
        log("✍️  Écriture des textes pour chaque réseau")
        try:
            data, writer = llm.call_json(build_prompt(entry, project), SCHEMA, writers=writers, models=models,
                                         timeout=240, log=log)
            for k, p in PLATFORMS.items():
                if isinstance(data.get(k), dict) and data[k].get("text"):
                    posts[k] = {**posts[k], **{f: data[k].get(f, posts[k][f]) for f in ITEM["properties"]}}
                    posts[k]["hashtags"] = _tags(posts[k]["hashtags"], p["tags"]) or posts[k]["hashtags"]
                    posts[k]["text"] = re.sub(r"(\s*#\w+)+\s*$", "", posts[k]["text"]).strip()
            log(f"   rédigé par {writer}")
        except (llm.LLMError, ValueError) as e:
            log(f"   ⚠️  {e} → textes simples")
            writer = "modèle simple"
    if not posts["youtube"]["text"].strip():
        posts["youtube"]["text"] = fallback(entry, project)["youtube"]["text"]
    elif writer != "modèle simple":  # on garde les chapitres, sources et crédits de la description automatique
        extra = youtube_extras(entry)
        if extra and extra.split("\n", 1)[0] not in posts["youtube"]["text"]:
            posts["youtube"]["text"] = posts["youtube"]["text"].rstrip() + "\n\n" + extra
    return kit(run_id, save(run_id, posts, writer))


def kit(run_id, data=None):
    """Kit prêt pour l'interface : textes + règles + vidéo conseillée pour chaque plateforme."""
    entry = history.find(run_id)
    data = data if data is not None else load(run_id)
    if data is None:
        return None
    out = []
    for k, p in PLATFORMS.items():
        fmt = next((f for f in p["formats"] if f in entry["videos"]), None)
        note = "" if fmt else f"Pas encore de vidéo en {' ou '.join(p['formats'])}."
        if k == "shorts" and entry.get("duration", 0) > 180:
            note = "Trop longue pour un Short (3 min max)."
        out.append({"key": k, "label": p["label"], "limit": p["limit"], "title_limit": p.get("title_limit"),
                    "tags": p["tags"], "links": p["links"], "tips": p["tips"], "format": fmt,
                    "formats": p["formats"], "video": entry["videos"].get(fmt) if fmt else None,
                    "thumbnail": (entry.get("thumbnails") or {}).get(fmt) if fmt else None, "note": note,
                    **data["posts"].get(k, {"title": "", "text": "", "hashtags": [], "comment": ""})})
    return {"writer": data.get("writer"), "platforms": out}
