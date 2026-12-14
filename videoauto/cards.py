"""Images générées avec Pillow : fonds, cartons intro/outro, slides texte, miniatures."""
import datetime
import os
import random

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .theme import font, hex_rgb

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def date_fr(d=None):
    d = d or datetime.date.today()
    return f"{JOURS[d.weekday()].capitalize()} {d.day} {MOIS[d.month - 1]} {d.year}"


DAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]


def date_text(lang="fr", d=None):
    d = d or datetime.date.today()
    if lang == "en":
        return f"{DAYS_EN[d.weekday()]}, {MONTHS_EN[d.month - 1]} {d.day}, {d.year}"
    if lang == "fr":
        return date_fr(d)
    return d.strftime("%d/%m/%Y")


def wrap(draw, text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if draw.textlength(test, font=fnt) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit_text(draw, text, family, max_w, max_h, start, min_size=20, max_lines=4):
    """Plus grande taille de police pour laquelle le texte tient dans la boîte."""
    size = start
    while size > min_size:
        f = font(family, size)
        lines = wrap(draw, text, f, max_w)
        if len(lines) <= max_lines and len(lines) * size * 1.2 <= max_h:
            return f, lines, size
        size -= 2
    f = font(family, min_size)
    return f, wrap(draw, text, f, max_w), min_size


def background(W, H, theme, rnd):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        k = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(theme.top[i] * (1 - k) + theme.bottom[i] * k) for i in range(3)))
    img = img.convert("RGBA")
    s = min(W, H) / 720
    if theme.get("glow", 0):
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        for _ in range(3):
            cx, cy, r = rnd.randint(0, W), rnd.randint(0, H), int(rnd.randint(150, 320) * s)
            gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=theme.accent + (theme.glow,))
        img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(int(120 * s))))
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = ImageDraw.Draw(over)
    if theme.get("grid"):
        step = int(64 * s)
        for x in range(0, W, step):
            g.line([(x, 0), (x, H)], fill=(255, 255, 255, 14))
        for y in range(0, H, step):
            g.line([(0, y), (W, y)], fill=(255, 255, 255, 14))
    if theme.get("dots"):
        for _ in range(int(60 * W * H / (1280 * 720))):
            x, y, r = rnd.randint(0, W), rnd.randint(0, H), rnd.choice([2, 2, 3, 4])
            g.ellipse([x, y, x + r, y + r], fill=theme.accent + (rnd.randint(40, 140),))
    if not theme.get("grid") and not theme.get("dots"):  # minimal : un simple trait d'accent
        g.rectangle([0, H - int(10 * s), W, H], fill=theme.accent + (255,))
    return Image.alpha_composite(img, over).convert("RGB")


def title_layer(W, H, title, subtitle, theme):
    """Titre + sous-titre centrés, sur calque transparent (pour l'animation d'apparition)."""
    s = min(W, H) / 720
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f, lines, size = fit_text(d, title, theme.font, W - int(160 * s), H * 0.45, int(84 * s), max_lines=3)
    lh = int(size * 1.15)
    block_h = lh * len(lines)
    y0 = H // 2 - block_h // 2 - int(30 * s)
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    for i, line in enumerate(lines):
        sd.text((W // 2 + 4, y0 + i * lh + lh // 2 + 4), line, font=f, fill=(0, 0, 0, 150), anchor="mm")
    layer = Image.alpha_composite(layer, shadow.filter(ImageFilter.GaussianBlur(6)))
    d = ImageDraw.Draw(layer)
    for i, line in enumerate(lines):
        d.text((W // 2, y0 + i * lh + lh // 2), line, font=f, fill=hex_rgb(theme.card_text) + (255,), anchor="mm")
    bar_w = min(max(int(d.textlength(x, font=f)) for x in lines), W - int(160 * s))
    by = y0 + block_h + int(18 * s)
    d.rounded_rectangle([W // 2 - bar_w // 2, by, W // 2 + bar_w // 2, by + int(8 * s)], 4, fill=theme.accent + (255,))
    if subtitle:
        fs, sl, ss = fit_text(d, subtitle, theme.font, W - int(160 * s), H * 0.2, int(38 * s), max_lines=2)
        for i, line in enumerate(sl):
            d.text((W // 2, by + int(60 * s) + i * int(ss * 1.2)), line, font=font(theme.font, ss, bold=False),
                   fill=hex_rgb(theme.card_subtext) + (255,), anchor="mm")
    return layer


def make_card(out_dir, name, W, H, title, subtitle, theme, seed=None):
    """Carton animable : <name>_bg.png + <name>_text.png (transparent)."""
    rnd = random.Random(seed)
    bg, txt = os.path.join(out_dir, f"{name}_bg.png"), os.path.join(out_dir, f"{name}_text.png")
    background(W, H, theme, rnd).save(bg)
    title_layer(W, H, title, subtitle, theme).save(txt)
    return bg, txt


def slide_card(path, W, H, title, theme, seed=None):
    """Slide sans image : fond du thème (+ titre en grand s'il y en a un)."""
    img = background(W, H, theme, random.Random(seed)).convert("RGBA")
    if title:
        img = Image.alpha_composite(img, title_layer(W, H, title, "", theme))
    img.convert("RGB").save(path)
    return path


def thumbnail(path, W, H, title, subtitle, theme, image=None, seed=None):
    """Miniature YouTube / couverture : image de fond assombrie + gros titre contouré."""
    s = min(W, H) / 720
    if image and os.path.exists(image):
        try:
            bg = ImageOps.fit(Image.open(image).convert("RGB"), (W, H), Image.LANCZOS)
        except OSError:
            bg = background(W, H, theme, random.Random(seed))
    else:
        bg = background(W, H, theme, random.Random(seed))
    img = bg.convert("RGBA")
    shade = Image.new("RGBA", (W, H))
    sd = ImageDraw.Draw(shade)
    for y in range(H):  # dégradé sombre vers le bas pour la lisibilité
        sd.line([(0, y), (W, y)], fill=(0, 0, 0, int(90 + 140 * (y / H) ** 1.5)))
    img = Image.alpha_composite(img, shade)
    d = ImageDraw.Draw(img)
    margin = int(60 * s)
    f, lines, size = fit_text(d, title.upper(), theme.font, W - 2 * margin, H * 0.5, int(110 * s), max_lines=3)
    lh = int(size * 1.1)
    y = H - margin - int(70 * s) - lh * len(lines)
    d.rectangle([margin, y - int(26 * s), margin + int(140 * s), y - int(14 * s)], fill=theme.accent + (255,))
    for i, line in enumerate(lines):
        d.text((margin, y + i * lh), line, font=f, fill=(255, 255, 255, 255),
               stroke_width=max(2, int(size * 0.06)), stroke_fill=(0, 0, 0, 255))
    if subtitle:
        d.text((margin, H - margin - int(40 * s)), subtitle, font=font(theme.font, int(36 * s)),
               fill=theme.accent + (255,), stroke_width=2, stroke_fill=(0, 0, 0, 255))
    img.convert("RGB").save(path)
    return path
