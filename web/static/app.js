"use strict";
/* Actucast — interface web (vanilla JS). Le brouillon est sauvegardé dans le navigateur (localStorage). */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const uid = () => Math.random().toString(36).slice(2, 10);
const DRAFT_KEY = "videoauto.draft.v1";

let META = null;
let state = { title: "", hashtags: "", hook: "", youtube_title: "", sources: [], lang: "", slides: [], options: {} };
let currentJob = null;

// ------------------------------------------------------------------ utilitaires
async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  const isJson = (r.headers.get("content-type") || "").includes("json");
  const data = isJson ? await r.json() : null;
  if (!r.ok) throw new Error((data && data.error) || `Erreur ${r.status}`);
  return data;
}
const postJSON = (url, body) => api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

let toastTimer;
function toast(msg, error = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (error ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), 3800);
}

function modal(html) {
  // conteneur neuf à chaque fenêtre : les actions d'une fenêtre précédente ne restent pas attachées
  const old = $("#modal-body"), body = old.cloneNode(false);
  old.dispatchEvent(new Event("dismiss"));
  old.replaceWith(body);
  body.innerHTML = html;
  $(".modal-box").classList.remove("wide");
  $("#modal").classList.remove("hidden");
  return body;
}
function closeModal() {
  $("#modal").classList.add("hidden");
  $(".modal-box").classList.remove("wide");
  $$("#modal-body video, #modal-body audio").forEach(v => {
    v.pause();
    if (v.src.startsWith("blob:")) URL.revokeObjectURL(v.src);
  });
  $("#modal-body").dispatchEvent(new Event("dismiss"));
  $("#modal-body").innerHTML = "";
}
function confirmBox(text, okLabel = "Confirmer") {
  return new Promise((resolve) => {
    const body = modal(`<h3>${esc(text)}</h3><div class="row" style="justify-content:flex-end;margin-top:18px">
      <button class="btn ghost" data-a="no">Annuler</button><button class="btn primary" data-a="yes">${esc(okLabel)}</button></div>`);
    body.addEventListener("click", (e) => {
      const a = e.target.dataset.a;
      if (a) { closeModal(); resolve(a === "yes"); }
    });
  });
}

function saveDraft() {
  studioChanged();
  updateEstimate();
}

function fmtDur(s) {
  s = Math.round(s);
  return s >= 60 ? `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")}` : `${s} s`;
}

function cleanText(t) { return (t || "").replace(/\[[^\]]*\]/g, "").replace(/\s+/g, " ").trim(); }

function estimateSlide(s) {
  const n = cleanText(s.text).length;
  const mode = state.options.mode;
  let d = mode === "voice" ? (n ? n / (14 * (state.options.speed || 1)) + (state.options.slide_tail ?? 0.6) : 3) : Math.max(3, n / (META?.defaults.reading_speed || 15) + 1);
  if (mode === "voice" && s.recording) d = s.recording.duration + (state.options.slide_tail ?? 0.6);
  if (s.duration) d = mode === "voice" && (n || s.recording) ? Math.max(d, +s.duration) : +s.duration;
  return d;
}

const transitionLabel = key => ({
  fade:"Fondu", fadeblack:"Fondu au noir", smoothleft:"Glissé doux à gauche", smoothup:"Glissé vers le haut",
  slideleft:"Glissé à gauche", circleopen:"Ouverture circulaire", wipeleft:"Balayage à gauche",
  zoomin:"Zoom avant", radial:"Balayage radial", dissolve:"Dissolution", hblur:"Flou horizontal",
  smoothright:"Glissé doux à droite", circleclose:"Fermeture circulaire", random:"Aléatoire", none:"Coupe sèche"
})[key] || key;

function updateEstimate() {
  const o = state.options;
  const messages=[];
  if (o.transitions==="none" && state.slides.some(s=>s.transition)) messages.push("Coupe sèche active. Les transitions individuelles sont suspendues.");
  if (o.mode==="voice" && !o.subtitles) messages.push("Sous-titres et karaoké masqués.");
  if (!o.highlights && state.slides.some(s=>s.highlight)) messages.push("Active les mises en avant animées pour afficher les valeurs saisies.");
  if (o.renderer==="hyperframes" && ["fadeblack","smoothright","circleclose","radial","dissolve","hblur"].includes(o.transitions))
    messages.push("Pour cet effet précis, le rendu utilisera FFmpeg.");
  if (o.renderer==="hyperframes" && (o.ticker || state.slides.some(s=>s.graphic || s.extras?.length || (s.transition && o.transitions!=="none"))))
    messages.push("Le bandeau défilant, les médias multiples, les graphiques et les transitions individuelles utilisent FFmpeg.");
  if (o.languages?.length && ["audio","subtitles"].includes(o.language_mode))
    messages.push("Les pistes multilingues utilisent des sous-titres sélectionnables. Pour les styles, titres et karaoké incrustés, choisis des vidéos séparées.");
  if (o.hook && (!o.intro || !o.formats?.includes("9:16") || !state.hook)) messages.push("L’accroche nécessite un texte d’accroche, une intro et le format vertical 9:16.");
  $("#effect-info").textContent=messages.join(" ");
  $("#music_volume").disabled=!o.music;
  for (const id of ["outro_title","outro_subtitle"]) $("#"+id).disabled=!o.outro;
  let total = state.slides.reduce((a, s) => a + estimateSlide(s), 0);
  if (o.intro) total += 4;
  if (o.outro) total += 3.5;
  $("#total-estimate").textContent = state.slides.length
    ? `${state.slides.length} slide${state.slides.length > 1 ? "s" : ""} · durée estimée ≈ ${fmtDur(total)}` : "";
  $$(".slide").forEach((el,i) => {
    const s = state.slides[i];
    if (s) $(".s-est", el).textContent = `≈ ${fmtDur(estimateSlide(s))}`;
  });
}

// ------------------------------------------------------------------ onglets
$$(".tab-btn").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
function showTab(name) {
  $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab-page").forEach((p) => p.classList.toggle("active", p.id === "tab-" + name));
  montage.tab(name);
  if (name==="cut") window.scrollTo(0,0);
  if (name === "studio") dashboard();
  if (name === "history") loadHistory();
  if (name === "settings") loadSettings();
  if (name === "news") buildNews();
}

// ------------------------------------------------------------------ slides
function newSlide(media = null, extra = {}) {
  return { id: uid(), text: "", title: "", duration: "", image_prompt: "", highlight: "", voice: "", image_credit: null, sources: [], cover: false, media, ...extra };
}

function renderSlides() {
  const box = $("#slides");
  if (!state.slides.length) {
    box.innerHTML = `<div class="empty">Aucun slide pour l'instant.<br>Glisse des images ci-dessus, importe un script, ou ajoute un slide texte.</div>`;
    updateEstimate();
    return;
  }
  box.innerHTML = state.slides.map((s, i) => {
    const m = s.media;
    const COVER = { mosaic: "mosaïque des sujets", summary: "sommaire des sujets", first: "image du 1er sujet", ai: "image générée par IA", none: "fond du thème" };
    const isCover = !m && i === 0 && s.cover;
    const thumb = m
      ? (m.kind === "video" ? `<video src="${esc(m.url)}" muted preload="metadata"></video><span class="badge">🎞 vidéo</span>` : `<img src="${esc(m.url)}" alt="">`)
      : isCover ? `<div class="ph cover-ph"><b>Couverture</b><span class="small">${COVER[state.options.cover || "mosaic"]}</span></div>`
      : `<div class="ph">Slide texte<br><span class="small">fond du thème${state.options.ai_images ? "<br>ou image générée" : ""}</span></div>`;
    return `<div class="slide" draggable="true" data-id="${esc(s.id)}">
      <div class="handle" title="Glisser pour déplacer"><span class="num">${i + 1}</span>⋮⋮</div>
      <div class="thumb" title="Cliquer pour ${m ? "remplacer" : "ajouter"} l'image">${thumb}
        <span class="replace btn tiny">${m ? "Remplacer" : "Ajouter"}</span></div>
      <div class="slide-body">
        <div class="slide-top">
          <input class="s-title" placeholder="Titre du slide (optionnel, bandeau animé)" value="${esc(s.title)}">
          <input class="s-dur" type="number" min="1" step="0.5" placeholder="durée s" title="Durée fixe en secondes (optionnel)" value="${esc(s.duration)}">
        </div>
        <textarea class="s-text" placeholder="Texte du slide (lu par la voix, ou affiché à lire)">${esc(s.text)}</textarea>
        <div class="slide-top">
          <input class="s-hl" placeholder="Mise en avant (ex. 67,3 %)" value="${esc(s.highlight)}">
          <button class="btn tiny" data-act="badge">Style</button>
          <input class="s-voice" placeholder="Voix (optionnel)" title="Nom (ou partie du nom) d'une voix pour ce slide" value="${esc(s.voice)}">
        </div>
        ${s.image_credit ? `<span class="muted small">Image : ${esc(s.image_credit)}</span>` : ""}
        ${!m && !isCover ? `<input class="s-prompt" placeholder="Description de l'image (pour la générer ou la chercher)" value="${esc(s.image_prompt)}">` : ""}
        ${!m && i === 0 ? `<label class="toggle small-toggle"><input type="checkbox" class="s-cover" ${s.cover ? "checked" : ""}><span></span>Slide de couverture (style dans Plus de réglages)</label>` : ""}
        <div class="studio-actions">
          <button class="btn tiny ${s.recording?"primary":""}" data-act="record">${s.recording ? "● Ma voix · "+fmtDur(s.recording.duration) : "● Ma voix"}</button>
          <button class="btn tiny" data-act="listen">${s.recording ? "▶ Ma prise" : "▶ Écouter"}</button>
          <button class="btn tiny" data-act="preview">Aperçu du slide</button>
          <button class="btn tiny" data-act="library">Médiathèque</button>
          <button class="btn tiny" data-act="rewrite">Réécrire</button>
        </div>
        ${m ? `<div class="studio-actions">${(s.extras||[]).map((x,j)=>`<button class="btn tiny ghost" data-act="remove-extra" data-index="${j}" title="Retirer ${esc(x.name)}">${j+2} · ${esc(x.name.slice(0,18))} ×</button>`).join("")}
          ${(s.extras||[]).length<5?'<button class="btn tiny ghost" data-act="add-extra">+ Média suivant</button>':""}</div>` : ""}
        <details class="slide-extra"><summary>Transition sortante et infographie</summary>
          <label>Transition vers la suite<select class="s-transition"><option value="">Du projet</option>
          ${META.transitions.map(t=>`<option ${s.transition===t?"selected":""} value="${esc(t)}">${esc(transitionLabel(t))}</option>`).join("")}</select></label>
          <label>Barres animées ou repère sur une carte importée<textarea class="s-graphic" maxlength="350" placeholder="Nord=24&#10;Sud=16">${esc(s.graphic)}</textarea></label>
          <div class="hint">Jusqu’à 5 barres. Pour un repère, indique la position en % du cadre, par exemple @50,45 Antananarivo. La transition apparaît au début du clip suivant.</div>
        </details>
        <div class="slide-foot">
          <span class="muted small s-est"></span><span class="spacer"></span>
          ${!isCover ? `<button class="btn tiny ghost" data-act="isearch" title="Images libres de droits (Wikimedia, Openverse) et images des articles cités">Chercher une image</button>
          <button class="btn tiny ghost" data-act="igen" title="Générer une image à partir de la description (Réglages → Images)">Générer</button>` : ""}
          ${m ? `<button class="btn tiny ghost" data-act="unmedia" title="Retirer l'image">Sans image</button>` : ""}
          <button class="btn tiny ghost" data-act="up" title="Monter">↑</button>
          <button class="btn tiny ghost" data-act="down" title="Descendre">↓</button>
          <button class="btn tiny ghost" data-act="dup" title="Dupliquer">⧉</button>
          <button class="btn tiny ghost danger" data-act="del" title="Supprimer">✕</button>
        </div>
      </div></div>`;
  }).join("");
  updateEstimate();
}

function slideOf(el) {
  const card = el.closest(".slide");
  return card && state.slides.find((s) => s.id === card.dataset.id);
}

$("#slides").addEventListener("input", (e) => {
  const s = slideOf(e.target);
  if (!s) return;
  if (e.target.classList.contains("s-transition")) {
    s.transition = e.target.value;
    if (s.transition && state.options.transitions==="none") {
      state.options.transitions="random";
      syncSettings();
      toast("Transitions activées pour le projet.");
    }
  }
  if (e.target.classList.contains("s-graphic")) s.graphic = e.target.value;
  if (e.target.classList.contains("s-text")) s.text = e.target.value;
  if (e.target.classList.contains("s-title")) s.title = e.target.value;
  if (e.target.classList.contains("s-dur")) s.duration = e.target.value;
  if (e.target.classList.contains("s-prompt")) s.image_prompt = e.target.value;
  if (e.target.classList.contains("s-hl")) {
    s.highlight = e.target.value;
    if (s.highlight && !state.options.highlights) {
      state.options.highlights=true;
      $("#highlights").checked=true;
    }
  }
  if (e.target.classList.contains("s-voice")) s.voice = e.target.value;
  if (e.target.classList.contains("s-cover")) { s.cover = e.target.checked; saveDraft(); return renderSlides(); }
  saveDraft();
});

$("#slides").addEventListener("click", async (e) => {
  const s = slideOf(e.target);
  if (!s) return;
  const i = state.slides.indexOf(s);
  const act = e.target.dataset.act;
  if (e.target.closest(".thumb")) return pickFileFor(s);
  if (!act) return;
  if (act === "record") return recordNarration(s);
  if (act === "listen" && s.recording) {
    const body = modal("<h3>Ma voix</h3><audio controls autoplay></audio>");
    $("audio",body).src = s.recording.url;
    return;
  }
  if (act === "listen") return listenText(s.text, state.lang || "fr", s.voice || state.options.voice);
  if (act === "badge") return textSettings(s,true);
  if (act === "preview") return previewSlide(i);
  if (act === "library") return openAssets(s);
  if (act === "rewrite") return rewriteSlide(s);
  if (act === "del") state.slides.splice(i, 1);
  if (act === "dup") state.slides.splice(i + 1, 0, { ...s, id: uid() });
  if (act === "up" && i > 0) [state.slides[i - 1], state.slides[i]] = [state.slides[i], state.slides[i - 1]];
  if (act === "down" && i < state.slides.length - 1) [state.slides[i + 1], state.slides[i]] = [state.slides[i], state.slides[i + 1]];
  if (act === "unmedia") { s.media = s.extras?.[0] || null; s.image_credit = s.media?.credit || null; s.extras = s.extras?.slice(1) || []; }
  if (act === "add-extra") return openAssets(s,true);
  if (act === "remove-extra") s.extras = s.extras.filter((_,i)=>i!==Number(e.target.dataset.index));
  if (act === "isearch") return openImageSearch(s);
  if (act === "igen") return openImageGen(s);
  saveDraft();
  renderSlides();
});

// ------------------------------------------------------------------ images d'un slide : chercher / générer
function setSlideImage(s, media, credit) {
  s.media = media;
  s.image_credit = credit || null;
  s.cover = false;
  saveDraft();
  renderSlides();
}

function openImageSearch(s) {
  const body = modal(`<h3>Chercher une image</h3>
    <p class="muted small">Images libres de droits (Wikimedia Commons, Openverse : usage commercial permis) et images des articles cités par ce slide. L'auteur et la licence sont ajoutés au crédit.</p>
    <div class="row"><input id="is-q" placeholder="Mots-clés, en anglais de préférence"><button class="btn" id="is-go">Chercher</button>
      <button class="btn ghost" id="is-ai" title="L'IA rédactrice active propose les mots-clés">Mots-clés par l'IA</button></div>
    <div id="is-res" class="img-grid"><p class="muted">Recherche…</p></div>`);
  $(".modal-box").classList.add("wide");
  const slide = { title: s.title, text: s.text, image_prompt: s.image_prompt };
  const run = async (opts = {}) => {
    const res = $("#is-res", body);
    res.innerHTML = `<p class="muted">${opts.ai ? "L'IA choisit les mots-clés, puis recherche…" : "Recherche…"}</p>`;
    try {
      const r = await postJSON("/api/images/search", { query: $("#is-q", body).value, slide, sources: s.sources || [], ...opts });
      $("#is-q", body).value = r.query;
      res.innerHTML = r.results.length ? r.results.map((x, k) => `<button class="img-pick" data-k="${k}" title="${esc(x.title)}">
          <img src="${esc(x.thumb)}" alt="" loading="lazy" referrerpolicy="no-referrer">
          <span class="small">${esc(x.source)}${x.license ? ` · ${esc(x.license)}` : ""}</span></button>`).join("")
        : `<p class="muted">Aucune image pour « ${esc(r.query)} ». Essaie d'autres mots, plus concrets, en anglais.</p>`;
      if (r.errors.length) res.insertAdjacentHTML("beforeend", `<p class="muted small full">Indisponible pour l'instant : ${esc(r.errors.join(" ; "))}</p>`);
      res.onclick = async (e) => {
        const b = e.target.closest(".img-pick");
        if (!b) return;
        b.classList.add("busy");
        try {
          const p = await postJSON("/api/images/pick", r.results[+b.dataset.k]);
          setSlideImage(s, p.media, p.credit);
          closeModal();
          toast("✓ Image ajoutée au slide");
        } catch (err) { b.classList.remove("busy"); toast(err.message, true); }
      };
    } catch (err) { res.innerHTML = `<p class="muted">${esc(err.message)}</p>`; }
  };
  $("#is-go", body).onclick = () => run();
  $("#is-q", body).onkeydown = (e) => { if (e.key === "Enter") run(); };
  $("#is-ai", body).onclick = () => run({ ai: true });
  run();
}

function openImageGen(s) {
  const provs = (META.image_gen || []).filter((w) => w.enabled && w.available);
  const body = modal(`<h3>Générer une image</h3>
    <div class="field"><label>Description (en anglais, c'est mieux compris)</label>
      <textarea id="ig-p" rows="3" placeholder="Vide : faite à partir du titre et du texte du slide">${esc(s.image_prompt)}</textarea></div>
    <div class="row wrap"><select id="ig-prov"><option value="">Premier fournisseur prêt</option>${provs.map((w) => `<option value="${w.name}">${esc(w.label)}</option>`).join("")}</select>
      <button class="btn primary" id="ig-go">Générer</button></div>
    <p class="muted small" id="ig-msg">${provs.length ? esc(provs[0].cost) : "Aucun fournisseur d'images prêt : voir Réglages → Images."}</p>
    <div id="ig-out"></div>`);
  let seed = 0;
  $("#ig-prov", body).onchange = (e) => { const w = provs.find((x) => x.name === e.target.value) || provs[0]; if (w) $("#ig-msg", body).textContent = w.cost; };
  $("#ig-go", body).onclick = async () => {
    const btn = $("#ig-go", body);
    btn.disabled = true;
    $("#ig-out", body).innerHTML = `<p class="muted">Génération en cours… (jusqu'à une minute avec l'offre gratuite)</p>`;
    try {
      const r = await postJSON("/api/images/generate", { prompt: $("#ig-p", body).value, slide: { title: s.title, text: s.text },
        provider: $("#ig-prov", body).value, seed: seed || undefined });
      $("#ig-out", body).innerHTML = `<img class="ig-img" src="${r.media.url}" alt="">
        <div class="row end"><button class="btn ghost" id="ig-again">Une autre</button><button class="btn primary" id="ig-keep">Garder cette image</button></div>`;
      $("#ig-keep", body).onclick = () => {
        if (!$("#ig-p", body).value.trim()) s.image_prompt = r.prompt;
        setSlideImage(s, r.media, r.credit); closeModal(); toast("✓ Image ajoutée au slide");
      };
      $("#ig-again", body).onclick = () => { seed = Math.floor(Math.random() * 1e6) + 1; $("#ig-go", body).click(); };
    } catch (err) { $("#ig-out", body).innerHTML = `<p class="muted">${esc(err.message)}</p>`; }
    btn.disabled = false;
  };
}

function pickFileFor(slide) {
  const inp = document.createElement("input");
  inp.type = "file";
  inp.accept = "image/*,video/*,.gif";
  inp.onchange = async () => {
    if (!inp.files.length) return;
    const [m] = await uploadFiles(inp.files);
    if (m) { slide.media = m; slide.image_credit = null; saveDraft(); renderSlides(); }
  };
  inp.click();
}

// réordonner par glisser-déposer
let dragId = null;
$("#slides").addEventListener("dragstart", (e) => {
  const card = e.target.closest(".slide");
  if (!card || ["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName) && card.contains(document.activeElement)) return;
  dragId = card.dataset.id;
  card.classList.add("dragging");
  e.dataTransfer.effectAllowed = "move";
});
$("#slides").addEventListener("dragend", () => {
  dragId = null;
  $$(".slide").forEach((c) => c.classList.remove("dragging", "drop-before", "drop-after", "file-over"));
});
$("#slides").addEventListener("dragover", (e) => {
  const card = e.target.closest(".slide");
  if (!card) return;
  e.preventDefault();
  $$(".slide").forEach((c) => c.classList.remove("drop-before", "drop-after", "file-over"));
  if (!dragId) { card.classList.add("file-over"); return; }   // fichier glissé sur une carte = remplacer l'image
  const r = card.getBoundingClientRect();
  card.classList.add(e.clientY < r.top + r.height / 2 ? "drop-before" : "drop-after");
});
$("#slides").addEventListener("drop", async (e) => {
  const card = e.target.closest(".slide");
  if (!card) return;
  e.preventDefault();
  e.stopPropagation();
  if (!dragId && e.dataTransfer.files.length) {
    const s = state.slides.find((x) => x.id === card.dataset.id);
    const [m] = await uploadFiles(e.dataTransfer.files);
    if (m && s) { s.media = m; saveDraft(); renderSlides(); }
    return;
  }
  const from = state.slides.findIndex((s) => s.id === dragId);
  const moved = state.slides.splice(from, 1)[0];
  let to = state.slides.findIndex((s) => s.id === card.dataset.id);
  if (card.classList.contains("drop-after")) to += 1;
  state.slides.splice(to, 0, moved);
  saveDraft();
  renderSlides();
});

// ------------------------------------------------------------------ envoi de fichiers
async function uploadFiles(files) {
  const fd = new FormData();
  [...files].forEach((f) => fd.append("files", f));
  toast(`Envoi de ${files.length} fichier${files.length > 1 ? "s" : ""}…`);
  try {
    const res = await api("/api/upload", { method: "POST", body: fd });
    if (!res.length) toast("Aucun fichier image/vidéo reconnu", true);
    else toast("✓ Ajouté");
    return res;
  } catch (err) { toast(err.message, true); return []; }
}

const dz = $("#dropzone");
dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("over"); });
dz.addEventListener("dragleave", () => dz.classList.remove("over"));
dz.addEventListener("drop", async (e) => {
  e.preventDefault();
  dz.classList.remove("over");
  addMedia(await uploadFiles(e.dataTransfer.files));
});
$("#file-input").addEventListener("change", async (e) => {
  addMedia(await uploadFiles(e.target.files));
  e.target.value = "";
});
function addMedia(list) {
  const sorted = [...list].sort((a, b) => a.name.localeCompare(b.name, "fr", { numeric: true }));
  sorted.forEach((m) => state.slides.push(newSlide(m)));
  saveDraft();
  renderSlides();
}
$("#btn-add-text").addEventListener("click", () => {
  state.slides.push(newSlide());
  saveDraft();
  renderSlides();
  $$(".s-text").at(-1)?.focus();
});

// ------------------------------------------------------------------ import
function applyImport(data, replace = true) {
  const slides = data.slides.map((s) => newSlide(s.media, {
    text: s.text || "", title: s.title || "", duration: s.duration || "", image_prompt: s.image_prompt || "",
    motion:s.motion || "", extras:s.extras || [], recording:s.recording || null, graphic:s.graphic || "", transition:s.transition || "", highlight: s.highlight || "", voice: s.voice || "", image_credit: s.image_credit || null, sources: s.sources || [], cover: !!s.cover && !s.media }));
  state.slides = replace ? slides : state.slides.concat(slides);
  if (data.title) state.title = data.title;
  if (data.hashtags?.length) state.hashtags = data.hashtags.join(" ");
  if (replace) Object.assign(state, { translations: {}, description: "", hook: "", youtube_title: "", sources: [], lang: "" });
  for (const k of ["hook", "youtube_title", "lang", "description"]) if (data[k]) state[k] = data[k];
  if (data.sources?.length) state.sources = data.sources;
  syncHeader();
  syncLanguages();
  saveDraft();
  renderSlides();
  let msg = `✓ ${slides.length} slides importés`;
  if (data.missing?.length) msg += ` — ${data.missing.length} image(s) introuvable(s)`;
  toast(msg, !!data.missing?.length);
}
async function askReplace() {
  return !state.slides.length || confirmBox("Remplacer les slides actuels ?", "Remplacer");
}
$("#btn-load-script").addEventListener("click", async () => {
  if (!(await askReplace())) return;
  try { applyImport(await api("/api/project-script")); } catch (e) { toast(e.message, true); }
});
$("#import-file").addEventListener("change", async (e) => {
  const f = e.target.files[0];
  e.target.value = "";
  if (!f || !(await askReplace())) return;
  const fd = new FormData();
  fd.append("file", f);
  try { applyImport(await api("/api/import", { method: "POST", body: fd })); } catch (err) { toast(err.message, true); }
});
$("#btn-paste").addEventListener("click", () => {
  const body = modal(`<h3>Coller un texte</h3>
    <p class="muted small">Un <b>script.json</b>, ou du texte simple : un paragraphe par slide (séparés par une ligne vide).
    Optionnel : <code># Titre de la vidéo</code> en 1re ligne, <code>## Titre du slide</code> avant un paragraphe.</p>
    <textarea id="paste-area" style="min-height:260px" placeholder="# Mon titre&#10;&#10;## Sujet 1&#10;Premier paragraphe…&#10;&#10;Deuxième paragraphe…"></textarea>
    <div class="row" style="justify-content:flex-end;margin-top:12px">
      <button class="btn ghost" data-a="add">Ajouter à la suite</button><button class="btn primary" data-a="replace">Remplacer les slides</button></div>`);
  body.addEventListener("click", async (e) => {
    const a = e.target.dataset.a;
    if (!a) return;
    const fd = new FormData();
    fd.append("text", $("#paste-area").value);
    try { const data = await api("/api/import", { method: "POST", body: fd }); closeModal(); applyImport(data, a === "replace"); }
    catch (err) { toast(err.message, true); }
  });
});
$("#btn-clear").addEventListener("click", async () => {
  if (!state.slides.length || !(await confirmBox("Vider tous les slides ?", "Vider"))) return;
  state.slides = [];
  Object.assign(state, { translations: {}, title: "", description: "", hook: "", youtube_title: "", sources: [], lang: "" });
  syncHeader();
  syncLanguages();
  saveDraft();
  renderSlides();
});

// ------------------------------------------------------------------ réglages de la vidéo
const BOOL_OPTS = ["karaoke", "subtitles", "music", "intro", "outro", "slide_titles", "ken_burns", "progress_bar", "ai_images", "highlights", "hook"];

function syncHeader() {
  $("#video-title").value = state.title || "";
  $("#hashtags").value = state.hashtags || "";
  $("#video-hook").value = state.hook || "";
  $("#video-yt-title").value = state.youtube_title || "";
  const src = state.sources || [];
  $("#sources-box").innerHTML = src.length ? `<b>Sources (ajoutées à la description) :</b><br>` +
    src.map((x) => `• ${esc(x.source || "")} — <a href="${/^https?:\/\//i.test(x.url) ? esc(x.url) : "#"}" target="_blank" rel="noopener">${esc(x.title || x.url)}</a>`).join("<br>") : "";
  if (state.hook || src.length) $("#extra-head").open = true;
}
$("#video-title").addEventListener("input", (e) => { state.title = e.target.value; saveDraft(); });
$("#video-hook").addEventListener("input", (e) => { state.hook = e.target.value; saveDraft(); });
$("#video-yt-title").addEventListener("input", (e) => { state.youtube_title = e.target.value; saveDraft(); });
$("#hashtags").addEventListener("input", (e) => { state.hashtags = e.target.value; saveDraft(); });

const LANGS = {fr: "Français", en: "Anglais", es: "Espagnol", de: "Allemand", it: "Italien", pt: "Portugais", mg: "Malgache"};
function compatibleVoices(code) {
  return META.voices.filter(g => g.available).flatMap(g => g.voices)
    .filter(v => v.ready && v.enabled && (v.lang === code || (v.lang === "multi" && ["fr","en","es","de","pt","it"].includes(code))));
}
function voiceChoices(available) {
  const automatic = available.some(v => !v.manual);
  const hint = automatic ? "Automatique" : available.length ? "Choisis une voix" : "Aucune voix disponible";
  return `<option value="">${hint}</option>` + available.map(v =>
    `<option value="${esc(v.name)}">${esc(v.name)}${v.restricted ? " · non commercial" : v.manual ? " · choix manuel" : ""}</option>`).join("");
}
function languageList(codes) {
  return codes.map(code => `<option value="${esc(code)}">${esc(LANGS[code] || code)}</option>`).join("");
}

function sourceScript() {
  const {title, hook, description, youtube_title, hashtags, slides, lang} = payload();
  return {lang: lang || "fr", title: title || META.defaults.title, hook, description, youtube_title,
    hashtags: (hashtags || "").split(/[ ,]+/).filter(Boolean),
    outro_title: state.options.outro_title, outro_subtitle: state.options.outro_subtitle,
    slides: slides.map(({title, text, highlight}) => ({title, text, highlight}))};
}

// Certains navigateurs laissent une promesse en attente même après annulation.
function translationStep(job, ms, task) {
  const {signal} = job;
  signal.throwIfAborted();
  return new Promise((resolve, reject) => {
    const stop = () => { clearTimeout(timer); reject(signal.reason); };
    const timer = setTimeout(() => job.abort(Error("Délai dépassé. Réessaie ou change de moteur.")), ms);
    signal.addEventListener("abort", stop, {once:true});
    Promise.resolve().then(task).then(resolve, reject).finally(() => {
      clearTimeout(timer);
      signal.removeEventListener("abort", stop);
    });
  });
}

async function browserTranslation(pair, rows, job, report) {
  const {signal} = job;
  if (!window.Translator?.create) throw Error("Ce navigateur ne propose pas la traduction locale ici. Choisis l’IA ou saisis le texte.");
  report("Vérification des langues…");
  const availability = window.Translator.availability
    ? await translationStep(job, 10000, () => window.Translator.availability(pair)) : "unknown";
  if (availability === "unavailable") {
    throw Error(`Traduction locale indisponible pour ${LANGS[pair.sourceLanguage]} → ${LANGS[pair.targetLanguage]}. Choisis l’IA ou saisis le texte.`);
  }
  report(availability.startsWith("download") ? "Téléchargement du modèle…" : "Préparation du traducteur…");
  const translator = await translationStep(job, 120000, async () => {
    const instance = await window.Translator.create({...pair, signal, monitor(m) {
      m.addEventListener("downloadprogress", e => {
        if (!signal.aborted) report(`Téléchargement du modèle · ${Math.round(100 * e.loaded)} %`);
      }, {signal});
    }});
    if (signal.aborted) instance.destroy?.();
    return instance;
  });
  try {
    for (const [i, row] of rows.entries()) {
      signal.throwIfAborted();
      report(`Traduction ${i+1}/${rows.length} · ${row.label}`);
      const parts = row.source.split(/(\[[^\]]+\]|\n)/g);
      for (let j = 0; j < parts.length; j += 2) {
        const text = parts[j].trim();
        if (!text) continue;
        const result = await translationStep(job, 30000, () => translator.translate(text, {signal}));
        signal.throwIfAborted();
        if (!result?.trim()) throw Error("Le navigateur a renvoyé un texte vide.");
        parts[j] = parts[j].replace(text, () => result.trim());
      }
      row.write(parts.join(""));
    }
  } finally {
    translator.destroy?.();
  }
}

function editTranslation(code) {
  const src = sourceScript();
  if (!src.slides.length) return toast("Ajoute un slide avant de traduire.", true);
  const key = JSON.stringify(src);
  const saved = state.translations?.[code];
  const oldSource = saved ? JSON.parse(saved.key) : null;
  const version = structuredClone(src);
  version.hashtags = saved?.script.hashtags ?? src.hashtags;
  const body = modal(`<form class="translation">
    <header>
      <h3>Script · ${esc(LANGS[src.lang])} → ${esc(LANGS[code])}</h3>
      <div class="row">
        <select aria-label="Moteur de traduction">
          <option value="local">Navigateur · gratuit</option>
          <option value="ai">IA configurée · crédits possibles</option>
        </select>
        <button type="button" class="btn primary all">Tout traduire</button>
        <button type="button" class="btn changed">Champs modifiés</button>
        <button type="button" class="btn stop hidden">Annuler</button>
      </div>
      <details><summary>Lexique · ${esc(LANGS[code])}</summary><textarea class="dictionary" maxlength="2000" rows="2" placeholder="Un remplacement par ligne, par exemple Tananarive=Antananarivo"></textarea>
        <p class="hint">Appliqué aux nouvelles traductions. Enregistre la version pour conserver le lexique.</p></details>
      <div role="status"></div>
    </header>
    <div class="translation-fields"></div>
    <footer class="row"><span class="hint">Les champs non traduits restent dans la langue source.</span>
      <button class="btn primary">Enregistrer cette version</button></footer>
  </form>`);
  const form = $("form", body), status = $('[role="status"]', body);
  const engine = $("select", form), stop = $(".stop", form);
  const dictionary = $(".dictionary",form);
  dictionary.value = saved?.dictionary || "";
  const rows = [];
  let active;
  function report(message, error = false) {
    status.textContent = message;
    status.classList.toggle("error", error);
  }
  function help() {
    report(engine.value === "local" ? "Le navigateur peut télécharger un modèle au premier usage."
      : "L’IA reçoit les champs sélectionnés et peut consommer des crédits.");
  }
  api("/api/local-models").then(models => {
    for (const model of models) engine.add(new Option("Ollama · " + model, "ollama:" + model));
    if (!models.length) engine.add(new Option("Ollama · serveur à démarrer", "offline"));
  }).catch(() => {});
  engine.onchange = () => {
    if (engine.value === "offline") return report("Lance Ollama avec un modèle installé puis rouvre la traduction.",true);
    if (engine.value.startsWith("ollama:")) return report("Modèle Ollama sur cet ordinateur. Vérifie le sens et les noms, surtout en malgache.");
    help();
  };
  help();
  if (saved && saved.key !== key) report("Le script source a changé. Vérifie chaque slide avant d’enregistrer.", true);

  function section(title, labels, index) {
    const slide = index !== undefined;
    const original = slide ? src.slides[index] : src;
    const target = slide ? version.slides[index] : version;
    const priorIndex = saved?.ids ? saved.ids.indexOf(state.slides[index]?.id) : index;
    const previous = slide ? saved?.script.slides[priorIndex] : saved?.script;
    const before = slide ? oldSource?.slides[priorIndex] : oldSource;
    const group = document.createElement("section");
    group.innerHTML = `<div class="row"><strong>${esc(title)}</strong>
      <button type="button" class="btn tiny">Traduire la section</button></div>`;
    $(".translation-fields", form).append(group);
    const selected = [];
    for (const [name, label] of Object.entries(labels)) {
      const source = original[name] || "";
      const el = document.createElement("div");
      el.className = "translation-field";
      el.innerHTML = `<div><b>${label}</b><div class="original"></div></div>
        <textarea aria-label="${esc(title)} · ${label} · ${esc(LANGS[code])}" rows="${name === "text" ? 3 : 1}"></textarea>`;
      group.append(el);
      const input = $("textarea", el);
      input.value = target[name] = previous?.[name] ?? source;
      input.oninput = () => { target[name] = input.value.trim(); };
      input.required = Boolean(source.trim());
      const display = $(".original", el);
      if (!input.required) {
        display.textContent = "Source vide";
        input.placeholder = "Facultatif";
        continue;
      }
      const changed = Boolean(saved && source !== before?.[name]);
      const flag = document.createElement("small");
      flag.textContent = changed ? " · À revoir" : (input.value === source ? " · Source" : " · Traduit");
      $("b",el).append(flag);
      input.addEventListener("input", () => { flag.textContent = " · Modifié"; });
      const listen = document.createElement("button");
      listen.className = "btn tiny ghost";
      listen.type = "button";
      listen.textContent = "▶ Écouter";
      listen.onclick = () => {
        const voice = state.options.language_voices?.[code] || compatibleVoices(code).find(v=>!v.manual)?.name;
        if (!voice) return report("Choisis une voix compatible pour cette langue.",true);
        if (META.voices.find(g=>g.engine==="elevenlabs")?.voices.some(v=>v.name===voice) && !confirm("Écouter avec ElevenLabs peut utiliser des crédits. Continuer ?")) return;
        playVoice(voice,listen,input.value);
      };
      $("b",el).after(listen);
      const row = {source, changed, name, label:title + " · " + label, index, input,
        write(value) {
          input.value = applyDictionary(value,dictionary.value);
          input.oninput();
          flag.textContent = input.value.trim() === source.trim() ? " · Identique" : " · Traduit";
        }};
      selected.push(row);
      rows.push(row);
      const lines = source.split("\n");
      lines.forEach((line, n) => {
        const lineEl = document.createElement("div");
        lineEl.textContent = line;
        display.append(lineEl);
        if (!line.trim()) return;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "btn tiny ghost";
        button.textContent = lines.length === 1 ? "Traduire" : "Traduire la ligne " + (n+1);
        lineEl.append(button);
        button.onclick = () => {
          if (lines.length === 1) return fill([row]);
          const values = input.value.split("\n");
          if (values.length !== lines.length) return report("Rétablis le même nombre de lignes que la source ou traduis la section.", true);
          fill([{...row, source:line, current:values[n], write(value) {
            values[n] = applyDictionary(value.replace(/\n/g, " "),dictionary.value);
            input.value = values.join("\n");
            input.oninput();
            flag.textContent = " · Ligne traduite";
          }}]);
        };
      });
    }
    const button = $("button", group);
    button.classList.toggle("hidden", !selected.length);
    button.onclick = () => fill(selected);
  }
  section("Présentation", {title:"Titre", hook:"Accroche", youtube_title:"Titre YouTube", description:"Description"});
  src.slides.forEach((_, i) => section(`Slide ${i+1}`, {title:"Titre", text:"Narration", highlight:"Mise en avant"}, i));
  section("Fin", {outro_title:"Titre", outro_subtitle:"Sous-titre"});

  function cancel() { active?.abort(Error("Traduction annulée.")); }
  stop.onclick = cancel;
  body.addEventListener("dismiss", cancel, {once:true});
  $(".all", form).onclick = () => fill(rows);
  const changed = rows.filter(r=>r.changed);
  $(".changed",form).classList.toggle("hidden", !changed.length);
  $(".changed",form).onclick = () => fill(changed);
  async function fill(selected) {
    if (active || !selected.length) return;
    if (engine.value === "offline") return engine.onchange();
    const all = selected === rows;
    if (selected.some(r => (r.current ?? r.input.value) !== r.source) &&
        !window.confirm("Remplacer les modifications dans les textes sélectionnés ?")) return;
    const job = active = new AbortController();
    const controls = $$("button:not(.stop), textarea, select", form);
    controls.forEach(el => el.disabled = true);
    stop.classList.remove("hidden");
    try {
      if (engine.value === "local") {
        await browserTranslation({sourceLanguage:src.lang, targetLanguage:code}, selected, job, report);
        if (all) version.hashtags = src.hashtags;
      } else {
        const local = engine.value.startsWith("ollama:");
        const full = all && !local;
        const groups = new Map();
        for (const row of selected) {
          const key = full ? "all" : row.index ?? "meta";
          if (!groups.has(key)) groups.set(key, []);
          groups.get(key).push(row);
        }
        let n = 0;
        for (const group of groups.values()) {
          report(`Traduction par ${local ? "Ollama" : "l’IA"} · ${++n}/${groups.size}`);
          const request = full ? {...payload(), target:code} : {lang:src.lang, target:code,
            fields:Object.fromEntries(group.map(r => [r.name, r.source]))};
          if (local) request.local_model = engine.value.slice(7);
          const data = await translationStep(job, 180000, () => api("/api/translate", {
            method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(request), signal:job.signal
          }));
          job.signal.throwIfAborted();
          const values = group.map(r => full && r.index !== undefined ? data.slides[r.index][r.name] : data[r.name]);
          if (values.some(v => !v?.trim())) throw Error("Traduction incomplète.");
          group.forEach((r,i) => r.write(values[i]));
          if (full) version.hashtags = data.hashtags ?? src.hashtags;
        }
      }
      report("Traduction terminée. Relis le texte puis enregistre la version.");
    } catch (err) {
      report(err.message || "La traduction a échoué. Réessaie ou change de moteur.", true);
    } finally {
      active = null;
      controls.forEach(el => el.disabled = false);
      stop.classList.add("hidden");
    }
  }
  form.onsubmit = e => {
    e.preventDefault();
    if (active) return;
    for (const {input} of rows) {
      if (input.value.trim()) continue;
      input.focus();
      report("Complète les champs qui contiennent du texte dans le script source.", true);
      return;
    }
    (state.translations ??= {})[code] = {key, dictionary:dictionary.value, script:version, ids:state.slides.map(s=>s.id)};
    saveDraft();
    closeModal();
    syncLanguages();
    toast("Version enregistrée dans le brouillon.");
  };
}

function languageOptions(root, source, opts, history = false) {
  const main = opts.translate || source;
  const codes = Object.keys(LANGS).filter(code => code !== main);
  const extra = codes.filter(code => opts.languages?.includes(code));
  const mode = opts.language_mode || "separate";
  const read = opts.mode === "read";
  root.innerHTML = `<div class="field"><label>Langues supplémentaires</label>
    <select class="add-language" aria-label="Ajouter une langue"></select>
    <div class="chips selected-languages"></div></div>
    <div class="chips edit-languages"></div>
    <div class="field ${extra.length ? "" : "hidden"}"><label>Sortie</label>
      <select aria-label="Sortie multilingue">
        <option value="separate">Une vidéo par langue</option>
        ${read ? "" : '<option value="audio">Un MP4 · voix et sous-titres</option>'}
        <option value="subtitles">Un MP4 · sous-titres multilingues</option>
      </select></div>
    <div class="voice-alerts"></div><div class="track-voices"></div><p class="hint"></p>`;
  const select = $("select[aria-label='Sortie multilingue']", root);
  select.value = read && mode === "audio" ? "subtitles" : mode;
  function refresh() {
    const langs = extra;
    const add = $(".add-language", root);
    add.innerHTML = '<option value="">+ Ajouter une langue</option>' + languageList(codes.filter(c => !langs.includes(c)));
    add.onchange = () => {
      if (add.value) langs.push(add.value);
      refresh();
      if (!history) saveDraft();
    };
    $(".selected-languages", root).innerHTML = langs.map(c => `<button type="button" class="active" data-lang="${c}">${esc(LANGS[c])} ×</button>`).join("");
    if (!history) $(".edit-languages", root).innerHTML = [main,...langs].filter(c => c !== source).map(c =>
      `<button type="button" data-edit="${esc(c)}">${state.translations?.[c] ? "✓ " : ""}Éditer · ${esc(LANGS[c])}</button>`).join("");
    if (!history) $("#batch-translate").classList.toggle("hidden",![main,...langs].some(c=>c!==source && !state.translations?.[c]));
    opts.languages = langs;
    opts.language_mode = select.value;
    select.parentElement.classList.toggle("hidden", !langs.length);
    const multi = langs.length && select.value !== "separate";
    const count = (multi ? 1 : langs.length + 1) * opts.formats.length;
    const voices = $(".track-voices", root);
    const spoken = read ? [] : [main, ...(select.value === "subtitles" ? [] : langs)];
    if (!history) $("#voice-field").classList.toggle("hidden", !spoken.includes(source));
    const previous = opts.language_voices || {};
    opts.language_voices = {};
    voices.replaceChildren();
    const alerts = $(".voice-alerts", root);
    alerts.replaceChildren();
    for (const code of spoken) {
      const available = compatibleVoices(code);
      if (!available.some(v => !v.manual) && !(code===source && !history && state.slides.length && state.slides.every(s=>s.recording || s.voice || !cleanText(s.text)))) {
        const btn = document.createElement("button");
        btn.className = "btn tiny ghost voice-needed";
        btn.textContent = available.length ? `${langLabel(code)} · choix manuel · Catalogue` : `${langLabel(code)} · Installer une voix →`;
        btn.onclick = () => openVoiceLibrary(code);
        alerts.append(btn);
      }
      if (code === source && !history) continue;
      const label = document.createElement("label");
      label.className = "field";
      label.innerHTML = `Voix · ${esc(langLabel(code))}<select>${voiceChoices(available)}</select>`;
      const choice = $("select", label);
      if (available.some(v => v.name === previous[code])) {
        opts.language_voices[code] = previous[code];
        choice.value = previous[code];
      }
      choice.onchange = () => {
        if (choice.value) opts.language_voices[code] = choice.value;
        else delete opts.language_voices[code];
        if (!history) saveDraft();
      };
      voices.append(label);
    }
    const note = multi ? "FFmpeg, titres et textes en sous-titres sélectionnables. Les images restent identiques." :
      history ? "Chaque version conserve ses propres textes et son rythme." : "L’aperçu utilise la langue principale.";
    $(".hint", root).textContent = langs.length || history || source !== main
      ? `${count} fichier${count > 1 ? "s" : ""} MP4. ${note} La traduction et les voix peuvent consommer des crédits.` : "";
  }
  root.onclick = e => {
    if (e.target.dataset.edit) return editTranslation(e.target.dataset.edit);
    const btn = e.target.closest("[data-lang]");
    if (!btn) return;
    extra.splice(extra.indexOf(btn.dataset.lang), 1);
    refresh();
    if (!history) saveDraft();
  };
  select.onchange = () => { refresh(); if (!history) saveDraft(); };
  refresh();
}

$("#script-lang").onchange = e => {
  state.lang = e.target.value;
  state.options.voice = "";
  syncSettings();
  saveDraft();
};

function syncLanguages() {
  const source = state.lang || "fr";
  $("#script-lang").innerHTML = languageList(Object.keys(LANGS));
  $("#script-lang").value = source;
  $("#translate").innerHTML = `<option value="">Langue du script · ${esc(LANGS[source] || source)}</option>` + languageList(Object.keys(LANGS));
  $("#translate").value = state.options.translate || "";
  languageOptions($("#language-options"), source, state.options);
}

function translateEntry(entry) {
  const source = entry.lang || "fr";
  const options = {formats: Object.keys(entry.videos), mode: entry.mode, languages: [], language_mode: "separate"};
  const body = modal(`<h3>Traduire « ${esc(entry.title)} »</h3>
    <p class="muted small">Original en ${esc(LANGS[source] || source)} conservé. Tu peux choisir une voix par langue.</p>
    <div class="field"><label for="target-lang">Langue principale du nouvel export</label>
      <select id="target-lang">${languageList(Object.keys(LANGS))}</select></div>
    <div class="field"><label>Formats</label><div class="chips" id="target-formats">
      ${["16:9","9:16","1:1"].map(f => `<button data-f="${f}" class="${options.formats.includes(f) ? "active" : ""}">${f}</button>`).join("")}</div></div>
    <div id="targets"></div>
    <button class="btn primary" id="translate-go">Générer les versions</button>`);
  const main = $("#target-lang", body);
  main.value = source;
  const refresh = () => {
    options.translate = main.value;
    languageOptions($("#targets", body), source, options, true);
  };
  main.onchange = refresh;
  $("#target-formats", body).onclick = e => {
    if (!e.target.dataset.f) return;
    e.target.classList.toggle("active");
    options.formats = $$("#target-formats .active", body).map(b => b.dataset.f);
    refresh();
  };
  refresh();
  $("#translate-go", body).onclick = async e => {
    if (!options.formats.length) return toast("Choisis un format", true);
    const missing = entry.engine && missingVoice(source, options);
    if (missing) return toast(`Choisis une voix en ${langLabel(missing)} ou utilise les sous-titres seuls.`,true);
    if (main.value === source && !options.languages.length) return toast("Choisis une autre langue", true);
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const {job} = await postJSON(`/api/redo/${entry.id}`, options);
      closeModal();
      startJob(job);
    } catch (err) { btn.disabled = false; toast(err.message, true); }
  };
}

const studioOptions = ["pitch","music_track","speed","slide_tail","pronunciation","ticker","outro_title","outro_subtitle"];
for (const key of studioOptions) $("#" + key).oninput = e => {
  state.options[key] = ["pitch","speed","slide_tail"].includes(key) ? Number(e.target.value) : e.target.value;
  saveDraft();
};

function buildSettings() {
  for (const code of META.languages.sort((a,b) => langLabel(a).localeCompare(langLabel(b), "fr")))
    LANGS[code] = langLabel(code);
  const newsLang = $("#news-lang");
  const current = newsLang.value;
  newsLang.innerHTML = languageList(Object.keys(LANGS));
  newsLang.value = current || "fr";
  const d = META.defaults;
  const o = state.options;
  for (const k of ["mode", "theme", "transitions", "text_style", "resolution", "music_volume", "renderer", "voice_mode", "cover", ...studioOptions, ...BOOL_OPTS]) if (o[k] === undefined) o[k] = d[k];
  if (o.seed == null) o.seed = Math.floor(Math.random()*1000000);
  if (o.translate === undefined) o.translate = "";
  if (o.renderer === "hyperframes" && !META.hyperframes.ok) o.renderer = "ffmpeg";
  if (!o.formats) o.formats = [...d.formats];
  if (o.voice === undefined) o.voice = "";

  $("#transitions").innerHTML = `<option value="random">Aléatoires</option><option value="none">Aucune (coupe sèche)</option>` +
    META.transitions.map((t) => `<option value="${t}">${esc(transitionLabel(t))}</option>`).join("");

  $("#themes").innerHTML = META.themes.map((t) => `<button class="theme" data-value="${t.key}">
    <div class="sw" style="background:${t.bg}">${t.colors.map((c) => `<i style="background:${c}"></i>`).join("")}</div><b>${esc(t.name)}</b></button>`).join("");

  syncSettings();
}

function syncSettings() {
  syncLanguages();
  syncBrand();
  const o = state.options;
  $$("#mode button").forEach((b) => b.classList.toggle("active", b.dataset.value === o.mode));
  $$("#renderer button").forEach((b) => b.classList.toggle("active", b.dataset.value === o.renderer));
  $$("#renderer button[data-value=hyperframes]").forEach((b) => { b.disabled = !META.hyperframes.ok; });
  $("#renderer-hint").textContent = !META.hyperframes.ok ? META.hyperframes.reason
    : o.renderer === "hyperframes" ? "Animations, chiffres clés, karaoké animé. Compte ≈ 1 min de calcul par minute de vidéo et par format." : "";
  $$("[data-only=hf]").forEach((el) => el.classList.toggle("hidden", o.renderer !== "hyperframes"));
  $$("#formats button").forEach((b) => b.classList.toggle("active", o.formats.includes(b.dataset.value)));
  $$("#themes .theme").forEach((b) => b.classList.toggle("active", b.dataset.value === o.theme));
  for (const k of ["transitions", "text_style", "resolution", "music_volume", "voice_mode", "translate", "cover", ...studioOptions]) $("#" + k).value = o[k] ?? "";
  const gen = (META.image_gen || []).filter((w) => w.enabled && w.available);
  $("#opts-hint").textContent = (o.ai_images || o.cover === "ai")
    ? (gen.length ? `Images générées par : ${gen.map((w) => w.label.split(" (")[0]).join(", puis ")}.${gen[0].name === "pollinations" ? " Pollinations gratuit : compte 45 s par image." : ""}`
      : "Aucun fournisseur d'images prêt : voir Réglages → Images.") : "";
  const source = state.lang || "fr";
  const compatible = compatibleVoices(source);
  $("#voice").innerHTML = voiceChoices(compatible);
  if (o.voice && !compatible.some(v => v.name === o.voice)) o.voice = "";
  $("#voice").value = o.voice || "";
  BOOL_OPTS.forEach((k) => { $("#" + k).checked = !!o[k]; });
  const voice = o.mode === "voice";
  $$("[data-only=voice]").forEach((el) => el.classList.toggle("hidden", !voice));
  const el = META.voices.find((g) => g.engine === "elevenlabs");
  $("#voice-hint").textContent = [
    voice && el && !el.available ? "Voix locales uniquement." : "",
    voice && o.voice_mode === "alternate" ? (o.voice ? `Dialogue : ${o.voice} + une voix de l'autre genre.` : "Dialogue : deux voix tirées au sort, homme et femme si possible.") : "",
  ].filter(Boolean).join(" ");
  updateEstimate();
}

$("#mode").addEventListener("click", (e) => {
  if (!e.target.dataset.value) return;
  state.options.mode = e.target.closest("button").dataset.value;
  syncSettings(); saveDraft();
});
$("#renderer").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b || b.disabled) return;
  state.options.renderer = b.dataset.value;
  syncSettings(); saveDraft();
});
$("#formats").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  const f = b.dataset.value, list = state.options.formats;
  if (list.includes(f)) { if (list.length > 1) list.splice(list.indexOf(f), 1); } else list.push(f);
  syncSettings(); saveDraft();
});
$("#themes").addEventListener("click", (e) => {
  const b = e.target.closest(".theme");
  if (!b) return;
  state.options.theme = b.dataset.value;
  syncSettings(); saveDraft();
});
["transitions", "text_style", "resolution", "music_volume", "voice", "voice_mode", "translate", "cover"].forEach((k) =>
  $("#" + k).addEventListener("input", (e) => {
    state.options[k] = k === "resolution" ? +e.target.value : k === "music_volume" ? +e.target.value : e.target.value;
    if (k === "translate") syncSettings();
    if (k==="voice_mode" && state.options.voice_mode==="per_slide") state.options.voice="";
    if (k==="voice" && state.options.voice && state.options.voice_mode==="per_slide") state.options.voice_mode="per_video";
    saveDraft();
    if (k === "voice" || k === "voice_mode" || k === "cover") syncSettings();
  }));
BOOL_OPTS.forEach((k) => $("#" + k).addEventListener("change", (e) => { state.options[k] = e.target.checked;
  if (k==="karaoke" && e.target.checked) state.options.subtitles=true;
  if (k==="subtitles" && !e.target.checked) state.options.karaoke=false;
  syncSettings(); saveDraft(); }));

// écouter une voix
async function playVoice(name, btn, text) {
  if (!name) return toast("Choisis une voix précise pour l'écouter");
  const old = btn.textContent;
  btn.textContent = "…";
  btn.disabled = true;
  try {
    const r = await fetch("/api/preview-voice", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, text, ...(text ? {pronunciation:state.options.pronunciation, speed:state.options.speed, pitch:state.options.pitch} : {}) }) });
    if (!r.ok) throw new Error((await r.json()).error || "Erreur");
    if (!btn.isConnected) return;
    const player = (text && $("#listen-player")) || $("#audio-player");
    if (player.src.startsWith("blob:")) URL.revokeObjectURL(player.src);
    player.src = URL.createObjectURL(await r.blob());
    await player.play();

  } catch (e) { toast(e.message, true); }
  btn.textContent = old;
  btn.disabled = false;
}
$("#btn-preview-voice").addEventListener("click", (e) => playVoice($("#voice").value, e.currentTarget));

// ------------------------------------------------------------------ génération
function renderOptions() {
  const o = { ...state.options };
  delete o.lang;
  if (!o.voice) delete o.voice;
  if (!o.translate) delete o.translate;
  return o;
}

function payload() {
  return {
    title: state.title, hashtags: state.hashtags, hook: state.hook, youtube_title: state.youtube_title,
    sources: state.sources, lang: state.lang, description: state.description || "",
    slides: state.slides.map(({ text, title, duration, image_prompt, media, highlight, voice, image_credit, sources, graphic, transition, motion, recording, extras, cover }) =>
      ({ text, title, duration, image_prompt, media, highlight, voice, image_credit, sources, graphic, transition, motion, recording, extras, cover })),
    options: renderOptions(),
  };
}

function missingVoice(source, opts, preview = false, slides = null) {
  const main = opts.translate || source;
  const extra = preview || opts.language_mode === "subtitles" ? [] : (opts.languages || []);
  return [main,...extra].find(code => !(slides && source === code && slides.every(s=>s.recording || s.voice || !cleanText(s.text))) && !compatibleVoices(code).some(v => !v.manual ||
    v.name === opts.language_voices?.[code] || (code === source && opts.voice === v.name)));
}

async function generate(preview, onJob = startJob) {
  if (!state.slides.length) return toast("Ajoute au moins un slide", true);
  const body = payload();
  if (body.options.mode === "voice" && body.slides.some(s => cleanText(s.text))) {
    const missing = missingVoice(body.lang || "fr",body.options,preview,body.slides);
    if (missing) return toast(`Choisis une voix en ${langLabel(missing)} ou installe-la dans Réglages → Voix.`,true);
  }
  const targets = [body.options.translate || body.lang, ...(preview ? [] : body.options.languages || [])];
  body.options.translations = {};
  for (const code of targets) {
    if (!code || code === (body.lang || "fr")) continue;
    const saved = state.translations?.[code];
    if (!saved) continue;
    if (saved.key !== JSON.stringify(sourceScript())) return toast("Source modifiée. Vérifie et enregistre le script en " + LANGS[code] + ".", true);
    body.options.translations[code] = saved.script;
  }
  if (preview) body.options.preview = true;
  const pending = targets.filter(c => c && c !== (body.lang || "fr") && !body.options.translations[c]);
  if (pending.length && !(await confirmBox(
    "Traduire automatiquement en " + pending.map(langLabel).join(", ") + " ? Cette action peut consommer des crédits. Pour une version gratuite, choisis Éditer.",
    "Traduire et générer"))) return;
  if (!pending.length && !preview && body.options.languages?.length && !(await confirmBox(
    "Générer les versions sélectionnées ? La synthèse vocale peut consommer des crédits.", "Générer"))) return;
  try {
    const { job } = await postJSON("/api/render", body);
    await onJob(job);
  } catch (e) { toast(e.message, true); }
}
$("#btn-generate").addEventListener("click", () => generate(false));
$("#btn-preview").addEventListener("click", () => generate(true));

function startJob(job) {
  currentJob = job;
  showTab("create");
  $("#progress-card").classList.remove("hidden");
  $("#result-card").classList.add("hidden");
  $("#btn-generate").disabled = true;
  $("#btn-preview").disabled = true;
  $("#btn-generate").textContent = "⏳ Génération en cours…";
  pollJob();
}

async function pollJob() {
  if (!currentJob) return;
  let j;
  try { j = await api(`/api/jobs/${currentJob}`); } catch { return setTimeout(pollJob, 1500); }
  const pct = Math.round((j.progress || 0) * 100);
  $("#progress-bar").style.width = pct + "%";
  $("#progress-pct").textContent = pct + "%";
  $("#progress-msg").textContent = j.status === "queued" ? `En file d'attente (position ${j.queue_position})` : j.message;
  $("#progress-log").textContent = j.log.join("\n");
  if (j.status === "done") return finishJob(j.result);
  if (j.status === "error") {
    $("#progress-msg").textContent = "❌ " + j.error;
    resetGenerate();
    return toast(j.error, true);
  }
  setTimeout(pollJob, 800);
}

function resetGenerate() {
  currentJob = null;
  $("#btn-generate").disabled = false;
  $("#btn-preview").disabled = false;
  $("#btn-generate").textContent = "✨ Générer la vidéo";
}

function finishJob(entry) {
  resetGenerate();
  $("#progress-msg").textContent = `✅ Terminé en ${entry.render_time} s`;
  if (entry.warnings?.length) toast("⚠️ " + entry.warnings.join(" — "), true);
  showResult(entry, $("#result-card"));
  $("#result-card").classList.remove("hidden");
  $("#result-card").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function downloadsHTML(e) {
  if (e.preview) return `<span class="muted small">Aperçu basse qualité : rien n'est gardé dans l'historique.</span>`;
  const links = Object.entries(e.videos).map(([f, p]) => `<a class="btn tiny" href="/download/${p}">⬇ Vidéo ${f}</a>`);
  Object.entries(e.thumbnails || {}).forEach(([f, p]) => links.push(`<a class="btn tiny ghost" href="/download/${p}">🖼 Miniature ${f}</a>`));
  for (const [code, track] of Object.entries(e.tracks || {[e.lang || "fr"]: e})) {
    links.push(`<a class="btn tiny ghost" href="/download/${track.srt}">💬 SRT · ${esc(LANGS[code] || code)}</a>`);
  }
  links.unshift(`<button class="btn tiny primary" data-kit="${e.id}">Préparer la publication</button>`);
  links.push(`<button class="btn tiny ghost" data-copy="${e.description}">Copier la description YouTube</button>`);
  Object.entries(e.published || {}).forEach(([k, u]) => links.push(`<a class="btn tiny ghost" href="${esc(u)}" target="_blank" rel="noopener">▶ ${k === "youtube" ? "YouTube" : "Short"}</a>`));
  return links.join("");
}

function showResult(entry, root, versions = entry.versions || []) {
  const formats = Object.keys(entry.videos);
  const fbox = $("[id$=formats]", root) || $(".r-formats", root);
  const video = $("video", root);
  $(".language-player", root)?.remove();
  const controls = document.createElement("div");
  controls.className = "language-player";
  video.before(controls);
  const audio = entry.audio_languages || [];
  const subtitles = entry.tracks ? [entry.lang, ...Object.keys(entry.tracks).filter(code => code !== entry.lang)] : [];
  if (versions.length > 1) {
    const row = document.createElement("div");
    row.className = "chips";
    versions.forEach(v => {
      const btn = document.createElement("button");
      btn.textContent = v.tracks ? Object.keys(v.tracks).join(" + ").toUpperCase() : LANGS[v.lang || "fr"] || v.lang;
      btn.classList.toggle("active", v.id === entry.id);
      btn.onclick = () => showResult(v, root, versions);
      row.append(btn);
    });
    controls.append(row);
  }
  video.replaceChildren();
  let format = formats[0], language = audio[0], applyCaptions = () => {};
  const play = (f, resume = false) => {
    const time = resume ? video.currentTime : 0;
    const playing = resume && !video.paused;
    format = f;
    video.onloadedmetadata = () => {
      applyCaptions();
      if (time) video.currentTime = time;
      if (playing) video.play().catch(() => {});
    };
    video.src = language && language !== audio[0]
      ? `/api/play/${entry.id}/${f}/${language}` : `/media/output/${entry.videos[f]}`;
    video.style.maxWidth = f === "9:16" ? "300px" : f === "1:1" ? "440px" : "100%";
    video.style.margin = "10px auto";
    $$("button", fbox).forEach(b => b.classList.toggle("active", b.dataset.f === f));
  };
  if (audio.length > 1) {
    const label = document.createElement("label");
    label.innerHTML = `Audio<select>${languageList(audio)}</select>`;
    $("select", label).onchange = e => { language = e.target.value; play(format, true); };
    controls.append(label);
  }
  if (subtitles.length) {
    const label = document.createElement("label");
    label.innerHTML = `Sous-titres<select>${languageList(subtitles)}<option value="">Désactivés</option></select>`;
    const select = $("select", label);
    controls.append(label);
    for (const code of subtitles) {
      const track = document.createElement("track");
      track.kind = "subtitles";
      track.default = code === entry.lang;
      track.label = LANGS[code];
      track.srclang = code;
      track.src = "/media/output/" + entry.tracks[code].vtt;
      video.append(track);
    }
    applyCaptions = () => $$("track", video).forEach(t => {
      t.track.mode = t.srclang === select.value ? "showing" : "disabled";
    });
    select.onchange = applyCaptions;
  }
  fbox.innerHTML = formats.map(f => `<button data-f="${f}">${f}</button>`).join("");
  fbox.onclick = ev => ev.target.dataset.f && play(ev.target.dataset.f);
  play(format);
  $("[id$=downloads]", root).innerHTML = downloadsHTML(entry);
}

document.addEventListener("click", async (e) => {
  const id = e.target.dataset?.kit;
  if (!id) return;
  const entry = (await api("/api/history")).find((x) => x.id === id);
  if (entry) openKit(entry);
});

document.addEventListener("click", async (e) => {
  const p = e.target.dataset?.copy;
  if (!p) return;
  try {
    const txt = await (await fetch(`/media/output/${p}`)).text();
    await navigator.clipboard.writeText(txt);
    toast("✓ Description copiée (titre, chapitres, hashtags)");
  } catch { toast("Copie impossible", true); }
});

// ------------------------------------------------------------------ historique
async function loadHistory() {
  const box = $("#history");
  const items = await api("/api/history");
  if (!items.length) { box.innerHTML = `<div class="empty">Aucune vidéo pour l'instant. Crée-en une dans Créer, ou laisse Actucast la faire dans Actu auto.</div>`; return; }
  box.innerHTML = items.map((e) => {
    const thumb = e.thumbnails?.["16:9"] || Object.values(e.thumbnails || {})[0];
    const voice = e.engine ? `${e.engine} · ${e.voices.join(", ")}` : "lecture (sans voix)";
    return `<div class="h-card" data-id="${e.id}">
      <div class="h-thumb" data-act="view">${thumb ? `<img src="/media/output/${thumb}" loading="lazy" alt="">` : ""}
        <span class="play">▶</span><span class="dur">${fmtDur(e.duration)}</span></div>
      <div class="h-info"><b>${esc(e.title)}</b>
        <span class="muted small">${new Date(e.date).toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" })}, ${e.slides} slides</span>
        <div class="h-tags">${Object.keys(e.videos).map((f) => `<span class="tag">${f}</span>`).join("")}${(e.tracks ? [] : ["16:9", "9:16", "1:1"]).filter((f) => !e.videos[f]).map((f) => `<button class="tag add" data-act="addfmt" data-f="${f}" title="Fabriquer aussi ce format : même voix, même musique">+ ${f}</button>`).join("")}<span class="tag">${esc(voice)}</span><span class="tag">${esc(e.theme)}</span>${e.options?.renderer === "hyperframes" ? `<span class="tag">motion design</span>` : ""}${e.social ? `<span class="tag done">textes prêts</span>` : ""}<span class="tag">${esc(e.tracks ? Object.keys(e.tracks).join(" · ").toUpperCase() : (e.lang || "fr").toUpperCase())}</span></div>
        ${Object.entries(e.published || {}).map(([k, u]) => `<a class="small" href="${esc(u)}" target="_blank" rel="noopener">${k === "youtube" ? "En ligne sur YouTube" : "Short en ligne"}</a>`).join(" ")}</div>
      <div class="h-actions">
        <button class="btn tiny primary" data-act="kit" title="Textes adaptés à chaque réseau, prêts à copier">Publier</button>
        <button class="btn tiny ghost" data-act="translate">Traduire</button>
        <button class="btn tiny ghost" data-act="edit">Modifier</button>
        <button class="btn tiny ghost" data-act="redo">Refaire</button>
        <button class="btn tiny ghost danger" data-act="del" title="Supprimer" aria-label="Supprimer">✕</button>
      </div></div>`;
  }).join("");
  box.onclick = async (ev) => {
    const act = ev.target.closest("[data-act]")?.dataset.act;
    const card = ev.target.closest(".h-card");
    if (!act || !card) return;
    const entry = items.find((x) => x.id === card.dataset.id);
    if (act === "translate") translateEntry(entry);
    if (act === "view") viewEntry(entry, items.filter(i => (i.group || i.id) === (entry.group || entry.id)));
    if (act === "edit") editEntry(entry);
    if (act === "redo") redoEntry(entry);
    if (act === "publish") publishEntry(entry);
    if (act === "kit") openKit(entry);
    if (act === "addfmt") addFormat(entry, ev.target.closest("[data-f]").dataset.f, ev.target.closest("[data-f]"));
    if (act === "del" && (await confirmBox(`Supprimer « ${entry.title} » et ses fichiers ?`, "Supprimer"))) {
      await api(`/api/history/${entry.id}`, { method: "DELETE" });
      loadHistory();
    }
  };
}

function viewEntry(entry, versions) {
  const body = modal(`<h3>${esc(entry.title)}</h3><div class="chips small-chips r-formats"></div><video controls autoplay playsinline></video>
    <div class="downloads" id="modal-downloads"></div>`);
  showResult(entry, body, versions);
}

async function editEntry(entry) {
  if (!(await askReplace())) return;
  try {
    const data = await api(`/api/history/${entry.id}/project`);
    applyImport(data);
    Object.assign(state.options, {typography:{},voice:""}, data.options || {}, {translate: "", languages: []});
    syncSettings();
    saveDraft();
    showTab("create");
  } catch (e) { toast(e.message, true); }
}

function publishEntry(entry) {
  if (!META.youtube?.connected) {
    toast("Connecte d'abord ta chaîne YouTube (Réglages)", true);
    return showTab("settings");
  }
  const done = entry.published || {};
  const body = modal(`<h3>📤 Publier « ${esc(entry.youtube_title || entry.title)} »</h3>
    <p class="muted small">Chaîne : <b>${esc(META.youtube.channel || "connectée")}</b>. Le 16:9 part en vidéo normale (avec miniature et sous-titres),
    le 9:16 en Short s'il dure 3 min ou moins. ${Object.keys(done).length ? "Déjà publié : " + Object.keys(done).join(", ") + " (pas renvoyé)." : ""}</p>
    <div class="field"><label>Visibilité</label><select id="pub-privacy">
      <option value="unlisted">Non répertoriée (seuls ceux qui ont le lien)</option>
      <option value="private">Privée (toi seul)</option>
      <option value="public">Publique</option></select></div>
    <div class="row" style="justify-content:flex-end"><button class="btn primary" id="pub-go">Publier</button></div>
    <pre id="pub-log" class="small"></pre>`);
  $("#pub-go", body).onclick = async () => {
    $("#pub-go", body).disabled = true;
    try {
      const { job } = await postJSON(`/api/publish/${entry.id}`, { privacy: $("#pub-privacy", body).value });
      const j = await followJob(job, (j) => { $("#pub-log", body).textContent = j.log.join("\n"); });
      toast("✓ Publié");
      $("#pub-log", body).textContent += "\n" + Object.values(j.result || {}).join("\n");
      loadHistory();
    } catch (e) { toast(e.message, true); $("#pub-go", body).disabled = false; }
  };
}

// ------------------------------------------------------------------ ajouter un format à une vidéo existante
async function addFormat(entry, fmt, btn) {
  if (btn) { btn.disabled = true; btn.textContent = `${fmt} : en file…`; }
  try {
    const { job } = await postJSON(`/api/add-format/${entry.id}`, { formats: [fmt] });
    toast(`Fabrication du ${fmt} : même voix, même musique`);
    const j = await followJob(job, (j) => { if (btn) btn.textContent = `${fmt} : ${Math.round((j.progress || 0) * 100)} %`; });
    toast(`✓ ${fmt} ajouté à « ${entry.title} » en ${j.result.render_time} s`);
    Object.assign(entry, j.result);
    if ($("#tab-history").classList.contains("active")) loadHistory();
    return j.result;
  } catch (e) {
    toast(e.message, true);
    if (btn) { btn.disabled = false; btn.textContent = `+ ${fmt}`; }
  }
}

// ------------------------------------------------------------------ kit de publication (réseaux sociaux)
async function copyText(txt, what) {
  try { await navigator.clipboard.writeText(txt); toast(`✓ ${what} copié`); }
  catch {  // http non sécurisé : repli
    const t = document.createElement("textarea");
    t.value = txt; document.body.appendChild(t); t.select();
    document.execCommand("copy"); t.remove(); toast(`✓ ${what} copié`);
  }
}

function postText(p) {  // texte final : légende + hashtags
  const tags = (p.hashtags || []).join(" ");
  return [p.text.trim(), tags].filter(Boolean).join(p.key === "x" ? " " : "\n\n");
}

async function openKit(entry) {
  const body = modal(`<div class="kit-head"><h3>Publier « ${esc(entry.youtube_title || entry.title)} »</h3>
      <span class="muted small" id="kit-writer"></span>
      <button class="btn ghost" id="kit-gen">Réécrire avec l'IA</button></div>
    <div id="kit-body"><p class="muted">Chargement…</p></div>`);
  body.parentElement.classList.add("wide");
  let kit = null, cur = 0, saveTimer = null;

  const save = () => {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(async () => {
      const posts = Object.fromEntries(kit.platforms.map((p) => [p.key, { title: p.title, text: p.text, hashtags: p.hashtags, comment: p.comment }]));
      try { await api(`/api/social/${entry.id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ posts }) }); }
      catch (e) { toast(e.message, true); }
    }, 600);
  };
  const over = (p) => postText(p).length > p.limit || (p.title_limit && p.title.length > p.title_limit);

  const renderNav = () => {
    $(".kit-nav", body).innerHTML = kit.platforms.map((p, i) => `<button class="${i === cur ? "active" : ""}" data-i="${i}">
      <span>${esc(p.label)}</span><small class="${over(p) ? "warn" : ""}">${p.format ? p.format : "—"}${over(p) ? " trop long" : ""}</small></button>`).join("");
  };
  const counts = () => {
    const p = kit.platforms[cur];
    const n = postText(p).length;
    const c = $("#k-count", body);
    c.textContent = `${n.toLocaleString("fr-FR")} / ${p.limit.toLocaleString("fr-FR")} caractères, hashtags compris`;
    c.classList.toggle("over", n > p.limit);
    if (p.title_limit) {
      const t = $("#k-tcount", body);
      t.textContent = `${p.title.length} / ${p.title_limit}`;
      t.classList.toggle("over", p.title.length > p.title_limit);
    }
    const tc = $("#k-tagcount", body);
    tc.textContent = `${p.hashtags.length} (conseillé : ${p.tags})`;
    tc.classList.toggle("over", p.hashtags.length > p.tags);
    renderNav();
  };
  const renderPane = () => {
    const p = kit.platforms[cur];
    const yt = p.key === "youtube" || p.key === "shorts";
    $(".kit-pane", body).innerHTML = `<div class="kit-fields">
        ${p.title_limit ? `<div class="field"><label for="k-title">Titre <span class="count" id="k-tcount"></span></label>
          <div class="row"><input id="k-title" value="${esc(p.title)}"><button class="btn tiny ghost" data-c="title">Copier</button></div></div>` : ""}
        <div class="field"><label for="k-text">${yt ? "Description" : "Texte du post"} <span class="count" id="k-count"></span></label>
          <textarea id="k-text" class="k-text">${esc(p.text)}</textarea></div>
        <div class="field"><label for="k-tags">Hashtags <span class="count" id="k-tagcount"></span></label>
          <input id="k-tags" value="${esc(p.hashtags.join(" "))}"></div>
        ${p.comment || !yt ? `<div class="field"><label for="k-comment">Premier commentaire (à poster toi-même juste après)</label>
          <div class="row"><textarea id="k-comment" style="min-height:70px">${esc(p.comment)}</textarea><button class="btn tiny ghost" data-c="comment">Copier</button></div></div>` : ""}
        <div class="kit-actions">
          <button class="btn primary" data-c="all">Copier ${yt ? "la description" : "le post"} avec les hashtags</button>
          ${p.key === "youtube" && META.youtube?.connected ? `<button class="btn" data-yt="1">Envoyer sur YouTube</button>` : ""}
        </div></div>
      <div class="kit-side">
        ${p.video ? `<video src="/media/output/${p.video}" controls playsinline preload="metadata" style="${p.format === "9:16" ? "max-width:200px" : ""}"></video>
          <a class="btn" href="/download/${p.video}">Télécharger la vidéo ${p.format}</a>` : ""}
        ${p.thumbnail && yt ? `<a class="btn ghost" href="/download/${p.thumbnail}">Télécharger la miniature</a>` : ""}
        ${p.note ? `<p class="note">${esc(p.note)}</p>` : ""}
        ${!p.video && p.key !== "shorts" ? `<button class="btn primary" data-addfmt="${p.formats[0]}">Ajouter le format ${p.formats[0]}</button>` : ""}
        <p class="tips">${esc(p.tips)}</p>
      </div>`;
    counts();
  };
  const render = () => {
    $("#kit-writer", body).textContent = kit.writer ? `Textes : ${kit.writer}` : "";
    $("#kit-body", body).innerHTML = `<div class="kit"><nav class="kit-nav" aria-label="Réseaux"></nav><div class="kit-pane"></div></div>`;
    renderPane();
  };
  const generate = async () => {
    const btn = $("#kit-gen", body);
    btn.disabled = true;
    btn.textContent = "Écriture en cours…";
    if (!kit) $("#kit-body", body).innerHTML = `<p class="muted">L'IA écrit un texte pour chaque réseau (environ 1 minute)…</p><pre id="kit-log"></pre>`;
    try {
      const { job } = await postJSON(`/api/social/${entry.id}/generate`);
      const j = await followJob(job, (j) => { const l = $("#kit-log", body); if (l) l.textContent = j.log.join("\n"); });
      kit = j.result;
      entry.social = true;
      render();
    } catch (e) { toast(e.message, true); }
    btn.disabled = false;
    btn.textContent = "Réécrire avec l'IA";
  };

  body.addEventListener("click", async (e) => {
    const nav = e.target.closest(".kit-nav button");
    if (nav) { cur = +nav.dataset.i; renderPane(); return; }
    const c = e.target.dataset.c;
    const p = kit && kit.platforms[cur];
    if (c === "title") copyText(p.title, "Titre");
    if (c === "comment") copyText(p.comment, "Commentaire");
    if (c === "all") copyText(postText(p), "Texte");
    if (e.target.dataset.yt) { closeModal(); publishEntry(entry); }
    const f = e.target.dataset.addfmt;
    if (f) {
      e.target.disabled = true;
      const done = await addFormat(entry, f, e.target);
      if (done) { const k = await api(`/api/social/${entry.id}`); if (k.platforms) { kit.platforms = k.platforms; renderPane(); } }
    }
  });
  body.addEventListener("input", (e) => {
    if (!kit) return;
    const p = kit.platforms[cur];
    if (e.target.id === "k-title") p.title = e.target.value;
    if (e.target.id === "k-text") p.text = e.target.value;
    if (e.target.id === "k-comment") p.comment = e.target.value;
    if (e.target.id === "k-tags") p.hashtags = e.target.value.split(/[\s,]+/).filter(Boolean).map((t) => (t.startsWith("#") ? t : "#" + t));
    counts();
    save();
  });
  $("#kit-gen", body).onclick = generate;

  try {
    const k = await api(`/api/social/${entry.id}`);
    if (k.platforms) { kit = k; render(); } else generate();
  } catch (e) { toast(e.message, true); }
}

async function followJob(id, onTick) {
  let failures=0;
  for (;;) {
    let j;
    try { j = await api(`/api/jobs/${id}`); failures=0; }
    catch (err) {
      if (++failures>4) throw Error("Suivi interrompu. Vérifie le serveur et la file des productions.");
      await new Promise(r=>setTimeout(r,1500));
      continue;
    }
    onTick && onTick(j);
    if (j.status === "done") return j;
    if (j.status === "error") throw new Error(j.error);
    await new Promise((r) => setTimeout(r, 1000));
  }
}

// ------------------------------------------------------------------ actu automatique
let newsTopic = null;
function buildNews() {
  if (!META) return;
  const count = $("#news-stories");
  if (count.options.length === 1) {
    for (let n=1; n<=META.story_limit; n++) count.add(new Option(n,n));
  }
  if (!newsTopic && META.topics.length) newsTopic = (META.topics.find((t) => t.key === "tech_ia") || META.topics[0]).key;
  $("#topics").innerHTML = META.topics.map((t) => `<button class="topic ${t.key === newsTopic && !$("#news-subject").value.trim() ? "active" : ""}" data-key="${t.key}">
    <b>${esc(t.name)}</b><span class="muted small">${esc(t.description)}</span><span class="muted small">${t.feeds} sources</span></button>`).join("");
  const ready = META.writers.filter((w) => w.enabled && w.available);
  $("#writers-status").innerHTML = "Écrit par, dans l'ordre : " + (ready.length ? ready.map((w) => esc(w.label.split(" (")[0])).join(", puis ")
    : "aucune IA disponible, donc un script simple fait avec les résumés") + `. <a href="#" id="go-llm">Changer</a>`;
  $("#go-llm").onclick = (e) => { e.preventDefault(); showTab("settings"); };
  $("#news-publish-toggle").classList.toggle("hidden", !META.youtube?.connected);
}
$("#topics").addEventListener("click", (e) => {
  const b = e.target.closest(".topic");
  if (!b) return;
  newsTopic = b.dataset.key;
  $("#news-subject").value = "";
  buildNews();
});
$("#news-subject").addEventListener("input", () => $$("#topics .topic").forEach((b) => b.classList.toggle("active", !$("#news-subject").value.trim() && b.dataset.key === newsTopic)));

function newsSettings(auto) {
  const subject = $("#news-subject").value.trim();
  const body = {
    topic: newsTopic, subject, hours: +$("#news-hours").value, stories: +$("#news-stories").value || null,
    simple: $("#news-simple").checked, images: $("#news-images").value, lang: $("#news-lang").value, search: $("#news-search").checked,
    auto, publish: auto && $("#news-publish").checked, options: renderOptions(),
  };
  // L’actu automatique conserve la langue du script, y compris en cas de publication.
  delete body.options.languages;
  delete body.options.language_mode;
  delete body.options.language_voices;
  delete body.options.translate;
  body.style = $("#news-style").value;
  body.seconds = +$("#news-seconds").value;
  return body;
}

async function runNews(auto) {
  const subject = $("#news-subject").value.trim();
  if (!subject && !newsTopic) return toast("Choisis un thème", true);
  if (!auto && state.slides.length && !(await confirmBox("Le script remplacera les slides actuels de l'onglet Créer. Continuer ?", "Continuer"))) return;
  const body = newsSettings(auto);
  const ids = $$("#feed input:checked").map(el=>Number(el.value));
  if (ids.length) body.selection = {token:$("#feed").dataset.token,ids};
  $("#news-script").disabled = $("#news-auto").disabled = true;
  $("#news-progress").classList.remove("hidden");
  try {
    const { job } = await postJSON("/api/news", body);
    const j = await followJob(job, (j) => {
      const pct = Math.round((j.progress || 0) * 100);
      $("#news-bar").style.width = pct + "%";
      $("#news-pct").textContent = pct + "%";
      $("#news-msg").textContent = j.status === "queued" ? "En file d'attente…" : j.message;
      $("#news-log").textContent = j.log.join("\n");
      $("#news-log").scrollTop = 1e9;
    });
    if (auto && !j.result.project) {
      $("#news-msg").textContent = "✅ Vidéo prête";
      finishJob(j.result);
      $("#progress-card").classList.add("hidden");
      showTab("create");
    } else {
      if (auto && state.slides.length && !await confirmBox("Vidéo suspendue. Remplacer le brouillon par le script français ?", "Importer")) {
        $("#news-msg").textContent = "Script français sauvegardé dans " + j.result.script;
      } else {
        applyImport(j.result.project);
        if (j.result.project.lang !== body.lang) {
          state.options.translate = body.lang;
          syncLanguages();
          saveDraft();
          toast(j.result.project.notice + " · Édite la traduction avant le rendu.", true);
        } else if (j.result.project.notice) toast(j.result.project.notice);
        $("#news-msg").textContent = "✅ Script prêt : relis-le dans l'onglet Créer";
        showTab("create");
      }
    }
  } catch (e) {
    $("#news-msg").textContent = "❌ " + e.message;
    toast(e.message, true);
  }
  $("#news-script").disabled = $("#news-auto").disabled = false;
}
$("#news-simple").onchange = e => {
  $("#writers-status").classList.toggle("hidden", e.target.checked);
  $("#news-search").disabled = e.target.checked;
  if (e.target.checked) $("#news-search").checked = false;
};
$("#news-script").addEventListener("click", () => runNews(false));
$("#news-auto").addEventListener("click", () => runNews(true));

function redoEntry(entry) {
  const voiceSel = voiceChoices(compatibleVoices(entry.lang || "fr"));
  const body = modal(`<h3>🔁 Refaire « ${esc(entry.title)} »</h3>
    <p class="muted small">${entry.tracks ? "Seule la langue principale sera reprise. Utilise Traduire pour plusieurs langues. " : ""}Même musique, mêmes couleurs, mêmes transitions. Change ce que tu veux :</p>
    <div class="grid2">
      <div class="field"><label for="redo-voice">Voix</label><select id="redo-voice">${voiceSel}</select></div>
      <div class="field"><label for="redo-vmode">Nombre de voix</label><select id="redo-vmode">
        <option value="per_video">Une seule voix</option>
        <option value="alternate">Dialogue : 2 voix qui alternent</option>
        <option value="per_slide">Une voix différente par slide</option></select></div>
    </div>
    <div class="field"><label>Formats</label><div class="chips" id="redo-formats">
      ${["16:9", "9:16", "1:1"].map((f) => `<button data-value="${f}" class="${entry.videos[f] ? "active" : ""}">${f}</button>`).join("")}</div></div>
    <div class="field"><label>Thème</label><select id="redo-theme">${META.themes.map((t) => `<option value="${t.key}" ${t.key === entry.theme ? "selected" : ""}>${esc(t.name)}</option>`).join("")}</select></div>
    <div class="row" style="justify-content:flex-end"><button class="btn primary" id="redo-go">Lancer</button></div>`);
  $("#redo-voice", body).value = "";
  $("#redo-vmode", body).value = entry.options?.voice_mode || "per_video";
  if (entry.mode === "read" || !entry.engine) $("#redo-vmode", body).closest(".grid2").classList.add("hidden");
  $("#redo-formats", body).onclick = (e) => e.target.dataset.value && e.target.classList.toggle("active");
  $("#redo-go", body).onclick = async () => {
    const formats = $$("#redo-formats .active", body).map((b) => b.dataset.value);
    if (!formats.length) return toast("Choisis au moins un format", true);
    const opts = { formats, theme: $("#redo-theme", body).value };
    if ($("#redo-voice", body).value) opts.voice = $("#redo-voice", body).value;
    opts.voice_mode = $("#redo-vmode", body).value;
    try { const { job } = await postJSON(`/api/redo/${entry.id}`, opts); closeModal(); startJob(job); }
    catch (e) { toast(e.message, true); }
  };
}

// ------------------------------------------------------------------ page réglages
let library, modelBusy = false, refreshing = false, requestedLanguage = "";
const languageNames = new Intl.DisplayNames(["fr"], {type: "language"});
const regionNames = new Intl.DisplayNames(["fr"], {type: "region"});
function langLabel(code) {
  return LANGS[code] || languageNames.of(code) || code;
}
function modelName(m) {
  const key = m.label || m.id;
  const country = key.match(/^[a-z]{2}_([A-Z]{2})-/)?.[1];
  return country ? `${regionNames.of(country)} · ${key.slice(6)}` : key;
}
function renderLibrary() {
  if (!library) return;
  const lang = $("#model-language").value, engine = $("#model-engine").value, status = $("#model-state").value;
  const norm = text => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const query = norm($("#model-search").value.trim());
  const installedVoices = new Map();
  for (const v of META.voices.flatMap(g => g.voices)) {
    if (!v.ready || !v.enabled || !v.model) continue;
    if (!installedVoices.has(v.model)) installedVoices.set(v.model, []);
    installedVoices.get(v.model).push(v);
  }
  const items = library.items.filter(m => (!lang || m.lang === lang) && (!engine || m.engine === engine)
    && (!status || status === m.status) && norm([m.id, modelName(m), m.repo, m.engine, langLabel(m.lang)].join(" ")).includes(query));
  items.sort((a,b) => Number(b.status === "installed") - Number(a.status === "installed") ||
    langLabel(a.lang).localeCompare(langLabel(b.lang), "fr"));
  $("#model-count").textContent = `${items.length} résultat(s) · ${library.items.filter(m => m.status === "installed").length} modèles installés`;
  const button = (action, label, cls = "") => `<button class="btn tiny ${cls}" data-task="${action}" ${modelBusy ? "disabled" : ""}>${label}</button>`;
  $("#model-results").innerHTML = items.map(m => {
    const installed = m.status === "installed";
    const action = m.status === "missing" ? button("install", "Télécharger") :
      m.status === "protected" ? "Fichiers protégés" :
      (installed ? button(m.enabled ? "disable" : "enable", m.enabled ? "Désactiver" : "Activer", "ghost") : "Incomplet") + button("delete", "Supprimer", "ghost danger");
    const local = installedVoices.get(m.id) || [];
    const listen = local.length ? `<div class="row"><select aria-label="Voix à écouter">${local.map(v => `<option>${esc(v.name)}</option>`).join("")}</select>${button("listen", "▶ Écouter", "ghost")}</div>` : "";
    return `<article class="model" data-key="${esc(m.id)}">
      <div><b>${esc(langLabel(m.lang))} · ${esc(modelName(m))}</b>
      ${installed ? `<span class="pill ${m.enabled ? "on" : "off"}">${m.enabled ? "Installé" : "Désactivé"}</span>` : ""}
      <div class="hint">${esc(m.engine.toUpperCase())} · ${m.size ? fmtSize(m.size) : "Taille à vérifier"}${m.speakers > 1 ? " · " + m.speakers + " voix" : ""} · ${esc(m.license)}</div>
      <a class="small" href="${esc(m.link)}" target="_blank" rel="noopener noreferrer">${esc(m.repo)} ↗</a></div>
      <div class="model-buttons">${action}</div>${listen}</article>`;
  }).join("") || '<p class="hint">Aucun modèle pour ces filtres.</p>';
}
async function fetchLibrary() {
  library = await api("/api/voice-models");
  const filter = $("#model-language");
  const selected = requestedLanguage || filter.value;
  requestedLanguage = "";
  const langs = [...new Set(library.items.map(m => m.lang))].sort((a,b) => langLabel(a).localeCompare(langLabel(b),"fr"));
  filter.innerHTML = '<option value="">Toutes les langues</option>' + langs.map(code => `<option value="${code}">${esc(langLabel(code))}</option>`).join("");
  filter.value = selected;
  renderLibrary();
}
async function refreshModels(force = false, repo = "") {
  if (refreshing) return;
  refreshing = true;
  const note = $("#model-status");
  $("#model-refresh").disabled = $("#model-add").disabled = true;
  try {
    const {job} = await postJSON("/api/voice-models/refresh", {force,repo});
    const {result} = await followJob(job, j => { if (!modelBusy) note.textContent = j.message + "…"; });
    if (repo) {
      clearModelFilters();
      $("#model-search").value = repo;
    }
    if (force || result.added || repo) await fetchLibrary();
    if (!modelBusy) note.textContent = result.errors.length ? "Catalogue local conservé. Sources indisponibles · " + result.errors.join(", ") :
      result.added ? `${result.added} nouveaux modèles détectés.` : "Catalogue à jour.";
  } catch (e) { note.textContent = e.message; }
  finally {
    refreshing = false;
    $("#model-refresh").disabled = $("#model-add").disabled = false;
  }
}
function clearModelFilters() {
  $$(".model-filters input, .model-filters select").forEach(e => e.value = "");
}
function openVoiceLibrary(code) {
  closeModal();
  clearModelFilters();
  requestedLanguage = code;
  showTab("settings");
  $("#voice-library").scrollIntoView({block: "start"});
}
$("#model-refresh").onclick = () => refreshModels(true);
$("#model-add").onclick = () => {
  const repo = $("#model-repo").value.trim();
  if (repo) refreshModels(true,repo);
};
$$(".model-filters input, .model-filters select").forEach(e => e.oninput = renderLibrary);
$("#model-results").onclick = async e => {
  const btn = e.target.closest("[data-task]");
  if (!btn || modelBusy) return;
  const row = btn.closest("article"), action = btn.dataset.task;
  const model = library.items.find(m => m.id === row.dataset.key);
  if (action === "listen") return playVoice($("select",row).value,btn);
  const folder = library.folder;
  const shared = library.shared && model.repo === "rhasspy/piper-voices";
  if (action === "delete" && !(await confirmBox(`Supprimer ${modelName(model)} et toutes ses voix ? ${shared ? "Le dossier " + folder + " est partagé. Cela affectera les autres applications. Désactiver permet de garder les fichiers." : "Les vidéos déjà créées seront conservées."}`, "Supprimer"))) return;
  if (action === "install" && model.id.startsWith("hf-") && !(await confirmBox(`Télécharger depuis ${model.repo} ? Licence · ${model.license}. Vérifie la source et les conditions avant utilisation. La compatibilité sera contrôlée à l’installation.`, "Télécharger"))) return;
  modelBusy = true;
  renderLibrary();
  const note = $("#model-status");
  try {
    const {job} = await postJSON("/api/voice-models/" + encodeURIComponent(model.id), {action, folder, confirm:action === "delete" ? model.id : ""});
    await followJob(job, j => {
      note.textContent = j.status === "queued" ? "En attente de la fin du rendu…" : `${j.message} · ${Math.round(100*j.progress)} %`;
    });
    META = await api("/api/meta");
    buildSettings();
    refreshStatus();
    renderInstalled();
    await Promise.all([fetchLibrary(),loadVoicesDir()]);
    note.textContent = modelName(model) + " · " + ({install:"installé",delete:"supprimé",enable:"activé",disable:"désactivé"})[action];
    toast(note.textContent);
  } catch (err) { note.textContent = err.message; toast(err.message, true); }
  finally { modelBusy = false; renderLibrary(); }
};


async function loadSettings() {
  META = await api("/api/meta");
  const lb = $("#logo-box");
  lb.innerHTML = META.logo ? `<img src="/api/logo?t=${Date.now()}" alt="logo">` : `<span class="muted small">Pas de logo</span>`;
  $("#music-list").innerHTML = META.music.length ? META.music.map((m) => `<div class="list-item"><span class="name">${esc(m)}</span>
      <button class="btn tiny ghost" data-play="${esc(m)}">▶</button><button class="btn tiny ghost danger" data-del="${esc(m)}">✕</button></div>`).join("")
    : `<div class="hint" style="margin:0">Aucune pour l'instant : une musique est composée pour chaque vidéo.</div>`;
  $("#el-status").innerHTML = META.elevenlabs_key ? `<span class="pill on">clé enregistrée</span>` : "Aucune clé pour l'instant.";
  loadLLM();
  const yt = META.youtube || {};
  $("#yt-status").innerHTML = `<p style="margin:0 0 10px">${!yt.configured ? `<span class="pill">pas connecté</span> Il faut d'abord le fichier d'identifiants.` :
    yt.connected ? `<span class="pill on">connecté</span> ${yt.channel ? esc(yt.channel) : ""}` : `<span class="pill">identifiants reçus</span> Clique sur « Se connecter ».`}</p>`;
  $("#yt-login").disabled = !yt.configured;
  $("#yt-logout").classList.toggle("hidden", !yt.connected);
  renderInstalled();
  try {
    await fetchLibrary();
    if (!modelBusy) refreshModels();
  } catch (err) { $("#model-status").textContent = err.message; }
}
function renderInstalled() {
  $("#voices-list").innerHTML = META.voices.filter(g => ["elevenlabs","melo"].includes(g.engine)).map((g) => `<div class="voice-group"><h4>${esc(g.label)}
      <span class="pill ${g.available ? "on" : "off"}">${g.available ? "disponible" : esc(g.reason)}</span></h4>
      <div class="voice-items">${g.voices.map((v) => `<div class="list-item"><span class="name">${v.enabled ? "" : "⏸ "}${esc(v.name)}</span>
        ${g.available && v.ready ? `<button class="btn tiny ghost" data-voice="${esc(v.name)}">▶</button>` : ""}</div>`).join("")}</div></div>`).join("");
}
$("#logo-file").addEventListener("change", async (e) => {
  const fd = new FormData();
  fd.append("file", e.target.files[0]);
  e.target.value = "";
  try { await api("/api/logo", { method: "POST", body: fd }); toast("✓ Logo enregistré"); loadSettings(); } catch (err) { toast(err.message, true); }
});
$("#logo-delete").addEventListener("click", async () => { await api("/api/logo", { method: "DELETE" }); loadSettings(); });
$("#music-file").addEventListener("change", async (e) => {
  const fd = new FormData();
  [...e.target.files].forEach((f) => fd.append("files", f));
  e.target.value = "";
  await api("/api/music", { method: "POST", body: fd });
  toast("✓ Musique(s) ajoutée(s)");
  loadSettings();
});
$("#music-list").addEventListener("click", async (e) => {
  const { play, del } = e.target.dataset;
  if (play) { const p = $("#audio-player"); p.src = `/api/music/${encodeURIComponent(play)}`; p.play(); }
  if (del && (await confirmBox(`Supprimer ${del} ?`, "Supprimer"))) { await api(`/api/music/${encodeURIComponent(del)}`, { method: "DELETE" }); loadSettings(); }
});
$("#voices-list").addEventListener("click", (e) => e.target.dataset.voice && playVoice(e.target.dataset.voice, e.target));
$("#el-save").addEventListener("click", async () => {
  await postJSON("/api/elevenlabs-key", { key: $("#el-key").value });
  $("#el-key").value = "";
  toast("✓ Clé enregistrée");
  await loadSettings();
  buildSettings();
  refreshStatus();
});

// ------------------------------------------------------------------ dossier des voix
const fmtSize = (b) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} Go` : b >= 1e6 ? `${Math.round(b / 1e6)} Mo` : `${Math.round(b / 1e3)} Ko`);
function showVoicesDir(d) {
  $("#vdir-path").textContent = `${d.path}${d.custom ? " (dossier choisi)" : ""} — ${d.exists ? fmtSize(d.bytes) : "vide"}`;
  $("#vdir-reset").hidden = !d.custom;
}
async function loadVoicesDir() {
  try { showVoicesDir(await api("/api/voices-dir")); } catch (e) { $("#vdir-path").textContent = e.message; }
}
async function setVoicesDir(path, move) {
  if (!path && !move && !confirm("Revenir au dossier voices/ du projet ? Les voix du dossier choisi restent où elles sont.")) return;
  $("#vdir-status").textContent = move ? "Déplacement…" : "";
  try {
    const r = await postJSON("/api/voices-dir", { path, move });
    showVoicesDir(r);
    const bits = [];
    if (r.moved) bits.push(`${r.moved} fichier(s) déplacé(s)`);
    if (r.deduplicated) bits.push(`${r.deduplicated} doublon(s) supprimé(s), ${fmtSize(r.saved_bytes)} libérés`);
    if (r.conflicts?.length) bits.push(`laissés en place (contenu différent) : ${r.conflicts.join(", ")}`);
    $("#vdir-status").textContent = bits.join(" · ") || "✓ Dossier enregistré";
    $("#vdir-input").value = "";
    await loadSettings();
    buildSettings();
  } catch (e) { $("#vdir-status").textContent = e.message; toast(e.message, true); }
}
$("#vdir-move").addEventListener("click", () => setVoicesDir($("#vdir-input").value.trim(), true));
$("#vdir-use").addEventListener("click", () => setVoicesDir($("#vdir-input").value.trim(), false));
$("#vdir-reset").addEventListener("click", () => setVoicesDir("", false));
$("#vdir-open").addEventListener("click", async () => {
  try { await postJSON("/api/voices-dir/open", {}); } catch (e) { toast(e.message, true); }
});
loadVoicesDir();

// ------------------------------------------------------------------ IA rédactrices
let LLM = [];
const LLM_OPEN = new Set();
const KIND = { cli: "compte connecté", api: "clé API", local: "local" };
function llmBody(w) {
  const custom = w.custom ? `
      <div class="field"><label>Nom</label><input class="l-label" value="${esc(w.label)}"></div>
      <div class="field"><label>Adresse de l'API (base URL)</label><input class="l-url" value="${esc(w.base_url)}" placeholder="https://.../v1"></div>` : "";
  const key = w.key_env || w.custom ? `
      <div class="field"><label>Clé API ${w.custom ? "(optionnelle)" : ""}</label>
        <div class="row wrap">
          <input class="l-key" type="password" autocomplete="off" placeholder="${w.has_key ? "clé enregistrée, laisser vide pour la garder" : esc(w.key_env || "aucune clé")}">
          ${w.has_key ? `<button class="btn tiny ghost danger l-delkey">Effacer la clé</button>` : ""}
          ${w.signup ? `<a class="small" href="${esc(w.signup)}" target="_blank" rel="noopener">Obtenir une clé</a>` : ""}
        </div></div>` : "";
  return `${custom}
      <div class="field"><label>Modèle</label>
        <div class="row">
          <input class="l-model" list="dl-${w.name}" placeholder="${w.kind === "local" ? "auto : le 1er chargé" : w.kind === "cli" ? "par défaut" : "nom du modèle"}" value="${esc(w.model)}">
          <datalist id="dl-${w.name}"></datalist>
          ${w.kind !== "cli" ? `<button class="btn tiny ghost l-list" title="Demande la liste des modèles au fournisseur">Lister</button>` : ""}
        </div></div>
      ${key}
      ${w.kind === "cli" ? `<p class="hint">Utilise le compte déjà connecté dans le terminal (${esc(w.name)}).</p>` : ""}
      ${w.custom ? `<div class="row end"><button class="btn tiny ghost danger l-remove">Supprimer ce fournisseur</button><button class="btn tiny l-csave">Enregistrer</button></div>` : ""}`;
}
function renderLLM() {
  LLM = [...LLM.filter((w) => w.enabled), ...LLM.filter((w) => !w.enabled)];  // les IA actives d'abord
  const row = (w, i) => {
    const open = LLM_OPEN.has(w.name);
    return `<div class="llm-row ${w.enabled ? "" : "off"} ${open ? "open" : ""}" data-i="${i}">
    <div class="l-head">
      <label class="toggle" title="Utiliser cette IA"><input type="checkbox" class="l-on" ${w.enabled ? "checked" : ""}><span></span></label>
      <button class="l-open" aria-expanded="${open}">
        <span class="l-title"><b>${esc(w.label)}</b>
          <span class="muted small">${w.custom ? "compatible OpenAI" : KIND[w.kind]}${w.search ? ", recherche web" : ""}${w.model ? `, ${esc(w.model)}` : ""}</span></span>
        <span class="pill ${w.available ? "on" : "off"}">${w.available ? "prêt" : esc(w.reason)}</span>
        <span class="chev" aria-hidden="true"></span>
      </button>
      <div class="l-move"><button class="btn tiny ghost" data-mv="-1" title="Monter" aria-label="Monter">↑</button><button class="btn tiny ghost" data-mv="1" title="Descendre" aria-label="Descendre">↓</button></div>
    </div>
    ${open ? `<div class="l-body">${llmBody(w)}</div>` : ""}
  </div>`;
  };
  const rows = LLM.map(row), active = LLM.filter((w) => w.enabled).length;
  const moreOpen = LLM_OPEN.has("__more");
  $("#llm-list").innerHTML = (active ? rows.slice(0, active).join("") : `<p class="hint">Aucune IA active : un script simple sera fait avec les résumés.</p>`)
    + (LLM.length > active ? `<details class="llm-more" ${moreOpen ? "open" : ""}><summary>Autres fournisseurs (${LLM.length - active}), désactivés</summary>
      ${rows.slice(active).join("")}</details>` : "") + `<div class="llm-add">${LLM_OPEN.has("__new") ? `<div class="l-body l-new">
      <h4>Fournisseur compatible OpenAI</h4>
      <p class="hint">Tout service qui suit l'API OpenAI (/chat/completions) : Together, Fireworks, Perplexity, un serveur vLLM ou llama.cpp chez toi…</p>
      <div class="grid2">
        <div class="field"><label>Nom</label><input class="n-label" placeholder="Ex. : Together AI"></div>
        <div class="field"><label>Adresse de l'API (base URL)</label><input class="n-url" placeholder="https://api.together.xyz/v1"></div>
        <div class="field"><label>Modèle</label><input class="n-model" placeholder="Ex. : meta-llama/Llama-4-70B"></div>
        <div class="field"><label>Clé API (optionnelle)</label><input class="n-key" type="password" autocomplete="off"></div>
      </div>
      <div class="row end"><button class="btn ghost n-cancel">Annuler</button><button class="btn primary n-save">Ajouter</button></div>
    </div>` : `<button class="btn ghost n-open">Ajouter un fournisseur compatible OpenAI</button>`}</div>`;
}
function loadLLM() { LLM = META.writers.map((w) => ({ ...w })); renderLLM(); loadImg(); }

// ------------------------------------------------------------------ fournisseurs d'images
let IMG = [];
const IMG_OPEN = new Set();
function renderImg() {
  $("#img-list").innerHTML = IMG.map((w, i) => {
    const open = IMG_OPEN.has(w.name);
    return `<div class="llm-row ${w.enabled ? "" : "off"} ${open ? "open" : ""}" data-i="${i}">
    <div class="l-head">
      <label class="toggle" title="Utiliser ce fournisseur"><input type="checkbox" class="l-on" ${w.enabled ? "checked" : ""}><span></span></label>
      <button class="l-open" aria-expanded="${open}">
        <span class="l-title"><b>${esc(w.label)}</b><span class="muted small">${esc(w.cost)}${w.model ? `, ${esc(w.model)}` : ""}</span></span>
        <span class="pill ${w.available ? "on" : "off"}">${w.available ? "prêt" : esc(w.reason)}</span>
        <span class="chev" aria-hidden="true"></span>
      </button>
      <div class="l-move"><button class="btn tiny ghost" data-mv="-1" aria-label="Monter">↑</button><button class="btn tiny ghost" data-mv="1" aria-label="Descendre">↓</button></div>
    </div>
    ${open ? `<div class="l-body">
      <div class="field"><label>Modèle</label><input class="l-model" value="${esc(w.model)}" placeholder="${w.name === "pollinations" ? "par défaut" : w.name === "gemini" ? "par défaut" : "nom du modèle d'image"}"></div>
      ${w.key_env ? `<div class="field"><label>Clé API${w.key_optional ? " (facultative)" : ""}</label><div class="row wrap">
        <input class="l-key" type="password" autocomplete="off" placeholder="${w.has_key ? "clé enregistrée, laisser vide pour la garder" : esc(w.key_env)}">
        ${w.has_key ? `<button class="btn tiny ghost danger l-delkey">Effacer la clé</button>` : ""}
        <a class="small" href="${esc(w.signup)}" target="_blank" rel="noopener">${w.key_optional ? "Créer un compte" : "Obtenir une clé"}</a></div>
        ${["openai", "xai"].includes(w.name) ? `<p class="hint">Même clé que l'IA rédactrice ${w.name === "xai" ? "Grok" : "OpenAI"}.</p>` : ""}</div>`
      : `<p class="hint">Utilise la clé du CLI gemini-api (gemini-api configure). La facturation Google doit être activée.</p>`}
    </div>` : ""}</div>`;
  }).join("");
}
function loadImg() { IMG = (META.image_gen || []).map((w) => ({ ...w })); renderImg(); }
function syncImgInputs() {
  $$("#img-list .llm-row").forEach((row) => {
    const w = IMG[+row.dataset.i];
    w.enabled = $(".l-on", row).checked;
    if ($(".l-model", row)) w.model = $(".l-model", row).value.trim();
    if ($(".l-key", row)?.value) w.newKey = $(".l-key", row).value;
  });
}
async function saveImg(keys = {}) {
  syncImgInputs();
  IMG.forEach((w) => { if (w.newKey) keys[w.key_env] = w.newKey; });
  const r = await postJSON("/api/images/config", { providers: IMG.map(({ name, enabled, model }) => ({ name, enabled, model })), keys });
  META.image_gen = r.providers;
  META.ai_images = r.providers.some((w) => w.enabled && w.available);
  loadImg();
  syncSettings();
}
$("#img-list").addEventListener("click", async (e) => {
  const row = e.target.closest(".llm-row");
  if (!row) return;
  const i = +row.dataset.i, w = IMG[i];
  if (e.target.closest(".l-open")) { syncImgInputs(); IMG_OPEN.has(w.name) ? IMG_OPEN.delete(w.name) : IMG_OPEN.add(w.name); renderImg(); return; }
  if (e.target.dataset.mv) {
    syncImgInputs();
    const j = i + +e.target.dataset.mv;
    if (j >= 0 && j < IMG.length) { [IMG[i], IMG[j]] = [IMG[j], IMG[i]]; renderImg(); }
  }
  if (e.target.classList.contains("l-delkey") && (await confirmBox(`Effacer la clé ${w.key_env} du fichier .env ?`, "Effacer la clé"))) {
    try { await saveImg({ [w.key_env]: "" }); toast("✓ Clé effacée"); } catch (err) { toast(err.message, true); }
  }
});
$("#img-list").addEventListener("change", (e) => { if (e.target.classList.contains("l-on")) { syncImgInputs(); renderImg(); } });
$("#img-save").addEventListener("click", async () => {
  try { await saveImg(); toast("✓ Fournisseurs d'images enregistrés"); } catch (err) { toast(err.message, true); }
});
function syncLLMInputs() {
  $$("#llm-list .llm-row").forEach((row) => {
    const w = LLM[+row.dataset.i];
    w.enabled = $(".l-on", row).checked;
    if ($(".l-model", row)) w.model = $(".l-model", row).value;
    if ($(".l-key", row)?.value) w.newKey = $(".l-key", row).value;
  });
}
async function llmRefresh(list) {
  META.writers = list;
  loadLLM();
  buildNews();
}
$("#llm-list").addEventListener("click", async (e) => {
  const t = e.target;
  if (t.closest(".n-open")) { LLM_OPEN.add("__new"); syncLLMInputs(); renderLLM(); $(".n-label").focus(); return; }
  if (t.closest(".n-cancel")) { LLM_OPEN.delete("__new"); renderLLM(); return; }
  if (t.closest(".n-save")) {
    const box = t.closest(".l-new");
    const body = { label: $(".n-label", box).value, base_url: $(".n-url", box).value, model: $(".n-model", box).value, key: $(".n-key", box).value };
    try {
      const list = await postJSON("/api/llm/custom", body);
      LLM_OPEN.delete("__new");
      toast(`✓ ${body.label} ajouté à la fin de la liste`);
      llmRefresh(list);
    } catch (err) { toast(err.message, true); }
    return;
  }
  const row = t.closest(".llm-row");
  if (!row) return;
  const i = +row.dataset.i, w = LLM[i];
  if (t.closest(".l-open")) {
    syncLLMInputs();
    LLM_OPEN.has(w.name) ? LLM_OPEN.delete(w.name) : LLM_OPEN.add(w.name);
    renderLLM();
    return;
  }
  if (t.dataset.mv) {
    syncLLMInputs();
    const j = i + +t.dataset.mv;
    if (j >= 0 && j < LLM.length) { [LLM[i], LLM[j]] = [LLM[j], LLM[i]]; renderLLM(); }
  }
  if (t.classList.contains("l-list")) {
    t.textContent = "…";
    try {
      const models = await api(`/api/llm/models/${w.name}`);
      $(`#dl-${w.name}`).innerHTML = models.map((m) => `<option value="${esc(m)}">`).join("");
      toast(`${models.length} modèles : clique dans le champ Modèle pour choisir`);
    } catch (err) { toast(err.message, true); }
    t.textContent = "Lister";
  }
  if (t.classList.contains("l-delkey") && (await confirmBox(`Effacer la clé de ${w.label} du fichier .env ?`, "Effacer la clé"))) {
    try { llmRefresh(await postJSON("/api/llm", { keys: { [w.name]: "" } })); toast("✓ Clé effacée"); }
    catch (err) { toast(err.message, true); }
  }
  if (t.classList.contains("l-csave")) {
    syncLLMInputs();
    const body = { id: w.name, label: $(".l-label", row).value, base_url: $(".l-url", row).value, model: w.model, key: w.newKey || "" };
    try { llmRefresh(await postJSON("/api/llm/custom", body)); toast("✓ Fournisseur enregistré"); }
    catch (err) { toast(err.message, true); }
  }
  if (t.classList.contains("l-remove") && (await confirmBox(`Supprimer ${w.label} et sa clé ?`, "Supprimer"))) {
    try { llmRefresh(await api(`/api/llm/custom/${w.name}`, { method: "DELETE" })); toast("✓ Fournisseur supprimé"); }
    catch (err) { toast(err.message, true); }
  }
});
$("#llm-list").addEventListener("toggle", (e) => {
  if (e.target.classList?.contains("llm-more")) e.target.open ? LLM_OPEN.add("__more") : LLM_OPEN.delete("__more");
}, true);
$("#llm-list").addEventListener("change", (e) => { if (e.target.classList.contains("l-on")) { syncLLMInputs(); renderLLM(); } });
$("#llm-save").addEventListener("click", async () => {
  syncLLMInputs();
  const body = { writers: LLM.filter((w) => w.enabled).map((w) => w.name), models: {}, keys: {} };
  LLM.forEach((w) => { body.models[w.name] = w.model; if (w.newKey) body.keys[w.name] = w.newKey; });
  try { llmRefresh(await postJSON("/api/llm", body)); toast("✓ IA rédactrices enregistrées"); }
  catch (err) { toast(err.message, true); }
});

$("#yt-client").addEventListener("change", async (e) => {
  const fd = new FormData();
  fd.append("file", e.target.files[0]);
  e.target.value = "";
  try { await api("/api/youtube/client", { method: "POST", body: fd }); toast("✓ Identifiants enregistrés"); loadSettings(); }
  catch (err) { toast(err.message, true); }
});
$("#yt-login").addEventListener("click", async () => {
  toast("Autorise Actucast dans l'onglet Google qui s'ouvre…");
  try {
    const { job } = await postJSON("/api/youtube/login");
    await followJob(job);
    toast("✓ Chaîne connectée");
  } catch (e) { toast(e.message, true); }
  loadSettings();
});
$("#yt-logout").addEventListener("click", async () => { await postJSON("/api/youtube/logout"); loadSettings(); });

function refreshStatus() {
  $("#engine-status").innerHTML = META.voices.map((g) => `<span class="pill ${g.available ? "on" : "off"}" title="${esc(g.reason || "")}">${esc(g.engine)}</span>`).join("");
}

// menu des réglages : section visible soulignée
const setLinks = $$(".settings-nav a");
const spy = new IntersectionObserver((items) => items.forEach((it) => {
  if (it.isIntersecting) setLinks.forEach((a) => a.classList.toggle("active", a.getAttribute("href") === "#" + it.target.id));
}), { rootMargin: "-90px 0px -60% 0px" });
$$(".set-section").forEach((s) => spy.observe(s));
setLinks.forEach((a) => a.addEventListener("click", (e) => {
  e.preventDefault();
  $(a.getAttribute("href")).scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}));

// ------------------------------------------------------------------ démarrage
$("#modal-close").addEventListener("click", closeModal);
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });

document.addEventListener("DOMContentLoaded", async function init() {
  try {
    const saved = JSON.parse(localStorage.getItem(DRAFT_KEY) || "null");
    if (saved && Array.isArray(saved.slides)) state = { ...state, ...saved, options: saved.options || {} };
  } catch { /* brouillon illisible : on repart de zéro */ }
  META = await api("/api/meta");
  buildSettings();
  syncHeader();
  renderSlides();
  refreshStatus();
  startStudio();
  if ($("#tab-cut").classList.contains("active")) montage.tab("cut");
});

const settingsPanel = $(".panel");
new ResizeObserver(() => {
  settingsPanel.style.top = `min(76px, calc(100vh - ${settingsPanel.offsetHeight + 16}px))`;
}).observe(settingsPanel);
