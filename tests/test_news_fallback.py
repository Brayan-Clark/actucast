import datetime
import tempfile
import unittest
from unittest.mock import patch

from videoauto import news, project
from web import server


class NewsFallback(unittest.TestCase):
    def test_quota_and_explicit_simple(self):
        articles = [dict(title=title, summary="Résumé disponible.", link=f"https://example.org/{i}",
                         date=datetime.datetime.now(datetime.timezone.utc), source="RSS")
                    for i, title in enumerate(["Football Paris victoire finale", "Football Paris mercato joueur",
                                               "Football Paris projet stade", "Football Paris grève arbitres",
                                               "Football Paris calendrier championnat"])]
        for simple in (True, False):
            with self.subTest(simple=simple), tempfile.TemporaryDirectory() as folder, \
                 patch.object(news, "collect", side_effect=[news.cluster(articles[:1]), news.cluster(articles)]), \
                 patch.object(news, "resolve_google", side_effect=lambda a, log: a), \
                 patch.object(news, "read_article", side_effect=lambda a: a), \
                 patch.object(news.llm, "available", return_value=True), \
                 patch.object(news.llm, "call_json", side_effect=news.llm.LLMError("quota")) as call:
                path = news.build(subject="Football Paris", stories=5, images="none", simple=simple,
                                  search="off", out_dir=folder, log=lambda _: None)
                script = project.load(path)
                self.assertEqual(call.call_count, 0 if simple else 1)
                self.assertEqual(len(script["slides"]), 7)
                self.assertEqual(len(script["sources"]), 5)

    def test_reviewed_script_bypasses_writer(self):
        original = server.build_project({"title": "Titre", "slides": [{"text": "Bonjour"}]})
        version = dict(title="Title", outro_title="Bye", outro_subtitle="Subscribe", slides=[{"text": "Hello!"}])
        options = dict(mode="read", translate="en", translations={"en": version})
        with patch.object(news, "translate_project") as writer, patch.object(server.render, "render", return_value={}) as render:
            server.render_fn(original, options)(lambda _: None, lambda *_: None)
            writer.assert_not_called()
            self.assertEqual(render.call_args.args[0]["slides"][0]["text"], "Hello!")
            self.assertNotIn("translations", render.call_args.args[1])
