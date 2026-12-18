"""Cache local borné, sans désérialisation de code ni accès réseau."""
import hashlib
import json
import os
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from . import tts
from .paths import CACHE_DIR

CACHE = Path(CACHE_DIR) / "studio"
_lock = threading.Lock()
_checked = {}


def target(kind, key, ext, limit):
    folder = CACHE / kind
    folder.mkdir(parents=True, exist_ok=True)
    with _lock:
        if time.monotonic()-_checked.get(kind, -60) > 60:
            _checked[kind] = time.monotonic()
            files = []
            for item in folder.glob("*"+ext):
                try:
                    st = item.stat()
                    files.append((st.st_mtime, st.st_size, item))
                except OSError:
                    continue
            size = 0
            for _, n, item in sorted(files, reverse=True):
                size += n
                if size > limit:
                    item.unlink(missing_ok=True)
    digest = hashlib.sha256(json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()
    return folder / (digest + ext)


def speak(engine, voice, text):
    if voice["engine"] == "elevenlabs":
        return engine.synth(voice,text)  # cache avec alignement intégré
    try:
        path = target("audio", [1,tts.SR,voice,text], ".npz", 256*1024**2)
        if path.is_file():
            with np.load(path, allow_pickle=False) as data:
                return data["pcm"], [tts.Word(*w) for w in json.loads(str(data["words"]))]
    except (OSError,ValueError,KeyError):
        return engine.synth(voice,text)
    pcm, words = engine.synth(voice,text)
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            try:
                np.savez(f, pcm=pcm, words=json.dumps(words,default=float))
                f.close()
                os.replace(f.name,path)
            finally:
                Path(f.name).unlink(missing_ok=True)
    except OSError:
        pass
    return pcm,words


def clip(render, source, out, width, height, frames, ass, zoom, rnd, tmp):
    """Les pistes audio et transitions sont assemblées après ces clips muets."""
    try:
        fingerprint = []
        for file in source if isinstance(source,list) else [source]:
            stat = os.stat(file)
            fingerprint.append(hashlib.sha256(Path(file).read_bytes()).hexdigest() if os.path.dirname(file) == tmp
                               else (file,stat.st_size,stat.st_mtime_ns))
        key = [1,fingerprint,width,height,frames,Path(ass).read_text(encoding="utf8"),zoom,rnd.getstate() if zoom else None]
        path = target("clips",key,".mp4",1024**3)
        if path.exists():
            os.link(path,out)
            return
    except OSError:
        path = None
    render(source,out,width,height,frames,ass,zoom,rnd,tmp)
    if path:
        try:
            os.link(out,path)
        except OSError:
            pass
