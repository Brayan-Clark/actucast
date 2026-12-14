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
  $("#modal-body").innerHTML = html;
  $("#modal").classList.remove("hidden");
  return $("#modal-body");
}
function closeModal() {
  $("#modal").classList.add("hidden");
  $$("#modal-body video").forEach((v) => v.pause());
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
  localStorage.setItem(DRAFT_KEY, JSON.stringify(state));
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
  let d = mode === "voice" ? (n ? n / 14 + 0.9 : 3) : Math.max(3, n / (META?.defaults.reading_speed || 15) + 1);
  if (s.duration) d = mode === "voice" && n ? Math.max(d, +s.duration) : +s.duration;
  return d;
}

function updateEstimate() {
  const o = state.options;
  let total = state.slides.reduce((a, s) => a + estimateSlide(s), 0);
  if (o.intro) total += 4;
  if (o.outro) total += 3.5;
  $("#total-estimate").textContent = state.slides.length
    ? `${state.slides.length} slide${state.slides.length > 1 ? "s" : ""} · durée estimée ≈ ${fmtDur(total)}` : "";
  $$(".slide").forEach((el) => {
    const s = state.slides.find((x) => x.id === el.dataset.id);
    if (s) $(".s-est", el).textContent = `≈ ${fmtDur(estimateSlide(s))}`;
  });
}

// ------------------------------------------------------------------ onglets
$$(".tab-btn").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
function showTab(name) {
  $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab-page").forEach((p) => p.classList.toggle("active", p.id === "tab-" + name));
  if (name === "history") loadHistory();
  if (name === "settings") loadSettings();
  if (name === "news") buildNews();
}

// ------------------------------------------------------------------ slides
function newSlide(media = null, extra = {}) {
  return { id: uid(), text: "", title: "", duration: "", image_prompt: "", highlight: "", voice: "", image_credit: null, sources: [], media, ...extra };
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
    const thumb = m
      ? (m.kind === "video" ? `<video src="${m.url}" muted preload="metadata"></video><span class="badge">🎞 vidéo</span>` : `<img src="${m.url}" alt="">`)
      : `<div class="ph">📝 Slide texte<br><span class="small">fond du thème${META?.ai_images ? "<br>ou image IA" : ""}</span></div>`;
    return `<div class="slide" draggable="true" data-id="${s.id}">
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
          <input class="s-hl" placeholder="Chiffre clé (ex. 67,3 %) — animé en Motion design" value="${esc(s.highlight)}">
          <input class="s-voice" placeholder="Voix (optionnel)" title="Nom (ou partie du nom) d'une voix pour ce slide" value="${esc(s.voice)}">
        </div>
        ${s.image_credit ? `<span class="muted small">Image : ${esc(s.image_credit)}</span>` : ""}
        ${!m && META?.ai_images ? `<input class="s-prompt" placeholder="🖼 Prompt d'image IA (optionnel, si « Images IA » est activé)" value="${esc(s.image_prompt)}">` : ""}
        <div class="slide-foot">
          <span class="muted small s-est"></span><span class="spacer"></span>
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
  if (e.target.classList.contains("s-text")) s.text = e.target.value;
  if (e.target.classList.contains("s-title")) s.title = e.target.value;
  if (e.target.classList.contains("s-dur")) s.duration = e.target.value;
  if (e.target.classList.contains("s-prompt")) s.image_prompt = e.target.value;
  if (e.target.classList.contains("s-hl")) s.highlight = e.target.value;
  if (e.target.classList.contains("s-voice")) s.voice = e.target.value;
  saveDraft();
});

$("#slides").addEventListener("click", async (e) => {
  const s = slideOf(e.target);
  if (!s) return;
  const i = state.slides.indexOf(s);
  const act = e.target.dataset.act;
  if (e.target.closest(".thumb")) return pickFileFor(s);
  if (!act) return;
  if (act === "del") state.slides.splice(i, 1);
  if (act === "dup") state.slides.splice(i + 1, 0, { ...s, id: uid() });
  if (act === "up" && i > 0) [state.slides[i - 1], state.slides[i]] = [state.slides[i], state.slides[i - 1]];
  if (act === "down" && i < state.slides.length - 1) [state.slides[i + 1], state.slides[i]] = [state.slides[i], state.slides[i + 1]];
  if (act === "unmedia") { s.media = null; s.image_credit = null; }
  saveDraft();
  renderSlides();
});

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
    highlight: s.highlight || "", voice: s.voice || "", image_credit: s.image_credit || null, sources: s.sources || [] }));
  state.slides = replace ? slides : state.slides.concat(slides);
  if (data.title) state.title = data.title;
  if (data.hashtags?.length) state.hashtags = data.hashtags.join(" ");
  if (replace) Object.assign(state, { hook: "", youtube_title: "", sources: [], lang: "" });
  for (const k of ["hook", "youtube_title", "lang"]) if (data[k]) state[k] = data[k];
  if (data.sources?.length) state.sources = data.sources;
  syncHeader();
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
  Object.assign(state, { title: "", hook: "", youtube_title: "", sources: [], lang: "" });
  syncHeader();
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
    src.map((x) => `• ${esc(x.source || "")} — <a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title || x.url)}</a>`).join("<br>") : "";
  if (state.hook || src.length) $("#extra-head").open = true;
}
$("#video-title").addEventListener("input", (e) => { state.title = e.target.value; saveDraft(); });
$("#video-hook").addEventListener("input", (e) => { state.hook = e.target.value; saveDraft(); });
$("#video-yt-title").addEventListener("input", (e) => { state.youtube_title = e.target.value; saveDraft(); });
$("#hashtags").addEventListener("input", (e) => { state.hashtags = e.target.value; saveDraft(); });

function buildSettings() {
  const d = META.defaults;
  const o = state.options;
  for (const k of ["mode", "theme", "transitions", "text_style", "resolution", "music_volume", "renderer", "voice_mode", ...BOOL_OPTS]) if (o[k] === undefined) o[k] = d[k];
  if (o.translate === undefined) o.translate = "";
  if (o.renderer === "hyperframes" && !META.hyperframes.ok) o.renderer = "ffmpeg";
  if (!o.formats) o.formats = [...d.formats];
  if (o.voice === undefined) o.voice = "";

  $("#transitions").innerHTML = `<option value="random">Aléatoires</option><option value="none">Aucune (coupe sèche)</option>` +
    META.transitions.map((t) => `<option value="${t}">${t}</option>`).join("");

  let vopts = `<option value="">🎲 Aléatoire (meilleur moteur dispo)</option>`;
  for (const g of META.voices) {
    const vs = g.voices.filter((v) => v.enabled && v.ready);
    if (!vs.length) continue;
    vopts += `<optgroup label="${esc(g.label)}${g.available ? "" : " — indisponible"}">` +
      vs.map((v) => `<option value="${esc(v.name)}" ${g.available ? "" : "disabled"}>${esc(v.name)}</option>`).join("") + `</optgroup>`;
  }
  $("#voice").innerHTML = vopts;

  $("#themes").innerHTML = META.themes.map((t) => `<button class="theme" data-value="${t.key}">
    <div class="sw" style="background:${t.bg}">${t.colors.map((c) => `<i style="background:${c}"></i>`).join("")}</div><b>${esc(t.name)}</b></button>`).join("");
  $("#ai-toggle").classList.toggle("hidden", !META.ai_images);

  syncSettings();
}

function syncSettings() {
  const o = state.options;
  $$("#mode button").forEach((b) => b.classList.toggle("active", b.dataset.value === o.mode));
  $$("#renderer button").forEach((b) => b.classList.toggle("active", b.dataset.value === o.renderer));
  $$("#renderer button[data-value=hyperframes]").forEach((b) => { b.disabled = !META.hyperframes.ok; });
  $("#renderer-hint").textContent = !META.hyperframes.ok ? META.hyperframes.reason
    : o.renderer === "hyperframes" ? "Animations, chiffres clés, karaoké animé. Compte ≈ 1 min de calcul par minute de vidéo et par format." : "";
  $$("[data-only=hf]").forEach((el) => el.classList.toggle("hidden", o.renderer !== "hyperframes"));
  $$("#formats button").forEach((b) => b.classList.toggle("active", o.formats.includes(b.dataset.value)));
  $$("#themes .theme").forEach((b) => b.classList.toggle("active", b.dataset.value === o.theme));
  for (const k of ["transitions", "text_style", "resolution", "music_volume", "voice_mode", "translate"]) $("#" + k).value = o[k] ?? "";
  $("#voice").value = o.voice || "";
  BOOL_OPTS.forEach((k) => { $("#" + k).checked = !!o[k]; });
  const voice = o.mode === "voice";
  $("#voice-field").classList.toggle("hidden", !voice);
  $$("[data-only=voice]").forEach((el) => el.classList.toggle("hidden", !voice));
  const el = META.voices.find((g) => g.engine === "elevenlabs");
  $("#voice-hint").textContent = voice && el && !el.available ? "ElevenLabs inactif (pas de clé) → MeloTTS / Piper." : "";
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
["transitions", "text_style", "resolution", "music_volume", "voice", "voice_mode", "translate"].forEach((k) =>
  $("#" + k).addEventListener("input", (e) => { state.options[k] = k === "resolution" ? +e.target.value : k === "music_volume" ? +e.target.value : e.target.value; saveDraft(); }));
BOOL_OPTS.forEach((k) => $("#" + k).addEventListener("change", (e) => { state.options[k] = e.target.checked; syncSettings(); saveDraft(); }));

// écouter une voix
async function playVoice(name, btn) {
  if (!name) return toast("Choisis une voix précise pour l'écouter");
  const old = btn.textContent;
  btn.textContent = "…";
  btn.disabled = true;
  try {
    const r = await fetch("/api/preview-voice", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) });
    if (!r.ok) throw new Error((await r.json()).error || "Erreur");
    const player = $("#audio-player");
    player.src = URL.createObjectURL(await r.blob());
    player.play();
  } catch (e) { toast(e.message, true); }
  btn.textContent = old;
  btn.disabled = false;
}
$("#btn-preview-voice").addEventListener("click", (e) => playVoice($("#voice").value, e.currentTarget));

// ------------------------------------------------------------------ génération
function renderOptions() {
  const o = { ...state.options };
  if (!o.voice) delete o.voice;
  if (!o.translate) delete o.translate;
  return o;
}

function payload() {
  return {
    title: state.title, hashtags: state.hashtags, hook: state.hook, youtube_title: state.youtube_title,
    sources: state.sources, lang: state.lang,
    slides: state.slides.map(({ text, title, duration, image_prompt, media, highlight, voice, image_credit, sources }) =>
      ({ text, title, duration, image_prompt, media, highlight, voice, image_credit, sources })),
    options: renderOptions(),
  };
}

async function generate(preview) {
  if (!state.slides.length) return toast("Ajoute au moins un slide", true);
  const body = payload();
  if (preview) body.options.preview = true;
  try {
    const { job } = await postJSON("/api/render", body);
    startJob(job);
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
  showResult(entry, $("#result-card"));
  $("#result-card").classList.remove("hidden");
  $("#result-card").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function downloadsHTML(e) {
  if (e.preview) return `<span class="muted small">Aperçu basse qualité : rien n'est gardé dans l'historique.</span>`;
  const links = Object.entries(e.videos).map(([f, p]) => `<a class="btn tiny" href="/download/${p}">⬇ Vidéo ${f}</a>`);
  Object.entries(e.thumbnails || {}).forEach(([f, p]) => links.push(`<a class="btn tiny ghost" href="/download/${p}">🖼 Miniature ${f}</a>`));
  links.push(`<a class="btn tiny ghost" href="/download/${e.srt}">💬 Sous-titres .srt</a>`);
  links.push(`<button class="btn tiny ghost" data-copy="${e.description}">📝 Copier la description</button>`);
  Object.entries(e.published || {}).forEach(([k, u]) => links.push(`<a class="btn tiny ghost" href="${esc(u)}" target="_blank" rel="noopener">▶ ${k === "youtube" ? "YouTube" : "Short"}</a>`));
  return links.join("");
}

function showResult(entry, root) {
  const formats = Object.keys(entry.videos);
  const fbox = $("[id$=formats]", root) || $(".r-formats", root);
  const video = $("video", root);
  fbox.innerHTML = formats.map((f, i) => `<button data-f="${f}" class="${i ? "" : "active"}">${f}</button>`).join("");
  const play = (f) => {
    video.src = `/media/output/${entry.videos[f]}`;
    video.style.maxWidth = f === "9:16" ? "300px" : f === "1:1" ? "440px" : "100%";
    video.style.margin = "10px auto";
    $$("button", fbox).forEach((b) => b.classList.toggle("active", b.dataset.f === f));
  };
  fbox.onclick = (ev) => ev.target.dataset.f && play(ev.target.dataset.f);
  play(formats[0]);
  $("[id$=downloads]", root).innerHTML = downloadsHTML(entry);
}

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
  if (!items.length) { box.innerHTML = `<div class="empty">Aucune vidéo pour l'instant.</div>`; return; }
  box.innerHTML = items.map((e) => {
    const thumb = e.thumbnails?.["16:9"] || Object.values(e.thumbnails || {})[0];
    const voice = e.engine ? `${e.engine} · ${e.voices.join(", ")}` : "lecture (sans voix)";
    return `<div class="h-card" data-id="${e.id}">
      <div class="h-thumb" data-act="view">${thumb ? `<img src="/media/output/${thumb}" loading="lazy" alt="">` : ""}
        <span class="play">▶</span><span class="dur">${fmtDur(e.duration)}</span></div>
      <div class="h-info"><b>${esc(e.title)}</b>
        <span class="muted small">${new Date(e.date).toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" })} · ${e.slides} slides</span>
        <div class="h-tags">${Object.keys(e.videos).map((f) => `<span class="tag">${f}</span>`).join("")}<span class="tag">${esc(voice)}</span><span class="tag">${esc(e.theme)}</span>${e.options?.renderer === "hyperframes" ? `<span class="tag">✨ motion</span>` : ""}${e.lang && e.lang !== "fr" ? `<span class="tag">${esc(e.lang)}</span>` : ""}</div>
        ${Object.entries(e.published || {}).map(([k, u]) => `<a class="small" href="${esc(u)}" target="_blank" rel="noopener">▶ ${k === "youtube" ? "En ligne sur YouTube" : "Short"}</a>`).join(" · ")}</div>
      <div class="h-actions">
        <button class="btn tiny" data-act="view">▶ Voir</button>
        <button class="btn tiny ghost" data-act="edit">✏️ Modifier</button>
        <button class="btn tiny ghost" data-act="redo">🔁 Refaire</button>
        <button class="btn tiny ghost" data-act="publish" title="Publier sur YouTube">📤 YouTube</button>
        <button class="btn tiny ghost danger" data-act="del">🗑</button>
      </div></div>`;
  }).join("");
  box.onclick = async (ev) => {
    const act = ev.target.closest("[data-act]")?.dataset.act;
    const card = ev.target.closest(".h-card");
    if (!act || !card) return;
    const entry = items.find((x) => x.id === card.dataset.id);
    if (act === "view") viewEntry(entry);
    if (act === "edit") editEntry(entry);
    if (act === "redo") redoEntry(entry);
    if (act === "publish") publishEntry(entry);
    if (act === "del" && (await confirmBox(`Supprimer « ${entry.title} » et ses fichiers ?`, "Supprimer"))) {
      await api(`/api/history/${entry.id}`, { method: "DELETE" });
      loadHistory();
    }
  };
}

function viewEntry(entry) {
  const body = modal(`<h3>${esc(entry.title)}</h3><div class="chips small-chips r-formats"></div><video controls autoplay playsinline></video>
    <div class="downloads" id="modal-downloads"></div>`);
  showResult(entry, body);
}

async function editEntry(entry) {
  if (!(await askReplace())) return;
  try {
    const data = await api(`/api/history/${entry.id}/project`);
    applyImport(data);
    Object.assign(state.options, data.options || {});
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

async function followJob(id, onTick) {
  for (;;) {
    let j;
    try { j = await api(`/api/jobs/${id}`); } catch { await new Promise((r) => setTimeout(r, 1500)); continue; }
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
  if (!newsTopic && META.topics.length) newsTopic = (META.topics.find((t) => t.key === "tech_ia") || META.topics[0]).key;
  $("#topics").innerHTML = META.topics.map((t) => `<button class="topic ${t.key === newsTopic && !$("#news-subject").value.trim() ? "active" : ""}" data-key="${t.key}">
    <b>${esc(t.name)}</b><span class="muted small">${esc(t.description)}</span><span class="muted small">${t.feeds} sources</span></button>`).join("");
  const ready = META.writers.filter((w) => w.enabled && w.available);
  $("#writers-status").innerHTML = "Rédaction (dans l'ordre) : " + (ready.length ? ready.map((w) => esc(w.label.split(" (")[0])).join(" → ")
    : "aucune IA disponible → script simple à partir des résumés") + ` · <a href="#" id="go-llm">changer</a>`;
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

async function runNews(auto) {
  const subject = $("#news-subject").value.trim();
  if (!subject && !newsTopic) return toast("Choisis un thème", true);
  if (!auto && state.slides.length && !(await confirmBox("Le script remplacera les slides actuels de l'onglet Créer. Continuer ?", "Continuer"))) return;
  const body = {
    topic: newsTopic, subject, hours: +$("#news-hours").value, stories: +$("#news-stories").value || null,
    images: $("#news-images").value, lang: $("#news-lang").value, search: $("#news-search").checked,
    auto, publish: auto && $("#news-publish").checked, options: renderOptions(),
  };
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
    if (auto) {
      $("#news-msg").textContent = "✅ Vidéo prête";
      finishJob(j.result);
      $("#progress-card").classList.add("hidden");
      showTab("create");
    } else {
      applyImport(j.result.project);
      $("#news-msg").textContent = "✅ Script prêt : relis-le dans l'onglet Créer";
      showTab("create");
    }
  } catch (e) {
    $("#news-msg").textContent = "❌ " + e.message;
    toast(e.message, true);
  }
  $("#news-script").disabled = $("#news-auto").disabled = false;
}
$("#news-script").addEventListener("click", () => runNews(false));
$("#news-auto").addEventListener("click", () => runNews(true));

function redoEntry(entry) {
  const voiceSel = $("#voice").innerHTML;
  const body = modal(`<h3>🔁 Refaire « ${esc(entry.title)} »</h3>
    <p class="muted small">Même musique, mêmes couleurs, mêmes transitions. Change ce que tu veux :</p>
    <div class="field"><label>Voix</label><select id="redo-voice">${voiceSel}</select></div>
    <div class="field"><label>Formats</label><div class="chips" id="redo-formats">
      ${["16:9", "9:16", "1:1"].map((f) => `<button data-value="${f}" class="${entry.videos[f] ? "active" : ""}">${f}</button>`).join("")}</div></div>
    <div class="field"><label>Thème</label><select id="redo-theme">${META.themes.map((t) => `<option value="${t.key}" ${t.key === entry.theme ? "selected" : ""}>${esc(t.name)}</option>`).join("")}</select></div>
    <div class="row" style="justify-content:flex-end"><button class="btn primary" id="redo-go">Lancer</button></div>`);
  $("#redo-voice", body).value = "";
  $("#redo-formats", body).onclick = (e) => e.target.dataset.value && e.target.classList.toggle("active");
  $("#redo-go", body).onclick = async () => {
    const formats = $$("#redo-formats .active", body).map((b) => b.dataset.value);
    if (!formats.length) return toast("Choisis au moins un format", true);
    const opts = { formats, theme: $("#redo-theme", body).value };
    if ($("#redo-voice", body).value) opts.voice = $("#redo-voice", body).value;
    try { const { job } = await postJSON(`/api/redo/${entry.id}`, opts); closeModal(); startJob(job); }
    catch (e) { toast(e.message, true); }
  };
}

// ------------------------------------------------------------------ page réglages
async function loadSettings() {
  META = await api("/api/meta");
  const lb = $("#logo-box");
  lb.innerHTML = META.logo ? `<img src="/api/logo?t=${Date.now()}" alt="logo">` : `<span class="muted small">Pas de logo</span>`;
  $("#music-list").innerHTML = META.music.length ? META.music.map((m) => `<div class="list-item"><span class="name">🎵 ${esc(m)}</span>
      <button class="btn tiny ghost" data-play="${esc(m)}">▶</button><button class="btn tiny ghost danger" data-del="${esc(m)}">✕</button></div>`).join("")
    : `<div class="muted small">Aucune — musique générée automatiquement à chaque vidéo.</div>`;
  $("#el-status").innerHTML = META.elevenlabs_key ? "✅ Clé enregistrée." : "Aucune clé.";
  loadLLM();
  const yt = META.youtube || {};
  $("#yt-status").innerHTML = !yt.configured ? "❌ Pas de fichier d'identifiants." :
    yt.connected ? `✅ Connecté${yt.channel ? " à <b>" + esc(yt.channel) + "</b>" : ""}.` : "Identifiants OK — clique sur « Se connecter ».";
  $("#yt-login").disabled = !yt.configured;
  $("#yt-logout").classList.toggle("hidden", !yt.connected);
  $("#voices-list").innerHTML = META.voices.map((g) => `<div class="voice-group"><h4>${esc(g.label)}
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

// ------------------------------------------------------------------ IA rédactrices
let LLM = [];
const KIND = { cli: "compte connecté", api: "clé API", local: "local" };
function renderLLM() {
  $("#llm-list").innerHTML = LLM.map((w, i) => `<div class="llm-row ${w.enabled ? "" : "off"}" data-i="${i}">
    <label class="toggle"><input type="checkbox" class="l-on" ${w.enabled ? "checked" : ""}><span></span></label>
    <div class="l-name"><b>${esc(w.label)}</b>
      <span class="muted small">${KIND[w.kind]}${w.search ? " · 🌐 recherche web" : ""}</span>
      <span class="pill ${w.available ? "on" : "off"}">${w.available ? "prêt" : esc(w.reason)}</span></div>
    <div class="l-fields">
      <input class="l-model" list="dl-${w.name}" placeholder="${w.kind === "local" ? "modèle (auto : le 1er chargé)" : w.kind === "cli" ? "modèle (défaut)" : "modèle"}" value="${esc(w.model)}">
      <datalist id="dl-${w.name}"></datalist>
      ${w.kind !== "cli" ? `<button class="btn tiny ghost l-list" title="Voir les modèles disponibles">Lister</button>` : ""}
      ${w.key_env ? `<input class="l-key" type="password" placeholder="${w.has_key ? "clé enregistrée ✓ (laisser vide)" : w.key_env}">
        ${w.signup ? `<a class="small" href="${esc(w.signup)}" target="_blank" rel="noopener">obtenir une clé</a>` : ""}` : ""}
    </div>
    <div class="l-move"><button class="btn tiny ghost" data-mv="-1">↑</button><button class="btn tiny ghost" data-mv="1">↓</button></div>
  </div>`).join("");
}
function loadLLM() { LLM = META.writers.map((w) => ({ ...w })); renderLLM(); }
function syncLLMInputs() {
  $$(".llm-row").forEach((row) => {
    const w = LLM[+row.dataset.i];
    w.enabled = $(".l-on", row).checked;
    w.model = $(".l-model", row).value;
    if ($(".l-key", row)?.value) w.newKey = $(".l-key", row).value;
  });
}
$("#llm-list").addEventListener("click", async (e) => {
  const row = e.target.closest(".llm-row");
  if (!row) return;
  const i = +row.dataset.i;
  if (e.target.dataset.mv) {
    syncLLMInputs();
    const j = i + +e.target.dataset.mv;
    if (j >= 0 && j < LLM.length) { [LLM[i], LLM[j]] = [LLM[j], LLM[i]]; renderLLM(); }
  }
  if (e.target.classList.contains("l-list")) {
    e.target.textContent = "…";
    try {
      const models = await api(`/api/llm/models/${LLM[i].name}`);
      $(`#dl-${LLM[i].name}`).innerHTML = models.map((m) => `<option value="${esc(m)}">`).join("");
      toast(`${models.length} modèles : clique dans le champ « modèle » pour choisir`);
    } catch (err) { toast(err.message, true); }
    e.target.textContent = "Lister";
  }
});
$("#llm-list").addEventListener("change", (e) => { if (e.target.classList.contains("l-on")) { syncLLMInputs(); renderLLM(); } });
$("#llm-save").addEventListener("click", async () => {
  syncLLMInputs();
  const body = { writers: LLM.filter((w) => w.enabled).map((w) => w.name), models: {}, keys: {} };
  LLM.forEach((w) => { body.models[w.name] = w.model; if (w.newKey) body.keys[w.name] = w.newKey; });
  try { await postJSON("/api/llm", body); toast("✓ IA rédactrices enregistrées"); await loadSettings(); }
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

// ------------------------------------------------------------------ démarrage
$("#modal-close").addEventListener("click", closeModal);
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });

(async function init() {
  try {
    const saved = JSON.parse(localStorage.getItem(DRAFT_KEY) || "null");
    if (saved && Array.isArray(saved.slides)) state = { ...state, ...saved, options: saved.options || {} };
  } catch { /* brouillon illisible : on repart de zéro */ }
  META = await api("/api/meta");
  buildSettings();
  syncHeader();
  renderSlides();
  refreshStatus();
})();
