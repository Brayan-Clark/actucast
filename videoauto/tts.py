"""Moteurs de synthèse vocale : ElevenLabs (en ligne, émotions), MeloTTS (local), Piper (local, secours).

synth(voice, text) -> (audio float32 mono à SR Hz, [Word(start, end, text), ...])
Les balises d'émotion ElevenLabs ([laughs], [excited]...) sont envoyées telles quelles à ElevenLabs
et retirées pour les sous-titres et pour les moteurs locaux.
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
import warnings
import wave
from collections import namedtuple
from pathlib import Path

import numpy as np

from . import voice_sources, voice_store
from .paths import CACHE_DIR, ROOT, voices_dir

SR = 44100
SENTENCE_GAP = 0.25
TTS_CACHE = os.path.join(CACHE_DIR, "tts")

Word = namedtuple("Word", "start end text")


class EngineError(Exception):
    pass


# ---------------------------------------------------------------- texte

def clean_with_map(text):
    """Retire les [balises] et normalise les espaces. Renvoie (texte propre, index propre -> index original)."""
    out, mapping, i = [], [], 0
    while i < len(text):
        if text[i] == "[":
            j = text.find("]", i)
            if j != -1:
                i = j + 1
                continue
        ch = " " if text[i].isspace() else text[i]
        if ch == " " and (not out or out[-1] == " "):
            i += 1
            continue
        if ch in ",." and out and out[-1] == " ":  # "fou [rire] ," -> "fou," (on garde "Bonjour !")
            out.pop(), mapping.pop()
        out.append(ch)
        mapping.append(i)
        i += 1
    while out and out[-1] == " ":
        out.pop(), mapping.pop()
    return "".join(out), mapping


def clean(text):
    return clean_with_map(text)[0]


def split_sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s.strip()]


def merge_punct(words):
    """« sujets » + « : » -> « sujets : » (la ponctuation française isolée n'est pas un mot)."""
    out = []
    for w in words:
        if out and re.fullmatch(r"[^\w]+", w.text):
            prev = out[-1]
            out[-1] = Word(prev.start, max(prev.end, w.end), f"{prev.text} {w.text}")
        else:
            out.append(w)
    return out


def word_weight(w):
    return len(w) + 1 + (3 if w[-1] in ",;:" else 0) + (4 if w[-1] in ".!?…" else 0)


def spread_words(words, t0, t1):
    """Répartit des mots sur [t0, t1] proportionnellement à leur longueur."""
    weights = [word_weight(w) for w in words]
    total, t, out = sum(weights) or 1, t0, []
    for w, k in zip(words, weights):
        d = (t1 - t0) * k / total
        out.append(Word(t, t + d, w))
        t += d
    return out


# ---------------------------------------------------------------- audio

def resample(x, sr):
    if sr == SR or len(x) == 0:
        return x.astype(np.float32)
    n = int(round(len(x) * SR / sr))
    return np.interp(np.linspace(0, len(x), n, endpoint=False), np.arange(len(x)), x).astype(np.float32)


def read_wav(path):
    with wave.open(path) as w:
        sr, ch, data = w.getframerate(), w.getnchannels(), w.readframes(w.getnframes())
    x = np.frombuffer(data, "<i2").astype(np.float32) / 32768
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return resample(x, sr)


def speech_bounds(pcm):
    """Début et fin de la parole (en s) en ignorant les silences en bord."""
    loud = np.flatnonzero(np.abs(pcm) > 0.03)
    if not len(loud):
        return 0.0, len(pcm) / SR
    return loud[0] / SR, loud[-1] / SR


def sentence_by_sentence(say, text):
    """Moteurs locaux : une synthèse par phrase -> timings de phrase exacts, mots estimés à l'intérieur."""
    audio, words, t = [], [], 0.0
    for sentence in split_sentences(clean(text)):
        pcm = say(sentence)
        s0, s1 = speech_bounds(pcm)
        words += merge_punct(spread_words(sentence.split(), t + s0, t + s1))
        audio += [pcm, np.zeros(int(SENTENCE_GAP * SR), np.float32)]
        t += len(pcm) / SR + SENTENCE_GAP
    return (np.concatenate(audio) if audio else np.zeros(0, np.float32)), words


# ---------------------------------------------------------------- Piper

class PiperEngine:
    name = "piper"
    label = "Piper (local)"

    def __init__(self):
        self.models = {}

    @staticmethod
    def path(voice):
        if voice.get("community"):
            return str(voice_sources.ROOT / voice["model"] / "voice.onnx")
        return os.path.join(voices_dir(), voice.get("model", "") + ".onnx")

    def voice_ok(self, voice):
        base = self.path(voice)
        return all(os.path.isfile(f) and not os.path.islink(f) for f in (base, base + ".json"))

    def available(self):
        return True, ""

    def _model(self, voice):
        path = self.path(voice)
        if path not in self.models:
            warnings.filterwarnings("ignore", category=DeprecationWarning)
            from piper import PiperVoice
            self.models[path] = PiperVoice.load(path)
        return self.models[path]

    def say(self, voice, text):
        from piper import SynthesisConfig
        model = self._model(voice)
        cfg = SynthesisConfig(speaker_id=voice.get("speaker"), length_scale=voice.get("length_scale"))
        chunks = [c.audio_int16_array for c in model.synthesize(text, syn_config=cfg)]
        pcm = np.concatenate(chunks).astype(np.float32) / 32768 if chunks else np.zeros(0, np.float32)
        return resample(pcm, model.config.sample_rate)

    def synth(self, voice, text):
        return sentence_by_sentence(lambda s: self.say(voice, s), text)

    def close(self):
        pass


class MmsEngine:
    name = "mms"
    label = "MMS-TTS (usage non commercial)"

    def __init__(self):
        self.loaded = None

    def available(self):
        if any(m["engine"] == self.name for m in voice_sources.installed()):
            return True, ""
        return False, "À télécharger dans Réglages → Voix"

    def voice_ok(self, voice):
        return (voice_sources.ROOT / voice["model"] / "voice.onnx").is_file()

    def say(self, voice, text):
        import onnxruntime as ort
        import unicodedata
        key = voice["model"]
        if self.loaded != key:
            folder = voice_sources.ROOT / key
            self.vocab = json.loads((folder / "vocab.json").read_text(encoding="utf-8"))
            self.blank = self.vocab[json.loads((folder / "tokenizer_config.json").read_text())["pad_token"]]
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            self.session = ort.InferenceSession(str(folder / "voice.onnx"), sess_options=options,
                                                providers=["CPUExecutionProvider"])
            self.loaded = key
        if len(text) > 200:
            pos = text.rfind(" ", 50, 200)
            pos = pos if pos > 0 else 200
            return np.concatenate([self.say(voice, text[:pos]), self.say(voice, text[pos:].strip())])
        ids = [self.blank]
        for c in unicodedata.normalize("NFC", text.lower().replace("’", "'")):
            if c in self.vocab:
                ids.extend((self.vocab[c], self.blank))
        if len(ids) < 3:
            raise EngineError("Aucun caractère reconnu par cette voix MMS")
        tokens = np.array([ids], dtype=np.int64)
        inputs = {"input_ids": tokens}
        if len(self.session.get_inputs()) == 2:
            inputs["attention_mask"] = np.ones_like(tokens)
        wave = self.session.run(None, inputs)[0].reshape(-1)
        if not wave.size or not np.isfinite(wave).all():
            raise EngineError("Audio MMS invalide")
        return resample(wave, 16000)

    def synth(self, voice, text):
        return sentence_by_sentence(lambda s: self.say(voice, s), text)

    def close(self):
        self.session = self.loaded = None


class MgVocaEngine:
    name = "mgvoca"
    label = "MG-Voca (malagasy, local)"

    def __init__(self):
        self.session = None
        self.config = None

    def available(self):
        if voice_store.state(voice_store.MG) != "installed" and not any(m["engine"] == self.name for m in voice_sources.installed()):
            return False, "À télécharger dans Réglages → Voix"
        return True, ""

    def voice_ok(self, voice):
        return self.available()[0] and voice.get("speaker") in (0, 1)

    def _load(self, voice):
        import onnxruntime as ort
        from .vendor.mgvoca import mg_text

        folder, _, names = voice_store.location(voice_store.MG)
        if voice.get("community"):
            folder, names = voice_sources.ROOT / voice["model"], voice_sources.local_names(self.name)
        self.config = json.loads((folder / names[1]).read_text(encoding="utf-8"))
        if self.config["frontend_fingerprint"] != mg_text.frontend_fingerprint():
            raise EngineError("Configuration MG-Voca incompatible. Réinstalle le modèle.")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(folder / names[0]), sess_options=options,
                                            providers=["CPUExecutionProvider"])

    def say(self, voice, sentence):
        from .vendor.mgvoca import mg_text

        if self.session is None or self.loaded != voice["model"]:
            self._load(voice)
            self.loaded = voice["model"]
        text = sentence.rstrip()
        if not text.endswith((".", "!", "?", "…")):
            text += "."
        try:
            tokens = mg_text.phonemize(text)
        except mg_text.NothingToPronounce:
            return np.zeros(0, np.float32)
        # Les dates et les montants sont développés en lettres avant le contrôle de taille.
        if len(tokens) > min(350, self.config["max_tokens"]):
            mid = len(sentence) // 2
            cuts = [i for i, c in enumerate(sentence) if c.isspace() and i and i < len(sentence) - 1]
            cut = min(cuts, key=lambda pos: abs(pos - mid), default=mid)
            if not cut:
                raise EngineError("Texte trop long pour MG-Voca")
            return np.concatenate([self.say(voice, sentence[:cut].strip()), self.say(voice, sentence[cut:].strip())])
        inputs = {"tokens": np.array([tokens.ids], np.int64), "stress": np.array([tokens.stress], np.int64),
                  "voice": np.array([voice["speaker"]], np.int64), "speed": np.array([1.0], np.float32),
                  "pitch_shift": np.array([0.0], np.float32), "pitch_range": np.array([1.0], np.float32)}
        pcm = self.session.run(["audio"], inputs)[0].reshape(-1)
        if not pcm.size or not np.isfinite(pcm).all():
            raise EngineError("Audio MG-Voca invalide")
        # Les voix MG-Voca ajoutent parfois près d'une seconde de silence à chaque extrémité.
        active = np.flatnonzero(np.abs(pcm) > .006)
        margin = int(.1 * self.config["sample_rate"])
        if active.size:
            pcm = pcm[max(0, active[0] - margin):active[-1] + margin + 1]
        pcm = pcm / max(1.0, float(np.abs(pcm).max()) / .99)
        return resample(pcm, self.config["sample_rate"])

    def synth(self, voice, text):
        return sentence_by_sentence(lambda s: self.say(voice, s), text)

    def close(self):
        self.session = None


# ---------------------------------------------------------------- MeloTTS

class MeloEngine:
    name = "melo"
    label = "MeloTTS (local)"
    PY = os.path.join(ROOT, ".venv-melo", "bin", "python")
    WORKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "melo_worker.py")

    def __init__(self, tmp_dir):
        self.proc = None
        self.tmp_dir = tmp_dir
        self.n = 0

    def voice_ok(self, voice):
        return True

    def available(self):
        if not os.path.exists(self.PY):
            return False, "MeloTTS non installé (./setup.sh)"
        return True, ""

    def _start(self):
        env = dict(os.environ, HF_HOME=os.path.join(CACHE_DIR, "hf"), NLTK_DATA=os.path.join(CACHE_DIR, "nltk_data"),
                   TOKENIZERS_PARALLELISM="false", PYTHONWARNINGS="ignore")
        self.proc = subprocess.Popen([self.PY, self.WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, env=env)
        if self.proc.stdout.readline().strip() != "READY":
            self.proc = None
            raise EngineError("MeloTTS n'a pas démarré")

    def say(self, voice, text):
        if self.proc is None:
            self._start()
        os.makedirs(self.tmp_dir, exist_ok=True)
        self.n += 1
        out = os.path.join(self.tmp_dir, f"melo_{self.n}.wav")
        self.proc.stdin.write(json.dumps({"text": text, "out": out, "speed": voice.get("speed", 1.0)}) + "\n")
        self.proc.stdin.flush()
        answer = self.proc.stdout.readline().strip()
        if answer != "OK":
            raise EngineError(f"MeloTTS : {answer or 'arrêt inattendu'}")
        x = read_wav(out)
        os.remove(out)
        return x

    def synth(self, voice, text):
        return sentence_by_sentence(lambda s: self.say(voice, s), text)

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()
            self.proc = None


# ---------------------------------------------------------------- ElevenLabs

def load_dotenv(path=os.path.join(ROOT, ".env")):
    if os.path.exists(path):
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class ElevenLabsEngine:
    name = "elevenlabs"
    label = "ElevenLabs (en ligne)"
    API = "https://api.elevenlabs.io/v1"
    OUT_SR = 22050  # pcm_22050 : disponible sur toutes les offres

    def __init__(self, settings):
        load_dotenv()
        self.key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        self.model = settings.get("model", "eleven_v3")
        self.language = settings.get("language_code")

    def voice_ok(self, voice):
        return bool(voice.get("voice_id"))

    def available(self):
        if not self.key:
            return False, "pas de clé ELEVENLABS_API_KEY dans .env"
        return True, ""

    def _request(self, path, body=None):
        req = urllib.request.Request(self.API + path, method="POST" if body else "GET",
                                     data=json.dumps(body).encode() if body else None,
                                     headers={"xi-api-key": self.key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            raise EngineError(f"ElevenLabs HTTP {e.code} : {detail}") from None
        except urllib.error.URLError as e:
            raise EngineError(f"ElevenLabs injoignable : {e.reason}") from None

    def credits_left(self):
        """Caractères restants sur l'abonnement (None si la clé n'a pas le droit de lire l'info)."""
        try:
            s = self._request("/user/subscription")
            return s["character_limit"] - s["character_count"]
        except (EngineError, KeyError):
            return None

    def list_voices(self):
        return self._request("/voices").get("voices", [])

    def close(self):
        pass

    def synth(self, voice, text):
        key = json.dumps([self.model, self.language, voice["voice_id"], voice.get("settings"), text])
        cache = os.path.join(TTS_CACHE, hashlib.sha256(key.encode()).hexdigest() + ".json")
        if os.path.exists(cache):  # déjà payé : on réutilise
            data = json.load(open(cache))
        else:
            body = {"text": text, "model_id": self.model}
            if self.language:
                body["language_code"] = self.language
            if voice.get("settings"):
                body["voice_settings"] = voice["settings"]
            data = self._request(f"/text-to-speech/{voice['voice_id']}/with-timestamps"
                                 f"?output_format=pcm_{self.OUT_SR}", body)
            os.makedirs(TTS_CACHE, exist_ok=True)
            json.dump({"audio_base64": data["audio_base64"], "alignment": data.get("alignment")}, open(cache, "w"))

        pcm = np.frombuffer(base64.b64decode(data["audio_base64"]), "<i2").astype(np.float32) / 32768
        audio = resample(pcm, self.OUT_SR)
        return audio, self.words_from_alignment(text, data.get("alignment"), len(audio) / SR)

    @staticmethod
    def words_from_alignment(text, alignment, duration):
        """Timings mot par mot à partir des timings caractère par caractère renvoyés par ElevenLabs."""
        cleaned, mapping = clean_with_map(text)
        al = alignment or {}
        starts, ends = al.get("character_start_times_seconds") or [], al.get("character_end_times_seconds") or []
        if len(al.get("characters") or []) != len(text) or len(starts) != len(text):
            return merge_punct(spread_words(cleaned.split(), 0.0, duration))  # repli : proportionnel
        return merge_punct([Word(starts[mapping[m.start()]], ends[mapping[m.end() - 1]], m.group())
                            for m in re.finditer(r"\S+", cleaned)])


def make_engines(cfg, tmp_dir):
    return {
        "elevenlabs": ElevenLabsEngine(cfg.get("elevenlabs", {})),
        "melo": MeloEngine(tmp_dir),
        "piper": PiperEngine(),
        "mgvoca": MgVocaEngine(),
        "mms": MmsEngine(),
    }


def pronounce(text, glossary):
    """Une ligne par substitution. La version écrite du projet reste intacte."""
    for line in str(glossary or "").splitlines()[:50]:
        key, sep, replacement = line.partition("=")
        key, replacement = key.strip(), replacement.strip()
        if sep and key and replacement and len(key) <= 80 and len(replacement) <= 100:
            if len(text) > 30000:
                raise ValueError("Dictionnaire de prononciation trop long")
            text = re.sub(r"(?<!\w)" + re.escape(key) + r"(?!\w)", lambda _: replacement, text)
    return text


def tempo(recording, speed, pitch=0):
    speed = float(speed)
    if not 0.75 <= speed <= 1.5:
        raise ValueError("Débit hors limites")
    if not -3 <= pitch <= 3:
        raise ValueError("Hauteur hors limites")
    if (speed == 1 and pitch == 0) or not recording:
        return recording
    pcm, words = recording
    factor = 2 ** (pitch/12)
    filters = f"asetrate={round(SR*factor)},aresample={SR},atempo={speed/factor}"
    proc = subprocess.run(["ffmpeg","-loglevel","error","-f","f32le","-ar",str(SR),"-ac","1",
                           "-i","pipe:0","-af",filters,"-f","f32le","pipe:1"],
                          input=np.asarray(pcm,dtype="<f4").tobytes(),capture_output=True,timeout=90,check=True)
    adjusted = np.frombuffer(proc.stdout,dtype="<f4").copy()
    ratio = len(adjusted)/max(1,len(pcm))
    return adjusted,[Word(w.start*ratio,w.end*ratio,w.text) for w in words]
