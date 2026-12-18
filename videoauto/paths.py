import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUDIO_DIR = os.path.join(ROOT, ".studio")
OUTPUT_DIR = os.path.join(ROOT, "output")
CACHE_DIR = os.path.join(ROOT, ".cache")
VOICES_DIR = os.path.join(ROOT, "voices")
MUSIC_DIR = os.path.join(ROOT, "music")
THEMES_DIR = os.path.join(ROOT, "themes")
ASSETS_DIR = os.path.join(ROOT, "assets")
INBOX_DIR = os.path.join(ROOT, "inbox")
CONFIG_FILE = os.path.join(ROOT, "config.json")
VOICES_FILE = os.path.join(ROOT, "voices.json")
HISTORY_FILE = os.path.join(OUTPUT_DIR, "history.json")
STATE_FILE = os.path.join(OUTPUT_DIR, ".last_voice")

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
VIDEO_EXT = (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v", ".gif")
MEDIA_EXT = IMAGE_EXT + VIDEO_EXT

# ---------------------------------------------------------------- dossier des voix
# Réglages propres à CETTE machine (non suivis par git) : aujourd'hui, le
# dossier des voix Piper. Un dossier commun à plusieurs programmes (Orbit,
# Ondaria…) évite de garder une copie des mêmes voix par projet.
LOCAL_FILE = os.path.join(ROOT, "local.json")


def _local():
    try:
        with open(LOCAL_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def voices_dir():
    """Dossier des voix Piper : celui choisi (local.json), sinon voices/ du projet."""
    chosen = _local().get("voices_dir")
    if isinstance(chosen, str) and chosen.strip():
        return os.path.abspath(os.path.expanduser(chosen.strip()))
    return VOICES_DIR


def set_voices_dir(path):
    """Retient le dossier des voix ; None ou le dossier par défaut = revenir à voices/."""
    data = _local()
    if not path or os.path.abspath(path) == VOICES_DIR:
        data.pop("voices_dir", None)
    else:
        data["voices_dir"] = os.path.abspath(path)
    save_local(data)


def save_local(data):
    tmp = LOCAL_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, LOCAL_FILE)
