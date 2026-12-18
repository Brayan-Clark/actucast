import datetime as dt
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from web import programs, server, studio


class Studio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(studio, "BASE", Path(tmp.name)/"studio"))
        self.enterContext(patch.object(server, "UPLOADS", tmp.name))
        self.api = server.app.test_client()
        self.url = "/api/studio/projects"
        self.id = "a"*32

    def save(self, rev, **extra):
        data = {"slides": [], "title": str(rev), **extra}
        return self.api.post(self.url,json=dict(id=self.id,rev=rev,data=data))

    def test_concurrency_and_versions(self):
        self.assertEqual(self.save(0).json["rev"],1)
        self.assertEqual(self.save(0).json["rev"],1)
        self.assertEqual(self.save(0,title="conflit").status_code,409)
        for n in range(1,32):
            self.assertEqual(self.save(n).json["rev"],n+1)
        saved = self.api.get(self.url+"/"+self.id+"?rev=3").json
        self.assertEqual(len(saved["versions"]),30)
        self.assertEqual(saved["data"]["title"],"2")
        self.assertEqual(self.api.get(self.url).json[0]["rev"],32)

    def test_assets_and_archive(self):
        img = Path(server.UPLOADS)/"a.png"
        img.write_bytes(b"media")
        slide = {"id":"x","media":{"ref":"upload:a.png","url":"https://example.org"}}
        asset = self.save(0,slides=[slide]).json["media"]["x"]
        img.unlink()
        response = self.api.get(asset["url"])
        self.assertEqual(response.data,b"media")
        response.close()
        archive = self.api.get(self.url+"/"+self.id+"/export")
        blob = io.BytesIO(archive.data)
        archive.close()
        imported = self.api.post("/api/studio/import",data={"archive":(blob,"demo.zip")})
        self.assertEqual(imported.json["slides"][0]["media"]["ref"],asset["ref"])
        self.assertEqual(len(self.api.get("/api/studio/assets").json),1)

    def test_invalid(self):
        self.assertEqual(self.save(0, slides=[{"id":"<script>"}]).status_code,400)
        self.assertEqual(self.save(0, slides=[{"id":"x","media":{"ref":"upload:../secret.png"}}]).status_code,400)
        self.assertEqual(self.api.post(self.url,json={},headers={"Origin":"https://example.org"}).status_code,403)
        self.assertEqual(self.api.get(self.url,headers={"Host":"example.org"}).status_code,403)
        blob = io.BytesIO()
        with zipfile.ZipFile(blob,"w") as z:
            z.writestr("project.json",'{"slides":[{"id":"x","media":{"ref":"library:../demo.png"}}]}')
        blob.seek(0)
        self.assertEqual(self.api.post("/api/studio/import",data={"archive":(blob,"demo.zip")}).status_code,400)

    def test_schedule(self):
        config = dict(topic="tech_ia",lang="fr",hours=24,options={},publish=True)
        self.assertEqual(self.api.post("/api/programs", json=dict(hour="08:30",config=config)).status_code,200)
        queue = []
        def make_job(d):
            self.assertFalse(d["publish"])
            return lambda log,progress: {"title":"Test"}
        tomorrow = dt.datetime.now()+dt.timedelta(days=1)
        for minute in (29,30,31):
            programs.tick(tomorrow.replace(hour=8,minute=minute),queue.append,make_job)
            self.assertEqual(len(queue),int(minute>=30))
        queue[0](None,None)
        item = self.api.get("/api/programs").json[0]
        self.assertIn("Test",item["status"])
        self.api.post("/api/programs/"+item["id"]+"/toggle")
        programs.tick(tomorrow+dt.timedelta(days=2),queue.append,make_job)
        self.assertEqual(len(queue),1)

    def sample(self):
        import wave
        import numpy as np
        from videoauto import tts

        stream = io.BytesIO()
        with wave.open(stream, "wb") as wav:
            wav.setparams((1, 2, tts.SR, 0, "NONE", ""))
            x = np.arange(tts.SR) / tts.SR
            wav.writeframes((np.sin(2*np.pi*440*x)*5000).astype("<i2").tobytes())
        stream.seek(0)
        response = self.api.post("/api/studio/recordings",data={"audio":(stream,"test.wav")})
        self.assertEqual(response.status_code,200,response.json)
        return response.json

    def test_personal_voice_archive(self):
        item = self.sample()
        self.assertAlmostEqual(item["duration"],1)
        self.assertEqual(self.api.get("/api/studio/assets").json,[])
        self.assertEqual(self.save(0,slides=[dict(id="test",recording=item)]).status_code,200)
        archive = self.api.get(self.url+"/"+self.id+"/export")
        blob = io.BytesIO(archive.data)
        archive.close()
        (studio.BASE/"media"/item["ref"][8:]).unlink()
        imported = self.api.post("/api/studio/import",data={"archive":(blob,"test.zip")})
        self.assertEqual(imported.json["slides"][0]["recording"],item)
        self.assertEqual(self.api.post("/api/studio/recordings", data={"audio":(io.BytesIO(b"invalid"),"bad.wav")}).status_code,400)

    def test_real_audio_and_graphic(self):
        import subprocess
        import numpy as np
        from videoauto import history, news, project, render, tts

        directory = server.UPLOADS
        for module in (history,render,server):
            self.enterContext(patch.object(module,"OUTPUT_DIR",directory))
        self.enterContext(patch.object(history,"HISTORY_FILE",str(Path(directory)/"history.json")))
        self.enterContext(patch.object(server,"check_voices",side_effect=AssertionError("appel TTS")))
        self.enterContext(patch.object(tts,"make_engines",side_effect=AssertionError("appel TTS")))
        take = self.sample()
        slide = dict(text="Voix personnelle",recording=take,graphic="Nord=10\nSud=24")
        src = server.build_project(dict(title="Micro",slides=[slide]))
        options = dict(seed=27,mode="voice",formats=["16:9"],resolution=240,renderer="ffmpeg",
                       music=False,transitions="none",intro=False,outro=False,ai_images=False,ticker="Journal test")
        entry = server.render_fn(src,options)(lambda _:None,lambda *_:None)
        self.assertEqual(entry["engine"],"micro")
        path = Path(directory)/entry["videos"]["16:9"]
        raw = subprocess.check_output(["ffmpeg","-loglevel","error","-i",str(path),"-vn","-ac","1",
                                       "-ar","8000","-f","f32le","pipe:1"])
        pcm = np.frombuffer(raw,"<f4")
        self.assertGreater(np.max(np.abs(pcm)),0.03)
        self.assertAlmostEqual(np.argmax(abs(np.fft.rfft(pcm[:8000]))),440,delta=1)
        saved = project.load(str(Path(directory)/entry["id"]/"sources"/"project.json"))
        self.assertTrue(Path(saved["slides"][0]["recording"]).is_file())
        translated = news.apply_translation(saved,"en",dict(title="Mic",slides=[dict(text="Personal voice")]),("",""))
        self.assertFalse(translated["slides"][0].get("recording"))

    def test_multiple_media_and_cache(self):
        import random
        from PIL import Image
        from videoauto import captions, media, reuse, theme

        folder = Path(server.UPLOADS)
        for name, color in (("one","red"),("two","blue")):
            Image.new("RGB",(320,180),color).save(folder/(name+".png"))
        slide = dict(id="media",media=dict(ref="upload:one.png"),extras=[dict(ref="upload:two.png")])
        self.assertEqual(self.save(0,slides=[slide]).status_code,200)
        data = self.api.get(self.url+"/"+self.id).json["data"]
        source = server.build_project(data)["slides"][0]
        ass = str(folder/"test.ass")
        captions.write_slide_ass(ass,captions.Layout(320,180),theme.Theme("tech",random.Random(1)),
                                 duration=1,graphic="@50,30 Test")
        self.enterContext(patch.object(reuse,"CACHE",folder/"cache"))
        for i in range(2):
            out = folder/f"test{i}.mp4"
            reuse.clip(media.render_slide if not i else self.fail,[source["image"],*source["extras"]],
                       str(out),320,180,25,ass,False,random.Random(1),str(folder))
            self.assertAlmostEqual(media.probe_duration(str(out)),1,delta=.05)

    def test_voice_tempo_and_lexicon(self):
        import numpy as np
        from videoauto import tts
        self.assertEqual(tts.pronounce("IA VIA","IA=intelligence artificielle"),"intelligence artificielle VIA")
        pcm = np.sin(2*np.pi*440*np.arange(tts.SR)/tts.SR)
        faster,words = tts.tempo((pcm,[tts.Word(0,1,"test")]),1.25)
        self.assertAlmostEqual(len(faster)/tts.SR,.8,delta=.04)
        self.assertAlmostEqual(words[0].end,len(faster)/tts.SR)

    def test_reject_invalid_settings(self):
        for options in ({"speed":500},{"resolution":100000},{"transitions":"broken"},{"theme":"../test"}):
            self.assertEqual(self.save(0,options=options).status_code,400)

    def test_brand_bundle(self):
        from PIL import Image
        png = io.BytesIO()
        Image.new("RGB",(40,30),"green").save(png,"PNG")
        png.seek(0)
        logo = self.api.post("/api/studio/logo",data={"logo":(png,"logo.png")}).json
        music = Path(server.UPLOADS)/"intro.wav"
        take = self.sample()
        music.write_bytes((studio.BASE/"media"/take["ref"][8:]).read_bytes())
        with patch.object(studio,"MUSIC_DIR",server.UPLOADS):
            asset = self.api.post("/api/studio/music",json={"name":"intro.wav"}).json["asset"]
        opts = dict(logo_asset=logo["ref"][8:],music_asset=asset,music_track="intro.wav")
        self.assertEqual(self.save(0,options=opts).status_code,200)
        archive = self.api.get(self.url+"/"+self.id+"/export")
        data = io.BytesIO(archive.data)
        archive.close()
        with patch.object(studio,"BASE",Path(server.UPLOADS)/"other"):
            imported = self.api.post("/api/studio/import",data={"archive":(data,"test.zip")})
            self.assertEqual(imported.json["options"],opts)
            self.assertEqual((studio.BASE/"music"/asset).read_bytes(),music.read_bytes())
            self.assertTrue((studio.BASE/"media"/opts["logo_asset"]).is_file())

    def test_mixed_voice(self):
        from videoauto import render, tts, voices
        import numpy as np
        slides = [dict(text="Privé", recording=self.sample()),dict(text="Synthèse")]
        source = server.build_project({"slides":slides})
        result = (np.zeros(tts.SR,np.float32),[tts.Word(0,1,"Synthèse")])
        with patch.object(render,"OUTPUT_DIR",server.UPLOADS), patch.object(tts,"make_engines",return_value={}), \
             patch.object(voices,"synthesize",return_value=("test",[{"name":"X"}]*2,[None,result])) as synth:
            entry = render.render(source,dict(preview=True,mode="voice",formats=["16:9"],renderer="ffmpeg",
                                  intro=False,outro=False,music=False,transitions="none",ai_images=False,
                                  slide_tail=0.5,loudness=None),log=lambda _:None)
        self.assertEqual(synth.call_args.args[0],[None,"Synthèse"])
        self.assertGreaterEqual(entry["duration"],3)
        self.assertEqual([part["index"] for part in entry["timeline"]],[0,1])
        self.assertAlmostEqual(sum(part["duration"] for part in entry["timeline"]),entry["duration"],delta=.05)

    def test_ollama_never_falls_back(self):
        from videoauto import news
        data = dict(lang="fr",target="mg",fields={"text":"Bonjour"},local_model="test")
        with patch.object(server,"local_models",return_value=[]),patch.object(news.llm,"call_json") as call:
            self.assertEqual(self.api.post("/api/translate",json=data).status_code,400)
            call.assert_not_called()
        with patch.object(server,"local_models",return_value=["test"]), \
             patch.object(news.llm,"call_json",return_value=({"text":"Manao ahoana"},None)) as call:
            self.assertEqual(self.api.post("/api/translate",json=data).json["text"],"Manao ahoana")
            self.assertEqual(call.call_args.kwargs["writers"],["ollama"])

    def test_tools(self):
        from videoauto import news,tts
        with patch.object(tts.ElevenLabsEngine,"available",return_value=(True,"")), \
                patch.object(tts.ElevenLabsEngine,"_request",return_value={"character_count":40,"character_limit":100}):
            self.assertEqual(self.api.post("/api/credits",json={}).json,{"used":40,"limit":100})
        for model in ("--bad", "bad;echo", "http://elsewhere/a", "../remote", "x:cloud","server.org/lib/model"):
            self.assertEqual(self.api.post("/api/local-models/pull",json={"name":model}).status_code,400)
        with patch.object(server.shutil,"which",return_value="/bin/ollama"), \
             patch.object(server.llm,"_local_up",return_value=[]), \
             patch.object(server.subprocess,"run") as run, \
             patch.object(server,"submit",side_effect=lambda fn,parallel: fn(None,lambda *_:None)):
            run.return_value.returncode=0
            res=self.api.post("/api/local-models/pull",json={"name":"example:3b"})
            self.assertEqual(res.status_code,200)
            self.assertEqual(run.call_args.args[0],["/bin/ollama","pull","example:3b"])
        with patch.object(news.llm,"call_json",return_value=({"review":"Dates à vérifier"},None)) as call:
            items=[dict(title="Les résultats",summary="10 %",link="https://example.org"),
                   dict(title="Les chiffres",summary="25 %")]
            response=self.api.post("/api/compare-sources",json={"articles":items})
            self.assertEqual(response.json,{"review":"Dates à vérifier"})
            self.assertNotIn("https://example.org",call.call_args.args[0])

    def test_motion_and_voice(self):
        import random
        from videoauto import media
        zoom=media.kenburns(320,180,75,random.Random(2),"in")
        self.assertIn("1+0.08*on/75",zoom)
        self.assertNotEqual(zoom,media.kenburns(320,180,75,random.Random(2),"out"))
        data={"slides":[{"text":"test","voice":"A","motion":"fixed"}]}
        slide=server.build_project(data)["slides"][0]
        self.assertEqual(server.slides_to_ui([slide])[0]["motion"],"fixed")

    def test_render_effects(self):
        """Comparer des pixels décodés du MP4, sans voix externe ni contenu utilisateur."""
        import subprocess
        import numpy as np
        from PIL import Image
        from videoauto import render
        folder = Path(server.UPLOADS)
        self.enterContext(patch.object(render, "OUTPUT_DIR", str(folder)))
        for color in ("red","blue"):
            Image.new("RGB",(640,360),color).save(folder/(color+".png"))
        slide = dict(text="Bonjour Madagascar", highlight="67 %", transition="fade",
                     media=dict(ref="upload:red.png"), recording=self.sample())
        src = server.build_project(dict(title="Test", slides=[slide,dict(media=dict(ref="upload:blue.png"))]))

        def video(enabled, style):
            opts = studio.checked_options(dict(mode="voice",seed=17,formats=["16:9"],renderer="ffmpeg",
                typography=dict(highlight=dict(size=135,color="#00ff00",border="#ffbc39",opacity=65,position="center"),karaoke=dict(color="#00ffff")),
                text_style=style, subtitles=True, karaoke=enabled, highlights=enabled, music=False,
                transitions="wipeleft" if enabled else "none", intro=False, outro=False, ai_images=False,
                ken_burns=False,progress_bar=False,logo_asset="none",slide_tail=.6))
            entry = server.render_fn(src,dict(opts,preview=True))(lambda _:None,lambda *_:None)
            self.assertEqual(entry["timeline"][0]["transition"], "fade" if enabled else "none")
            raw = subprocess.check_output(["ffmpeg","-loglevel","error","-i",str(folder/entry["videos"]["16:9"]),
                "-vf","select='eq(n,15)+eq(n,45)'","-fps_mode","passthrough","-pix_fmt","rgb24","-f","rawvideo","-"])
            return np.frombuffer(raw,"uint8").reshape(2,360,640,3).astype(int)

        for style,region in (("center",slice(140,220)),("subtitle",slice(290,350))):
            on, off = video(True,style), video(False,style)
            diff = np.abs(on[0]-off[0])
            badge = on[0,65:130]
            self.assertGreater(((badge[:,:,1]>170)&(badge[:,:,0]<90)&(badge[:,:,2]<90)).sum(),60)
            lyrics = on[0,region]
            self.assertGreater(((lyrics[:,:,1]>160)&(lyrics[:,:,2]>160)&(lyrics[:,:,0]<90)).sum(),25)
            self.assertGreater((diff[65:130]>60).sum(),500)
            self.assertGreater((diff[region]>60).sum(),100)
            self.assertGreater(on[1,30,30,0],60)
            self.assertGreater(on[1,30,30,2],60)
            self.assertLess(off[1,30,30,0],20)

    def test_typography(self):
        import random
        from videoauto import captions, hyper, theme
        for spec in (dict(color="#12345g"),dict(size=200),dict(font="</style>"),dict(size=True)):
            with self.assertRaises(ValueError):
                studio.checked_options(dict(typography=dict(title=spec)))
        for spec in (dict(opacity=-1),dict(background="red"),dict(border="#xyz123"),dict(position="top"),dict(shape="square"),dict(animation="bogus")):
            with self.assertRaises(ValueError):
                studio.checked_options(dict(typography={"highlight":spec}))
        face = next(iter(theme.local_fonts()), "")
        styles = dict(title=dict(font=face,size=125,color="#23e164"),subtitle=dict(size=150,color="#de0abc"),
                      center=dict(size=80),highlight=dict(color="#c0ffee"),karaoke=dict(color="#ff0110"))
        self.assertEqual(self.save(0,options={"typography":styles}).status_code,200)
        self.assertEqual(self.api.get(self.url+"/"+self.id).json["data"]["options"]["typography"],styles)
        th = theme.Theme("tech",random.Random(1),styles)
        header = captions.header(captions.Layout(1280,720),th)
        self.assertIn(f"Style: Title,{face or th.font},45,&H0064E123",header)
        self.assertIn(f"Style: Sub,{th.font},54,&H00BC0ADE",header)
        c = hyper.Composer(1280,720,th,{"mode":"voice","karaoke":True},1)
        self.assertIn(".hl{color:#c0ffee}",c.css())
        c.slide(0,0,1.5,dict(highlight="67 %",title="Test"),None,None,0,captions.reading_words("bonjour",15))
        self.assertIn("67 %","".join(c.html))
        self.assertIn("#ff0110","".join(c.js.lines))

    def test_slide_voice_override(self):
        from unittest.mock import Mock
        from videoauto import voices
        engine=Mock()
        engine.name="piper"
        engine.available.return_value=(True,"")
        engine.voice_ok.return_value=True
        model=dict(name="Solo",manual=True,lang="fr",enabled=True,engine="piper")
        opts=dict(engines=["piper"],lang="fr",seed=1)
        with patch.object(voices,"load_voices",return_value=[model]), patch.object(voices.reuse,"speak",return_value=None) as speak:
            _, selected, _ = voices.synthesize(["Texte"],{"piper":engine},opts,slide_voices=["Solo"])
            self.assertEqual(selected,[model])
            speak.assert_called_once()
            with self.assertRaisesRegex(ValueError,"Slide 1"):
                voices.synthesize(["Texte"],{"piper":engine},opts,slide_voices=["Inconnue"])
            with self.assertRaises(ValueError):
                voices.synthesize(["Texte","Sans voix"],{"piper":engine},opts,slide_voices=["Solo",None])
