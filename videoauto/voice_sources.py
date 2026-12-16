"""Découverte de dépôts Hugging Face. Aucun code distant n'est chargé."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
from urllib.parse import quote

from . import paths, voice_store as store

ROOT = Path(paths.ROOT) / ".models" / "community"
CACHE = Path(paths.CACHE_DIR) / "voice-sources-v1.json"
HUB = "https://huggingface.co/"
REPO = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}/[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}")
LANGS = {v: k for k, v in store.PIPER["languages"].items()}
LANGS["mlg"] = "mg"
SOURCES = ("piper", "mms-tts", "mgvoca", "mms-tts-mlg", "Xenova/mms-tts")
LAST_CHECK = 0


def identify(repo, filename):
    return "hf-" + hashlib.sha256(f"{repo}:{filename}".encode()).hexdigest()[:24]


def discover(repo):
    name = repo["id"]
    rev = repo["sha"]
    if (name == store.PIPER["source"] or repo.get("gated") or repo.get("private")
            or not REPO.fullmatch(name) or not re.fullmatch("[0-9a-f]{40}", rev)):
        return
    files = {i["rfilename"] for i in repo["siblings"]}
    license_id = next((t[8:] for t in repo.get("tags", []) if t.startswith("license:")), "à vérifier")
    for filename in sorted(files):
        if not filename.endswith(".onnx") or not all(re.fullmatch(r"[\w-][\w.-]*", part) for part in filename.split("/")):
            continue
        stem = Path(filename).stem
        locale = re.fullmatch(r"([a-z]{2})_[A-Z]{2}-[\w-]+", stem)
        mms = re.search(r"mms-tts-([a-z]{3})(?:-|$)", name.lower())
        if locale and filename + ".json" in files and stem not in store.MODELS:
            engine, lang = "piper", locale[1]
            wanted = [filename, filename + ".json"]
        elif mms and filename == ("onnx/model_quantized.onnx" if "onnx/model_quantized.onnx" in files else "onnx/model.onnx"):
            engine, lang = "mms", LANGS.get(mms[1])
            wanted = [filename, "vocab.json", "config.json", "tokenizer_config.json"]
            license_id = "CC BY-NC 4.0 · non commercial"
        elif "mgvoca" in stem.lower() and filename[:-5] + ".json" in files:
            if name == store.MG_REPO and filename == "onnx/mgvoca.onnx":
                continue  # modèle principal du catalogue embarqué
            engine, lang = "mgvoca", "mg"
            wanted = [filename, filename[:-5] + ".json"]
        else:
            continue
        if lang not in store.PIPER["languages"] or not set(wanted) <= files:
            continue
        yield {"id": identify(name, filename), "repo": name, "revision": rev, "engine": engine,
               "lang": lang, "files": wanted, "license": license_id, "link": HUB + name,
               "label": stem if engine != "mms" else name.split("/")[1], "speakers": 2 if engine == "mgvoca" else 1}


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def installed():
    if not ROOT.is_dir():
        return
    for d in ROOT.glob("hf-*"):
        if d.is_symlink() or not re.fullmatch("hf-[a-f0-9]{24}", d.name):
            continue
        item = _read(d / "manifest.json")
        if item.get("id") == d.name:
            yield item


def catalog():
    saved = _read(CACHE)
    items = {m["id"]: dict(m, status="missing") for m in saved.get("items", [])}
    disabled = paths._local().get("disabled_models", [])
    for m in installed():
        items[m["id"]] = dict(m, status="installed", enabled=m["id"] not in disabled)
    return list(items.values())


def refresh(force=False, repository=None):
    global LAST_CHECK
    with store.REFRESH_LOCK:
        saved = _read(CACHE)
        checked = saved.get("checked", 0)
        if not repository and not force and time.time() - max(checked, LAST_CHECK) < store.CHECK_INTERVAL:
            return 0, []
        items = {m["id"]: m for m in saved.get("items", [])}
        before = len(items)
        errors = []
        if repository:
            if not REPO.fullmatch(repository):
                raise ValueError("Indique un dépôt public sous la forme auteur/modèle.")
            matches = list(discover(store._fetch_json(HUB + "api/models/" + repository)))
            if not matches:
                raise ValueError("Aucun modèle supplémentaire reconnu dans ce dépôt.")
            items.update({m["id"]: m for m in matches})
        else:
            for source in SOURCES:
                try:
                    for order in (("lastModified", "downloads") if source in ("piper", "mms-tts") else ("lastModified",)):
                        url = f"{HUB}api/models?search={source}&limit=80&sort={order}&full=true"
                        for repo in store._fetch_json(url):
                            for item in discover(repo):
                                items[item["id"]] = item
                except (OSError, ValueError, KeyError, TypeError):
                    errors.append(source)
            if not errors:
                checked = time.time()
            LAST_CHECK = time.time() if not errors else time.time() - store.CHECK_INTERVAL + 600
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"items": list(items.values()), "checked": checked}), encoding="utf-8")
        os.replace(tmp, CACHE)
        return len(items) - before, errors


def local_names(engine):
    if engine == "mms":
        return ["voice.onnx", "vocab.json", "config.json", "tokenizer_config.json"]
    return ["voice.onnx", "voice.onnx.json"]


def validate(folder, item):
    import onnxruntime as ort
    engine = item["engine"]
    if engine == "mms":
        cfg = _read(folder / "config.json")
        tokenizer = _read(folder / "tokenizer_config.json")
        vocab = _read(folder / "vocab.json")
        if (tokenizer.get("pad_token") not in vocab or cfg.get("model_type") != "vits" or cfg.get("sampling_rate") != 16000
                or not tokenizer.get("add_blank") or tokenizer.get("phonemize") or tokenizer.get("is_uroman")
                or not vocab or not all(type(i) is int and 0 <= i < cfg["vocab_size"] for i in vocab.values())):
            raise ValueError("Ce modèle MMS nécessite un traitement de texte différent.")
    else:
        cfg = _read(folder / "voice.onnx.json")
        if engine == "piper":
            if not cfg.get("phoneme_id_map") or not cfg.get("audio", {}).get("sample_rate"):
                raise ValueError("Configuration Piper incompatible.")
            item["speakers"] = max(1, min(int(cfg.get("num_speakers", 1)), 4096))
        else:
            from .vendor.mgvoca import mg_text
            if cfg.get("frontend_fingerprint") != mg_text.frontend_fingerprint() or cfg.get("voices") != ["F", "M"]:
                raise ValueError("Format MG-Voca incompatible.")
            item["speakers"] = 2
    # Lecture en mémoire, sans résolution de données externes à côté du modèle.
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession((folder / "voice.onnx").read_bytes(), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    inputs = {i.name for i in session.get_inputs()}
    if engine == "mms" and inputs not in ({"input_ids"}, {"input_ids", "attention_mask"}):
        raise ValueError("Interface MMS incompatible.")
    if engine == "piper" and not {"input", "input_lengths", "scales"} <= inputs:
        raise ValueError("Interface Piper incompatible.")
    if engine == "mgvoca" and inputs != {"tokens", "stress", "voice", "speed", "pitch_shift", "pitch_range"}:
        raise ValueError("Interface MG-Voca incompatible.")


def install(key, progress):
    selected = next((m for m in catalog() if m["id"] == key and m["status"] == "missing"), None)
    if not selected or not REPO.fullmatch(selected["repo"]) or not re.fullmatch("[0-9a-f]{40}", selected["revision"]):
        raise ValueError("Référence inconnue")
    repo, rev = selected["repo"], selected["revision"]
    meta = store._fetch_json(f"{HUB}api/models/{repo}/revision/{rev}?blobs=true")
    item = next((m for m in discover(meta) if m["id"] == key and m["revision"] == rev), None)
    if not item:
        raise ValueError("Le modèle a changé. Actualise le catalogue.")
    files = {f["rfilename"]: f for f in meta["siblings"]}
    total = sum(files[path]["size"] for path in item["files"])
    ROOT.mkdir(parents=True, exist_ok=True)
    if total > min(512 * 1024**2, shutil.disk_usage(ROOT).free):
        raise ValueError("Modèle trop volumineux ou espace disque insuffisant")
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        folder = Path(temp) / key
        folder.mkdir()
        done = 0
        for path, dest in zip(item["files"], local_names(item["engine"])):
            f = files[path]
            digest = f.get("lfs", {}).get("sha256") or f["blobId"]
            if (not path.endswith(".onnx") and f["size"] > 4 * 1024**2) or (path.endswith(".onnx") and len(digest) != 64):
                raise ValueError("Fichier incompatible ou empreinte manquante")
            store._download(f"{HUB}{repo}/resolve/{rev}/{quote(path)}", folder / dest, f["size"], digest,
                            lambda n: progress((done + n) / total, f"{(done + n) / 1e6:.1f} Mo"))
            done += f["size"]
        progress(.99, "Vérification du modèle")
        validate(folder, item)
        item["size"] = total
        (folder / "manifest.json").write_text(json.dumps(item), encoding="utf-8")
        with store.LOCK:
            if (ROOT / key).exists():
                raise ValueError("Modèle déjà installé")
            folder.rename(ROOT / key)
            store.set_enabled(key, True)


def remove(key):
    with store.LOCK:
        if not any(m["id"] == key for m in installed()):
            raise ValueError("Modèle absent")
        shutil.rmtree(ROOT / key)
