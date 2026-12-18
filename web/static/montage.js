"use strict";

// Le brouillon se lit sans requête IA. Le MP4 d'aperçu fournit les durées exactes après synthèse.
const montage = (() => {
  const el = key => $("#cut-"+key);
  const track = el("track"), stage = el("stage"), film = el("film"), seek = el("seek");
  let parts = [], total = 0, at = 0, index = 0, px = 18, selected = null;
  let active = false, playing = false, rendered = null, revision = 0, running = false;
  let lastAudioPart, frame, previousTime, mediaKey, dragged, selectedId;
  const time = t => [Math.floor(t/60),Math.floor(t%60)].map(n=>String(n).padStart(2,"0")).join(":");
  const slide = () => state.slides[index];
  const partFor = i => parts.find(p=>p.index===i);
  const status = message => { el("info").textContent = message; };

  const voice = new Audio(), bed = new Audio();
  bed.loop = true;
  let muted = false, pending = null, voiceKey = "", bedKey = "", objectURL = "";
  const measured = new Map();
  function resetVoice() {
    pending?.abort();
    pending = null;
    voice.pause();
    voice.onloadedmetadata = voice.onerror = null;
    voice.removeAttribute("src");
    if (objectURL) URL.revokeObjectURL(objectURL);
    objectURL = voiceKey = "";
  }
  function soundLabel() {
    if (muted) return "Son coupé · M pour réactiver";
    if (rendered) return "Aperçu 360p · durées du rendu";
    const o=state.options;
    if (o.mode==="read") return o.music ? "Mode à lire · musique seule" : "Mode à lire · musique désactivée";
    if (!state.slides.some(s=>s.recording || cleanText(s.text)))
      return o.music ? "Musique seule · ajoute une narration" : "Ajoute une narration ou active la musique";
    return "Lecture locale · mixage final via Aperçu avec son";
  }
  function playTrack(audio,offset) {
    if (offset>=audio.duration) { audio.pause(); return; }
    if (audio.duration && Math.abs(audio.currentTime-offset)>.08) audio.currentTime=offset;
    if (audio.paused && offset<audio.duration) audio.play().catch(err=>{
      if (playing && err.name!=="AbortError") status("Audio indisponible · "+err.message);
    });
  }
  function syncAudio(p) {
    if (!playing || muted || rendered || !p) return;
    const o=state.options, s=state.slides[p.index];
    const music = !o.music ? "" : o.music_asset ? "/api/preview-music?asset="+encodeURIComponent(o.music_asset)
      : o.music_track || META.music?.length ? "/api/music/"+encodeURIComponent(o.music_track || META.music[0]) : "/api/preview-music";
    if (music!==bedKey) {
      bed.pause();
      bedKey=music;
      if (music) {
        bed.onloadedmetadata=()=>{ if (playing && !muted && !rendered && bedKey===music && !pending) playTrack(bed,at%bed.duration); };
        bed.onerror=()=>status("Musique illisible · vérifie la piste dans Créer.");
        bed.src=music;
      }
    }
    const audible = s && o.mode==="voice" && (s.recording || cleanText(s.text));
    const key = audible ? s.id : "";
    if (key!==voiceKey) {
      resetVoice();
      voiceKey=key;
      status(soundLabel());
      if (audible) prepareVoice(s);
    }
    if (pending) return;
    const offset=at-p.start;
    if (voiceKey && voice.readyState>=1 && voice.duration) playTrack(voice,offset);
    bed.volume=Math.min(1,(o.music_volume??.35)*(voiceKey ? .45 : 1));
    if (music && bed.readyState>=1 && bed.duration) playTrack(bed,at%bed.duration);
  }
  async function prepareVoice(s) {
    const o=state.options;
    const available=compatibleVoices(state.lang||"fr").filter(v=>META.voices.some(g=>
      ["piper","melo","mms","mgvoca"].includes(g.engine) && g.voices.includes(v)));
    const requested=s.voice || o.voice;
    const local=available.find(v=>v.name===requested) || available.find(v=>!v.manual);
    if (!s.recording && !local) {
      status("Aucune voix locale compatible · utilise Ma voix ou Aperçu avec son.");
      return;
    }
    const controller=pending=new AbortController();
    const timer=setTimeout(()=>controller.abort(),45000);
    bed.pause();
    status(s.recording ? "Chargement de la prise…" : "Voix locale · "+local.name+"…");
    try {
      let url=s.recording?.url;
      if (!url) {
        const response=await fetch("/api/preview-voice",{method:"POST",signal:controller.signal,
          headers:{"Content-Type":"application/json"},body:JSON.stringify({name:local.name,local_only:true,
            text:s.text,speed:o.speed,pitch:o.pitch,pronunciation:o.pronunciation})});
        if (!response.ok) throw new Error((await response.json()).error || "Voix indisponible");
        const blob=await response.blob();
        if (controller!==pending) return;
        url=objectURL=URL.createObjectURL(blob);
      }
      await new Promise((resolve,reject)=>{
        voice.onloadedmetadata=resolve;
        voice.onerror=()=>reject(new Error("Prise illisible"));
        controller.signal.addEventListener("abort",()=>reject(new Error("Délai dépassé")),{once:true});
        voice.src=url;
      });
      if (pending!==controller) return;
      const duration=voice.duration+(o.slide_tail??.6);
      if (Number.isFinite(duration) && duration>selected.duration) {
        measured.set(s.id,duration);
        draw();
      }
      status(s.recording ? "Ma voix · prise personnelle" : "Voix locale · "+local.name+" · mixage final via Aperçu avec son");
    } catch(err) {
      if (controller===pending) status("Narration indisponible · "+(controller.signal.aborted?"délai dépassé":err.message));
    } finally {
      clearTimeout(timer);
      if (controller===pending) {
        pending=null;
        previousTime=performance.now();
        syncAudio(selected);
      }
    }
  }
  el("sound").onclick=()=>{
    muted=!muted;
    film.muted=muted;
    if (muted) { resetVoice(); bed.pause(); }
    el("sound").textContent=muted?"Son coupé":"Son activé";
    el("sound").setAttribute("aria-pressed",String(muted));
    status(soundLabel());
    syncAudio(selected);
  };

  function pause() {
    voice.pause();
    bed.pause();
    testUntil=0;
    playing = false;
    cancelAnimationFrame(frame);
    film.pause();
    $("video",stage)?.pause();
    el("play").textContent = "▶ Lire";
  }

  let outgoing, currentPart, lyric, wordIndex=-1, testUntil=0;
  function transitionAt(part) {
    if (!part || part===parts.at(-1)) return "none";
    if (rendered) return part.transition || "none";
    if (state.options.transitions==="none") return "none";
    return state.slides[part.index]?.transition || state.options.transitions || "random";
  }
  function monitor(part) {
    const s = state.slides[part.index], opts = state.options;
    const sources = s?.media ? [s.media,...(s.extras || [])] : [];
    const relative = Math.max(0,at-part.start);
    const span = part.duration / Math.max(1,sources.length);
    const offset = Math.min(sources.length-1,Math.floor(relative/span));
    const source = sources[offset];
    const key = part.start+":"+offset;
    if (key !== mediaKey) {
      mediaKey = key;
      const heading = s ? opts.slide_titles && s.title : part.kind==="intro" ? state.title || META.defaults.title : opts.outro_title;
      const caption = s ? (opts.mode==="read" || opts.subtitles) && cleanText(s.text) : part.kind==="outro" ? opts.outro_subtitle : "";
      const effect=transitionAt(currentPart);
      outgoing=null;
      lyric=null;
      wordIndex=-1;
      if (playing && currentPart && parts.indexOf(currentPart)===parts.indexOf(part)-1 && effect!=="none" && relative<.5) {
        outgoing=document.createElement("div");
        outgoing.className="cut-outgoing";
        outgoing.dataset.effect=effect;
        $("video",stage)?.pause();
        outgoing.append(...stage.childNodes);
      }
      currentPart=part;
      const styles=opts.typography || {};
      stage.replaceChildren();
      if (source) {
        const node = document.createElement(source.kind==="video"?"video":"img");
        if (source.kind==="video") { node.muted=true; node.loop=true; node.playsInline=true; }
        if (source.kind==="image" && !s?.extras?.length && !s?.graphic && s?.motion!=="fixed" && (s?.motion || opts.ken_burns))
          node.dataset.motion=s?.motion || "in";
        node.src = source.url;
        stage.append(node);
      }
      const centered=s && !s.cover && (opts.text_style==="center" || (opts.text_style==="auto" && opts.mode==="read" && caption?.length<=140 && (source || !heading)));
      for (const [tag,value,role] of [["b",heading,"title"],["span",caption,centered?"center":"subtitle"],["strong",s && opts.highlights && s.highlight,"highlight"]]) {
        if (!value) continue;
        const label = document.createElement(tag);
        label.textContent=value;
        label.dataset.role=role;
        styleText(label,role,styles);
        if (role==="highlight") badgeStyle(label,styles.highlight || {},opts.formats[0]==="9:16");
        if (tag==="span" && s && opts.karaoke && opts.mode==="voice") {
          lyric={label,words:value.split(" "),color:styles.karaoke?.color || "#facc15"};
        }
        stage.append(label);
      }
    }
    const badge=$(":scope > strong",stage);
    if (badge) {
      const animation=opts.typography?.highlight?.animation || "pop";
      const fade=Math.min(.25,part.duration*.18);
      const f=playing && animation!=="none" ? Math.max(0,Math.min(1,(relative-Math.min(.65,part.duration*.14))/fade,(part.duration*.94-relative)/fade)) : 1;
      badge.style.opacity=f;
      badge.style.scale=animation==="pop" ? .7+f*.3+.14*Math.sin(f*Math.PI) : 1;
    }
    if (lyric) {
      const {words,label,color}=lyric;
      const seconds=voiceKey===s.id && voice.readyState && voice.duration || s.recording?.duration || Math.max(.3,part.duration-(opts.slide_tail??.6));
      const i=Math.min(words.length-1,Math.floor(relative/seconds*words.length));
      if (wordIndex!==i) {
        wordIndex=i;
        const start=i-i%7;
        const activeWord=document.createElement("em");
        activeWord.style.color=color;
        activeWord.textContent=words[i];
        label.replaceChildren(words.slice(start,i).join(" ")+" ",activeWord," "+words.slice(i+1,start+7).join(" "));
      }
    }
    if (outgoing) {
      if (!outgoing.parentNode) stage.append(outgoing);
      const progress=Math.min(1,relative/Math.min(.48,part.duration));
      const effect=outgoing.dataset.effect;
      if (progress>=1) { outgoing.remove(); outgoing=null; }
      else if (effect==="wipeleft") outgoing.style.clipPath="inset(0 "+progress*100+"% 0 0)";
      else if (effect==="smoothup") outgoing.style.transform="translateY(-"+progress*100+"%)";
      else if (effect.includes("left") || effect==="smoothright") outgoing.style.transform="translateX("+(effect==="smoothright"?1:-1)*progress*100+"%)";
      else if (effect==="circleopen") outgoing.style.maskImage="radial-gradient(circle,transparent "+progress*100+"%,black "+progress*100+"%)";
      else if (effect==="radial") outgoing.style.maskImage="conic-gradient(transparent "+progress*360+"deg, black "+progress*360+"deg)";
      else if (effect==="circleclose") outgoing.style.clipPath="circle("+80*(1-progress)+"%)";
      else {
        outgoing.style.opacity=1-progress;
        if (effect==="zoomin") outgoing.style.transform="scale("+(1+progress*.35)+")";
        if (effect==="hblur") outgoing.style.filter="blur("+(progress*16)+"px)";
        if (effect==="fadeblack") {
          outgoing.style.filter="brightness("+Math.max(0,1-2*progress)+")";
          outgoing.style.opacity=Math.min(1,2-2*progress);
        }
      }
    }
    const image = $(":scope > img[data-motion]",stage);
    if (image) image.style.transform="scale("+(1+.08*(image.dataset.motion==="in" ? (relative-offset*span)/span : 1-(relative-offset*span)/span))+")";
    const video = $(":scope > video",stage);
    if (video) {
      if (video.duration) {
        const t = (relative-offset*span)%video.duration;
        if (Math.abs(video.currentTime-t) > (playing ? .35 : .04)) video.currentTime=t;
      }
      if (playing && video.paused) video.play().catch(()=>{});
    }
  }

  function inspect() {
    const s = slide();
    selectedId = s.id;
    el("selected").textContent = "Slide "+(index+1);
    el("title").value = s.title || "";
    el("highlight").value = s.highlight || "";
    const part=partFor(index);
    const final=part===parts.at(-1);
    el("test").disabled=el("trans").disabled=final;
    el("effect").textContent=final?"Ajoute un slide ou une fin.":transitionLabel(transitionAt(part))+(rendered?"":" · simulation");
    el("trans").options[0].textContent="Projet · "+transitionLabel(state.options.transitions);
    el("text").value = s.text || "";
    el("duration").value = s.duration || "";
    el("trans").value = s.transition || "";
    el("motion").value = s.motion || "";
    el("motion").disabled = !!(s.graphic || s.extras?.length || s.media?.kind==="video");
    const voices = compatibleVoices(state.lang||"fr");
    el("voice").innerHTML = voiceChoices(voices);
    if (s.voice && !voices.some(v=>v.name===s.voice)) el("voice").add(new Option(s.voice,s.voice));
    el("voice").value=s.voice||"";
    el("voice").disabled=!!s.recording;
    el("left").disabled = index===0;
    el("right").disabled = index===state.slides.length-1;
    el("listen").textContent = s.recording ? "▶ Ma prise" : "Écouter";
  }

  function position(value, moveFilm=true, follow=false) {
    if (!parts.length) return;
    at = Math.max(0,Math.min(value,total));
    const p = parts.find(part=>at<part.start+part.duration) || parts.at(-1);
    if (rendered && moveFilm) film.currentTime = at;
    if (!rendered) monitor(p);
    if (selected !== p) {
      selected?.node.classList.remove("current");
      selected = p;
      p.node.classList.add("current");
      if (p.index!=null && p.index!==index) { index=p.index; inspect(); }
    }
    if (!playing && pending && voiceKey!==state.slides[p.index]?.id) resetVoice();
    if (moveFilm || p!==lastAudioPart) syncAudio(p);
    lastAudioPart=p;
    seek.value=at;
    el("clock").textContent = time(at)+" / "+time(total);
    const x = at*px;
    el("head").style.transform = "translateX("+x+"px)";
    const scroller = el("scroll");
    if (follow && (x < scroller.scrollLeft || x > scroller.scrollLeft+scroller.clientWidth-10))
      scroller.scrollLeft = Math.max(0,x-scroller.clientWidth*.25);
  }

  function draw(focusIndex=null,layoutOnly=false) {
    clearTimeout(redraw);
    parts = [];
    total = 0;
    selected = null;
    if (!layoutOnly) mediaKey = null;
    const o = state.options;
    el("narrate").checked=o.mode==="voice";
    el("music").checked=!!o.music;
    el("karaoke").disabled=o.mode!=="voice";
    el("karaoke").checked=o.mode==="voice" && !!o.karaoke && !!o.subtitles;
    const empty = !state.slides.length;
    el("name").textContent = state.title || "Sans titre";
    el("empty").classList.toggle("hidden",!empty);
    el("work").classList.toggle("hidden",empty);
    el("render").disabled = running || empty;
    el("export").disabled = running || empty;
    el("undo").disabled = !previousEdits.length;
    el("redo").disabled = !nextEdits.length;
    if (empty) { stage.replaceChildren(); track.replaceChildren(); return; }
    index = Math.max(0,Math.min(index,state.slides.length-1));
    const items = rendered?.timeline || [
      ...(o.intro?[{kind:"intro",duration:4}]:[]),
      ...state.slides.map((s,i)=>({kind:"slide",index:i,duration:Math.max(estimateSlide(s),measured.get(s.id)||0)})),
      ...(o.outro?[{kind:"outro",duration:3.5}]:[])
    ];
    for (const item of items) {
      const duration = Math.max(.1,Number(item.duration)||3);
      parts.push({...item,start:total,duration});
      total += duration;
    }
    px = Math.max(6,el("scroll").clientWidth/total)*(+el("zoom").value/6);
    const width = total*px;
    const step = Math.max(1,Math.ceil(68/px),Math.ceil(total/800));
    track.style.width = width+"px";
    track.replaceChildren();
    const ruler = document.createElement("div");
    ruler.className="cut-ruler";
    for (let t=0;t<total;t+=step) {
      const tick=document.createElement("span");
      tick.style.left = t*px+"px";
      tick.textContent = time(t);
      ruler.append(tick);
    }
    track.append(ruler);
    parts.forEach((p,k)=>{
      const s = state.slides[p.index];
      const node = p.node = document.createElement("button");
      node.type = "button";
      node.className = "cut-clip"+(s?"":" cut-bookend");
      node.dataset.part = k;
      node.style.left = p.start*px+"px";
      node.style.width = p.duration*px+"px";
      const name = s ? (p.index+1)+" · "+(s.title||cleanText(s.text)||"Slide") : p.kind==="intro"?"Intro":"Fin";
      const sound = !s || o.mode==="read" ? "" : s.recording ? "● Ma voix" : s.text ? "Voix" : "";
      const effect=transitionAt(p);
      const tag=effect==="none" ? "" : " · ⇄ "+transitionLabel(effect);
      node.title = name+" · "+p.duration.toFixed(1)+" s"+tag;
      node.innerHTML = `<b>${esc(name)}</b><small>${p.duration.toFixed(1)} s${esc(tag)}</small><span>${sound}</span>`;
      if (s) {
        if (s.media?.kind==="image") {
          const img = new Image();
          img.loading="lazy"; img.alt=""; img.src=s.media.url;
          img.draggable=false; node.prepend(img);
        }
        const handle = document.createElement("i");
        handle.title="Ajuster la durée";
        node.append(handle);
        node.draggable=true;
        node.ondragstart=e=>{
          pause();
          clearTimeout(redraw);
          dragged=p.index;
          e.dataTransfer.setData("text/plain",s.id);
        };
        node.ondragover=e=>{ if (dragged!=null) e.preventDefault(); };
        node.ondrop=e=>{
          if (dragged==null) return;
          e.preventDefault();
          move(dragged,p.index);
          dragged=null;
        };
        node.ondragend=()=>{ dragged=null; };
        handle.onpointerdown=e=>resize(e,p);
      }
      track.append(node);
    });
    if (o.music) {
      const music = document.createElement("div");
      music.className = "cut-music";
      music.textContent = "♫  "+(o.music_track||"Musique automatique");
      track.append(music);
    }
    const head = document.createElement("div");
    head.id="cut-head"; track.append(head);
    seek.max=total;
    stage.style.aspectRatio=o.formats[0].replace(":","/");
    stage.classList.toggle("hidden",!!rendered);
    film.classList.toggle("hidden",!rendered);
    inspect();
    if (!running && !layoutOnly) status(soundLabel());
    position(focusIndex===null ? at : (partFor(focusIndex)?.start ?? at),!layoutOnly,true);
  }

  function jump(part) {
    if (!part) return;
    pause();
    position(part.start,true,true);
  }
  function tick(now) {
    if (!playing) return;
    if (pending && !rendered) {
      previousTime=now;
      frame=requestAnimationFrame(tick);
      return;
    }
    position(rendered ? film.currentTime : at+(now-previousTime)/1000,false,true);
    previousTime=now;
    if ((testUntil && at>=testUntil) || at>=total || (rendered && film.ended)) return pause();
    frame=requestAnimationFrame(tick);
  }
  el("play").onclick=async()=>{
    if (playing) return pause();
    if (!parts.length) return;
    if (at>=total-.02) position(0);
    playing=true;
    syncAudio(selected);
    el("play").textContent="Ⅱ Pause";
    if (rendered) {
      try { await film.play(); } catch { pause(); return status("Aperçu indisponible. Relance le rendu."); }
    }
    previousTime=performance.now();
    frame=requestAnimationFrame(tick);
  };
  film.onended=()=>{ position(total,false); pause(); };
  el("prev").onclick=()=>jump(parts[Math.max(0,parts.indexOf(selected)-1)]);
  el("next").onclick=()=>jump(parts[parts.indexOf(selected)+1]);
  el("full").onclick=()=>$(".cut-player").requestFullscreen?.().catch(()=>toast("Plein écran indisponible.",true));
  seek.oninput=()=>position(+seek.value,true,true);
  const zoom=el("zoom"), scroll=el("scroll");
  function changeZoom(anchor) {
    const seconds=(scroll.scrollLeft+anchor)/px;
    draw(null,true);
    scroll.scrollLeft=seconds*px-anchor;
  }
  zoom.oninput=()=>changeZoom(Math.max(0,Math.min(scroll.clientWidth,at*px-scroll.scrollLeft)));
  el("work").addEventListener("wheel",e=>{
    if (!(e.ctrlKey || e.metaKey) || !e.deltaY || !parts.length) return;
    e.preventDefault();
    const anchor=scroll.contains(e.target) ? e.clientX-scroll.getBoundingClientRect().left :
      Math.max(0,Math.min(scroll.clientWidth,at*px-scroll.scrollLeft));
    const before=zoom.value;
    zoom.value=Number(before)-Math.sign(e.deltaY)*Math.max(1,Math.round(Number(before)*.15));
    if (zoom.value!==before) changeZoom(anchor);
  },{passive:false});
  new ResizeObserver(()=>{ if (active && parts.length && scroll.clientWidth) draw(null,true); }).observe(scroll);
  const monitorBox=$(".cut-monitor");
  monitorBox.onclick=()=>el("play").click();
  monitorBox.ondblclick=()=>document.fullscreenElement ? document.exitFullscreen() : el("full").click();
  track.onclick=e=>{
    if (e.target.closest("i")) return;
    const clip=e.target.closest(".cut-clip");
    if (clip) return jump(parts[clip.dataset.part]);
    pause();
    position((e.clientX-track.getBoundingClientRect().left)/px);
  };

  function modify(fn) {
    pause();
    checkpoint();
    fn();
    selectedId=slide()?.id;
    saveDraft();
    renderSlides();
    checkpoint();
    clearTimeout(redraw);
    draw(index);
  }
  el("style").onclick=()=>{pause();textSettings(slide());};
  el("badge").onclick=()=>{pause();textSettings(slide(),true);};
  el("test").onclick=()=>{
    const p=partFor(index);
    if (!p || p===parts.at(-1)) return;
    pause();
    const boundary=p.start+p.duration;
    position(Math.max(p.start,boundary-.75),true,true);
    testUntil=boundary+1;
    el("play").click();
  };
  for (const key of ["narrate","music","karaoke"]) el(key).onchange=e=>modify(()=>{
    if (key==="music") state.options.music=e.target.checked;
    else if (key==="karaoke") {
      state.options.karaoke=e.target.checked;
      if (e.target.checked) state.options.subtitles=true;
    }
    else state.options.mode=e.target.checked?"voice":"read";
    syncSettings();
  });
  function move(from,to) {
    if (from===to || to<0 || to>=state.slides.length) return;
    modify(()=>{ state.slides.splice(to,0,state.slides.splice(from,1)[0]); index=to; });
  }
  function resize(e,p) {
    e.preventDefault();
    pause();
    clearTimeout(redraw);
    const handle=e.currentTarget;
    const initial=e.clientX;
    let seconds=p.duration;
    p.node.draggable=false;
    p.node.style.zIndex="1";
    handle.setPointerCapture(e.pointerId);
    handle.onpointermove=event=>{
      seconds=Math.max(.5,Math.min(3600,Math.round((p.duration+(event.clientX-initial)/px)*10)/10));
      p.node.style.width=px*seconds+"px";
      $("small",p.node).textContent=seconds+" s";
    };
    handle.onpointerup=()=>{
      handle.onpointermove=null;
      p.node.style.zIndex="";
      if (seconds===p.duration) { p.node.draggable=true; return; }
      modify(()=>{ index=p.index; slide().duration=seconds; });
    };
    handle.onpointercancel=()=>draw();
  }
  el("left").onclick=()=>move(index,index-1);
  el("right").onclick=()=>move(index,index+1);
  el("delete").onclick=()=>modify(()=>{
    state.slides.splice(index,1);
    index=Math.max(0,Math.min(index,state.slides.length-1));
  });
  el("copy").onclick=()=>modify(()=>{
    const copy=structuredClone(slide());
    copy.id=uid();
    state.slides.splice(++index,0,copy);
  });
  el("add").onclick=el("new").onclick=()=>modify(()=>{
    index=state.slides.length?index+1:0;
    state.slides.splice(index,0,newSlide());
  });
  for (const key of ["title","text","highlight","duration","trans","motion","voice"]) {
    const input=el(key);
    input.onfocus=()=>{ pause(); checkpoint(); };
    input.oninput=()=>{
      if (key==="duration" && !input.validity.valid) return;
      const s=slide();
      s[key==="trans"?"transition":key]=input.value;
      if (key==="highlight" && input.value && !state.options.highlights) {
        state.options.highlights=true;
        $("#highlights").checked=true;
      }
      if (key==="trans" && input.value && state.options.transitions==="none") {
        state.options.transitions="random";
        syncSettings();
        toast("Transitions activées pour le projet.");
      }
      saveDraft();
      if (["title","text","highlight"].includes(key)) {
        const field=key==="highlight" ? ".s-hl" : ".s-"+key;
        $(field,$$(".slide")[index]).value=input.value;
      } else renderSlides();
      draw(index);
    };
    input.onchange=()=>{checkpoint(); el("undo").disabled=!previousEdits.length; el("redo").disabled=!nextEdits.length;};
  }
  for (const op of ["undo","redo"]) el(op).onclick=()=>{
    pause();
    $("#"+op).click();
    draw(index);
  };
  for (const [key,act] of Object.entries({record:"record",listen:"listen",media:"library",preview:"preview"})) {
    el(key).onclick=()=>{
      pause();
      $("[data-act="+act+"]",$$(".slide")[index]).click();
    };
  }
  el("replace").onclick=()=>{ pause(); pickFileFor(slide()); };
  el("more").onclick=()=>{ showTab("create"); $$(".slide")[index].scrollIntoView({block:"center"}); };
  el("back").onclick=()=>showTab("create");
  el("link").onclick=()=>{showTab("cut"); window.scrollTo(0,0);};
  el("import").onclick=el("files").onclick=()=>$("#file-input").click();
  el("open").onclick=()=>showTab("studio");
  el("export").onclick=()=>{ pause(); if (!currentJob) generate(false); else toast("Rendu en cours."); };
  el("render").onclick=async()=>{
    if (running || currentJob) return toast("Rendu en cours.");
    pause();
    if ((state.options.mode==="voice" || state.options.ai_images || state.options.cover==="ai") &&
        !confirm("Créer un aperçu complet avec les réglages du projet ? Les voix et images en ligne peuvent consommer des crédits.")) return;
    const start=revision;
    running=true;
    el("render").disabled=el("export").disabled=true;
    await generate(true,async job=>{
      const result=await followJob(job,j=>status("Rendu · "+Math.round(j.progress*100)+" % · "+j.message));
      if (!active || start!==revision) return;
      pause();
      resetVoice();
      rendered=result.result;
      film.src="/media/output/"+Object.values(rendered.videos)[0];
      at=0;
      draw();
    });
    running=false;
    if (active) draw();
  };

  let redraw;
  let draggingHead=false;
  track.onpointerdown=e=>{
    if (!e.target.closest(".cut-ruler,#cut-head")) return;
    e.preventDefault();
    clearTimeout(redraw);
    pause();
    draggingHead=true;
    track.setPointerCapture(e.pointerId);
    position((e.clientX-track.getBoundingClientRect().left)/px);
  };
  track.onpointermove=e=>{
    if (draggingHead) position((e.clientX-track.getBoundingClientRect().left)/px);
  };
  track.onlostpointercapture=()=>{draggingHead=false;};
  function changed() {
    measured.clear();
    resetVoice();
    revision++;
    if (!active) return;
    pause();
    if (rendered) { film.removeAttribute("src"); film.load(); rendered=null; }
    clearTimeout(redraw);
    redraw=setTimeout(()=>{ if (active && !["title","text","highlight","duration","trans","motion","voice"].some(k=>el(k)===document.activeElement)) draw(); },50);
  }
  function tab(name) {
    clearTimeout(redraw);
    pause();
    active=name==="cut";
    if (!active) {
      resetVoice();
      revision++;
      rendered=null;
      stage.replaceChildren();
      if (film.hasAttribute("src")) {film.removeAttribute("src"); film.load();}
      return;
    }
    if (!META) return;
    checkpoint();
    el("trans").innerHTML='<option value="">Du projet</option>'+META.transitions.map(t=>`<option value="${esc(t)}">${esc(transitionLabel(t))}</option>`).join("");
    index=Math.max(0,state.slides.findIndex(s=>s.id===selectedId));
    at=0;
    draw(index>0 ? index : null);
  }
  document.addEventListener("keydown",e=>{
    if (!active || !parts.length || !$("#modal").classList.contains("hidden") ||
        e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey ||
        e.target.closest('input:not([type="range"]):not([type="checkbox"]),textarea,select,[contenteditable],#tools-nav')) return;
    if (e.code==="Space" || e.key===" " || e.key.toLowerCase()==="m") {
      e.preventDefault();
      if (!e.repeat) el(e.key.toLowerCase()==="m"?"sound":"play").click();
      return;
    }
    if (e.target.closest("input")) return;
    if (e.key==="ArrowLeft" || e.key==="ArrowRight") {
      e.preventDefault(); pause(); position(at+(e.key==="ArrowLeft"?-1:1),true,true);
    }
  });
  return {tab,changed};
})();
