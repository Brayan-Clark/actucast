import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from videoauto import paths, tts, voice_sources as sources, voice_store as store, voices
from web import server


class Response(io.BytesIO):
    def geturl(self):
        return "https://huggingface.co/test"


class Catalog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.key = "es_ES-prueba-low"
        for obj, name, value in (
            (paths, "LOCAL_FILE", str(self.folder / "local.json")),
            (paths, "VOICES_DIR", str(self.folder / "piper")),
            (store, "MG_DIR", self.folder / "mg"),
            (store, "CACHE", self.folder / "official.json"),
            (store, "MODELS", dict(store.MODELS)),
            (store, "LAST_CHECK", 0),
            (sources, "CACHE", self.folder / "community.json"),
            (sources, "ROOT", self.folder / "community"),
            (sources, "LAST_CHECK", 0),
        ):
            change = patch.object(obj, name, value)
            change.start()
            self.addCleanup(change.stop)
        self.model = b"test"
        self.cfg = b"{}"
        store.MODELS[self.key] = dict(size=4, sha256=hashlib.sha256(self.model).hexdigest(),
                                      config_size=2, config_blob=hashlib.sha1(b"blob 2\0{}").hexdigest(), speakers=2)

    def download(self, data):
        with patch.object(store.urllib.request, "urlopen", side_effect=[Response(data), Response(self.cfg)]):
            store.install(self.key, lambda *_: None)

    def test_install_disable_enable_delete(self):
        self.download(self.model)
        self.assertEqual(store.state(self.key), "installed")
        def active():
            return [v["speaker"] for v in voices.usable(voices.load_voices(), tts.PiperEngine(), "es")]
        self.assertEqual(active(), [0, 1])
        store.set_enabled(self.key, False)
        self.assertEqual(active(), [])
        self.assertEqual(store.state(self.key), "installed")
        store.set_enabled(self.key, True)
        self.assertEqual(active(), [0, 1])
        with self.assertRaises(ValueError):
            store.remove(self.key, "/different")
        other = Path(paths.voices_dir()) / "other.onnx"
        other.write_bytes(b"other")
        store.remove(self.key, paths.voices_dir())
        self.assertEqual(active(), [])
        self.assertEqual(other.read_bytes(), b"other")

    def test_corrupt_download(self):
        with self.assertRaises(ValueError):
            self.download(b"oops")
        self.assertEqual(list(Path(paths.voices_dir()).iterdir()), [])

    def test_protected_files(self):
        folder, _, names = store.location(self.key)
        folder.mkdir()
        (folder / names[0]).symlink_to(self.folder / "unrelated")
        self.assertEqual(store.state(self.key), "protected")
        with self.assertRaises(ValueError):
            store.remove(self.key, str(folder))
        with self.assertRaises(ValueError):
            store.location("../outside")
        client = server.app.test_client()
        self.assertEqual(client.post("/api/voice-models/" + self.key, json={"action": "delete"}).status_code, 400)

    def test_multi_repo_discovery(self):
        cases = (
            ("exemple/piper", ["es_ES-otro-medium.onnx", "es_ES-otro-medium.onnx.json"], "piper"),
            ("exemple/mms-tts-mlg", ["onnx/model.onnx", "vocab.json", "tokenizer_config.json", "config.json"], "mms"),
            ("exemple/mgvoca", ["onnx/mgvoca.onnx", "onnx/mgvoca.json"], "mgvoca"),
        )
        for repo, files, engine in cases:
            record = dict(id=repo, sha="a"*40, siblings=[dict(rfilename=f) for f in files])
            with patch.object(store, "_fetch_json", return_value=record):
                self.assertEqual(sources.refresh(repository=repo)[0], 1)
            self.assertEqual(sources.catalog()[-1]["engine"], engine)
        with patch.object(store, "_fetch_json", side_effect=OSError):
            self.assertTrue(sources.refresh(force=True)[1])
        self.assertEqual(len(sources.catalog()), 3)
        with self.assertRaises(ValueError):
            sources.refresh(repository="https://example.org/model")
        self.assertFalse(list(sources.discover(dict(record, private=True))))

    def test_new_piper_and_daily_cache(self):
        key = "es_ES-nueva-medium"
        path = "es/es_ES/nueva/medium/" + key + ".onnx"
        metadata = dict(sha="a"*40, siblings=[dict(rfilename=path, size=4, lfs={"sha256": "b"*64}),
                                               dict(rfilename=path+".json", size=2, blobId="c"*40)])
        with patch.object(store, "_fetch_json", side_effect=[metadata, {key: {"num_speakers": 1}}]) as fetch:
            self.assertEqual(store.refresh(), 1)
            self.assertEqual(store.refresh(), 0)
            self.assertEqual(fetch.call_count, 2)
        del store.MODELS[key]
        store.load_cache()
        self.assertEqual(store.MODELS[key]["revision"], metadata["sha"])

    def test_manual_only(self):
        model = {"engine": "piper", "model": self.key, "lang": "es", "name": "Test", "enabled": True, "manual": True}
        self.download(self.model)
        self.assertFalse(voices.usable([model], tts.PiperEngine(), "es"))
        self.assertEqual(voices.usable([model], tts.PiperEngine(), "es", "Test"), [model])
