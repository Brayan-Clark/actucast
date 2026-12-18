"""Historique des vidéos générées (output/history.json) + sauvegarde du projet pour pouvoir le refaire."""
import json
import os
import shutil
import threading

from .paths import HISTORY_FILE, OUTPUT_DIR


_lock = threading.Lock()


def load():
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, encoding="utf-8") as file:
            return json.load(file)
    except json.JSONDecodeError:
        return []


def _save(items):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    tmp = HISTORY_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as file:
        json.dump(items, file, ensure_ascii=False, indent=2)
    os.replace(tmp, HISTORY_FILE)


def add(entry):
    with _lock:
        _save([entry, *load()])


def find(run_id):
    items = load()
    if str(run_id).isdigit() and int(run_id) <= len(items):  # n° dans la liste (1 = plus récent)
        return items[int(run_id) - 1]
    return next((e for e in items if e["id"] == run_id), None)


def remove(run_id):
    with _lock:
        items = load()
        if not any(e["id"] == run_id for e in items):
            return False
        _save([e for e in items if e["id"] != run_id])
        shutil.rmtree(os.path.join(OUTPUT_DIR, run_id), ignore_errors=True)
        return True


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
        if s.get("extras"):
            extras = []
            for j,path in enumerate(s["extras"]):
                name = f"{i+1:02d}_{j+1}_{os.path.basename(path)}"
                shutil.copy2(path, os.path.join(src,name))
                extras.append(name)
            s["extras"] = extras
        if s.get("recording"):
            name = f"{i+1:02d}_narration.wav"
            shutil.copy2(s["recording"], os.path.join(src,name))
            s["recording"] = name
        slides.append(s)
    data = {k: project.get(k) for k in ("title", "hashtags", "description", "name", "youtube_title", "hook",
                                        "sources", "lang", "topic", "generated") if project.get(k) is not None}
    data["slides"], data["options"] = slides, project.get("options", {})
    with open(os.path.join(src, "project.json"), "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    return os.path.join(src, "project.json")


def update(run_id, **fields):
    with _lock:
        items = load()
        for e in items:
            if e["id"] == run_id:
                e.update(fields)
        _save(items)
