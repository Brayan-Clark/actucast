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
    if not title:
        return layer
    d = ImageDraw.Draw(layer)
    f, lines, size = fit_text(d, title, theme.face("title"), W - int(160 * s), H * 0.45, int(84 * s * theme.scale("title")), max_lines=3)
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
        d.text((W // 2, y0 + i * lh + lh // 2), line, font=f, fill=hex_rgb(theme.ink("title", theme.card_text)) + (255,), anchor="mm")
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


# ---------------------------------------------------------------- couverture du slide d'ouverture

def _tile(img_path, w, h, radius):
    try:
        im = ImageOps.fit(Image.open(img_path).convert("RGB"), (w, h), Image.LANCZOS, centering=(0.5, 0.4))
    except OSError:
        return None
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius, fill=255)
    out = Image.new("RGBA", (w, h))
    out.paste(im, (0, 0), mask)
    return out


def _badge(d, x, y, n, size, theme):
    d.ellipse([x, y, x + size, y + size], fill=theme.accent + (255,))
    lum = sum(c * k for c, k in zip(theme.accent, (0.299, 0.587, 0.114)))
    d.text((x + size / 2, y + size / 2 + 1), str(n), font=font(theme.font, int(size * 0.58)),
           fill=(15, 15, 20, 255) if lum > 140 else (255, 255, 255, 255), anchor="mm")


def cover(path, W, H, style, topics, theme, seed=None, date_txt=""):
    """Slide d'ouverture : « mosaic » = vignettes numérotées des sujets, « summary » = sommaire (liste numérotée).
    topics : [(titre, image ou None)]. Une zone libre est gardée en bas pour le bandeau et les sous-titres."""
    s = min(W, H) / 720
    img = background(W, H, theme, random.Random(seed)).convert("RGBA")
    d = ImageDraw.Draw(img)
    portrait = H > W
    top, bottom = int(H * (0.13 if portrait else 0.15)), int(H * (0.74 if portrait else 0.78))  # bandeau en haut, sous-titres en bas
    m = int(W * 0.05)
    with_img = [(t, p) for t, p in topics if p and os.path.exists(p)]
    if style == "mosaic" and len(with_img) >= 2:
        items = with_img[:4]
        n = len(items)
        cols = (2 if n == 4 else 1) if portrait else (2 if n == 4 else n) if W > H else 2
        rows = -(-n // cols)
        gap = int(18 * s)
        tw = (W - 2 * m - gap * (cols - 1)) // cols
        th = (bottom - top - gap * (rows - 1)) // rows
        for i, (title, p) in enumerate(items):
            r, c = divmod(i, cols)
            tw2 = W - 2 * m if (n == 3 and cols == 2 and i == 2) else tw  # carré : la 3e prend toute la largeur
            x, y = m + c * (tw + gap), top + r * (th + gap)
            tile = _tile(p, tw2, th, int(16 * s))
            if not tile:
                continue
            shade = Image.new("RGBA", (tw2, th))
            sd = ImageDraw.Draw(shade)
            for yy in range(th):  # assombrit le bas de la vignette pour lire le titre
                k = max(0.0, (yy / th - 0.45) / 0.55)
                sd.line([(0, yy), (tw2, yy)], fill=(0, 0, 0, int(200 * k)))
            mask = tile.split()[3]
            tile = Image.composite(Image.alpha_composite(tile, shade), tile, mask)
            img.alpha_composite(tile, (x, y))
            d = ImageDraw.Draw(img)
            bs = int(46 * s)
            _badge(d, x + int(14 * s), y + int(14 * s), i + 1, bs, theme)
            pad = int(16 * s)
            f, lines, size = fit_text(d, title, theme.font, tw2 - 2 * pad, th * 0.34, int(34 * s), min_size=14,
                                      max_lines=2)
            lh = int(size * 1.15)
            for j, line in enumerate(lines):
                d.text((x + pad, y + th - pad - lh * (len(lines) - j)), line, font=f, fill=(255, 255, 255, 255))
    else:  # sommaire : numéro + titre (+ petite vignette si le sujet a une image)
        items = topics[:5]
        n = max(1, len(items))
        if date_txt:
            d.text((m, top), date_txt, font=font(theme.font, int((40 if portrait else 30) * s), bold=False),
                   fill=theme.accent + (255,))
            top += int(60 * s)
        row_h = min(int((210 if portrait else 130) * s), (bottom - top) // n)
        thumb = int(row_h * 0.82)
        y = top + ((bottom - top) - row_h * n) // 2
        for i, (title, p) in enumerate(items):
            x = m
            tile = _tile(p, int(thumb * 1.5), thumb, int(10 * s)) if p and os.path.exists(p) and not portrait else None
            bs = int(row_h * 0.5)
            _badge(d, x, y + (row_h - bs) // 2, i + 1, bs, theme)
            x += bs + int(22 * s)
            if tile:
                img.alpha_composite(tile, (x, y + (row_h - thumb) // 2))
                d = ImageDraw.Draw(img)
                x += tile.width + int(22 * s)
            f, lines, size = fit_text(d, title, theme.font, W - x - m, row_h * 0.9, int((58 if portrait else 44) * s),
                                      min_size=16, max_lines=3 if portrait else 2)
            lh = int(size * 1.15)
            ty = y + (row_h - lh * len(lines)) // 2
            for j, line in enumerate(lines):
                d.text((x, ty + j * lh), line, font=f, fill=hex_rgb(theme.card_text) + (255,))
            y += row_h
    img.convert("RGB").save(path)
    return path
