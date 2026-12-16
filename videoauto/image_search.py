"""Recherche d'images libres de droits pour un slide.

Sources, sans clé ni inscription :
- Openverse (Flickr, musées, etc.) : licences qui autorisent l'usage commercial et la modification ;
- Wikimedia Commons : uniquement des licences libres ;
- les images des articles cités par le slide (droits de l'éditeur : à créditer, comme aujourd'hui).
Chaque résultat garde l'auteur et la licence pour le crédit affiché dans la vidéo.
"""
import concurrent.futures as cf
import html
import json
import re
import urllib.parse
import urllib.request

UA = "Actucast/1.0 (+https://github.com/Brayan-Clark/actucast)"
STOP = {"no", "text", "letters", "editorial", "illustration", "photographic", "style", "with", "and", "the", "of", "a",
        "an", "in", "on", "at", "for", "to", "vibrant", "colors", "warm", "realistic", "photo", "image", "picture"}


def _get(url, timeout=15):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return json.loads(r.read())


def _clean(t):
    return re.sub(r"<[^>]+>", "", html.unescape(t or "")).strip()


def openverse(q, n=12):
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(
        {"q": q, "page_size": n, "license_type": "commercial,modification", "mature": "false"})
    out = []
    for r in _get(url).get("results", []):
        lic = f"CC {r['license'].upper()} {r.get('license_version') or ''}".strip() if r["license"] not in ("cc0", "pdm") \
            else ("CC0" if r["license"] == "cc0" else "domaine public")
        out.append({"thumb": r.get("thumbnail") or r["url"], "url": r["url"], "page": r.get("foreign_landing_url"),
                    "title": r.get("title") or "", "author": r.get("creator") or "", "license": lic,
                    "source": (r.get("source") or r.get("provider") or "openverse").replace("_", " ").title(),
                    "width": r.get("width"), "height": r.get("height")})
    return out


def wikimedia(q, n=12):
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrsearch": f"{q} filetype:bitmap",
        "gsrnamespace": 6, "gsrlimit": n, "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 1280})
    data = _get(url)
    out = []
    for p in sorted((data.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0)):
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata", {})
        if not ii.get("thumburl"):
            continue
        out.append({"thumb": ii["thumburl"].replace("/1280px-", "/500px-"), "url": ii["thumburl"],
                    "page": ii.get("descriptionurl"), "title": p["title"].removeprefix("File:").rsplit(".", 1)[0],
                    "author": _clean(meta.get("Artist", {}).get("value"))[:80],
                    "license": _clean(meta.get("LicenseShortName", {}).get("value")) or "licence libre",
                    "source": "Wikimedia Commons", "width": ii.get("width"), "height": ii.get("height")})
    return out


def articles(sources):
    from . import news
    out = []
    for s in sources[:3]:
        url = s.get("url") if isinstance(s, dict) else s
        if not url:
            continue
        a = news.read_article({"link": url, "title": s.get("title", "") if isinstance(s, dict) else ""})
        for img in a.get("images") or []:
            out.append({"thumb": img, "url": img, "page": url, "title": a.get("title", ""), "author": "",
                        "license": "droits de l'éditeur",
                        "source": s.get("source") if isinstance(s, dict) and s.get("source") else
                        urllib.parse.urlparse(url).netloc.removeprefix("www.")})
    return out


def search(q, sources=(), n=12):
    """Renvoie (résultats, requête utilisée, erreurs). Si la requête est trop précise, on retire des mots."""
    words = q.split()
    tries = [q] + [" ".join(words[:k]) for k in (3, 2) if len(words) > k]
    for i, qq in enumerate(tries):
        out, errors = _search(qq, sources if i == 0 else (), n)
        if len([r for r in out if r["license"] != "droits de l'éditeur"]) >= 4 or i == len(tries) - 1:
            if i:  # garder les images d'articles trouvées au premier essai
                first, _ = _search("", sources, n) if sources else ([], [])
                out = first + [r for r in out if r["url"] not in {x["url"] for x in first}]
            return out, qq, errors
    return [], q, []


def _search(q, sources=(), n=12):
    jobs = {"Articles": lambda: articles(list(sources))} if sources else {}
    if q.strip():
        jobs.update({"Openverse": lambda: openverse(q, n), "Wikimedia": lambda: wikimedia(q, n)})
    results, errors = {}, []
    with cf.ThreadPoolExecutor(3) as ex:
        futs = {ex.submit(f): k for k, f in jobs.items()}
        for f in cf.as_completed(futs):
            try:
                results[futs[f]] = f.result()
            except Exception as e:  # noqa: BLE001
                errors.append(f"{futs[f]} : {str(e)[:120]}")
    seen, out = set(), []
    for k in ("Articles", "Openverse", "Wikimedia"):
        for r in results.get(k, []):
            if r["url"] not in seen:
                seen.add(r["url"])
                out.append(r)
    return out, errors


def credit(r):
    who = f" — {r['author']}" if r.get("author") else ""
    lic = f", {r['license']}" if r.get("license") and r["license"] != "droits de l'éditeur" else ""
    return f"{r.get('source') or 'image'}{who}{lic}"[:140]


def keywords(slide):
    """Mots-clés de recherche sans IA : la description d'image (anglais) nettoyée, sinon le titre."""
    p = slide.get("image_prompt") or ""
    if p:
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]+", p.split(":")[-1]) if w.lower() not in STOP]
        return " ".join(words[:5])
    return (slide.get("title") or (slide.get("text") or "")[:60]).strip()


KEYWORDS_SCHEMA = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}


def ai_keywords(slide, log=print):
    from . import llm
    prompt = ("Donne 2 à 4 mots-clés EN ANGLAIS pour chercher une photo libre de droits (Wikimedia, Flickr) qui "
              "illustre ce slide de vidéo d'actualité. Des noms concrets (lieu, objet, personne publique), pas "
              "d'adjectifs. Réponds en JSON {\"query\": \"...\"}.\n\n"
              f"Titre : {slide.get('title', '')}\nTexte : {(slide.get('text') or '')[:600]}")
    data, who = llm.call_json(prompt, KEYWORDS_SCHEMA, timeout=90, log=log)
    return (data.get("query") or "").strip(), who
