"""Rendu « motion design » avec HyperFrames (https://github.com/heygen-com/hyperframes, Apache 2.0).

On garde tout le travail du pipeline (voix, timings des mots, musique, mixage) et on remplace seulement
l'image : une page HTML par format, animée avec GSAP, que HyperFrames transforme en MP4 image par image.
Le son (déjà mixé et normalisé) est ajouté ensuite avec ffmpeg, sans réencodage de la vidéo.

Installé dans le dossier du projet : .hyperframes/node_modules (./setup.sh --hyperframes).
Télémétrie HyperFrames désactivée (HYPERFRAMES_NO_TELEMETRY=1).
"""
import html
import json
import os
import random
import shutil
import subprocess

from PIL import Image, ImageEnhance, ImageFilter

from . import captions
from .paths import ROOT
from .project import is_video

HF_DIR = os.path.join(ROOT, ".hyperframes")
HF_BIN = os.path.join(HF_DIR, "node_modules", ".bin", "hyperframes")
GSAP = os.path.join(HF_DIR, "node_modules", "gsap", "dist", "gsap.min.js")
TRANSITIONS = ["fade", "slide", "push", "zoom", "wipe", "circle"]
FFMPEG_TO_HF = {"fade": "fade", "fadeblack": "fade", "dissolve": "fade", "smoothleft": "slide", "slideleft": "slide",
                "smoothright": "slide", "smoothup": "push", "wipeleft": "wipe", "circleopen": "circle",
                "circleclose": "circle", "zoomin": "zoom", "radial": "circle", "hblur": "fade"}
# polices incluses dans HyperFrames (pas besoin de fichier)
FONT_FOR_THEME = {"tech": "Montserrat", "minimal": "Inter", "neon": "Poppins"}


class HyperError(RuntimeError):
    pass


def available():
    if not (os.path.exists(HF_BIN) and os.path.exists(GSAP)):
        return False, "HyperFrames n'est pas installé (./setup.sh --hyperframes)"
    if not shutil.which("node"):
        return False, "Node.js introuvable (il faut Node 22.19 ou plus)"
    return True, ""


def env():
    e = dict(os.environ, HYPERFRAMES_NO_TELEMETRY="1", DO_NOT_TRACK="1")
    e.setdefault("HYPERFRAMES_RENDER_LOCK", "off")
    return e


# ---------------------------------------------------------------- utilitaires

def rgb(t, a=1.0):
    return f"rgba({t[0]},{t[1]},{t[2]},{a})"


def esc(t):
    return html.escape(t or "", quote=True)


def lum(t):
    return 0.299 * t[0] + 0.587 * t[1] + 0.114 * t[2]


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


class JS:
    """Accumule les animations de la timeline (temps absolus, en secondes)."""

    def __init__(self):
        self.lines = []

    def fromto(self, sel, a, b, t):
        self.lines.append(f"tl.fromTo({json.dumps(sel)},{json.dumps(a)},{json.dumps(b)},{t:.3f});")

    def to(self, sel, b, t):
        self.lines.append(f"tl.to({json.dumps(sel)},{json.dumps(b)},{t:.3f});")

    def set(self, sel, b, t):
        self.lines.append(f"tl.set({json.dumps(sel)},{json.dumps(b)},{t:.3f});")


# ---------------------------------------------------------------- images

def prepare_image(src, assets, name, W, H):
    """Image nette (taille raisonnable) + version floutée et assombrie pour le fond."""
    img = Image.open(src).convert("RGB")
    scale = min(1.0, 2 * max(W, H) / max(img.size))
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    fg = os.path.join(assets, f"{name}.jpg")
    img.save(fg, quality=92)
    small = img.copy()
    small.thumbnail((max(64, W // 6), max(64, H // 6)))
    bg = small.filter(ImageFilter.GaussianBlur(max(3, small.width // 40)))
    bg = ImageEnhance.Brightness(bg).enhance(0.55)
    bgp = os.path.join(assets, f"{name}_bg.jpg")
    bg.save(bgp, quality=85)
    return f"assets/{name}.jpg", f"assets/{name}_bg.jpg"


# ---------------------------------------------------------------- composition

class Composer:
    def __init__(self, W, H, theme, opts, seed):
        self.W, self.H = W, H
        self.v = H > W
        self.u = min(W, H) / 100.0  # 1 unité = 1 % du petit côté
        self.theme, self.opts = theme, opts
        self.rnd = random.Random(seed)
        self.font = theme.get("hf_font") or FONT_FOR_THEME.get(getattr(theme, "key", ""), "Montserrat")
        self.accent = theme.accent
        self.on_accent = "#111111" if lum(theme.accent) > 150 else "#FFFFFF"
        self.hl = theme.ink("karaoke", theme.get("highlight", "#FACC15"))
        self.html, self.js = [], JS()
        self.n = 0

    def uid(self, p):
        self.n += 1
        return f"{p}{self.n}"

    # ---------- décors
    def backdrop(self, sid, t0, dur, image_bg=None):
        th = self.theme
        out = [f'<div class="fill" style="background:linear-gradient(160deg,{rgb(th.top)},{rgb(th.bottom)})"></div>']
        if image_bg:
            out.append(f'<img class="fill cover" src="{image_bg}" alt="">')
        else:
            for i in range(3):
                gid = f"{sid}g{i}"
                size = self.rnd.uniform(45, 75) * self.u
                x, y = self.rnd.uniform(-10, 80), self.rnd.uniform(-10, 70)
                out.append(f'<div id="{gid}" class="glow" style="width:{size:.0f}px;height:{size:.0f}px;left:{x:.0f}%;'
                           f'top:{y:.0f}%;background:radial-gradient(circle,{rgb(self.accent, th.get("glow", 40) / 140)},'
                           f'transparent 70%)"></div>')
                self.js.fromto(f"#{gid}", {"x": 0, "y": 0},
                               {"x": self.rnd.uniform(-8, 8) * self.u, "y": self.rnd.uniform(-6, 6) * self.u,
                                "duration": dur, "ease": "sine.inOut"}, t0)
            if th.get("grid"):
                step = round(8 * self.u)
                out.append(f'<div class="fill" style="background-image:linear-gradient(rgba(255,255,255,.05) 1px,'
                           f'transparent 1px),linear-gradient(90deg,rgba(255,255,255,.05) 1px,transparent 1px);'
                           f'background-size:{step}px {step}px"></div>')
        return "".join(out)

    def kinetic(self, text, cls, t, stagger=0.06, dur=0.55):
        """Mots qui montent un par un."""
        spans = []
        for w in (text or "").split():
            wid = self.uid("k")
            spans.append(f'<span class="kw"><span id="{wid}" class="kwi">{esc(w)}</span></span>')
            self.js.fromto(f"#{wid}", {"yPercent": 110, "opacity": 0},
                           {"yPercent": 0, "opacity": 1, "duration": dur, "ease": "power3.out"}, t)
            t += stagger
        return f'<div class="{cls}">{" ".join(spans)}</div>', t

    # ---------- scènes
    def scene(self, k, t0, dur, inner, transition, trans_d):
        sid = f"s{k}"
        self.html.append(f'<div id="{sid}" class="clip scene" data-start="{t0:.3f}" data-duration="{dur:.3f}" '
                         f'data-track-index="{k % 2}" style="z-index:{10 + k}"><div id="{sid}c" class="fill sc">'
                         f'{inner}</div></div>')
        sel, d = f"#{sid}c", max(0.05, trans_d)
        if k == 0 or not transition or trans_d <= 0:
            return
        if transition == "fade":
            self.js.fromto(sel, {"opacity": 0}, {"opacity": 1, "duration": d, "ease": "none"}, t0)
        elif transition == "slide":
            self.js.fromto(sel, {"xPercent": 100}, {"xPercent": 0, "duration": d, "ease": "power3.out"}, t0)
        elif transition == "push":
            self.js.fromto(sel, {"yPercent": 100}, {"yPercent": 0, "duration": d, "ease": "power3.out"}, t0)
        elif transition == "zoom":
            self.js.fromto(sel, {"scale": 1.3, "opacity": 0}, {"scale": 1, "opacity": 1, "duration": d,
                                                                "ease": "power2.out"}, t0)
        elif transition == "wipe":
            self.js.fromto(sel, {"clipPath": "inset(0% 100% 0% 0%)"},
                           {"clipPath": "inset(0% 0% 0% 0%)", "duration": d, "ease": "power2.inOut"}, t0)
        elif transition == "circle":
            self.js.fromto(sel, {"clipPath": "circle(0% at 50% 50%)"},
                           {"clipPath": "circle(75% at 50% 50%)", "duration": d, "ease": "power2.in"}, t0)

    def intro(self, k, t0, dur, title, sub, transition, trans_d, hook=None, image=None):
        sid = f"s{k}"
        inner = self.backdrop(sid, t0, dur, image_bg=image[1] if (hook and image) else None)
        if hook:  # vertical : accroche en gros (sur la 1re image s'il y en a une), pour retenir dès la 1re seconde
            if image:
                fid = f"{sid}f"
                inner += f'<img id="{fid}" class="fill contain" src="{image[0]}" alt="">'
                inner += '<div class="fill" style="background:linear-gradient(180deg,rgba(0,0,0,.15),rgba(0,0,0,.75))"></div>'
                self.js.fromto(f"#{fid}", {"scale": 1.25}, {"scale": 1.05, "duration": dur, "ease": "power2.out"}, t0)
            small, _ = self.kinetic(title.upper(), "intro-kicker", t0 + 0.1, 0.04, 0.4)
            big, t_end = self.kinetic(hook, "intro-hook", t0 + 0.25, 0.09, 0.45)
            inner += f'<div class="intro-box">{small}{big}</div>'
        else:
            big, t_end = self.kinetic(title, "intro-title", t0 + 0.35, 0.08, 0.7)
            bid, did = f"{sid}b", f"{sid}d"
            inner += (f'<div class="intro-box">{big}<div id="{bid}" class="bar"></div>'
                      f'<div id="{did}" class="intro-sub">{esc(sub)}</div></div>')
            self.js.fromto(f"#{bid}", {"scaleX": 0}, {"scaleX": 1, "duration": 0.6, "ease": "power3.inOut"}, t_end)
            self.js.fromto(f"#{did}", {"y": 3 * self.u, "opacity": 0},
                           {"y": 0, "opacity": 1, "duration": 0.5, "ease": "power2.out"}, t_end + 0.2)
        self.scene(k, t0, dur, inner, transition, trans_d)

    def outro(self, k, t0, dur, title, sub, transition, trans_d):
        sid = f"s{k}"
        inner = self.backdrop(sid, t0, dur)
        big, t_end = self.kinetic(title, "intro-title", t0 + 0.3, 0.08, 0.6)
        bid, did, fid = f"{sid}b", f"{sid}d", f"{sid}x"
        inner += (f'<div class="intro-box">{big}<div id="{bid}" class="bar"></div>'
                  f'<div id="{did}" class="pill">{esc(sub)}</div></div><div id="{fid}" class="fill" '
                  f'style="background:#000;opacity:0"></div>')
        self.js.fromto(f"#{bid}", {"scaleX": 0}, {"scaleX": 1, "duration": 0.5, "ease": "power3.inOut"}, t_end)
        self.js.fromto(f"#{did}", {"scale": 0.6, "opacity": 0},
                       {"scale": 1, "opacity": 1, "duration": 0.5, "ease": "back.out(2)"}, t_end + 0.15)
        self.js.to(f"#{did}", {"scale": 1.06, "duration": 0.35, "ease": "sine.inOut", "yoyo": True, "repeat": 3},
                   t_end + 0.8)
        self.js.fromto(f"#{fid}", {"opacity": 0}, {"opacity": 1, "duration": 0.8, "ease": "none"}, t0 + dur - 0.85)
        self.scene(k, t0, dur, inner, transition, trans_d)

    def slide(self, k, t0, dur, slide, media, transition, trans_d, center_words=None):
        """media : (src net, src flou) pour une image, ("video", chemin) pour une vidéo, None = carton."""
        sid = f"s{k}"
        inner = ""
        title = slide.get("title") or ""
        show_title = self.opts.get("slide_titles", True) and title
        if media and media[0] == "video":
            inner += self.backdrop(sid, t0, dur)
            inner += (f'<video id="{sid}v" class="clip fill contain" src="{media[1]}" muted playsinline '
                      f'data-start="{t0:.3f}" data-duration="{dur:.3f}" data-track-index="2"></video>')
        elif media:
            fid = f"{sid}f"
            inner += self.backdrop(sid, t0, dur, image_bg=media[1])
            inner += f'<img id="{fid}" class="fill contain" src="{media[0]}" alt="">'
            motion = slide.get("motion") or self.opts.get("ken_burns", True)
            if motion and motion != "fixed":
                forward = motion == "in" if motion in ("in","out") else self.rnd.random() < 0.6
                z0, z1 = (1.0, 1.1) if forward else (1.1, 1.0)
                dx = self.rnd.choice([-1, 0, 1]) * 2.5 * self.u
                self.js.fromto(f"#{fid}", {"scale": z0, "x": -dx / 2}, {"scale": z1, "x": dx / 2, "duration": dur,
                                                                        "ease": "none"}, t0)
            if slide.get("image_credit"):
                inner += f'<div class="credit">{esc(slide["image_credit"])}</div>'
        else:  # slide sans image : fond animé + titre en grand
            inner += self.backdrop(sid, t0, dur)
            if show_title:
                big, _ = self.kinetic(title, "card-title", t0 + 0.25, 0.07, 0.6)
                inner += f'<div class="card-box">{big}</div>'
                show_title = False
        if show_title:
            tid = f"{sid}t"
            inner += f'<div id="{tid}" class="banner"><span>{esc(title.upper())}</span></div>'
            self.js.fromto(f"#{tid}", {"clipPath": "inset(0% 100% 0% 0%)", "x": -4 * self.u},
                           {"clipPath": "inset(0% 0% 0% 0%)", "x": 0, "duration": 0.55, "ease": "power3.out"},
                           t0 + 0.2)
        if slide.get("highlight") and self.opts.get("highlights", True):
            hid = f"{sid}h"
            inner += f'<div class="hl-wrap"><div id="{hid}" class="hl">{esc(slide["highlight"])}</div></div>'
            animation = self.theme.badge(self.v)["animation"]
            if animation != "none":
                t_in = t0 + min(.65, dur * .14)
                t_out = t0 + dur * .78
                pop = animation == "pop"
                self.js.fromto(f"#{hid}", {"scale": .7 if pop else 1, "opacity": 0},
                               {"scale": 1, "opacity": 1, "duration": min(.45, dur * .35),
                                "ease": "back.out(2.2)" if pop else "power2.out"}, t_in)
                self.js.to(f"#{hid}", {"opacity": 0, "duration": min(.3, dur * .16)}, t_out)
        if center_words:
            cid = f"{sid}cv"
            spans = []
            karaoke = self.opts.get("karaoke") and self.opts.get("mode") == "voice"
            for w in center_words:
                wid = self.uid("r")
                spans.append(f'<span id="{wid}" class="rw">{esc(w.text)}</span>')
                if karaoke:
                    self.js.to(f"#{wid}", {"color": self.hl, "duration": .05}, t0 + w.start)
                    self.js.to(f"#{wid}", {"color": self.theme.ink("center", "#fff"), "duration": .05}, t0 + w.end)
                    continue
                self.js.fromto(f"#{wid}", {"opacity": 0, "y": 1.5 * self.u},
                               {"opacity": 1, "y": 0, "duration": 0.25, "ease": "power2.out"}, t0 + 0.2 + w.start)
            inner += (f'<div id="{cid}" class="fill veil"></div><div class="center-box"><div class="center-text">'
                      f'{" ".join(spans)}</div></div>')
            self.js.fromto(f"#{cid}", {"opacity": 0}, {"opacity": 1, "duration": 0.3}, t0 + 0.05)
        self.scene(k, t0, dur, inner, transition, trans_d)

    # ---------- sous-titres (au-dessus de tout, temps absolus)
    def captions(self, t0, spans, karaoke):
        base = self.theme.ink("subtitle", self.theme.get("sub_text", "#FFFFFF"))
        for s0, s1, ws in spans:
            cid = self.uid("c")
            a, b = t0 + s0, t0 + s1
            words = []
            for j, w in enumerate(ws):
                wid = f"{cid}w{j}"
                words.append(f'<span id="{wid}" class="cw">{esc(w.text)}</span>')
                if karaoke:
                    w_end = ws[j + 1].start if j + 1 < len(ws) else s1
                    self.js.to(f"#{wid}", {"color": self.hl, "scale": 1.07, "duration": 0.08, "ease": "power1.out"},
                               t0 + w.start)
                    if j + 1 < len(ws):
                        self.js.to(f"#{wid}", {"color": base, "scale": 1, "duration": 0.08}, t0 + w_end)
            self.html.append(f'<div class="clip cue" data-start="{a:.3f}" data-duration="{max(0.1, b - a):.3f}" '
                             f'data-track-index="5"><div id="{cid}i" class="cin">{" ".join(words)}</div></div>')
            self.js.fromto(f"#{cid}i", {"y": 1.5 * self.u, "opacity": 0, "scale": 0.94},
                           {"y": 0, "opacity": 1, "scale": 1, "duration": 0.14, "ease": "power2.out"}, a)

    def overlays(self, total, logo, progress):
        if logo:
            self.html.append(f'<img class="clip logo" src="{logo}" data-start="0" data-duration="{total:.3f}" '
                             f'data-track-index="6" alt="">')
        if progress:
            self.html.append(f'<div class="clip prog" data-start="0" data-duration="{total:.3f}" data-track-index="7">'
                             f'<div id="pbar" class="pbar"></div></div>')
            self.js.fromto("#pbar", {"scaleX": 0}, {"scaleX": 1, "duration": total, "ease": "none"}, 0)

    # ---------- page
    def css(self):
        u, v, th = self.u, self.v, self.theme
        cap_fs = 6.4 * u if v else 4.6 * u
        box = th.get("sub_box", "#000000")
        cap_bg = "transparent" if v else rgb(hexrgb(box), th.get("sub_box_opacity", 0.7) * 0.85)
        stroke = f"-webkit-text-stroke:{0.16 * cap_fs:.1f}px #000;paint-order:stroke fill;" if v else ""
        badge = th.badge(v)
        edge = hexrgb(badge["border"])
        align = {"left":"flex-start", "center":"center", "right":"flex-end"}[badge["position"]]
        radius = {"glass":f"{2.5*u:.0f}px", "pill":"999px", "block":"0", "plain":"0"}[badge["shape"]]
        shadow = f"0 0 {5*u:.0f}px {rgb(edge,.5)}" if badge["shape"]=="glass" else "none"
        custom = []
        if badge["shape"] == "plain":
            custom.append(".hl{background:none;border:none;text-shadow:0 2px 5px #000}")
        for key, selector in (("title", ".intro-title,.intro-hook,.card-title,.banner"),
                              ("subtitle", ".cin"), ("center", ".center-text"), ("highlight", ".hl")):
            spec = th.styles.get(key, {})
            if spec.get("font"):
                custom.append(f"{selector}{{font-family:'{spec['font']}',sans-serif}}")
            if spec.get("color"):
                custom.append(f"{selector}{{color:{spec['color']}}}")
        return f"""
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{background:#000;width:{self.W}px;height:{self.H}px;overflow:hidden}}
#root{{position:relative;width:{self.W}px;height:{self.H}px;overflow:hidden;font-family:'{self.font}',sans-serif;color:#fff}}
.scene{{position:absolute;inset:0}}
.fill{{position:absolute;inset:0;width:100%;height:100%}}
.cover{{object-fit:cover}} .contain{{object-fit:contain}}
.glow{{position:absolute;border-radius:50%}}
.kw{{display:inline-block;overflow:hidden;vertical-align:bottom;padding:0 .04em .08em}}
.kwi{{display:inline-block}}
.intro-box,.card-box{{position:absolute;left:7%;right:7%;top:0;bottom:0;display:flex;flex-direction:column;
  align-items:center;justify-content:center;text-align:center}}
.intro-title,.card-title{{font-weight:900;font-size:{(8.5 if v else 9.5) * u * th.scale("title"):.0f}px;line-height:1.08;color:{th.get('card_text', '#fff')};
  text-shadow:0 {0.6 * u:.0f}px {2 * u:.0f}px rgba(0,0,0,.45)}}
.card-title{{font-size:{(8 if v else 8.5) * u * th.scale("title"):.0f}px}}
.intro-hook{{font-weight:900;font-size:{9 * u * th.scale("title"):.0f}px;line-height:1.08;text-shadow:0 {0.5 * u:.0f}px {2 * u:.0f}px rgba(0,0,0,.7)}}
.intro-kicker{{font-weight:700;font-size:{3.6 * u:.0f}px;letter-spacing:.12em;color:{rgb(self.accent)};margin-bottom:{3 * u:.0f}px}}
.bar{{width:{28 * u:.0f}px;height:{1.1 * u:.0f}px;border-radius:{u:.0f}px;background:{rgb(self.accent)};margin:{3.2 * u:.0f}px auto 0;transform-origin:50% 50%}}
.intro-sub{{margin-top:{3 * u:.0f}px;font-size:{4.2 * u:.0f}px;font-weight:600;color:{th.get('card_subtext', '#e6e6e6')}}}
.pill{{margin-top:{4 * u:.0f}px;display:inline-block;padding:{1.6 * u:.0f}px {4 * u:.0f}px;border-radius:{10 * u:.0f}px;
  background:{rgb(self.accent)};color:{self.on_accent};font-weight:800;font-size:{4 * u:.0f}px}}
.banner{{position:absolute;left:{5 * u:.0f}px;top:{(11 if v else 6) * u:.0f}px;max-width:86%;background:{rgb(self.accent)};
  color:{self.on_accent};font-weight:800;font-size:{(4.2 if v else 3.8) * u * th.scale("title"):.0f}px;letter-spacing:.03em;
  padding:{1.1 * u:.0f}px {2.4 * u:.0f}px;border-radius:{0.8 * u:.0f}px;box-shadow:0 {0.8 * u:.0f}px {3 * u:.0f}px rgba(0,0,0,.35)}}
.hl-wrap{{z-index:3;position:absolute;left:6%;right:6%;top:27%;transform:translateY(-50%);
  display:flex;justify-content:{align}}}
.hl{{max-width:100%;overflow-wrap:anywhere;background:{rgb(hexrgb(badge["background"]),badge["opacity"]/100)};
  border:{max(1,.5*u):.1f}px solid {rgb(edge)};color:#fff;font-weight:900;
  font-size:{9*u*th.scale("highlight"):.0f}px;line-height:1;padding:{2*u:.0f}px {3.5*u:.0f}px;
  border-radius:{radius};box-shadow:{shadow}}}
.credit{{position:absolute;{'left:0;right:0;text-align:center;top:' + f'{5 * u:.0f}px' if v else f'right:{2 * u:.0f}px;bottom:{1.5 * u:.0f}px'};
  font-size:{1.9 * u:.0f}px;color:rgba(255,255,255,.75);text-shadow:0 0 {0.5 * u:.0f}px #000}}
.credit::before{{content:'Image : '}}
.veil{{background:rgba(0,0,0,.45)}}
.center-box{{position:absolute;left:8%;right:8%;top:0;bottom:0;display:flex;align-items:center;justify-content:center;text-align:center}}
.center-text{{font-weight:800;font-size:{(6.5 if v else 6) * u * th.scale("center"):.0f}px;line-height:1.25;text-shadow:0 {0.4 * u:.0f}px {1.5 * u:.0f}px rgba(0,0,0,.8)}}
.rw{{display:inline-block}}
.cue{{position:absolute;left:6%;right:6%;bottom:{(22 if v else 5.5) * u:.0f}px;display:flex;justify-content:center;z-index:500}}
.cin{{display:inline-block;text-align:center;font-weight:800;font-size:{cap_fs * th.scale("subtitle"):.0f}px;line-height:1.25;color:{th.get('sub_text', '#fff')};
  background:{cap_bg};padding:{0.6 * u:.0f}px {1.8 * u:.0f}px;border-radius:{1.2 * u:.0f}px;{stroke}
  {'text-shadow:0 ' + f'{0.5 * u:.0f}px {1.2 * u:.0f}px rgba(0,0,0,.6);' if v else ''}}}
.cw{{display:inline-block;margin:0 .07em}}
.logo{{position:absolute;top:{3.5 * u:.0f}px;right:{3.5 * u:.0f}px;width:{(16 if v else 11) * self.W / 100:.0f}px;opacity:.9;z-index:600}}
.prog{{position:absolute;left:0;right:0;bottom:0;height:{max(4, 0.8 * u):.0f}px;z-index:600}}
.pbar{{width:100%;height:100%;background:{rgb(self.accent)};transform-origin:0 50%}}
{"".join(custom)}
"""

    def page(self, total):
        return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><style>{self.css()}</style></head>
<body><div id="root" data-composition-id="root" data-start="0" data-duration="{total:.3f}" data-width="{self.W}" data-height="{self.H}" data-fps="25">
{chr(10).join(self.html)}
<script src="assets/gsap.min.js"></script>
<script>
const tl = gsap.timeline({{paused: true}});
{chr(10).join(self.js.lines)}
window.__timelines = window.__timelines || {{}};
window.__timelines.root = tl;
</script>
</div></body></html>
"""


def build_project(workdir, *, W, H, FPS, total, parts, starts, plan, opts, theme, trans, trans_frames, logo,
                  project, seed, voice_mode, date_txt):
    """Écrit workdir/index.html + assets/. Renvoie le chemin du dossier."""
    assets = os.path.join(workdir, "assets")
    os.makedirs(assets, exist_ok=True)
    shutil.copy2(GSAP, os.path.join(assets, "gsap.min.js"))
    c = Composer(W, H, theme, opts, seed)
    L = captions.Layout(W, H)
    trans_d = trans_frames / FPS
    names = [FFMPEG_TO_HF.get(t, t if t in TRANSITIONS else "fade") for t in trans]
    if opts.get("transitions") == "random":
        rnd = random.Random(seed + 7)
        names = [rnd.choice(TRANSITIONS) for _ in trans]
    media_cache = {}

    def media_for(path, key):
        if not path:
            return None
        if path not in media_cache:
            if is_video(path):
                ext = os.path.splitext(path)[1]
                dst = os.path.join(assets, f"{key}{ext}")
                shutil.copy2(path, dst)
                media_cache[path] = ("video", f"assets/{key}{ext}")
            else:
                media_cache[path] = prepare_image(path, assets, key, W, H)
        return media_cache[path]

    first_img = next((p["slide"]["image"] for p in plan if p["slide"].get("image") and not p["slide"].get("_cover")
                      and not is_video(p["slide"]["image"])), None)
    for k, (kind, n, idx) in enumerate(parts):
        t0 = starts[k]
        dur = n / FPS + (trans_d if k < len(parts) - 1 else 0)
        tr = names[k - 1] if k > 0 and trans_frames else None
        if kind == "intro":
            hook = project.get("hook") if (H > W and opts.get("hook", True)) else None
            c.intro(k, t0, dur, opts["title"], date_txt, tr, trans_d, hook=hook,
                    image=media_for(first_img, "m0") if hook and first_img else None)
        elif kind == "outro":
            c.outro(k, t0, dur, opts["outro_title"], opts["outro_subtitle"], tr, trans_d)
        else:
            p = plan[idx]
            s = p["slide"]
            media = media_for(s.get("image"), f"m{idx + 1}")
            center = p["words"] if p["style"] == "center" else None
            c.slide(k, t0, dur, s, media, tr, trans_d, center_words=center)
            if p["style"] == "subtitle" and p["words"]:
                spans = captions.cue_spans(captions.group_words(p["words"], int(L.max_chars * (0.7 if H > W else 1) / theme.scale("subtitle"))),
                                           n / FPS - 0.1)
                c.captions(t0, spans, bool(opts["karaoke"] and voice_mode and p["pcm"] is not None))
    logo_src = None
    if logo:
        shutil.copy2(logo, os.path.join(assets, "logo.png"))
        logo_src = "assets/logo.png"
    c.overlays(total, logo_src, opts.get("progress_bar"))
    with open(os.path.join(workdir, "index.html"), "w", encoding="utf-8") as f:
        f.write(c.page(total))
    return workdir


def render(workdir, out_file, audio, total, *, quality="looks", log=print):
    """Rendu HyperFrames (vidéo muette) puis ajout du son mixé."""
    silent = os.path.join(workdir, "silent.mp4")
    cmd = [HF_BIN, "render", workdir, "-o", silent, "--fps", "25", "--quality", quality, "--quiet"]
    r = subprocess.run(cmd, capture_output=True, text=True, env=env(), cwd=HF_DIR)
    if r.returncode != 0 or not os.path.exists(silent):
        raise HyperError(f"HyperFrames : {(r.stderr or r.stdout).strip()[-600:]}")
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", silent, "-i", audio,
                        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                        "-t", f"{total:.3f}", "-movflags", "+faststart", out_file], capture_output=True, text=True)
    if r.returncode != 0:
        raise HyperError(f"ffmpeg (son) : {r.stderr.strip()[-300:]}")
    return out_file
