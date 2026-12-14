import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
