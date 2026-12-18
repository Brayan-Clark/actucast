"""Textes à l'écran (sous-titres ASS rendus par ffmpeg/libass) + export SRT.

Styles :
  - subtitle  : sous-titres en bas (bandeau semi-transparent)
  - karaoke   : idem, le mot prononcé s'allume (style TikTok)
  - center    : texte en grand au centre (citation, mode lecture)
  - title     : bandeau titre du slide, qui glisse depuis la gauche
"""
import math
import re

from .theme import ass_color, font
from .tts import Word, merge_punct


class Layout:
    def __init__(self, W, H):
        self.W, self.H = W, H
        self.vertical = H > W
        self.s = min(W, H) / 720
        self.fs = round(min(W, H) * (0.058 if self.vertical else 0.05))
        self.margin_v = round(H * (0.20 if self.vertical else 0.055))   # en vertical : au-dessus de l'UI TikTok
        self.margin_lr = round(W * 0.07)
        chars_per_line = (W - 2 * self.margin_lr) / (self.fs * 0.56)
        self.max_chars = int(chars_per_line * (2 if self.vertical else 1.15))


# ---------------------------------------------------------------- découpage

def group_words(words, max_chars):
    """Regroupe les mots en sous-titres : coupe en fin de phrase, ou à la virgule, ou quand c'est trop long."""
    cues, cur, length = [], [], 0
    for w in words:
        if cur and length + 1 + len(w.text) > max_chars:
            cues.append(cur)
            cur, length = [], 0
        cur.append(w)
        length += len(w.text) + (1 if length else 0)
        if w.text[-1] in ".!?…" or (w.text[-1] in ",;:" and length > max_chars * 0.55):
            cues.append(cur)
            cur, length = [], 0
    if cur:
        cues.append(cur)
    return cues


def reading_words(text, cps):
    """Mode lecture : timings fictifs basés sur la vitesse de lecture (caractères / seconde)."""
    words, t = [], 0.0
    for w in text.split():
        d = (len(w) + 1) / cps + (0.35 if w[-1] in ".!?…" else 0.12 if w[-1] in ",;:" else 0)
        words.append(Word(t, t + d, w))
        t += d
    return merge_punct(words)


def cue_spans(cues, slide_end, hold=0.5):
    """(début, fin, mots) ; chaque sous-titre reste affiché jusqu'au suivant (max +hold s)."""
    spans = []
    for i, c in enumerate(cues):
        nxt = cues[i + 1][0].start if i + 1 < len(cues) else slide_end
        spans.append((c[0].start, max(c[-1].end, min(nxt, c[-1].end + hold)), c))
    return spans


# ---------------------------------------------------------------- ASS

def ass_time(t):
    cs = max(0, int(round(t * 100)))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def esc(text):
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def luminance(rgb):
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def header(L, theme):
    sub_txt = ass_color(theme.ink("subtitle", theme.sub_text))
    center_txt = ass_color(theme.ink("center", theme.sub_text))
    box = ass_color(theme.sub_box, theme.get("sub_box_opacity", 0.7))
    pad = max(4, round(L.fs * 0.28))
    title_fg = "#111111" if luminance(theme.accent) > 150 else "#FFFFFF"
    fmt = ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
           "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
           "MarginL, MarginR, MarginV, Encoding")
    title_fg = theme.ink("title", title_fg)
    styles = [
        f"Style: Sub,{theme.face('subtitle')},{round(L.fs*theme.scale('subtitle'))},{sub_txt},{sub_txt},{box},&H00000000,-1,0,0,0,100,100,0,0,3,{pad},0,2,"
        f"{L.margin_lr},{L.margin_lr},{L.margin_v},1",
        f"Style: Center,{theme.face('center')},{round(L.fs * (1.5 if L.vertical else 1.6)*theme.scale('center'))},{center_txt},{center_txt},&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,"
        f"{max(3, round(L.fs * 0.1))},{max(2, round(L.fs * 0.06))},5,{L.margin_lr},{L.margin_lr},0,1",
        f"Style: Title,{theme.face('title')},{round(L.fs*theme.scale('title'))},{ass_color(title_fg)},{ass_color(title_fg)},"
        f"{ass_color('#%02X%02X%02X' % theme.accent)},&H00000000,-1,0,0,0,100,100,0,0,3,{pad},0,7,0,0,0,1",
    ]
    badge = ass_color(theme.ink("highlight", "#FFFFFF"))
    styles.append(f"Style: Badge,{theme.face('highlight')},{L.fs},{badge},{badge},&H151A100A,&H00000000,"
                  f"-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1")
    return (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {L.W}\nPlayResY: {L.H}\nWrapStyle: 0\n"
            f"ScaledBorderAndShadow: yes\n\n[V4+ Styles]\n{fmt}\n" + "\n".join(styles) +
            "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")


def dialogue(start, end, style, text, layer=0):
    return f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{text}\n"


def subtitle_events(spans, karaoke, theme, centered=False):
    out = []
    hl = ass_color(theme.ink("karaoke", theme.highlight))
    base = ass_color(theme.ink("center" if centered else "subtitle", theme.sub_text))
    for start, end, words in spans:
        if not karaoke:
            out.append(dialogue(start, end, "Sub", "{\\fad(80,80)}" + esc(" ".join(w.text for w in words))))
            continue
        for k, w in enumerate(words):  # un événement par mot : le mot courant est en couleur
            w_end = words[k + 1].start if k + 1 < len(words) else end
            parts = [(f"{{\\c{hl}}}{esc(x.text)}{{\\c{base}}}" if j == k else esc(x.text))
                     for j, x in enumerate(words)]
            out.append(dialogue(w.start if k else start, w_end, "Center" if centered else "Sub", " ".join(parts), layer=int(centered)))
    return out


def center_event(L, text, start, end):
    """Texte en grand au centre, sur un voile sombre (lisible même sur une image chargée)."""
    veil = (f"{{\\an7\\pos(0,0)\\bord0\\shad0\\1c&H000000&\\1a&H66&\\fad(250,250)\\p1}}"
            f"m 0 0 l {L.W} 0 {L.W} {L.H} 0 {L.H}{{\\p0}}")
    return [dialogue(start, end, "Center", veil, layer=0),
            dialogue(start, end, "Center", "{\\fad(250,250)}" + esc(text), layer=1)]


def title_event(L, title, end):
    x1, y = round(L.W * 0.05), round(L.H * (0.09 if L.vertical else 0.07))
    return [dialogue(0.15, max(0.5, end - 0.2), "Title",
                     f"{{\\an7\\move({-L.W // 2},{y},{x1},{y},0,400)\\fad(0,250)}}" + esc(title.upper()), layer=1)]


def overlay_events(L, theme, duration, ticker, graphic):
    """Bandeau, barres proportionnelles ou repère sur une carte fournie par le créateur."""
    W, H = L.W, L.H
    if ticker:
        label = esc(" ".join(ticker.split())[:180])
        fs = round(L.fs*0.75)
        distance = round(len(label)*fs*0.65)
        yield dialogue(0,duration,"Title",rf"{{\an4\q2\fs{fs}\move({W},{round(H*.94)},{-distance},{round(H*.94)})}}" + label,3)
    if not graphic:
        return
    lines = graphic.splitlines()[:5]
    if lines[0].startswith("@"):
        spec, _, title = lines[0][1:].partition(" ")
        x, y = (float(v) for v in spec.split(","))
        if not (0 <= x <= 100 and 0 <= y <= 100):
            raise ValueError("Coordonnées du repère hors de la carte")
        at = rf"\pos({round(x*W/100)},{round(y*H/100)})"
        yield dialogue(0,duration,"Title",rf"{{\an5{at}\fad(300,150)\fscx30\fscy30\t(0,500,\fscx100\fscy100)}}" + "● " + esc(title),3)
        return
    values = []
    for line in lines:
        label, _, number = line.rpartition("=")
        if not label or not 0 <= float(number) <= 1e12:
            raise ValueError("Utilise une ligne par barre, par exemple Antananarivo=45")
        values.append((label[:32], float(number)))
    peak = max(v for _,v in values) or 1
    color = ass_color(theme.highlight)
    for i,(name,value) in enumerate(values):
        x, y = round(.13*W), round(H*(.30+i*.085))
        w, h = round(.72*W*value/peak), max(3,round(.012*H))
        fs = min(round(.04*H),round(.042*W))
        yield dialogue(0,duration,"Center",rf"{{\an1\fs{fs}\pos({x},{y})}}" + esc(f"{name}   {value:g}"),2)
        yield dialogue(0,duration,"Center",rf"{{\an7\pos({x},{y})\bord0\shad0\1c{color}\fscx0\t(0,800,\fscx100)\p1}}m 0 0 l {w} 0 {w} {h} 0 {h}",2)


def rounded_box(w, h, r):
    """Tracé ASS du cartouche, avec les quatre coins en courbes de Bézier."""
    q = round(r * .45)
    return (f"m {r} 0 l {w-r} 0 b {w-q} 0 {w} {q} {w} {r} "
            f"l {w} {h-r} b {w} {h-q} {w-q} {h} {w-r} {h} "
            f"l {r} {h} b {q} {h} 0 {h-q} 0 {h-r} "
            f"l 0 {r} b 0 {q} {q} 0 {r} 0")


def highlight_event(L, value, duration, theme):
    label = " ".join(value.split())
    spec = theme.badge(L.vertical)
    size = round(L.fs * 1.8 * theme.scale("highlight"))
    face = font(theme.face("highlight"), size)
    width = face.getlength(label) + size * .7
    shrink = min(1, L.W * .86 / max(width, 1))
    size = max(1, round(size * shrink))
    w, h = round(width * shrink), round(size * 1.42)
    inset = round(L.W * .06 + w / 2)
    x = {"left":inset, "center":L.W // 2, "right":L.W-inset}[spec["position"]]
    y = round(L.H * .27)
    animated = spec["animation"] != "none"
    start, end = (min(.65, duration * .14), duration * .94) if animated else (0, duration)
    fade = round(min(.25, duration * .18) * 1000)
    tags = rf"\an5\pos({x},{y})\q2"
    if animated:
        tags += rf"\fad({fade},{fade})"
    if spec["animation"] == "pop":
        tags += (rf"\fscx70\fscy70\t(0,{fade},\fscx106\fscy106)"
                 rf"\t({fade},{round(fade*1.4)},\fscx100\fscy100)")
    layers = []
    if spec["shape"] != "plain":
        radius = {"glass":round(size*.27), "pill":h//2, "block":0}[spec["shape"]]
        path = rounded_box(w,h,radius)
        border = ass_color(spec["border"])
        thickness = max(1, round(size*.055))
        if spec["shape"] == "glass":
            glow = rf"\1a&HFF&\3c{border}\3a&H64&\bord{thickness*2}\blur{size*.26:.1f}"
            layers.append(dialogue(start,end,"Badge",rf"{{{tags}{glow}\p1}}{path}",2))
        alpha = round(255*(100-spec["opacity"])/100)
        paint = (rf"\1c{ass_color(spec['background'])}\1a&H{alpha:02X}&"
                 rf"\3c{border}\bord{thickness}\shad0")
        layers.append(dialogue(start,end,"Badge",rf"{{{tags}{paint}\p1}}{path}",3))
    shade = r"\bord1\3c&H15100A&\shad1" if spec["shape"] == "plain" else ""
    layers.append(dialogue(start,end,"Badge",rf"{{{tags}\fs{size}{shade}}}"+esc(label),4))
    return "".join(layers)


def write_slide_ass(path, L, theme, *, spans=None, karaoke=False, center_text=None, title=None, duration=0.0, ticker="", graphic=None, highlight=None, centered=False):
    with open(path, "w", encoding="utf-8") as f:
        f.write(header(L, theme))
        f.writelines(overlay_events(L,theme,duration,ticker,graphic))
        if title:
            f.writelines(title_event(L, title, duration))  # au-dessus du voile (layer 1)
        if highlight and highlight.strip():
            f.write(highlight_event(L, highlight, duration, theme))
        if center_text:
            events = center_event(L, center_text, 0 if centered else .2, duration)
            f.writelines(events[:1] if centered else events)
        if spans:
            f.writelines(subtitle_events(spans, karaoke, theme, centered))


# ---------------------------------------------------------------- SRT

def srt_time(t):
    ms = max(0, int(round(t * 1000)))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(path, cues):
    with open(path, "w", encoding="utf-8") as f:
        for i, (s, e, text) in enumerate(cues, 1):
            f.write(f"{i}\n{srt_time(s)} --> {srt_time(e)}\n{text}\n\n")


def short_label(text, n=6):
    words = re.sub(r"\s+", " ", text).strip().split(" ")
    label = " ".join(words[:n]).rstrip(",;:.")
    return label + ("…" if len(words) > n else "")


def fmt_ts(t):
    t = int(math.floor(t))
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"

