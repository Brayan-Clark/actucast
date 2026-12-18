"""Prises de narration locales. Seul le WAV mono validé est conservé."""
import re
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

from flask import jsonify, request

from videoauto import tts
from . import studio

MAX_SECONDS = 300
_gate = threading.BoundedSemaphore(1)


def inspect(path):
    try:
        with wave.open(str(path)) as audio:
            frames = audio.getnframes()
            if (audio.getframerate()!=tts.SR or audio.getsampwidth()!=2 or audio.getnchannels()!=1
                    or not tts.SR//4 <= frames <= tts.SR*MAX_SECONDS):
                raise ValueError("La prise doit durer entre 0,25 seconde et 5 minutes.")
            audio.setpos(frames-1)
            if len(audio.readframes(1)) != 2:
                raise ValueError("Prise tronquée.")
            return round(frames/tts.SR,3)
    except (wave.Error, EOFError) as exc:
        raise ValueError("Audio WAV illisible.") from exc


def store(path):
    duration = inspect(path)
    with open(path,"rb") as file:
        item = studio.preserve(file,".wav","Ma voix","")
    return dict(item,duration=duration)


def resolve(item,archive=None):
    if not isinstance(item,dict) or not isinstance(item.get("ref"),str) or not re.fullmatch(
            r"library:[0-9a-f]{64}\.wav",item["ref"]):
        raise ValueError("Référence de prise invalide.")
    name = item["ref"][8:]
    if archive:
        member = "media/"+name
        if member not in archive.NameToInfo or archive.getinfo(member).file_size > MAX_SECONDS*tts.SR*2+4096:
            raise ValueError("Prise absente ou trop longue.")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"take.wav"
            path.write_bytes(archive.read(member))
            if store(path)["ref"] != item["ref"]:
                raise ValueError("La prise a été modifiée.")
    path = studio.BASE/"media"/name
    if path.is_symlink() or not path.is_file():
        raise ValueError("Prise introuvable. Importe-la de nouveau.")
    return str(path),dict(studio.asset(name,"Ma voix",""),duration=inspect(path))


@studio.studio.post("/recordings")
def upload():
    if not request.content_length or request.content_length > 50*1024**2:
        return jsonify(error="Taille maximale de la prise : 50 Mo."),413
    if not _gate.acquire(blocking=False):
        return jsonify(error="Une prise est déjà en conversion."),429
    try:
        source = request.files.get("audio")
        if not source:
            raise ValueError("Choisis un enregistrement.")
        with tempfile.TemporaryDirectory() as folder:
            raw = Path(folder)/"audio"
            dest = Path(folder)/"take.wav"
            source.save(raw)
            subprocess.run(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","file",
                            "-format_whitelist","wav,mp3,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,ogg,flac,aac",
                            "-threads","1","-i",str(raw),"-map","0:a:0","-vn","-t",str(MAX_SECONDS+1),
                            "-ac","1","-ar",str(tts.SR),"-c:a","pcm_s16le",str(dest)],
                           check=True,timeout=40,stderr=subprocess.DEVNULL)
            return jsonify(store(dest))
    except (OSError,subprocess.SubprocessError):
        return jsonify(error="Audio illisible. Essaie un fichier WAV, MP3, M4A, OGG ou WebM."),400
    except ValueError as exc:
        return jsonify(error=str(exc)),400
    finally:
        _gate.release()
