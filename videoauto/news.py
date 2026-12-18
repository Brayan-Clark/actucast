"""Actu automatique : thème -> recherche des dernières nouvelles -> script.json + images -> (vidéo).

1. Collecte : flux RSS des sites du thème (topics/<thème>.json), articles des dernières N heures.
2. Tri : mots-clés du thème + récence + « sujet repris par plusieurs sites » = sujet important.
3. Lecture : texte et image principale des meilleurs articles.
4. (optionnel) Recherche Google via Gemini, si le quota de la clé le permet.
5. Écriture du script par Gemini, uniquement à partir des faits trouvés, avec les sources citées.
   Sans Gemini : script simple fait à partir des résumés des articles.
6. Images : image de l'article source (ou image IA, ou fond du thème).
"""
import datetime
import email.utils
import hashlib
import html
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

from . import llm
from .paths import ROOT

TOPICS_DIR = os.path.join(ROOT, "topics")
WEB_STORY_LIMIT = 20  # Taille de la liste proposée par Actu auto.
NEWS_DIR = os.path.join(ROOT, "news")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
STOP = set("""le la les un une des du de d l à au aux et ou en dans sur pour par avec sans ce cette ces son sa ses
leur leurs qui que quoi dont est sont a ont été être fait plus moins très pas ne se s y il elle ils elles on nous vous
the a an of to in on for and or with is are be by at from as its it this that new nouveau nouvelle comment pourquoi
voici tout tous toute vos votre notre nos mais aussi encore après avant entre quand""".split())


# ---------------------------------------------------------------- thèmes

def list_topics():
    out = []
    for f in sorted(os.listdir(TOPICS_DIR)) if os.path.isdir(TOPICS_DIR) else []:
        if f.endswith(".json"):
            with open(os.path.join(TOPICS_DIR, f), encoding="utf-8") as file:
                d = json.load(file)
            out.append({"key": f[:-5], "name": d.get("name", f[:-5]), "description": d.get("description", ""),
                        "feeds": len(d.get("feeds", [])), "theme": d.get("theme")})
    return out


def load_topic(key):
    if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
        raise ValueError("Thème invalide")
    path = os.path.join(TOPICS_DIR, f"{key}.json")
    if not os.path.exists(path):
        keys = ", ".join(t["key"] for t in list_topics())
        raise ValueError(f"Thème d'actu inconnu : {key} (disponibles : {keys})")
    d = json.load(open(path, encoding="utf-8"))
    d["key"] = key
    return d


# mots d'une demande qui ne servent à rien pour chercher (« les dernières nouvelles sur ... »)
FILLER = set("""dernier derniere dernière derniers dernieres dernières nouvel nouvelle nouvelles nouveau nouveaux news
actu actus actualite actualité actualites actualités info infos information informations aujourd hui jour jours
semaine semaines récent récente récentes recent recents quoi neuf parle parler sujet sujets vidéo video résumé resume
fais faire donne donner veux voudrais svp stp latest est-ce passe passé quel quelle quels quelles monde"""
             .split())


def subject_keywords(subject):
    """« Les dernier nouvel et polique a Madagascar » -> ["polique", "Madagascar"] (mots utiles, ordre gardé)."""
    out = []
    for w in re.findall(r"[\w'’-]+", subject):
        w = re.sub(r"^[LlDdJjNnMmSsTtCcQq]u?[’']", "", w.strip("'’-"))  # l'IA -> IA, qu'il -> il
        low = w.lower()
        if (len(low) > 1 or low.isdigit()) and low not in STOP and low not in FILLER \
                and low not in [x.lower() for x in out]:
            out.append(w if w[:1].isupper() or w.isupper() else low)
    return out


def subject_queries(subject):
    """Requêtes à essayer, de la plus précise à la plus large."""
    kw = subject_keywords(subject) or [subject.strip()]
    queries = [" ".join(kw)]
    if len(kw) > 1:
        queries.append(max(kw, key=lambda w: (w[:1].isupper(), len(w))))  # nom propre / mot le plus précis
    return list(dict.fromkeys(q for q in queries if q))


def custom_topic(subject, query=None, hours=48):
    """Sujet libre (« la Formule 1 ») : Google Actualités + Bing Actualités avec les mots-clés du sujet."""
    query = query or subject_queries(subject)[0]
    q = urllib.parse.quote(query)
    days = max(1, round(hours / 24))
    return {"key": re.sub(r"[^\w]+", "_", query.lower()).strip("_")[:30] or "sujet", "name": subject,
            "query": query, "title": f"L'actu : {query}", "description": f"Les dernières nouvelles sur : {subject}",
            "keywords": [w.lower() for w in subject_keywords(query)],
            "feeds": [f"https://news.google.com/rss/search?q={q}+when:{days}d&hl=fr&gl=FR&ceid=FR:fr",
                      f"https://www.bing.com/news/search?q={q}&format=rss&setlang=fr&cc=FR"],
            "hashtags": ["#" + re.sub(r"\W", "", w.title()) for w in subject_keywords(query)[:3]] + ["#actu"],
            "stories": 3, "tone": "clair et dynamique, tutoiement", "custom": True}


QUERY_SCHEMA = {"type": "object", "properties": {"queries": {"type": "array", "items": {"type": "string"}}},
                "required": ["queries"]}


def llm_queries(subject, writers=None, models=None, log=print):
    """L'IA reformule le sujet en 1 à 3 requêtes de recherche d'actualité (et corrige les fautes)."""
    if not llm.available(writers):
        return []
    try:
        out, _ = llm.call_json(
            "Transforme cette demande en 1 à 3 requêtes courtes (2 à 4 mots) pour un moteur de recherche "
            "d'actualités, de la plus précise à la plus large. Corrige les fautes d'orthographe. "
            f"Langue de la demande. Demande : « {subject} »", QUERY_SCHEMA, writers=writers, models=models,
            timeout=120, log=lambda *_: None)
        return [q.strip() for q in out.get("queries", []) if q.strip()][:3]
    except (llm.LLMError, ValueError):
        return []


def find_custom(subject, hours, writers=None, models=None, log=print, target=3, simple=False):
    topic = custom_topic(subject, hours=hours)
    groups = collect(topic, hours, log)
    if len(groups) >= target:
        return topic, groups
    articles = [a for g in groups for a in g["items"]]
    seen = {a["link"] for a in articles}
    titles = {a["title"].casefold() for a in articles}
    ignore = {w for k in topic["keywords"] for w in words(k)}
    original_queries = subject_queries(subject)
    queries = original_queries.copy()
    if not groups and not simple:
        queries += llm_queries(subject, writers, models, log)
    for query in list(dict.fromkeys(queries))[1:]:
        for group in collect(custom_topic(subject, query, hours), hours, log):
            for article in group["items"]:
                title = article["title"].casefold()
                if article["link"] in seen or title in titles:
                    continue
                if query in original_queries and ignore and not ignore.intersection(words(title + " " + article["summary"])):
                    continue
                seen.add(article["link"])
                titles.add(title)
                articles.append(article)
        groups = cluster(articles, ignore)
        if len(groups) >= target:
            break
    return topic, groups


# ---------------------------------------------------------------- réseau

def http_get(url, timeout=15, limit=3_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit)
        charset = r.headers.get_content_charset() or "utf-8"
        return data, charset, r.geturl()


def strip_html(text):
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text or "", flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


# ---------------------------------------------------------------- flux RSS / Atom

def _local(tag):
    return tag.rsplit("}", 1)[-1].lower()


def _parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d


def parse_feed(data, feed_url):
    root = ET.fromstring(data)
    channel_title = ""
    for el in root.iter():
        if _local(el.tag) == "title" and el.text:
            channel_title = el.text.strip()
            break
    host = urllib.parse.urlparse(feed_url).netloc.replace("www.", "")
    if channel_title.lower().strip(" :-") in ("actualités", "actualites", "news", "rss", "feed", "toutes les actualités", ""):
        channel_title = host
    items = []
    for it in root.iter():
        if _local(it.tag) not in ("item", "entry"):
            continue
        a = {"title": "", "link": "", "date": None, "summary": "", "image": None,
             "source": channel_title or host, "host": host}
        for ch in it:
            name, text = _local(ch.tag), (ch.text or "").strip()
            if name == "title":
                a["title"] = strip_html(text)
            elif name == "link":
                href = ch.get("href")
                if href and ch.get("rel", "alternate") == "alternate":
                    a["link"] = href
                elif text and not a["link"]:
                    a["link"] = text
            elif name in ("pubdate", "published", "updated", "date") and not a["date"]:
                a["date"] = _parse_date(text)
            elif name in ("description", "summary", "encoded", "content") and len(text) > len(a["summary"]):
                if not a["image"]:
                    m = re.search(r"<img[^>]+src=[\"']([^\"']+)", html.unescape(text))
                    a["image"] = m.group(1) if m else None
                a["summary"] = strip_html(text)[:700]
            elif name in ("content", "thumbnail") and ch.get("url") and not a["image"]:
                if (ch.get("medium") or ch.get("type") or "image").startswith("image") or name == "thumbnail":
                    a["image"] = ch.get("url")
            elif name == "enclosure" and (ch.get("type") or "").startswith("image") and not a["image"]:
                a["image"] = ch.get("url")
            elif name == "source" and text:  # Google / Bing Actualités : vrai nom du site
                a["source"] = html.unescape(text)
            elif name == "image" and text and not a["image"]:  # Bing : <News:Image>
                a["image"] = html.unescape(text)
        if "bing.com" in host:  # Bing Actualités : lien de redirection -> vrai lien ; image relative
            real = urllib.parse.parse_qs(urllib.parse.urlparse(a["link"]).query).get("url")
            if real:
                a["link"] = real[0]
            if a["image"] and a["image"].startswith("/"):
                a["image"] = "https://www.bing.com" + a["image"] + "&w=1200"
            a["host"] = urllib.parse.urlparse(a["link"]).netloc.replace("www.", "")
        if a["title"] and a["link"]:
            items.append(a)
    return items


def fetch_feed(url, log=print):
    try:
        data, _, _ = http_get(url)
        return parse_feed(data, url)
    except Exception as e:  # noqa: BLE001 - un flux en panne ne bloque pas les autres
        log(f"   ⚠️  flux illisible ({urllib.parse.urlparse(url).netloc}) : {str(e)[:80]}")
        return []


# ---------------------------------------------------------------- tri

def words(text):
    return {w for w in re.findall(r"[a-zà-ÿ0-9]+", text.lower()) if len(w) > 2 and w not in STOP}


def cluster(articles, ignore=frozenset()):
    """Regroupe les articles qui parlent du même sujet (mots du titre en commun, hors mots du thème)."""
    groups = []
    for a in articles:
        title = re.sub(r"\s+-\s+[^-]{2,40}$", "", a["title"])  # « Titre - Nom du site » (Google Actualités)
        wa = words(title) - ignore
        for g in groups:
            wg = g["words"]
            if wa and (wa == wg or len(wa & wg) >= max(2, 0.5 * max(len(wa), len(wg)))):
                g["items"].append(a)
                break
        else:
            groups.append({"items": [a], "words": set(wa)})
    return groups


def score_group(g, keywords, now):
    kw = [k.lower() for k in keywords]
    text = " ".join(a["title"] + " " + a["summary"][:200] for a in g["items"]).lower()
    hits = sum(1 for k in kw if re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", text))
    newest = max(a["date"] for a in g["items"])
    age_h = (now - newest).total_seconds() / 3600
    sources = len({a["source"] for a in g["items"]})
    return 3 * min(hits, 4) + 4 * min(sources - 1, 4) + max(0.0, 6 - age_h / 8) + (1 if any(a["image"] for a in g["items"]) else 0)


def collect(topic, hours=48, log=print):
    log(f"🔎 Recherche « {topic.get('query') or topic['name']} » dans {len(topic['feeds'])} sources (dernières {hours} h)")
    with ThreadPoolExecutor(max_workers=8) as pool:
        lists = list(pool.map(lambda u: fetch_feed(u, log), topic["feeds"]))
    now = datetime.datetime.now(datetime.timezone.utc)
    seen, arts = set(), []
    for lst in lists:
        for a in lst:
            if not a["date"] or (now - a["date"]).total_seconds() > hours * 3600 or a["date"] > now + datetime.timedelta(hours=2):
                continue
            key = re.sub(r"\W+", "", a["title"].lower())[:80]
            if key in seen or a["link"] in seen:
                continue
            seen.update({key, a["link"]})
            arts.append(a)
    ignore = frozenset(w for k in topic.get("keywords", []) for w in words(k)) if topic.get("custom") else frozenset()
    groups = cluster(sorted(arts, key=lambda a: a["date"], reverse=True), ignore)
    for g in groups:
        g["score"] = score_group(g, topic.get("keywords", []), now)
    groups.sort(key=lambda g: g["score"], reverse=True)
    log(f"   {len(arts)} articles récents, {len(groups)} sujets différents")
    return groups


# ---------------------------------------------------------------- lecture des articles

JUNK = re.compile(r"cookie|newsletter|abonnez-vous|inscrivez-vous|tous droits réservés|publicité|javascript|"
                  r"votre navigateur|consentement|partenaires|subscribe|sign up|all rights reserved", re.I)


class _ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paras, self.meta, self._in_p, self._skip, self._buf = [], {}, 0, 0, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta":
            k = (a.get("property") or a.get("name") or "").lower()
            if k in ("og:image", "twitter:image", "og:description", "description", "og:title") and a.get("content"):
                self.meta.setdefault(k, a["content"])
        elif tag in ("script", "style", "nav", "footer", "aside", "form"):
            self._skip += 1
        elif tag == "p" and not self._skip:
            self._in_p += 1
            self._buf = []

    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "footer", "aside", "form") and self._skip:
            self._skip -= 1
        elif tag == "p" and self._in_p:
            self._in_p -= 1
            t = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if len(t) > 60 and not JUNK.search(t):
                self.paras.append(t)

    def handle_data(self, data):
        if self._in_p and not self._skip:
            self._buf.append(data)


def _ld_images(page):
    """Images déclarées dans les données structurées (JSON-LD) de la page."""
    out = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        for m in re.finditer(r'"(?:image|thumbnailUrl)"\s*:\s*(\{[^{}]*\}|\[[^\]]*\]|"[^"]+")', block):
            out += re.findall(r'https?://[^"\s]+', m.group(1).replace("\\/", "/"))
    return out


def read_article(a, max_chars=2500):
    """Ajoute le texte de l'article et ses images candidates (og:image, twitter:image, JSON-LD)."""
    if "news.google." in urllib.parse.urlparse(a["link"]).netloc:
        return a  # redirection Google Actualités non lisible : voir resolve_google()
    try:
        data, charset, final = http_get(a["link"], timeout=12)
        page = data.decode(charset, errors="replace")
        p = _ArticleParser()
        p.feed(page)
        text = " ".join(p.paras)
        if len(text) > len(a.get("summary", "")):
            a["text"] = text[:max_chars]
        if not a.get("title") and p.meta.get("og:title"):
            a["title"] = html.unescape(p.meta["og:title"]).strip()
        if not a.get("summary") and p.meta.get("og:description"):
            a["summary"] = html.unescape(p.meta["og:description"]).strip()[:700]
        found = [p.meta.get("og:image"), p.meta.get("twitter:image")] + _ld_images(page)
        imgs = [urllib.parse.urljoin(final, u) for u in found if u]
        a["images"] = list(dict.fromkeys(([a["image"]] if a.get("image") else []) + imgs))
        if a["images"]:
            a["image"] = a["images"][0]
    except Exception:  # noqa: BLE001 - article illisible : on garde le résumé du flux
        pass
    return a


def resolve_google(a, log=print):
    """Lien Google Actualités (redirection illisible) -> même article retrouvé par son titre sur Bing Actualités."""
    if "news.google." not in a["link"]:
        return a
    title = re.sub(r"\s+-\s+[^-]{2,40}$", "", a["title"]).strip()
    q = urllib.parse.quote(title[:150])
    for b in fetch_feed(f"https://www.bing.com/news/search?q={q}&format=rss&setlang=fr&cc=FR", log=lambda *_: None)[:5]:
        wt, wb = words(title), words(b["title"])
        if wt and len(wt & wb) / len(wt) >= 0.6:
            a.update(link=b["link"], host=b["host"], image=a.get("image") or b.get("image"))
            return a
    return a


def download_image(url, dest_dir, min_width=500):
    if not url:
        return None
    try:
        data, _, _ = http_get(url, timeout=15, limit=12_000_000)
        from io import BytesIO

        from PIL import Image
        img = Image.open(BytesIO(data))
        ratio = img.width / max(1, img.height)
        if img.width < min_width or img.height < 280 or not 0.5 <= ratio <= 2.4:
            return None  # icône, logo ou bannière
        img = img.convert("RGB")
        if img.width > 2400:
            img = img.resize((2400, round(img.height * 2400 / img.width)), Image.LANCZOS)
        os.makedirs(dest_dir, exist_ok=True)
        path = os.path.join(dest_dir, hashlib.sha1(url.encode()).hexdigest()[:12] + ".jpg")
        img.save(path, quality=90)
        return path
    except Exception:  # noqa: BLE001
        return None


def find_image(articles, img_dir, taken=()):
    """1re image utilisable parmi les articles cités, puis parmi les autres sites qui traitent la même nouvelle.
    Évite de réutiliser une image déjà prise par un autre slide (sauf s'il n'y a rien d'autre)."""
    fallback = None
    for a in articles:
        for url in a.get("images") or ([a["image"]] if a.get("image") else []):
            path = download_image(url, img_dir)
            if path and path not in taken:
                return path, a["source"]
            fallback = fallback or (path and (path, a["source"]))
    for a in articles:
        for alt in a.get("alternates") or []:
            read_article(resolve_google(alt, lambda *_: None))
            for url in alt.get("images") or ([alt["image"]] if alt.get("image") else []):
                path = download_image(url, img_dir)
                if path and path not in taken:
                    return path, alt["source"]
    return fallback


# ---------------------------------------------------------------- écriture du script

SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "youtube_title": {"type": "string"},
        "video_title": {"type": "string"},
        "hook": {"type": "string"},
        "summary": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "slides": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "text": {"type": "string"},
                "sources": {"type": "array", "items": {"type": "integer"}},
                "highlight": {"type": "string"},
                "image_prompt": {"type": "string"},
            },
            "required": ["title", "text", "sources"],
        }},
    },
    "required": ["youtube_title", "hook", "slides", "hashtags"],
}

LANG_NAMES = {"fr": "français", "en": "anglais", "es": "espagnol", "de": "allemand", "it": "italien", "pt": "portugais", "mg": "malgache"}


def build_prompt(topic, stories, web_notes, n_stories, lang, emotions, date_txt):
    lines = []
    for i, a in enumerate(stories, 1):
        body = a.get("text") or a["summary"]
        lines.append(f"[{i}] {a['source']} — {a['date']:%d/%m %Hh%M} — {a['title']}\n{body}\n")
    web = f"\nCompléments d'une recherche web (à utiliser seulement s'ils concordent) :\n{web_notes}\n" if web_notes else ""
    emo = ("Tu peux ajouter 1 balise d'émotion par slide au maximum, parmi [excited] [laughs] [curious] "
           "[surprised] [sighs], au début d'une phrase." if emotions else "N'ajoute aucune balise entre crochets.")
    length = (f"environ {max(4, round(topic['seconds']*2.3/(n_stories+2)))} mots par slide, "
              f"{topic['seconds']} secondes au total" if topic.get("seconds") else "40 à 110 mots")
    return f"""Nous sommes le {date_txt}. Écris le script d'une vidéo d'actualité « {topic['title']} » en {LANG_NAMES.get(lang, lang)}.
Thème : {topic.get('description', topic['name'])}
Ton : {topic.get('tone', 'clair et dynamique')}.

ARTICLES (numérotés) :
{chr(10).join(lines)}{web}
RÈGLES :
- Choisis les {n_stories} sujets les plus importants et intéressants pour ce thème (évite les promos, bons plans, tests de produits).
- Uniquement des faits présents dans les articles. N'invente aucun chiffre, date ou nom. En cas de doute, reste général.
- Structure : 1 slide d'introduction qui annonce les sujets, puis 1 à 2 slides par sujet, puis 1 slide de conclusion courte qui dit au revoir.
- Chaque slide : "title" court (4 mots max, sans emoji), "text" = narration lue à voix haute ({length}), "sources" = numéros des articles utilisés.
- La narration sera lue par une synthèse vocale : écris les nombres, pourcentages et sigles difficiles en toutes lettres
  (ex. « trente pour cent », « GPT six point trois », « deux mille vingt-six »). Pas de listes, pas de parenthèses, pas d'URL.
- Pour chaque sujet, explique ce que c'est, pourquoi ça compte, et un exemple concret pour le spectateur.
- "highlight" : le chiffre ou mot-clé fort du slide en version courte et écrite (ex. « 67,3 % », « 24 h », « 8K »), sinon "".
- "image_prompt" : description en anglais d'une illustration sans texte pour ce slide.
- "hook" : phrase d'accroche de 4 à 9 mots pour les 2 premières secondes (TikTok), qui donne envie de rester.
- "youtube_title" : titre YouTube accrocheur mais honnête (70 caractères max).
- "video_title" : titre court affiché en grand dans l'intro (2 à 5 mots, orthographe correcte), ex. « L'actu {topic['name'] if not topic.get('custom') else 'du sujet'} ».
- "summary" : une phrase qui résume la vidéo. "hashtags" : 3 à 6 hashtags.
- {emo}"""


def fallback_script(topic, groups, n_stories):
    """Sans Gemini : un slide par sujet, avec le résumé du flux (moins naturel, mais réel)."""
    selected = groups[:n_stories]
    intro = "Bonjour ! Voici les dernières nouvelles. "
    if len(selected) > 5:
        intro += "À la une, " + selected[0]["items"][0]["title"] + ". Commençons ce journal."
    else:
        ordinals = ("Premier", "Deuxième", "Troisième", "Quatrième", "Cinquième")
        intro += " ".join(f"{label} sujet : {g['items'][0]['title']}." for label, g in zip(ordinals, selected))
    slides = [{"title": "Au programme", "text": intro, "sources": []}]
    for i, g in enumerate(selected, 1):
        a = g["items"][0]
        text = re.split(r"(?<=[.!?])\s+", (a.get("text") or a["summary"]))
        body = ""
        for s in text:
            if len(body) + len(s) > 450:
                break
            body += " " + s
        if not body and text:
            body = text[0][:450].rsplit(" ", 1)[0] + "…"
        slides.append({"title": " ".join(a["title"].split()[:4]), "text": (a["title"] + ". " + body).strip(),
                       "sources": [i]})
    slides.append({"title": "À demain", "text": "C'est tout pour aujourd'hui. Les liens sont dans la description. À demain !",
                   "sources": []})
    return {"youtube_title": topic["title"], "hook": groups[0]["items"][0]["title"][:60] if groups else "",
            "summary": "", "hashtags": topic.get("hashtags", []), "slides": slides}


def build(topic_key=None, *, subject=None, hours=48, stories=None, lang="fr", images="source", emotions=False,
          search="auto", writers=None, models=None, out_dir=None, log=print, simple=False,
          selection=None, style=None, seconds=None):
    """Fait tout jusqu'au script.json. Renvoie le chemin du script.json créé."""
    if selection:
        topic, groups = selection
        stories = len(groups)
        search = "off"
    elif subject:
        topic, groups = find_custom(subject, hours, writers, models, log, int(stories or 3), simple)
    else:
        topic = load_topic(topic_key)
        groups = collect(topic, hours, log)
    if style in ("Journal télévisé", "Documentaire", "Récit dynamique", "Résumé express"):
        topic = dict(topic, tone=style)
    if seconds in (30,60,180,300):
        topic = dict(topic, seconds=seconds)
    n_stories = int(stories or topic.get("stories", 3))
    if not groups:
        raise RuntimeError("Aucun article trouvé. " + (
            "Essaie avec 2 ou 3 mots-clés simples (ex. « politique Madagascar »)." if subject
            else "Essaie une durée plus longue (ex. 72 h)."))

    # les meilleurs sujets, et pour chacun l'article principal (+ 1 autre source si possible)
    # Limiter les lectures supplémentaires pour les longs journaux sans tronquer les sujets demandés.
    candidates = groups[:max(8, n_stories, min(WEB_STORY_LIMIT, n_stories * 3))]
    stories_list = []
    for g in candidates:  # article principal du sujet : de préférence un lien lisible (pas une redirection Google)
        readable = [a for a in g["items"] if "news.google." not in a["link"]]
        main = (readable or g["items"])[0]
        main["alternates"] = [a for a in g["items"] if a is not main][:6]  # même nouvelle, autres sites
        stories_list.append(main)
    log(f"📰 Lecture de {len(stories_list)} articles")
    with ThreadPoolExecutor(max_workers=6) as pool:
        stories_list = list(pool.map(lambda a: read_article(resolve_google(a, log)), stories_list))
    for i, a in enumerate(stories_list[:6], 1):
        log(f"   {i}. [{a['source']}] {a['title'][:90]}")

    web_notes, web_links = None, []
    if not simple and search in ("auto", True, "on") and llm.available(writers):
        from .cards import date_fr as _d
        web_notes, web_links = llm.web_search(
            f"Nous sommes le {_d()}. Quelles sont les actualités les plus importantes des dernières {hours} heures "
            f"sur : {topic.get('description', topic['name'])} ? Donne les faits précis (qui, quoi, quand, chiffres) "
            "et l'URL de la source de chaque fait. Réponds en texte court, sans introduction.",
            writers=writers, models=models, log=log)
        known = {a["link"] for a in stories_list}
        extra = []
        for w in web_links[:6]:
            path = urllib.parse.urlparse(w["url"]).path.strip("/")
            if w["url"] in known or path.count("/") < 1 and len(path) < 25:
                continue  # page d'accueil ou rubrique, pas un article
            extra.append({"title": w.get("title") or "", "link": w["url"], "summary": "", "image": None,
                          "date": datetime.datetime.now(datetime.timezone.utc), "alternates": [],
                          "host": urllib.parse.urlparse(w["url"]).netloc.replace("www.", "")})
        with ThreadPoolExecutor(max_workers=6) as pool:
            extra = list(pool.map(read_article, extra))
        for a in extra:
            if a.get("title") and (a.get("text") or a.get("summary")):
                a["source"] = a["host"]
                stories_list.append(a)
        if extra:
            log(f"   + {sum(1 for a in extra if a in stories_list)} articles lus depuis la recherche web")

    today = datetime.date.today()
    from .cards import date_fr
    data, writer = None, "simple"
    if not simple and llm.available(writers):
        log("✍️  Écriture du script")
        try:
            data, writer = llm.call_json(
                build_prompt(topic, stories_list, web_notes, n_stories, lang, emotions, date_fr(today)),
                SCRIPT_SCHEMA, writers=writers, models=models, log=log)
            log(f"   rédigé par {writer}")
        except llm.LLMError as e:
            log(f"   ⚠️  {e} → script simple fait à partir des résumés")
    else:
        log("   Script sans IA à partir des articles")
    if selection and data:
        cited = {i for slide in (data.get("slides") or [])[1:-1]
                 for i in (slide.get("sources") or []) if type(i) is int}
        if not set(range(1, n_stories + 1)).issubset(cited):
            log("   Sélection incomplète dans le script IA → utilisation des résumés de tous les sujets cochés")
            data = None
    if data and len(data.get("slides") or []) < min(n_stories, len(stories_list)) + 2:
        log("   Script trop court pour les sujets disponibles → utilisation des résumés")
        data = None
    if not data or not data.get("slides"):
        writer = "simple"
        count = min(n_stories, len(stories_list))
        log(f"   {count}/{n_stories} sujets disponibles" + (" — élargis la période pour en trouver plus" if count < n_stories else ""))
        if lang != "fr":
            log("   Script simple en français. Traduis-le dans Créer.")
            lang = "fr"
        data = fallback_script(topic, [{"items": [a]} for a in stories_list], n_stories)

    # dossier du projet
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
    out_dir = out_dir or os.path.join(NEWS_DIR, f"{stamp}_{topic['key']}")
    img_dir = os.path.join(out_dir, "images")
    os.makedirs(out_dir, exist_ok=True)

    used, slides, taken = [], [], set()
    for s in data["slides"]:
        src_ids = [i for i in (s.get("sources") or []) if isinstance(i, int) and 1 <= i <= len(stories_list)]
        for i in src_ids:
            if i not in used:
                used.append(i)
        slide = {"title": (s.get("title") or "").strip(), "text": (s.get("text") or "").strip(),
                 "highlight": (s.get("highlight") or "").strip(), "image_prompt": (s.get("image_prompt") or "").strip(),
                 "sources": [stories_list[i - 1]["link"] for i in src_ids]}
        if images == "source":
            found = find_image([stories_list[i - 1] for i in src_ids], img_dir, taken)
            if found:
                path, credit = found
                taken.add(path)
                slide["image"] = os.path.relpath(path, out_dir)
                slide["image_credit"] = credit
        slides.append(slide)
    missing = sum(1 for s in slides[1:-1] if not s.get("image")) if images == "source" else 0
    if missing:
        log(f"   🖼  {missing} slide(s) sans photo d'article → fond du thème (ou image IA si l'option est activée)")
    # l'intro devient une couverture (mosaïque ou sommaire des sujets, voir l'option « cover » du rendu)
    if slides and not slides[0].get("image"):
        slides[0]["cover"] = True

    sources = [{"title": stories_list[i - 1]["title"], "url": stories_list[i - 1]["link"],
                "source": stories_list[i - 1]["source"]} for i in used]
    known = {s["url"] for s in sources}
    sources += [{"title": w["title"], "url": w["url"], "source": "recherche web"}
                for w in web_links[:5] if w["url"] not in known]
    tags = [t if t.startswith("#") else "#" + t for t in (data.get("hashtags") or topic.get("hashtags", []))]
    project = {
        "title": (data.get("video_title") or topic["title"]) if topic.get("custom") else topic["title"],
        "youtube_title": data.get("youtube_title") or topic["title"],
        "hook": data.get("hook", ""), "description": data.get("summary", ""), "hashtags": tags[:6],
        "name": topic["key"], "lang": lang, "topic": topic["key"], "sources": sources,
        "options": {k: v for k, v in {"theme": topic.get("theme"), "ai_images": True if images == "ai" else None}.items() if v},
        "generated": {"date": datetime.datetime.now().isoformat(timespec="seconds"), "hours": hours,
                      "writer": writer, "requested_stories": n_stories},
        "slides": slides,
    }
    path = os.path.join(out_dir, "script.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(project, handle, ensure_ascii=False, indent=2)
    log(f"📝 Script : {os.path.relpath(path, ROOT)} ({len(slides)} slides, {len(sources)} sources)")
    return path


# ---------------------------------------------------------------- traduction d'un projet

TRANSLATE_SCHEMA = {
    "type": "object",
    "properties": {
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "title": {"type": "string"}, "youtube_title": {"type": "string"}, "hook": {"type": "string"},
        "description": {"type": "string"}, "outro_title": {"type": "string"}, "outro_subtitle": {"type": "string"},
        "slides": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string"}, "text": {"type": "string"}, "highlight": {"type": "string"}},
            "required": ["title", "text"]}},
    },
    "required": ["title", "slides"],
}


def translate_fields(fields, lang, writers=None, models=None, source_lang="fr"):
    """Une section ou une ligne de l’éditeur, sans envoyer le reste du script."""
    allowed = {"title", "hook", "youtube_title", "description", "text", "highlight", "outro_title", "outro_subtitle"}
    if (not isinstance(fields, dict) or not fields or not fields.keys() <= allowed
            or any(not isinstance(v, str) or not v.strip() for v in fields.values())):
        raise ValueError("Champs à traduire invalides")
    schema = {"type": "object", "properties": {k: {"type": "string"} for k in fields},
              "required": list(fields)}
    prompt = (f"Traduis chaque valeur du {LANG_NAMES.get(source_lang, source_lang)} en {LANG_NAMES.get(lang, lang)} ({lang}). "
              "Garde les clés, les retours à la ligne et toutes les balises entre crochets intactes. "
              "Pour la narration (text), écris les nombres et sigles en toutes lettres.\n"
              + json.dumps(fields, ensure_ascii=False))
    out, _ = llm.call_json(prompt, schema, writers=writers, models=models)
    for key, source in fields.items():
        value = out.get(key) if isinstance(out, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise llm.LLMError(f"Traduction incomplète ({key})")
        if source_lang != lang and len(source.split()) >= 3 and value.strip().casefold() == source.strip().casefold():
            raise llm.LLMError(f"Le modèle a répété le texte source ({key}). Essaie un autre modèle.")
        if re.findall(r"\[[^\]]+\]", source) != re.findall(r"\[[^\]]+\]", value):
            raise llm.LLMError(f"Balises modifiées dans la traduction ({key})")
    return {k: out[k] for k in fields}


def translate_project(project, lang, outro=("À demain !", "Abonne-toi pour ne rien rater"), writers=None, models=None,
                      log=print):
    """Traduit textes, titres et accroche (les balises [émotion] sont gardées telles quelles)."""
    src = {"hashtags": project.get("hashtags") or [], "title": project.get("title", ""), "youtube_title": project.get("youtube_title", ""),
           "hook": project.get("hook", ""), "description": project.get("description", ""),
           "outro_title": outro[0], "outro_subtitle": outro[1],
           "slides": [{"title": s.get("title", ""), "text": s.get("text", ""), "highlight": s.get("highlight", "")}
                      for s in project["slides"]]}
    log(f"🌍 Traduction en {LANG_NAMES.get(lang, lang)}")
    prompt = (f"Traduis ce script de vidéo en {LANG_NAMES.get(lang, lang)}, naturellement, comme un créateur natif. "
              "Garde exactement le même nombre de slides et les balises entre crochets comme [excited] en anglais. "
              "La narration est lue par une synthèse vocale : nombres et sigles en toutes lettres. "
              "Adapte aussi les hashtags au public cible, en gardant le #. Les champs vides restent vides.\n\n" + json.dumps(src, ensure_ascii=False, indent=1))
    out, _ = llm.call_json(prompt, TRANSLATE_SCHEMA, writers=writers, models=models, log=log)
    return apply_translation(project, lang, out, outro)


def apply_translation(project, lang, out, outro):
    src = dict(project, outro_title=outro[0], outro_subtitle=outro[1])
    if not isinstance(out, dict) or not isinstance(out.get("slides"), list) or len(out["slides"]) != len(project["slides"]):
        raise llm.LLMError("la traduction n'a pas le même nombre de slides")
    def check_fields(original, translated, fields):
        for key in fields:
            value = translated.get(key, "") if isinstance(translated, dict) else None
            if not isinstance(value, str) or (original.get(key) and not value.strip()):
                raise llm.LLMError(f"Traduction incomplète ({lang}, champ {key})")

    check_fields(src, out, ["title", "hook", "youtube_title", "description", "outro_title", "outro_subtitle"])
    for old, new in zip(src["slides"], out["slides"]):
        check_fields(old, new, ["title", "text", "highlight"])
    p = dict(project)
    tags = out.get("hashtags")
    if isinstance(tags, list) and tags and all(isinstance(t, str) for t in tags):
        p["hashtags"] = ["#" + t.strip().lstrip("#") for t in tags if t.strip()]
    for k in ("title", "youtube_title", "hook", "description"):
        if out.get(k):
            p[k] = out[k]
    p["slides"] = [dict(s, recording=None, voice=None, title=t.get("title", ""), text=t.get("text", ""), highlight=t.get("highlight", s.get("highlight", "")))
                   for s, t in zip(project["slides"], out["slides"])]
    p["lang"] = lang
    opts = dict(p.get("options") or {})
    opts.update({"outro_title": out.get("outro_title") or outro[0], "outro_subtitle": out.get("outro_subtitle") or outro[1]})
    p["options"] = opts
    p["name"] = f"{project.get('name') or 'video'}_{lang}"
    return p
