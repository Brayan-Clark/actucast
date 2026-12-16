"""Catalogue Piper actualisable, MG-Voca et installations à partir de références vérifiées."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time
import tempfile
import threading
import urllib.parse
import urllib.request

from . import paths

PIPER = json.loads(Path(__file__).with_name("piper_catalog.json").read_text(encoding="utf-8"))
MG = "mg-voca"
MG_DIR = Path(paths.ROOT) / ".models" / MG
MG_REPO = "darioooooo0o/malagasy-tts-mgvoca"
MG_REV = "9474e447c0a9b63b44fea19e833f2999038738bf"
MODELS = {MG: {"speakers": 2, "size": 21356577, "config_size": 740,
               "sha256": "9afe452f6f558a6defd92f405054436f698d99ef7a759853f56e9985004a5af0",
               "config_sha256": "e9fd7f961f536511bacbba53e18a781268f74394a3b423683c796932ea8b7e00"},
          **PIPER["models"]}
LOCK = threading.RLock()


CACHE = Path(paths.CACHE_DIR) / "piper-catalog-v1.json"
REFRESH_LOCK = threading.Lock()
LAST_CHECK = 0
CHECK_INTERVAL = 86400


def _valid_key(key):
    return (isinstance(key, str) and len(key) <= 100
            and re.fullmatch(r"[a-z]{2}_[A-Z]{2}-\w+-\w+", key)
            and key[:2] in PIPER["languages"])


def _valid_model(key, item):
    return (_valid_key(key) and isinstance(item, dict)
            and all(type(item.get(k)) is int and 0 < item[k] <= limit
                    for k, limit in (("size", 1024**3), ("config_size", 2**22), ("speakers", 4096)))
            and all(isinstance(item.get(k), str) and re.fullmatch(f"[a-f0-9]{{{n}}}", item[k])
                    for k, n in (("config_blob", 40), ("sha256", 64), ("revision", 40))))


def load_cache():
    global LAST_CHECK, MODELS
    if not CACHE.exists():
        return
    try:
        data = json.loads(CACHE.read_text(encoding="utf-8"))
        models = data["models"]
        if not isinstance(models, dict) or not models or not all(_valid_model(k, v) for k, v in models.items()):
            return
        LAST_CHECK = min(time.time(), float(data["checked"]))
        MODELS = {**MODELS, **models}
    except (OSError, ValueError, KeyError, TypeError):
        pass  # Le catalogue embarqué reste utilisable hors ligne.


load_cache()


def _fetch_json(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("Redirection non sécurisée")
        raw = response.read(8 * 1024**2 + 1)
    if len(raw) > 8 * 1024**2:
        raise ValueError("Catalogue trop volumineux")
    return json.loads(raw)


def parse_catalog(repo, index):
    revision = repo["sha"]
    files = {f["rfilename"]: f for f in repo["siblings"]}
    result = {}
    for key, entry in index.items():
        if not _valid_key(key):
            continue
        locale, name, quality = key.split("-")
        base = f"{key[:2]}/{locale}/{name}/{quality}/{key}.onnx"
        if base not in files or base + ".json" not in files:
            continue
        weights, cfg = files[base], files[base + ".json"]
        item = dict(size=weights["size"], config_size=cfg["size"], config_blob=cfg["blobId"],
                    sha256=weights.get("lfs", {}).get("sha256"), speakers=entry["num_speakers"],
                    revision=revision)
        if _valid_model(key, item):
            result[key] = item
    if not result:
        raise ValueError("Catalogue Piper incompatible")
    return result


def refresh(force=False):
    """Une vérification par jour à l'ouverture des réglages. Aucun poids n'est téléchargé."""
    global LAST_CHECK, MODELS
    with REFRESH_LOCK:
        if not force and time.time() - LAST_CHECK < CHECK_INTERVAL:
            return 0
        repo = _fetch_json("https://huggingface.co/api/models/rhasspy/piper-voices?blobs=true")
        revision = repo["sha"]
        if not re.fullmatch("[0-9a-f]{40}", revision):
            raise ValueError("Révision Piper invalide")
        index = _fetch_json(f"https://huggingface.co/rhasspy/piper-voices/resolve/{revision}/voices.json")
        latest = parse_catalog(repo, index)
        # Les anciennes références restent disponibles pour gérer les modèles déjà installés.
        previous = {k: v for k, v in MODELS.items() if "revision" in v}
        models = {**previous, **latest}
        checked = time.time()
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=CACHE.parent, delete=False, encoding="utf-8") as tmp:
            json.dump({"checked": checked, "models": models}, tmp)
        os.replace(tmp.name, CACHE)
        with LOCK:
            added = len(latest.keys() - MODELS.keys())
            MODELS = {**MODELS, **models}
            LAST_CHECK = checked
        return added


def location(key, piper_dir=None):
    if key not in MODELS:
        raise ValueError("Modèle inconnu")
    if key == MG:
        return MG_DIR, f"{MG_REPO}/resolve/{MG_REV}/onnx", ("mgvoca.onnx", "mgvoca.json")
    locale, name, quality = key.split("-")
    revision = MODELS[key].get("revision", PIPER["revision"])
    remote = f"{PIPER['source']}/resolve/{revision}/{locale.split('_')[0]}/{locale}/{name}/{quality}"
    return Path(piper_dir or paths.voices_dir()), remote, (key + ".onnx", key + ".onnx.json")


def state(key, piper_dir=None):
    folder, _, names = location(key, piper_dir)
    files = [folder / n for n in names]
    if any(f.is_symlink() or (f.exists() and not f.is_file()) for f in files):
        return "protected"
    if all(f.is_file() and f.stat().st_size for f in files):
        return "installed"
    return "partial" if any(f.exists() for f in files) else "missing"


def catalog():
    folder = paths.voices_dir()
    disabled = paths._local().get("disabled_models", [])
    items = []
    for key, info in MODELS.items():
        _, remote, _ = location(key, folder)
        page = remote.replace("/resolve/", "/tree/").rsplit("/onnx", 1)[0]
        items.append({"id": key, "engine": "mgvoca" if key == MG else "piper",
                      "repo": MG_REPO if key == MG else PIPER["source"],
                      "license": "Apache 2.0 · données CC BY 4.0" if key == MG else "Voir la fiche",
                      "lang": "mg" if key == MG else key.split("_")[0],
                      "size": info["size"] + info["config_size"], "speakers": info["speakers"],
                      "link": "https://huggingface.co/" + urllib.parse.quote(page),
                      "enabled": key not in disabled, "status": state(key, folder)})
    return items


def set_enabled(key, enabled):
    if key not in MODELS and not re.fullmatch("hf-[a-f0-9]{24}", key):
        raise ValueError("Modèle inconnu")
    with LOCK:
        settings = paths._local()
        disabled = set(settings.get("disabled_models", []))
        if enabled:
            disabled.discard(key)
        else:
            disabled.add(key)
        settings["disabled_models"] = sorted(disabled)
        paths.save_local(settings)


def _download(url, dest, size, digest, progress):
    # Les petits fichiers JSON du dépôt Piper sont des objets Git classiques.
    checksum = hashlib.sha256() if len(digest) == 64 else hashlib.sha1(f"blob {size}\0".encode())
    count = 0
    with urllib.request.urlopen(url, timeout=45) as response, dest.open("xb") as out:
        if not response.geturl().startswith("https://"):
            raise ValueError("Redirection non sécurisée")
        while chunk := response.read(256 * 1024):
            count += len(chunk)
            if count > size:
                raise ValueError("Taille du fichier inattendue")
            checksum.update(chunk)
            out.write(chunk)
            progress(count)
    if count != size or checksum.hexdigest() != digest:
        raise ValueError("Fichier incomplet ou empreinte incorrecte. Réessaie le téléchargement.")


def install(key, progress):
    with LOCK:
        folder, remote, names = location(key)
        info = MODELS[key]
    folder.mkdir(parents=True, exist_ok=True)
    total = info["size"] + info["config_size"]
    if state(key, folder) != "missing":
        raise ValueError("Des fichiers existent déjà. Vérifie le modèle dans Réglages.")
    if shutil.disk_usage(folder).free < total:
        raise ValueError("Espace disque insuffisant")
    with tempfile.TemporaryDirectory(dir=folder, prefix=".actucast-") as tmp:
        for index, name in enumerate(names):
            size = info["config_size"] if index else info["size"]
            digest = (info.get("config_blob") or info.get("config_sha256")) if index else info["sha256"]
            offset = info["size"] if index else 0
            url = "https://huggingface.co/" + urllib.parse.quote(remote + "/" + name)
            _download(url, Path(tmp) / name, size, digest,
                      lambda n: progress((offset + n) / total, f"{key} · {(offset + n) / 1e6:.1f} Mo"))
        json.loads((Path(tmp) / names[1]).read_text(encoding="utf-8"))
        with LOCK:
            if location(key)[0] != folder or state(key, folder) != "missing":
                raise ValueError("Le dossier des voix a changé, réessaie.")
            # Publication sans écrasement, le modèle apparaît après sa configuration.
            os.link(Path(tmp) / names[1], folder / names[1])
            try:
                os.link(Path(tmp) / names[0], folder / names[0])
            except OSError:
                (folder / names[1]).unlink()
                raise
            set_enabled(key, True)


def remove(key, expected_folder):
    with LOCK:
        folder, _, names = location(key)
        if str(folder) != expected_folder:
            raise ValueError("Le dossier a changé. Actualise le catalogue.")
        if state(key, folder) not in ("installed", "partial"):
            raise ValueError("Modèle absent ou protégé")
        for name in names:
            (folder / name).unlink(missing_ok=True)
