"""Tests hors ligne. Les appels IA et les voix sont simulés, le montage FFmpeg est réel."""
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import numpy as np

from videoauto import history, multilingual, news, render, tts, voices
from web import server


def translate(prompt, *args, **kwargs):
    return {"title": "Travel", "slides": [{"title": "Island", "text": "Welcome to Madagascar."}],
            "hashtags": ["#Travel"], "outro_title": "Goodbye", "outro_subtitle": "Subscribe"}, None


def synth(texts, engines, opts, log, **kwargs):
    lang = opts["lang"]
    duration = 1 if lang == "fr" else 2
    x = np.arange(tts.SR * duration) / tts.SR
    wave = np.sin(2 * np.pi * (330 if lang == "fr" else 440) * x).astype(np.float32)
    return "test", [{"name": lang}], [(wave, [tts.Word(0, duration, texts[0])])]


class Selection(unittest.TestCase):
    def test_translate_fields(self):
        client = server.app.test_client()
        data = {"lang": "fr", "target": "en", "fields": {"text": "[happy] Bonjour"}}
        with patch.object(news.llm, "call_json", return_value=({"text": "[happy] Hello"}, None)) as call:
            response = client.post("/api/translate", json=data)
            self.assertEqual(response.get_json(), {"text": "[happy] Hello"})
            self.assertEqual(call.call_args.args[1]["required"], ["text"])
            call.reset_mock()
            for fields in ({}, {"unknown": "x"}, {"text": " "}, {"title": 3}):
                self.assertEqual(client.post("/api/translate", json=dict(data, fields=fields)).status_code, 400)
            call.assert_not_called()
            for result in ({}, {"text": "Hello"}, {"text": ""}):
                call.return_value = result, None
                self.assertEqual(client.post("/api/translate", json=data).status_code, 400)

    def test_order_and_preview(self):
        options = dict(translate="en", languages=["fr", "en", "fr", "mg"], language_mode="audio")
        self.assertEqual(multilingual.selection("fr", options), (["en", "fr", "mg"], "audio"))
        self.assertEqual(multilingual.selection("fr", dict(options, preview=True)), (["en"], "separate"))

    def test_invalid(self):
        for options in (dict(languages=["../"]), dict(languages="en"), dict(language_mode="bad")):
            with self.assertRaises(ValueError):
                multilingual.selection("fr", options)

    def test_no_voice_before_translation(self):
        project = server.build_project({"slides": [{"text": "Bonjour"}]})
        with patch.object(news.llm, "call_json") as llm:
            with self.assertRaisesRegex(ValueError, "Aucune voix"):
                server.render_fn(project, dict(languages=["en"], engines=[]))(lambda _: None, lambda *_: None)
            llm.assert_not_called()

    def test_invalid_request(self):
        with server.app.test_client() as client:
            for options in ({"languages": ["../../"]}, {"language_voices": []}, {"language_mode": "unknown"}):
                response = client.post("/api/render", json={"slides": [{"text": "Bonjour"}], "options": options})
                self.assertEqual(response.status_code, 400)

    def test_incomplete(self):
        with patch.object(news.llm, "call_json", return_value=({"slides": [{}]}, None)):
            with self.assertRaises(news.llm.LLMError):
                news.translate_project({"slides": [{"text": "Bonjour"}]}, "en", log=lambda _: None)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg requis")
class Exports(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        for obj in (server, render, history):
            stack.enter_context(patch.object(obj, "OUTPUT_DIR", tmp.name))
        stack.enter_context(patch.object(history, "HISTORY_FILE", str(self.folder / "history.json")))
        stack.enter_context(patch.object(voices, "remember"))
        stack.enter_context(patch.object(news.llm, "call_json", side_effect=translate))
        stack.enter_context(patch.object(server, "check_voices"))
        self.synth = stack.enter_context(patch.object(voices, "synthesize", side_effect=synth))
        self.project = server.build_project({"title": "Voyage", "slides": [{"title": "Île", "text": "Bienvenue."}]})
        self.opts = dict(formats=["16:9"], resolution=240, renderer="ffmpeg", music=False, loudness=None,
                         languages=["en"], transitions="none", intro=False, outro=False, ai_images=False)

    def generate(self, mode):
        fn = server.render_fn(self.project, dict(self.opts, language_mode=mode))
        return fn(lambda _: None, lambda *_: None)

    def probe(self, entry):
        file = self.folder / entry["videos"]["16:9"]
        raw = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(file)])
        return json.loads(raw)["streams"]

    def test_dubbing(self):
        entry = self.generate("audio")
        streams = self.probe(entry)
        self.assertEqual([s["codec_type"] for s in streams], ["video", "audio", "audio", "subtitle", "subtitle"])
        self.assertEqual([s["tags"]["language"] for s in streams[1:]], ["fra", "eng", "fra", "eng"])
        self.assertAlmostEqual(float(streams[0]["duration"]), 2.6, delta=.05)
        self.assertAlmostEqual(float(streams[1]["duration"]), float(streams[2]["duration"]), delta=.05)
        self.assertIn("Welcome", (self.folder / entry["tracks"]["en"]["vtt"]).read_text())
        client = server.app.test_client()
        url = f"/api/play/{entry['id']}/16:9/"
        self.assertEqual(client.get(url + "xx").status_code, 404)
        with client.get(url + "en", headers={"Range": "bytes=0-99"}) as res:
            self.assertEqual(res.status_code, 206)
            self.assertEqual(len(res.data), 100)
        with patch.object(server, "submit", side_effect=lambda fn: fn(lambda _: None, lambda *_: None)["id"]):
            result = client.post("/api/redo/" + entry["id"], json={"translate": "en", "add_to": entry["id"]})
            self.assertEqual(result.status_code, 200)
            self.assertNotEqual(result.json["job"], entry["id"])
            self.assertEqual(self.probe(entry), streams)

    def test_subtitles(self):
        entry = self.generate("subtitles")
        self.assertEqual(self.synth.call_count, 1)
        self.assertEqual([s["codec_type"] for s in self.probe(entry)], ["video", "audio", "subtitle", "subtitle"])

    def test_reading(self):
        self.opts.update(mode="read", formats=["9:16", "1:1"])
        entry = self.generate("subtitles")
        self.synth.assert_not_called()
        self.assertEqual(set(entry["videos"]), {"9:16", "1:1"})
        self.assertEqual(entry["audio_languages"], [])
        self.assertEqual(len(entry["tracks"]), 2)

    def test_separate(self):
        entry = self.generate("separate")
        fr, en = entry["versions"]
        self.assertEqual(fr["group"], en["group"])
        self.assertEqual(fr["seed"], en["seed"])
        self.assertLess(fr["duration"], en["duration"])
        self.assertEqual(len(history.load()), 2)
        self.assertIn("#Travel", (self.folder / en["description"]).read_text())
