"""Bibliothèque privée. SQLite conserve les versions, les médias sont partagés par empreinte."""
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
import zipfile
from contextlib import contextmanager, closing
from pathlib import Path

from flask import Blueprint, abort, jsonify, request, send_file

from videoauto import multilingual, theme
from videoauto.media import TRANSITIONS
from videoauto.paths import MEDIA_EXT, MUSIC_DIR, STUDIO_DIR, VIDEO_EXT

studio = Blueprint("studio", __name__, url_prefix="/api/studio")
BASE = Path(STUDIO_DIR)
LIMIT = 4 * 1024**2
OPTIONS = set("""typography mode theme transitions text_style resolution music_volume renderer voice_mode cover
karaoke subtitles music intro outro slide_titles ken_burns progress_bar ai_images highlights hook
translate languages language_mode language_voices formats voice speed pitch ticker logo_asset music_track music_asset pronunciation slide_tail seed outro_title outro_subtitle""".split())


@contextmanager
def database():
    BASE.mkdir(mode=0o700, exist_ok=True)
    with closing(sqlite3.connect(BASE / "studio.db", timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS drafts(
          id TEXT, rev INTEGER, updated REAL, title TEXT, folder TEXT, count INTEGER, data TEXT,
          PRIMARY KEY(id,rev))""")
        db.execute("""CREATE TABLE IF NOT EXISTS assets(
          name TEXT PRIMARY KEY, label TEXT, credit TEXT, created REAL)""")
        yield db


@studio.errorhandler(ValueError)
@studio.errorhandler(zipfile.BadZipFile)
def invalid(_):
    return jsonify(error="Projet ou archive invalide. Vérifie le format, les médias et les limites."), 400


def body():
    if not request.is_json or not request.content_length or request.content_length > LIMIT:
        abort(413)
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValueError
    return data


def asset(name, label, credit):
    return dict(ref="library:" + name, url="/media/library/" + name, name=label,
                kind="audio" if name.endswith(".wav") else "video" if name.endswith(VIDEO_EXT) else "image", credit=credit)


def store_blob(directory, stream, suffix, expected=None):
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=directory,delete=False) as tmp:
        try:
            while chunk := stream.read(1024**2):
                digest.update(chunk)
                tmp.write(chunk)
            tmp.close()
            name = digest.hexdigest()+suffix
            if expected and name!=expected:
                raise ValueError("Empreinte du fichier invalide")
            if not (directory/name).exists():
                os.replace(tmp.name,directory/name)
            return name
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def preserve(stream, suffix, label, credit, expected=None):
    name = store_blob(BASE / "media", stream, suffix, expected)
    with database() as db:
        db.execute("INSERT OR IGNORE INTO assets VALUES (?,?,?,?)", (name, label, credit, time.time()))
    return asset(name, label, credit)


def checked_options(options):
    if not isinstance(options, dict):
        raise ValueError("Réglages de projet invalides")
    values = {k:v for k,v in options.items() if k in OPTIONS}
    theme.checked_typography(values.get("typography", {}))
    for key, low, high in (("pitch",-3,3),("speed",.75,1.5), ("slide_tail",0,10), ("music_volume",0,1), ("seed",0,2**32)):
        value = values.get(key,low)
        if type(value) not in (int,float) or not low <= value <= high:
            raise ValueError("Valeur hors limites pour " + key)
    if values.get("resolution",720) not in (360,480,720,1080):
        raise ValueError("Résolution invalide")
    if values.get("theme") and values["theme"] not in theme.list_themes():
        raise ValueError("Thème inconnu")
    if values.get("transitions","random") not in ["random","none",*TRANSITIONS]:
        raise ValueError("Transition inconnue")
    formats = values.get("formats",["16:9"])
    if not isinstance(formats,list) or not 1 <= len(formats) <= 3 or any(f not in ("16:9","9:16","1:1") for f in formats):
        raise ValueError("Formats incorrects")
    for key in ("ticker","pronunciation","outro_title","outro_subtitle"):
        if not isinstance(values.get(key,""),str) or len(values.get(key,""))>2500:
            raise ValueError("Texte de réglage invalide")
    if values.get("logo_asset") not in (None,"","none") and not re.fullmatch(r"[0-9a-f]{64}\.png",str(values["logo_asset"])):
        raise ValueError("Logo invalide")
    if values.get("music_asset") and not re.fullmatch(r"[0-9a-f]{64}\.(mp3|wav|ogg|m4a|flac)",str(values["music_asset"])):
        raise ValueError("Piste de projet invalide")
    if not isinstance(values.get("music_track",""),str):
        raise ValueError("Musique invalide")
    multilingual.selection("fr",values)
    return values


def duration(value):
    if value in (None,"",0):
        return None
    if not isinstance(value,(float,int,str)) or not 0.04 <= float(value) <= 3600:
        raise ValueError("Durée hors limites")
    return float(value)


@studio.post("/music")
def attach_music():
    name = body().get("name")
    if not isinstance(name,str) or Path(name).name != name or Path(name).suffix.lower() not in (".mp3",".wav",".ogg",".m4a",".flac"):
        raise ValueError
    path = Path(MUSIC_DIR)/name
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        return jsonify(asset=store_blob(BASE / "music", stream,path.suffix.lower()))


@studio.post("/logo")
def logo():
    from PIL import Image
    if not request.content_length or request.content_length > 10*1024**2:
        abort(413)
    try:
        with Image.open(request.files["logo"].stream) as img:
            if img.width * img.height > 16000000:
                raise ValueError
            img.thumbnail((1024,1024))
            with tempfile.TemporaryFile() as stream:
                img.convert("RGBA").save(stream,"PNG")
                stream.seek(0)
                return jsonify(preserve(stream,".png","Logo",""))
    except (OSError,Image.DecompressionBombError):
        raise ValueError("Logo illisible")


def normalize(data, archive=None):
    from .server import ref_to_path
    if not isinstance(data, dict) or not isinstance(data.get("slides"), list) or len(data["slides"]) > 500:
        raise ValueError
    options = data.get("options", {})
    if not isinstance(options, dict) or not isinstance(data.get("translations", {}), dict):
        raise ValueError
    data.pop("_project",None)
    if len(data.get("translations",{})) > len(multilingual.ISO):
        raise ValueError
    data["options"] = checked_options(options)
    if not isinstance(data.get("sources",[]),list) or any(not isinstance(item,dict) for item in data.get("sources",[])):
        raise ValueError
    for lang,version in data.get("translations",{}).items():
        if (lang not in multilingual.ISO or not isinstance(version,dict) or not isinstance(version.get("key"),str)
                or not isinstance(version.get("script"),dict) or not isinstance(version["script"].get("slides"),list)
                or not isinstance(json.loads(version["key"]),dict) or not isinstance(version.get("ids",[]),list)):
            raise ValueError
    for key in ("title", "folder", "hashtags", "hook", "youtube_title", "lang", "description"):
        if not isinstance(data.get(key, ""), str):
            raise ValueError
    if data.get("lang") and data["lang"] not in multilingual.ISO:
        raise ValueError
    seen = {}

    def keep(media,credit):
        if not isinstance(media, dict) or not isinstance(media.get("ref"), str):
            raise ValueError
        ref = media["ref"]
        suffix = Path(ref).suffix.lower()
        if suffix not in MEDIA_EXT:
            raise ValueError
        if ref not in seen:
            if archive:
                if not re.fullmatch(r"library:[0-9a-f]{64}\.[a-z0-9]+", ref):
                    raise ValueError
                member = "media/" + ref.split(":")[1]
                if member not in archive.NameToInfo:
                    raise ValueError
                stream = archive.open(member)
            else:
                path = ref_to_path(ref)
                if not path:
                    raise ValueError
                if ref.startswith("library:"):
                    seen[ref] = asset(Path(path).name, str(media.get("name",""))[:180], credit)
                    return seen[ref]
                stream = open(path, "rb")
            with stream:
                seen[ref] = preserve(stream, suffix, str(media.get("name",""))[:180], str(credit or "")[:500],
                                     ref[8:] if archive else None)
        return seen[ref]

    music_name = options.get("music_asset")
    if music_name:
        if archive:
            member = "music/"+music_name
            if member not in archive.NameToInfo:
                raise ValueError
            with archive.open(member) as stream:
                store_blob(BASE / "music", stream,Path(music_name).suffix,music_name)
        if not (BASE/"music"/music_name).is_file():
            raise ValueError
    logo_name = options.get("logo_asset")
    if logo_name and logo_name != "none":
        media = keep({"ref":"library:"+logo_name,"name":"Logo"},"")
        if media["ref"][8:] != logo_name:
            raise ValueError("Empreinte du logo invalide")
    ids = set()
    audio_seen = {}
    for slide in data["slides"]:
        if not isinstance(slide, dict) or not all(isinstance(slide.get(k, ""), str) for k in ("text","title","voice","highlight")):
            raise ValueError
        sid = slide.get("id")
        if not isinstance(sid, str) or not re.fullmatch("[a-zA-Z0-9_-]{1,64}", sid) or sid in ids:
            raise ValueError
        ids.add(sid)
        duration(slide.get("duration"))
        if not isinstance(slide.get("graphic",""),str) or len(slide.get("graphic","")) > 350:
            raise ValueError
        if slide.get("recording") is not None:
            from .recordings import resolve
            take = slide["recording"]
            if not isinstance(take,dict) or not isinstance(take.get("ref"),str):
                raise ValueError
            if take["ref"] not in audio_seen:
                audio_seen[take["ref"]] = resolve(take,archive)[1]
            slide["recording"] = audio_seen[take["ref"]]
        if slide.get("media") is not None:
            slide["media"] = keep(slide["media"],slide.get("image_credit"))
        extras = slide.get("extras",[])
        if not isinstance(extras,list) or len(extras)>5 or any(not isinstance(x,dict) for x in extras):
            raise ValueError
        if extras:
            slide["extras"] = [keep(item,str(item.get("credit") or "")[:500]) for item in extras]
    return data


@studio.get("/projects")
def projects():
    with database() as db:
        return jsonify([dict(r) for r in db.execute("""SELECT id,rev,title,folder,count,updated FROM drafts d
           WHERE rev=(SELECT MAX(rev) FROM drafts WHERE id=d.id) ORDER BY updated DESC""")])


@studio.get("/assets")
def assets():
    with database() as db:
        return jsonify([asset(*r) for r in db.execute("SELECT name,label,credit FROM assets WHERE name NOT LIKE '%.wav' ORDER BY created DESC LIMIT 300")])


@studio.post("/projects")
def save():
    packet = body()
    key = packet.get("id")
    rev = packet.get("rev")
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key) or type(rev) is not int:
        raise ValueError
    data = normalize(packet.get("data"))
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",",":"))
    if len(raw.encode()) > LIMIT:
        raise ValueError
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        prev = db.execute("SELECT rev,data FROM drafts WHERE id=? ORDER BY rev DESC LIMIT 1", (key,)).fetchone()
        if prev and (prev["data"] == raw or json.loads(prev["data"]) == data):
            rev = prev["rev"]
        else:
            if rev != (prev["rev"] if prev else 0):
                return jsonify(error="Version plus récente sur disque. Enregistre une copie pour conserver tes modifications."), 409
            rev += 1
            db.execute("INSERT INTO drafts VALUES (?,?,?,?,?,?,?)",
                       (key, rev, time.time(), data.get("title","")[:180], data.get("folder","")[:100], len(data["slides"]), raw))
            db.execute("DELETE FROM drafts WHERE id=? AND rev<=?", (key, rev-30))
    return jsonify(rev=rev, media={s["id"]:s["media"] for s in data["slides"] if s.get("media")})


@studio.get("/projects/<key>")
def read(key):
    with database() as db:
        versions = [dict(r) for r in db.execute("SELECT rev,updated,count FROM drafts WHERE id=? ORDER BY rev DESC", (key,))]
        if not versions:
            abort(404)
        row = db.execute("SELECT data FROM drafts WHERE id=? AND rev=?", (key, request.args.get("rev", versions[0]["rev"]))).fetchone()
        if not row:
            abort(404)
        return jsonify(data=json.loads(row[0]), versions=versions)


@studio.get("/projects/<key>/export")
def export(key):
    with database() as db:
        row = db.execute("SELECT data FROM drafts WHERE id=? ORDER BY rev DESC LIMIT 1", (key,)).fetchone()
    if not row:
        abort(404)
    data = json.loads(row[0])
    names = {m["ref"][8:] for s in data["slides"]
             for m in (s.get("media"),s.get("recording"),*s.get("extras",[])) if m}
    logo_name = data["options"].get("logo_asset")
    music_name = data["options"].get("music_asset")
    if logo_name and logo_name != "none":
        names.add(logo_name)
    tmp = tempfile.TemporaryFile()
    try:
        with zipfile.ZipFile(tmp, "w") as archive:
            archive.writestr("project.json", row[0])
            if music_name:
                archive.write(BASE/"music"/music_name,"music/"+music_name)
            for name in names:
                archive.write(BASE / "media" / name, "media/" + name)
        tmp.seek(0)
        return send_file(tmp, mimetype="application/zip", as_attachment=True, download_name="actucast-" + key[:8] + ".zip")
    except Exception:
        tmp.close()
        raise


@studio.post("/import")
def load_zip():
    file = request.files.get("archive")
    if not file:
        raise ValueError
    with zipfile.ZipFile(file) as archive:
        items = archive.infolist()
        if (len(items) > 3503 or len(items) != len(archive.NameToInfo) or "project.json" not in archive.NameToInfo
                or archive.getinfo("project.json").file_size > LIMIT or sum(i.file_size for i in items) > 1024**3
                or any(i.compress_type != zipfile.ZIP_STORED or i.flag_bits & 1 for i in items)):
            raise ValueError
        data = normalize(json.loads(archive.read("project.json")), archive)
        if len(json.dumps(data,ensure_ascii=False).encode()) > LIMIT-256:
            raise ValueError
        return jsonify(data)
