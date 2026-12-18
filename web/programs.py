"""Programmes quotidiens locaux. Une seule occurrence par date, publication manuelle."""
import datetime as dt
import json
import re
import threading
import uuid

from flask import Blueprint, jsonify

from .studio import database, body, checked_options
from videoauto import news, multilingual

programs = Blueprint("programs", __name__, url_prefix="/api/programs")


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS programs (
        id TEXT PRIMARY KEY, hour TEXT, config TEXT, enabled INTEGER, last TEXT, status TEXT)""")


def check_stories(count):
    if count is not None and (type(count) is not int or not 1 <= count <= news.WEB_STORY_LIMIT):
        raise ValueError(f"Choisis entre 1 et {news.WEB_STORY_LIMIT} sujets.")


def validate(data):
    if not isinstance(data, dict) or not isinstance(data.get("options"), dict):
        raise ValueError("Réglages invalides")
    options = checked_options(data["options"])
    options.setdefault("formats",["16:9"])
    if data.get("lang") not in multilingual.ISO or data.get("hours") not in (24,48,72,168):
        raise ValueError("Langue ou période invalide")
    if not data.get("subject") and data.get("topic") not in [t["key"] for t in news.list_topics()]:
        raise ValueError("Sujet inconnu")
    check_stories(data.get("stories"))
    return dict(data, options=options, auto=True, publish=False, selection=None)


@programs.get("")
def listing():
    with database() as db:
        init(db)
        return jsonify([dict(dict(row), config=json.loads(row["config"])) for row in db.execute(
            "SELECT * FROM programs ORDER BY hour")])


@programs.post("")
def create():
    packet = body()
    try:
        hour = packet.get("hour")
        if not isinstance(hour,str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",hour):
            raise ValueError("Heure invalide")
        data = validate(packet.get("config"))
    except (TypeError, ValueError) as error:
        return jsonify(error=str(error)),400
    with database() as db:
        init(db)
        today = dt.datetime.now()
        last = today.date().isoformat() if hour < today.strftime("%H:%M") else ""
        db.execute("INSERT INTO programs VALUES(?,?,?,1,?,?)",
                   (uuid.uuid4().hex,hour,json.dumps(data),last,"Planifié"))
    return jsonify(ok=True)


@programs.post("/<key>/<op>")
def change(key, op):
    with database() as db:
        init(db)
        if op == "toggle":
            db.execute("UPDATE programs SET enabled=1-enabled WHERE id=?", (key,))
        elif op == "remove":
            db.execute("DELETE FROM programs WHERE id=?", (key,))
        elif op == "retry":
            db.execute("UPDATE programs SET last='',enabled=1 WHERE id=? AND status LIKE 'Erreur%'", (key,))
        else:
            return jsonify(error="Action inconnue"),400
    return jsonify(ok=True)


def tick(now, submit, make_job):
    day = now.date().isoformat()
    with database() as db:
        init(db)
        db.execute("BEGIN IMMEDIATE")
        due = list(db.execute("""SELECT id,config FROM programs WHERE enabled=1 AND last<?
                            AND hour<=? AND status!='En file'""", (day,now.strftime("%H:%M"))))
        db.executemany("UPDATE programs SET last=?,status='En file' WHERE id=?", [(day,r["id"]) for r in due])

    for row in due:
        def run(log, progress, row=row):
            message = "Erreur de production"
            try:
                result = make_job(validate(json.loads(row["config"])))(log,progress)
                message = ("Script à relire · " + result["script"] if "project" in result
                           else "Vidéo prête · " + result["title"])
                return result
            except Exception as exc:
                message = "Erreur · " + str(exc)[:240]
                raise
            finally:
                with database() as db:
                    db.execute("UPDATE programs SET status=? WHERE id=?", (message,row["id"]))
        submit(run)


def start(app, submit, make_job):
    def loop():
        first = True
        while True:
            try:
                if first:
                    with database() as db:
                        init(db)
                        db.execute("UPDATE programs SET status='Erreur · session interrompue' WHERE status='En file'")
                    first = False
                tick(dt.datetime.now(),submit,make_job)
            except Exception:
                app.logger.exception("Erreur de planification")
            threading.Event().wait(30)
    threading.Thread(target=loop,daemon=True).start()
