"use strict";

const studioApi = "/api/studio";
const previousEdits = [], nextEdits = [];
const newId = () => crypto.randomUUID().replaceAll("-", "");
const when = seconds => new Date(seconds * 1000).toLocaleString("fr-FR");
let project, lastEdit, pendingSave, editTimer, diskTimer, dirty = false;

function persistBrowser() {
  try {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({...state, _project: project}));
  } catch {
    $("#save-status").textContent = "Stockage navigateur indisponible";
  }
}

function startStudio() {
  project = state._project || {id:newId(), rev:0};
  delete state._project;
  $("#folder").value = state.folder || "";
  lastEdit = JSON.stringify(state);
  updateHistory();
  timeline();
  if (state.slides.length || state.title || project.rev) studioChanged();
}

function updateHistory() {
  $("#undo").disabled = !previousEdits.length;
  $("#redo").disabled = !nextEdits.length;
}

function checkpoint() {
  clearTimeout(editTimer);
  timeline();
  const snapshot = JSON.stringify(state);
  if (snapshot === lastEdit) return;
  previousEdits.push(lastEdit);
  if (previousEdits.length > 30) previousEdits.shift();
  nextEdits.length = 0;
  lastEdit = snapshot;
  updateHistory();
}

function studioChanged() {
  if (!project) return;
  dirty = true;
  montage.changed();
  persistBrowser();
  $("#save-status").textContent = "Modifié";
  clearTimeout(editTimer);
  clearTimeout(diskTimer);
  editTimer = setTimeout(() => { checkpoint(); }, 350);
  diskTimer = setTimeout(() => flushProject().catch(saveError), 1800);
}

function saveError(err) {
  $("#save-status").textContent = "Échec sur disque";
  toast(err.message, true);
}

async function flushProject() {
  clearTimeout(diskTimer);
  if (pendingSave) await pendingSave;
  if (!dirty) return;
  const snapshot = structuredClone(state);
  dirty = false;
  $("#save-status").textContent = "Enregistrement…";
  pendingSave = postJSON(studioApi+"/projects", {...project, data:snapshot}).then(reply => {
    project.rev = reply.rev;
    const refs = new Map(snapshot.slides.map(s => [s.id, s.media?.ref]));
    for (const s of state.slides) {
      if (reply.media[s.id] && refs.get(s.id) === s.media?.ref) s.media = reply.media[s.id];
    }
    persistBrowser();
    if (!dirty) {
      lastEdit = JSON.stringify(state);
      $("#save-status").textContent = "Sur disque · v" + project.rev;
    }
  }).catch(err => { dirty = true; throw err; }).finally(() => { pendingSave = null; });
  await pendingSave;
  if (dirty) await flushProject();
}

function showDraft(data) {
  state = data;
  $("#folder").value = state.folder || "";
  buildSettings();
  syncHeader();
  renderSlides();
  timeline();
  lastEdit = JSON.stringify(state);
  updateHistory();
  persistBrowser();
}

function travel(from, to) {
  checkpoint();
  if (!from.length) return;
  to.push(lastEdit);
  showDraft(JSON.parse(from.pop()));
  studioChanged();
}

async function openDraft(data, target = {id:newId(), rev:0}, changed = true) {
  clearTimeout(editTimer);
  clearTimeout(diskTimer);
  project = target;
  previousEdits.length = nextEdits.length = 0;
  dirty = changed;
  showDraft(data);
  $("#save-status").textContent = project.rev ? "Sur disque · v" + project.rev : "Nouveau projet";
  $("#result-card").classList.add("hidden");
  showTab("create");
  closeModal();
  if (changed) await flushProject();
}

function action(button, task) {
  button.onclick = async () => {
    button.disabled = true;
    try { await task(); } catch (err) { toast(err.message,true); }
    finally { button.disabled = false; }
  };
}
$("#folder").oninput = e => { state.folder = e.target.value; saveDraft(); };
$("#undo").onclick = () => travel(previousEdits,nextEdits);
$("#redo").onclick = () => travel(nextEdits,previousEdits);
action($("#project-save"), async () => { checkpoint(); dirty = true; await flushProject().catch(saveError); });
action($("#project-new"), async () => {
  await flushProject();
  await openDraft({title:"", slides:[], options:{}, lang:"", hashtags:"", sources:[], hook:"", youtube_title:""}, undefined, false);
});
action($("#project-copy"), async () => {
  if (pendingSave) await pendingSave.catch(saveError);
  if (dirty) {
    try { await flushProject(); }
    catch (err) {
      if (!confirm(err.message+" Créer une copie indépendante du brouillon ?")) return;
    }
  }
  const copy = structuredClone(state);
  copy.title = (copy.title || "Sans titre") + " · copie";
  await openDraft(copy);
});
$("#project-import").onchange = async e => {
  const archive = e.target.files[0];
  e.target.value = "";
  if (!archive) return;
  try {
    const form = new FormData();
    form.append("archive",archive);
    const data = await api(studioApi+"/import",{method:"POST",body:form});
    await flushProject();
    await openDraft(data);
  } catch (err) { toast(err.message,true); }
};

async function dashboard() {
  budget();
  schedules().catch(err=>toast(err.message,true));
  try {
    await flushProject().catch(saveError);
    const [list, info] = await Promise.all([api(studioApi+"/projects"),api("/api/dashboard")]);
    $("#disk-info").textContent = list.length+" projet(s) · "+(info.free/1024**3).toFixed(1)+" Go libres · "+
      META.voices.filter(g=>g.available).map(g=>g.engine).join(", ");
    const labels = {queued:"En attente", running:"En cours", done:"Terminé", error:"Échec"};
    $("#queue").innerHTML = info.jobs.map(j=>`<div class="studio-item"><b>${labels[j.status]} · ${when(j.created)}</b>
        <div class="small">${esc(j.error || j.message)}</div>
        ${j.status==="running" ? `<progress value="${j.progress}" max="1"></progress>` : ""}</div>`).join("") || "Aucune tâche depuis le démarrage.";
    const search = $("#project-search");
    search.oninput = () => {
      const q = search.value.trim().toLowerCase();
      $("#projects").innerHTML = list.filter(p=>(p.title+" "+p.folder).toLowerCase().includes(q)).map(p=>
        `<article class="studio-item"><span class="muted small">${esc(p.folder || "Sans dossier")} · ${when(p.updated)}</span>
        <h3>${esc(p.title || "Sans titre")}${project.id===p.id ? " · actif" : ""}</h3>
        <div class="studio-actions"><span class="small">${p.count} slides · v${p.rev}</span>
        <button class="btn tiny" data-open="${p.id}">Ouvrir</button>
        <button class="btn tiny" data-versions="${p.id}">Versions</button>
        <button class="btn tiny" data-template="${p.id}">Utiliser les réglages</button>
        <a class="btn tiny ghost" href="${studioApi}/projects/${p.id}/export">Exporter ZIP</a></div></article>`).join("") || '<p class="hint">Aucun projet trouvé.</p>';
    };
    search.oninput();
  } catch (err) { toast(err.message,true); }
}
$("#refresh-dashboard").onclick = dashboard;
$("#projects").onclick = async e => {
  const {open,versions,template} = e.target.dataset;
  const id = open || versions || template;
  if (!id) return;
  try {
    await flushProject();
    const url = studioApi+"/projects/"+id;
    const saved = await api(url);
    const target = {id,rev:saved.versions[0].rev};
    if (open) return await openDraft(saved.data,target,false);
    if (template) {
      if (!confirm("Appliquer les réglages vidéo et audio de ce projet au projet actif ?")) return;
      checkpoint();
      state.options = saved.data.options;
      buildSettings();
      saveDraft();
      renderSlides();
      showTab("create");
      return;
    }
    const body = modal('<h3>Versions · '+esc(saved.data.title)+'</h3><p>La restauration crée une nouvelle version.</p>');
    for (const v of saved.versions) {
      const button = document.createElement("button");
      button.className = "btn";
      button.textContent = "Restaurer v"+v.rev+" · "+when(v.updated)+" · "+v.count+" slides";
      body.append(button);
      action(button,async()=>openDraft((await api(url+"?rev="+v.rev)).data,target));
    }
  } catch (err) { toast(err.message,true); }
};

async function openAssets(slide, append=false) {
  try {
    await flushProject();
    const media = await api(studioApi+"/assets");
    const body = modal(`<h3>Médiathèque · ${append ? "Ajouter un média au slide" : slide ? "Remplacer le média" : "Ajouter un slide"}</h3>
      <p>Images et vidéos des projets enregistrés · ${media.length} éléments récents</p>
      <input type="search" placeholder="Filtrer par nom ou crédit"><div class="asset-list"></div>`);
    const search = $("input",body);
    search.oninput = () => {
      const grid = $(".asset-list",body);
      grid.innerHTML = media.map((m,i) => (m.name+" "+m.credit).toLowerCase().includes(search.value.toLowerCase()) ?
        `<button class="btn" data-index="${i}">${m.kind==="image" ? `<img loading="lazy" alt="" src="${esc(m.url)}">` : "▶ Vidéo"}${esc(m.name)}</button>` : "").join("");
      grid.onclick = e => {
        const item = media[e.target.closest("button")?.dataset.index];
        if (!item) return;
        const dest = slide || newSlide();
        if (!slide) state.slides.push(dest);
        if (append) {
          dest.extras = [...(dest.extras||[]),item];
          saveDraft();
          renderSlides();
        } else setSlideImage(dest,item,item.credit);
        closeModal();
        if (!slide) showTab("create");
      };
    };
    search.oninput();
  } catch (err) { toast(err.message,true); }
}
$("#library").onclick = () => openAssets();

function timeline() {
  const bar = $("#timeline");
  let total = state.options.intro ? 4 : 0;
  bar.innerHTML = state.slides.map((s,i) => {
    const duration = estimateSlide(s), start = total;
    total += duration;
    return `<button class="btn" data-index="${i}" style="flex-grow:${duration}" title="${esc(s.title || s.text)}">
      <small>${fmtDur(start)} · ${i+1}</small><b>${esc(s.title || cleanText(s.text) || "Slide "+(i+1))}</b>≈ ${fmtDur(duration)}</button>`;
  }).join("");
  bar.onclick = e => {
    const slide = $$(".slide")[e.target.closest("button")?.dataset.index];
    if (slide) { slide.scrollIntoView({block:"center"}); $(".s-text",slide).focus({preventScroll:true}); }
  };
}

async function previewSlide(index) {
  if (currentJob) return toast("Un rendu est déjà en cours.",true);
  const body = payload();
  body.slides = [body.slides[index]];
  Object.assign(body.options,{preview:true,formats:[body.options.formats[0]],translate:"",languages:[],intro:false,
    outro:false,ai_images:false,cover:"none",hook:false,language_voices:{}});
  if (body.options.mode === "voice" && body.slides[0].text && !body.slides[0].recording && !confirm("Aperçu en langue source. La voix peut consommer des crédits. Continuer ?")) return;
  try {
    const {job} = await postJSON("/api/render",body);
    startJob(job);
  } catch(err) { toast(err.message,true); }
}

function listenText(text,lang,voice) {
  if (!text.trim()) return toast("Ajoute une narration.",true);
  const voices = compatibleVoices(lang);
  if (!voices.length) return toast("Installe une voix compatible dans Réglages.",true);
  const body = modal(`<h3>Comparer les voix · ${esc(LANGS[lang])}</h3><p>${esc(text)}</p>
    <select aria-label="Voix">${voiceChoices(voices)}</select>
    <p class="hint">ElevenLabs peut consommer des crédits.</p>
    <div class="studio-actions"><button class="btn primary">Écouter</button><audio controls id="listen-player"></audio></div>`);
  const select = $("select",body);
  select.firstElementChild.remove();
  select.value = (voices.find(v=>v.name===voice) || voices.find(v=>!v.manual) || voices[0]).name;
  $("button",body).onclick = e => playVoice(select.value,e.target,text);
}

function rewriteSlide(slide) {
  const body = modal(`<h3>Réécrire la narration</h3><p>${esc(slide.text)}</p>
    <select aria-label="Style"><option>Journal télévisé</option><option>Documentaire</option><option>Récit dynamique</option>
    <option>Résumé en deux phrases</option><option>Corrige seulement les fautes</option></select>
    <p class="hint">L’IA reçoit cette narration et peut consommer des crédits. Vérifie les faits avant de remplacer.</p>
    <button class="btn propose">Proposer une version</button>
    <textarea rows="5" aria-label="Proposition"></textarea><button class="btn primary use">Remplacer</button>`);
  action($(".propose",body), async () => {
    const result = await postJSON("/api/rewrite",{text:slide.text,style:$("select",body).value});
    $("textarea",body).value = result.text;
  });
  $(".use",body).onclick = () => {
    const value = $("textarea",body).value.trim();
    if (!value) return toast("La proposition est vide.",true);
    checkpoint();
    slide.text = value;
    saveDraft();
    renderSlides();
    closeModal();
  };
}

function clearFeed() { $("#feed").replaceChildren(); }
$("#topics").addEventListener("click",clearFeed);
$("#news-hours").addEventListener("change",clearFeed);
$("#news-subject").addEventListener("input",clearFeed);
action($("#headlines"), async () => {
  const feed = $("#feed");
  const params = newsSettings(false);
  feed.textContent = "Recherche dans les flux…";
  try {
    const {job} = await postJSON("/api/headlines",params);
    const {result} = await followJob(job);
    if (!feed.textContent) return;
    feed.dataset.token = result.token;
    if (!result.groups.length) {
      feed.textContent = "Aucun article trouvé.";
      return;
    }
    feed.innerHTML = `<div class="studio-actions">
      <button class="btn tiny" type="button">Tout sélectionner</button>
      <span role="status" class="hint"></span></div>
      <p class="hint">Les sujets cochés remplacent le nombre automatique pour ce lancement. Une sélection longue peut augmenter la durée et le coût de production.</p>`;
    const toggle = $("button",feed);
    const updateCount = () => {
      const n = $$("input:checked",feed).length;
      toggle.textContent = n === result.groups.length ? "Tout décocher" : "Tout sélectionner";
      $('[role="status"]',feed).textContent = n ? `${n} / ${result.groups.length} sujets cochés` :
        `${result.groups.length} sujets disponibles · choix automatique`;
    };
    toggle.onclick = () => {
      const select = !!$("input:not(:checked)",feed);
      $$("input",feed).forEach(input => input.checked = select);
      updateCount();
    };
    feed.onchange = updateCount;
    updateCount();
    result.groups.forEach((g,i) => {
      const el = document.createElement("article");
      el.className = "studio-item";
      el.innerHTML = `<label><input type="checkbox" value="${i}"> <b>${esc(g.articles[0].title)}</b></label>
        ${g.used ? '<span class="pill">Déjà traité</span>' : ""}
        <details><summary>${g.articles.length} article(s) · ${esc(g.articles[0].source)}</summary>
        ${g.articles.map((a,i)=>`<p>${i+1}. <a target="_blank" rel="noopener noreferrer" href="${/^https?:\/\//i.test(a.link)?esc(a.link):"#"}">${esc(a.source)} · ${esc(a.title)}</a><br>${esc(a.summary.slice(0,500))}</p>`).join("")}</details>`;
      addSourceReview(el,g.articles);
      feed.append(el);
    });
  } catch(err) { clearFeed(); throw err; }
});

action($("#program-add"), async () => {
  const config = newsSettings(true);
  config.publish = false;
  const hour = $("#program-hour").value;
  if (!confirm(`Générer chaque jour à ${hour} avec ces réglages ? Des crédits IA, images ou voix peuvent être consommés. Aucune publication automatique.`)) return;
  await postJSON("/api/programs",{config,hour});
  showTab("studio");
});

async function schedules() {
  const programs = await api("/api/programs");
  const box = $("#schedules");
  box.innerHTML = "<h2>Programme quotidien</h2>" + (programs.length ? "" : '<p class="hint">Ajoute un programme depuis Actu auto.</p>');
  for (const p of programs) {
    const el = document.createElement("article"), c = p.config;
    el.className = "studio-item";
    el.innerHTML = `<b>${esc(p.hour)} · ${esc(c.subject || c.topic)} · ${esc(c.lang)}</b>
      <p class="small">${esc(p.status)} · ${esc(c.options.formats.join(", "))}</p>
      <div class="studio-actions"><button class="btn tiny" data-op="toggle">${p.enabled?"Suspendre":"Reprendre"}</button>
      ${p.status.startsWith("Erreur")?'<button class="btn tiny" data-op="retry">Réessayer</button>':""}
      <button class="btn tiny ghost" data-op="remove">Retirer</button></div>`;
    for (const button of $$("button",el)) action(button,async()=>{
      if (button.dataset.op==="remove" && !confirm("Retirer ce programme quotidien ?")) return;
      await postJSON("/api/programs/"+p.id+"/"+button.dataset.op,{});
      await schedules();
    });
    box.append(el);
  }
}

function applyDictionary(value, dictionary) {
  const rules = new Map();
  for (const line of dictionary.split("\n").slice(0,50)) {
    const [from,to] = line.split("=").map(v=>v.trim());
    if (from && to) rules.set(from,to);
  }
  if (!rules.size) return value;
  const keys = [...rules.keys()].sort((a,b)=>b.length-a.length).map(k=>k.replace(/[.*+?^${}()|[\]\\]/g,"\\$&"));
  const pattern = new RegExp("(?<![\\p{L}\\p{N}])(?:"+keys.join("|")+")(?![\\p{L}\\p{N}])","gu");
  return value.split(/(\[[^\]]+\])/).map((v,i)=>i%2?v:v.replace(pattern,k=>rules.get(k))).join("");
}

action($("#detect-lang"), async () => {
  const text = cleanText(state.slides.map(s=>s.text).join(" ")).slice(0,4000);
  if (!text) return toast("Ajoute une narration.",true);
  let code;
  if (window.LanguageDetector) {
    const job = new AbortController();
    try {
      const detector = await translationStep(job,30000,()=>LanguageDetector.create({signal:job.signal}));
      try {
        const [top] = await translationStep(job,10000,()=>detector.detect(text,{signal:job.signal}));
        if (top?.confidence>0.7 && LANGS[top.detectedLanguage]) code = top.detectedLanguage;
      } finally { detector.destroy(); }
    } catch { /* Le lexique local reste disponible. */ }
  }
  const words = new Set(text.toLowerCase().match(/\p{L}+/gu));
  const samples = {mg:"ny sy ary dia ho izay amin'ny amin aza ao fa misy ity eto ireo tamin",
    fr:"le la du des et un une dans est pour sur les qui",en:"the a and that for in with are this is from",
    de:"der die das ein und den ist mit auf",es:"el los las una con por que para del",
    pt:"o os uma com que para dos da em",it:"il gli un che una con per della nel"};
  const scores = Object.entries(samples).map(([c,s])=>[c,s.split(" ").filter(w=>words.has(w)).length]).sort((a,b)=>b[1]-a[1]);
  if (scores[0][1]>=3 && scores[0][1]>scores[1][1] && (!code || scores[0][0]==="mg")) code=scores[0][0];
  if (!code) return toast("Langue incertaine. Choisis-la dans la liste.",true);
  if (confirm("Langue probable · "+LANGS[code]+". Utiliser cette langue pour le script ?")) {
    $("#script-lang").value=code;
    $("#script-lang").onchange({target:$("#script-lang")});
  }
});

action($("#batch-translate"), async () => {
  if (!state.slides.length) return toast("Ajoute un slide.",true);
  const source = sourceScript();
  const key = JSON.stringify(source);
  const codes = [state.options.translate,...state.options.languages].filter(c=>c && c!==source.lang && !state.translations?.[c]);
  if (!codes.length) return;
  if (!confirm("Traduire les versions absentes avec l’IA configurée ("+codes.map(c=>LANGS[c]).join(", ")+") ? Des crédits peuvent être consommés.")) return;
  const request = payload();
  const body = modal('<h3>Préparation des versions</h3><p role="status"></p><button class="btn">Annuler</button>');
  const job = new AbortController();
  body.addEventListener("dismiss",()=>job.abort(),{once:true});
  $("button",body).onclick = closeModal;
  const errors = [];
  const waiting = [...codes];
  const active = new Set();
  async function translateNext() {
    while (waiting.length && !job.signal.aborted) {
      const code=waiting.shift();
      active.add(code);
      $('[role="status"]',body).textContent = "Traduction · "+[...active].map(c=>LANGS[c]).join(", ");
      await translateOne(code);
      active.delete(code);
    }
  }
  async function translateOne(code) {
    const step = new AbortController();
    const cancel = () => step.abort();
    job.signal.addEventListener("abort",cancel,{once:true});
    try {
      const script = await translationStep(step,180000,()=>api("/api/translate",{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...request,target:code}),signal:step.signal
      }));
      if (job.signal.aborted) return;
      (state.translations??={})[code] = {key,script,ids:state.slides.map(s=>s.id)};
      saveDraft();
      syncLanguages();
    } catch(err) {
      if (job.signal.aborted) return;
      errors.push(LANGS[code]+" · "+err.message);
    } finally { job.signal.removeEventListener("abort",cancel); }
  }
  // Éviter le chargement simultané de deux grands modèles sur un serveur local.
  const first=META.writers.find(w=>w.enabled && w.available);
  await Promise.all(Array.from({length:first?.kind==="local"?1:2},translateNext));
  if (job.signal.aborted) return;
  $('[role="status"]',body).textContent = errors.join(" / ") || "Versions enregistrées dans le projet. Relis-les avec Éditer.";
  $("button",body).textContent = "Fermer";
});

function budget() {
  const input = $("#voice-rate");
  const chars = state.options.mode==="voice" ? state.slides.reduce((n,s)=>n+(s.recording?0:s.text.length),0) : 0;
  const rate = Number(input.value);
  $("#cost").textContent = chars.toLocaleString("fr-FR")+" caractères à synthétiser dans la langue source. "+
    (input.value && rate>=0 ? "Estimation au tarif saisi · "+(chars*rate/1000).toFixed(2)+". " : "")+
    "Hors cache, traduction, rédaction et images. Les voix locales ne consomment pas de crédits.";
}
$("#voice-rate").oninput = budget;
const seenJobs = new Map();
async function notifyJobs() {
  if (!window.Notification || Notification.permission!=="granted" || localStorage.getItem("actucast.alerts")!=="on") return;
  const {jobs} = await api("/api/dashboard");
  for (const j of jobs) {
    const old = seenJobs.get(j.id);
    if ((old==="running" || old==="queued" || (!old && j.created*1000>performance.timeOrigin)) && ["error","done"].includes(j.status)) {
      new Notification("ActuCast",{body:j.status==="done"?"Tâche terminée":"Échec de la tâche. Consulte le studio.",tag:j.id});
    }
    seenJobs.set(j.id,j.status);
  }
}
action($("#alerts"), async () => {
  if (!window.Notification) return toast("Notifications indisponibles ici.",true);
  const on = localStorage.getItem("actucast.alerts")!=="on";
  if (on && await Notification.requestPermission()!=="granted") return toast("Notifications refusées.",true);
  localStorage.setItem("actucast.alerts",on?"on":"off");
  toast(on?"Notifications activées tant que la page reste ouverte.":"Notifications désactivées.");
});
setInterval(()=>notifyJobs().catch(()=>{}),15000);

function syncBrand() {
  const {logo_asset:logo,music_track:track} = state.options;
  const el = $("#current-logo");
  el.textContent = !logo?"Logo global":logo==="none"?"Sans logo":"";
  if (logo && /^[0-9a-f]{64}\.png$/.test(logo)) {
    const image = new Image();
    image.alt = "Logo du projet";
    image.src = "/media/library/"+logo;
    image.style = "max-width:80px;max-height:36px";
    el.append(image);
  }
  const music = $("#music_track");
  music.replaceChildren(new Option("Automatique",""));
  for (const name of META.music) music.add(new Option(name,name));
  if (track && !META.music.includes(track)) music.add(new Option((state.options.music_asset?"Projet · ":"Absente · ")+track,track));
  music.value = track || "";
}
function setBrand(logo) {
  state.options.logo_asset = logo;
  syncBrand();
  saveDraft();
}
$("#brand-none").onclick = () => setBrand("none");
$("#brand-reset").onclick = () => setBrand("");
$("#brand-logo").onchange = async e => {
  const file = e.target.files[0], current = project;
  e.target.value = "";
  if (!file) return;
  const data = new FormData();
  data.append("logo",file);
  try {
    const logo = await api(studioApi+"/logo",{method:"POST",body:data});
    if (project===current) setBrand(logo.ref.slice(8));
  } catch(err) { toast(err.message,true); }
};
$("#music_track").oninput = async e => {
  const select = e.target, name = select.value, current = state.options;
  select.disabled = true;
  try {
    const asset = name ? (await postJSON(studioApi+"/music",{name})).asset : "";
    if (current!==state.options) return;
    current.music_track = name;
    current.music_asset = asset;
    if (name) current.music = true;
    syncSettings();
    saveDraft();
  } catch(err) { syncBrand(); toast(err.message,true); }
  finally { select.disabled = false; }
};
