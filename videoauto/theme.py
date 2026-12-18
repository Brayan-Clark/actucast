"""Thèmes visuels (themes/*.json) : police, palettes, couleurs des sous-titres."""
import functools
import json
import os
import re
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


@functools.lru_cache(maxsize=1)
def local_fonts():
    """Familles latines connues du moteur local, sans chemins ni syntaxe CSS/ASS."""
    try:
        result = subprocess.run(["fc-list", ":lang=fr", "-f", "%{family[0]}\n"],
                                capture_output=True, text=True, timeout=4, check=True)
    except (OSError, subprocess.SubprocessError):
        return ()
    return tuple(sorted({name for name in result.stdout.splitlines()
                         if re.fullmatch(r"[A-Za-z][A-Za-z0-9 ._-]{0,63}", name)}, key=str.casefold))


def checked_typography(styles):
    if not isinstance(styles, dict):
        raise ValueError("Typographie invalide")
    for role, spec in styles.items():
        if role not in ("title", "subtitle", "center", "highlight", "karaoke") or not isinstance(spec, dict):
            raise ValueError("Type de texte inconnu")
        allowed = {"color"} if role == "karaoke" else {"color", "font", "size"}
        if role == "highlight":
            allowed.update(("background","border","opacity","position","shape","animation"))
            if (spec.get("position","auto") not in ("auto","left","center","right") or
                    spec.get("shape","glass") not in ("glass","pill","block","plain") or
                    spec.get("animation","pop") not in ("pop","fade","none")):
                raise ValueError("Style de mise en avant inconnu")
            opacity = spec.get("opacity",82)
            if type(opacity) is not int or not 0 <= opacity <= 100:
                raise ValueError("Opacité attendue entre 0 et 100 %")
        if spec.keys() - allowed:
            raise ValueError("Propriété typographique inconnue")
        if spec.get("font", "") not in ("", *local_fonts()):
            raise ValueError("Police indisponible. Choisis une police installée ou celle du thème.")
        size = spec.get("size", 100)
        if type(size) is not int or not 60 <= size <= 160:
            raise ValueError("Taille attendue entre 60 et 160 %")
        for key in ("color", "background", "border"):
            if key in spec and (not isinstance(spec[key],str) or not re.fullmatch("#[a-fA-F0-9]{6}",spec[key])):
                raise ValueError("Couleur invalide")
    return styles


class Theme:
    def __init__(self, name, rnd, typography=None):
        self.styles = checked_typography(typography if typography is not None else {})
        path = os.path.join(THEMES_DIR, f"{name}.json")
        if not os.path.exists(path):
            raise ValueError(f"Thème inconnu : {name} (disponibles : {', '.join(list_themes())})")
        self.key = name
        with open(path, encoding="utf-8") as file:
            self.data = json.load(file)
        top, bottom, accent = rnd.choice(self.data["palettes"])
        self.top, self.bottom, self.accent = hex_rgb(top), hex_rgb(bottom), hex_rgb(accent)
        self.accent_hex = accent

    def badge(self, vertical):
        spec = dict(shape="glass", animation="pop", position="auto", background="#0a0a14",
                    opacity=82, border=self.accent_hex)
        spec.update(self.styles.get("highlight", {}))
        if spec["position"] == "auto":
            spec["position"] = "center" if vertical else "right"
        return spec

    def face(self, role):
        return self.styles.get(role, {}).get("font") or self.font

    def scale(self, role):
        return self.styles.get(role, {}).get("size", 100) / 100

    def ink(self, role, fallback):
        return self.styles.get(role, {}).get("color", fallback)

    def __getattr__(self, item):
        try:
            return self.data[item]
        except KeyError:
            raise AttributeError(item) from None

    def get(self, key, default=None):
        return self.data.get(key, default)
