"""Thèmes visuels (themes/*.json) : police, palettes, couleurs des sous-titres."""
import functools
import json
import os
import subprocess

from PIL import ImageFont

from .paths import THEMES_DIR


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def ass_color(h, opacity=1.0):
    """#RRGGBB -> &HAABBGGRR (ASS : alpha 00 = opaque)."""
    r, g, b = hex_rgb(h)
    return f"&H{int(round((1 - opacity) * 255)):02X}{b:02X}{g:02X}{r:02X}"


def list_themes():
    return sorted(f[:-5] for f in os.listdir(THEMES_DIR) if f.endswith(".json"))


@functools.lru_cache(maxsize=None)
def font_file(family, bold=True):
    """Trouve le fichier .ttf d'une police installée (via fontconfig)."""
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", f"{family}:{'bold' if bold else 'regular'}"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        if out and os.path.exists(out):
            return out
    except (OSError, subprocess.SubprocessError):
        pass
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(family, size, bold=True):
    path = font_file(family, bold)
    try:
        f = ImageFont.truetype(path, size)
        if bold and "[" in os.path.basename(path):  # police variable (ex. Ubuntu[wdth,wght]) -> graisse Bold
            try:
                f.set_variation_by_name("Bold")
            except (OSError, ValueError, AttributeError):
                pass
        return f
    except OSError:
        return ImageFont.load_default()


class Theme:
    def __init__(self, name, rnd):
        path = os.path.join(THEMES_DIR, f"{name}.json")
        if not os.path.exists(path):
            raise ValueError(f"Thème inconnu : {name} (disponibles : {', '.join(list_themes())})")
        self.key = name
        with open(path, encoding="utf-8") as file:
            self.data = json.load(file)
        top, bottom, accent = rnd.choice(self.data["palettes"])
        self.top, self.bottom, self.accent = hex_rgb(top), hex_rgb(bottom), hex_rgb(accent)
        self.accent_hex = accent

    def __getattr__(self, item):
        try:
            return self.data[item]
        except KeyError:
            raise AttributeError(item) from None

    def get(self, key, default=None):
        return self.data.get(key, default)
