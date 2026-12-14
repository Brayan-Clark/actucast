"""Historique des vidéos générées (output/history.json) + sauvegarde du projet pour pouvoir le refaire."""
import json
import os
import shutil

from .paths import HISTORY_FILE, OUTPUT_DIR


def load():
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        return json.load(open(HISTORY_FILE, encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def add(entry):
    items = load()
    items.insert(0, entry)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    tmp = HISTORY_FILE + ".tmp"
    json.dump(items, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    os.replace(tmp, HISTORY_FILE)


def find(run_id):
    items = load()
    if str(run_id).isdigit() and int(run_id) <= len(items):  # n° dans la liste (1 = plus récent)
        return items[int(run_id) - 1]
    return next((e for e in items if e["id"] == run_id), None)


def remove(run_id):
    items = load()
    entry = next((e for e in items if e["id"] == run_id), None)
    if entry:
        shutil.rmtree(os.path.join(OUTPUT_DIR, entry["id"]), ignore_errors=True)
        json.dump([e for e in items if e["id"] != run_id], open(HISTORY_FILE, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
    return entry is not None


def snapshot(project, run_dir):
    """Copie les médias du projet dans run_dir/sources + project.json (chemins relatifs)."""
    src = os.path.join(run_dir, "sources")
    os.makedirs(src, exist_ok=True)
    slides = []
    for i, s in enumerate(project["slides"]):
        s = dict(s)
        if s.get("image") and os.path.exists(s["image"]):
            name = f"{i + 1:02d}_{os.path.basename(s['image'])}"
            shutil.copy2(s["image"], os.path.join(src, name))
            s["image"] = name
        else:
            s["image"] = None
        slides.append(s)
    data = {k: project.get(k) for k in ("title", "hashtags", "description", "name", "youtube_title", "hook",
                                        "sources", "lang", "topic", "generated") if project.get(k) is not None}
    data["slides"], data["options"] = slides, project.get("options", {})
    json.dump(data, open(os.path.join(src, "project.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return os.path.join(src, "project.json")


def update(run_id, **fields):
    items = load()
    for e in items:
        if e["id"] == run_id:
            e.update(fields)
    tmp = HISTORY_FILE + ".tmp"
    json.dump(items, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    os.replace(tmp, HISTORY_FILE)
