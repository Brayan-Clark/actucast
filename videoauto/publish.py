"""Publication sur YouTube (API officielle YouTube Data v3), avec TON compte Google.

Mise en place (une seule fois) :
  1. https://console.cloud.google.com -> nouveau projet -> « API et services » -> activer « YouTube Data API v3 »
  2. « Écran de consentement OAuth » : type Externe, ajoute ton adresse dans « Utilisateurs test »
  3. « Identifiants » -> Créer -> « ID client OAuth » -> type « Application de bureau » -> Télécharger le JSON
  4. Mets ce fichier ici : .secrets/youtube_client.json  (ou via l'interface, onglet Réglages)
  5. ./run.sh --youtube-login   (ouvre le navigateur, tu autorises, c'est fini)

Par défaut les vidéos sont envoyées en « non répertorié » (unlisted) : tu vérifies, puis tu passes en public.
La case « contenu modifié ou synthétique » est cochée (voix de synthèse), comme YouTube le demande.
"""
import base64
import hashlib
import http.server
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from . import history
from .paths import OUTPUT_DIR, ROOT

SECRETS_DIR = os.path.join(ROOT, ".secrets")
CLIENT_FILE = os.path.join(SECRETS_DIR, "youtube_client.json")
TOKEN_FILE = os.path.join(SECRETS_DIR, "youtube_token.json")
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.force-ssl"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com"
SHORTS_MAX = 180  # secondes


class PublishError(RuntimeError):
    pass


def _write_secret(path, data):
    os.makedirs(SECRETS_DIR, exist_ok=True)
    os.chmod(SECRETS_DIR, 0o700)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.chmod(path, 0o600)


def save_client(raw):
    data = json.loads(raw)
    if not (data.get("installed") or data.get("web")):
        raise PublishError("Ce n'est pas un fichier d'identifiants OAuth Google (client_secret_….json)")
    _write_secret(CLIENT_FILE, data)


def _client():
    if not os.path.exists(CLIENT_FILE):
        raise PublishError("Identifiants manquants : mets ton client OAuth dans .secrets/youtube_client.json "
                           "(voir la notice dans videoauto/publish.py ou l'onglet Réglages)")
    data = json.load(open(CLIENT_FILE, encoding="utf-8"))
    return data.get("installed") or data.get("web")


def status():
    if not os.path.exists(CLIENT_FILE):
        return {"configured": False, "connected": False}
    tok = json.load(open(TOKEN_FILE, encoding="utf-8")) if os.path.exists(TOKEN_FILE) else {}
    return {"configured": True, "connected": bool(tok.get("refresh_token")), "channel": tok.get("channel")}


def _post_form(url, fields):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise PublishError(f"Google : {e.read().decode(errors='replace')[:300]}") from e


def login(open_browser=True, timeout=300, log=print):
    """Connexion OAuth (navigateur + serveur local temporaire). Enregistre le jeton de rafraîchissement."""
    c = _client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [""])[0] == state:
                result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            ok = "code" in result
            self.wfile.write(("<h2>Actucast : " + ("connecté à YouTube ✅" if ok else "connexion refusée ❌") +
                              "</h2><p>Tu peux fermer cet onglet.</p>").encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{srv.server_port}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    log("🔐 Autorise Actucast dans le navigateur qui s'ouvre (sinon ouvre ce lien) :\n" + url)
    if open_browser:
        webbrowser.open(url)
    t = threading.Thread(target=lambda: [srv.handle_request() for _ in range(5) if "code" not in result
                                         and "error" not in result], daemon=True)
    t.start()
    t.join(timeout)
    srv.server_close()
    if "code" not in result:
        raise PublishError(f"Connexion YouTube non terminée : {result.get('error', 'délai dépassé')}")
    tok = _post_form(TOKEN_URL, {"code": result["code"], "client_id": c["client_id"],
                                 "client_secret": c.get("client_secret", ""), "redirect_uri": redirect,
                                 "grant_type": "authorization_code", "code_verifier": verifier})
    if not tok.get("refresh_token"):
        raise PublishError("Google n'a pas renvoyé de jeton de rafraîchissement")
    tok["expires_at"] = time.time() + tok.get("expires_in", 3600) - 60
    _write_secret(TOKEN_FILE, tok)
    try:
        ch = _api("GET", "/youtube/v3/channels?part=snippet&mine=true")
        name = ch["items"][0]["snippet"]["title"] if ch.get("items") else None
        tok["channel"] = name
        _write_secret(TOKEN_FILE, tok)
        log(f"✅ Connecté à la chaîne : {name}")
    except PublishError as e:
        log(f"✅ Connecté (nom de chaîne illisible : {e})")
    return status()


def logout():
    if os.path.exists(TOKEN_FILE):
        os.remove(TOKEN_FILE)


def _token():
    if not os.path.exists(TOKEN_FILE):
        raise PublishError("Pas connecté à YouTube : ./run.sh --youtube-login (ou Réglages > YouTube)")
    tok = json.load(open(TOKEN_FILE, encoding="utf-8"))
    if tok.get("expires_at", 0) < time.time():
        c = _client()
        new = _post_form(TOKEN_URL, {"client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
                                     "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
        tok.update(access_token=new["access_token"], expires_at=time.time() + new.get("expires_in", 3600) - 60)
        _write_secret(TOKEN_FILE, tok)
    return tok["access_token"]


def _api(method, path, body=None, data=None, headers=None, raw=False):
    h = {"Authorization": f"Bearer {_token()}"}
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json; charset=UTF-8"
    h.update(headers or {})
    req = urllib.request.Request(API + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r if raw else json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise PublishError(f"YouTube {e.code} : {e.read().decode(errors='replace')[:400]}") from e


def _clean(text, limit):
    return (text or "").replace("<", "‹").replace(">", "›")[:limit]


def upload_video(path, *, title, description, tags, privacy="unlisted", lang="fr", category="28", log=print,
                 thumbnail=None, srt=None):
    meta = {
        "snippet": {"title": _clean(title, 100), "description": _clean(description, 4900),
                    "tags": [t.lstrip("#") for t in tags][:15], "categoryId": category,
                    "defaultLanguage": lang, "defaultAudioLanguage": lang},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True},
    }
    size = os.path.getsize(path)
    r = _api("POST", "/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status", body=meta,
             headers={"X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)}, raw=True)
    location = r.headers["Location"]
    log(f"   ⬆️  envoi de {os.path.basename(path)} ({size / 1e6:.0f} Mo)")
    with open(path, "rb") as f:
        req = urllib.request.Request(location, data=f.read(), method="PUT",
                                     headers={"Authorization": f"Bearer {_token()}", "Content-Type": "video/mp4"})
    try:
        with urllib.request.urlopen(req, timeout=3600) as resp:
            video = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise PublishError(f"YouTube (envoi) {e.code} : {e.read().decode(errors='replace')[:400]}") from e
    vid = video["id"]
    if thumbnail and os.path.exists(thumbnail):
        try:
            _api("POST", f"/upload/youtube/v3/thumbnails/set?videoId={vid}", data=open(thumbnail, "rb").read(),
                 headers={"Content-Type": "image/png"})
        except PublishError as e:
            log(f"   ⚠️  miniature refusée (chaîne non vérifiée ?) : {str(e)[:120]}")
    if srt and os.path.exists(srt):
        try:
            boundary = "videoauto" + secrets.token_hex(8)
            meta_c = json.dumps({"snippet": {"videoId": vid, "language": lang, "name": "", "isDraft": False}})
            body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta_c}\r\n"
                    f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n").encode() + \
                open(srt, "rb").read() + f"\r\n--{boundary}--\r\n".encode()
            _api("POST", "/upload/youtube/v3/captions?uploadType=multipart&part=snippet", data=body,
                 headers={"Content-Type": f"multipart/related; boundary={boundary}"})
        except PublishError as e:
            log(f"   ⚠️  sous-titres non envoyés : {str(e)[:120]}")
    return vid


def publish_entry(ref, *, privacy="unlisted", shorts=True, log=print):
    """Publie une vidéo de l'historique (n° ou id) : 16:9 en vidéo normale, 9:16 en Short si ≤ 3 min."""
    entry = history.find(ref)
    if not entry:
        raise PublishError(f"Vidéo introuvable dans l'historique : {ref}")
    desc_file = os.path.join(OUTPUT_DIR, entry["description"])
    desc_lines = open(desc_file, encoding="utf-8").read().splitlines()
    description = "\n".join(desc_lines[1:]).strip()  # la 1re ligne est le titre
    title = entry.get("youtube_title") or entry["title"]
    tags = [w for w in desc_lines[-1].split() if w.startswith("#")] if desc_lines else []
    lang = entry.get("lang") or "fr"
    done = dict(entry.get("published") or {})
    log(f"📤 Publication YouTube ({privacy}) : {title}")
    if "16:9" in entry["videos"] and "youtube" not in done:
        vid = upload_video(os.path.join(OUTPUT_DIR, entry["videos"]["16:9"]), title=title, description=description,
                           tags=tags, privacy=privacy, lang=lang, log=log,
                           thumbnail=os.path.join(OUTPUT_DIR, entry["thumbnails"].get("16:9", "")),
                           srt=os.path.join(OUTPUT_DIR, entry["srt"]))
        done["youtube"] = f"https://youtu.be/{vid}"
        log(f"   ✅ {done['youtube']}")
    if shorts and "9:16" in entry["videos"] and "youtube_short" not in done:
        if entry["duration"] > SHORTS_MAX:
            log(f"   ⏭  9:16 trop long pour un Short ({entry['duration']:.0f}s > {SHORTS_MAX}s)")
        else:
            vid = upload_video(os.path.join(OUTPUT_DIR, entry["videos"]["9:16"]),
                               title=_clean(title, 90) + " #Shorts", description=description, tags=tags,
                               privacy=privacy, lang=lang, log=log)
            done["youtube_short"] = f"https://youtube.com/shorts/{vid}"
            log(f"   ✅ {done['youtube_short']}")
    history.update(entry["id"], published=done)
    return done
