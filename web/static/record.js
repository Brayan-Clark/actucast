"use strict";

// Une prise reste en mémoire jusqu’à la validation. La fermeture coupe toujours le micro.
function recordNarration(slide) {
  const body = modal(`<h3>Ma voix · Slide ${state.slides.indexOf(slide)+1}</h3>
    <div class="read-aloud">${esc(cleanText(slide.text) || slide.title || "Lis ta narration à voix haute.")}</div>
    <p class="hint">Ta prise remplace la voix synthétique de ce slide dans la langue du script. Les sous-titres suivent le texte avec un minutage estimé.</p>
    <div class="studio-actions">
      <button class="btn primary mic-start">● Enregistrer</button>
      <button class="btn mic-stop hidden">■ Arrêter</button>
      <label class="btn">Importer un audio<input type="file" accept="audio/*,.webm,.m4a" hidden></label>
      <b class="mic-clock">00:00</b>
    </div>
    <p class="hint" role="status">5 minutes et 50 Mo maximum. L’enregistrement reste local.</p>
    <audio controls preload="metadata"></audio>
    <footer class="studio-actions">
      <button class="btn primary mic-use" disabled>Utiliser cette prise</button>
      ${slide.recording ? '<button class="btn ghost danger mic-remove">Retirer du slide</button>' : ""}
      <button class="btn ghost mic-close">Fermer</button>
    </footer>`);
  const start = $(".mic-start",body), stop = $(".mic-stop",body), file = $("input",body);
  const use = $(".mic-use",body), status = $('[role="status"]',body), player = $("audio",body);
  const remove = $(".mic-remove",body);
  let stream, recorder, timer, take, localURL, closed = false;
  if (slide.recording) player.src = slide.recording.url;
  else player.hidden = true;
  function reset() {
    clearInterval(timer);
    stream?.getTracks().forEach(track=>track.stop());
    stream = null;
    stop.classList.add("hidden");
    start.classList.remove("hidden");
    file.disabled = start.disabled = false;
    use.disabled = !take;
    if (remove) remove.disabled = false;
  }
  function busy() {
    player.pause();
    start.disabled = file.disabled = use.disabled = true;
    if (remove) remove.disabled = true;
  }
  function preview(blob) {
    if (!blob.size || blob.size > 50*1024**2) {
      status.textContent = "Prise vide ou trop volumineuse. Réessaie.";
      return;
    }
    take = blob;
    if (localURL) URL.revokeObjectURL(localURL);
    player.src = localURL = URL.createObjectURL(blob);
    player.hidden = false;
    status.textContent = "Réécoute la prise. Tu peux recommencer avant de l’utiliser.";
    use.disabled = false;
  }
  function finish() {
    if (recorder?.state === "recording") recorder.stop();
    stream?.getTracks().forEach(track=>track.stop());
    clearInterval(timer);
  }
  function dismiss() {
    closed = true;
    finish();
    player.pause();
    if (localURL) URL.revokeObjectURL(localURL);
  }
  body.addEventListener("dismiss",dismiss,{once:true});
  window.addEventListener("pagehide",dismiss,{once:true});
  body.addEventListener("dismiss",()=>window.removeEventListener("pagehide",dismiss),{once:true});
  $(".mic-close",body).onclick = closeModal;
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    start.hidden = true;
    start.classList.add("hidden");
    status.textContent = "Micro indisponible ici. Utilise localhost ou importe un fichier audio.";
  }
  start.onclick = async () => {
    busy();
    status.textContent = "Autorise le micro dans le navigateur…";
    try {
      stream = await navigator.mediaDevices.getUserMedia({audio:true});
      if (closed) return reset();
      const chunks = [];
      recorder = new MediaRecorder(stream);
      recorder.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
      recorder.onerror = () => {
        recorder.onstop = null;
        reset();
        status.textContent = "Enregistrement interrompu. Vérifie le micro.";
      };
      recorder.onstop = () => {
        reset();
        if (!closed) preview(new Blob(chunks,{type:recorder.mimeType}));
      };
      recorder.start(1000);
      start.classList.add("hidden");
      stop.classList.remove("hidden");
      status.textContent = "● Enregistrement en cours";
      const t0 = performance.now();
      const tick = () => {
        const n = Math.floor((performance.now()-t0)/1000);
        $(".mic-clock",body).textContent = [Math.floor(n/60),n%60].map(v=>String(v).padStart(2,"0")).join(":");
        if (n >= 299) finish();
      };
      tick();
      timer = setInterval(tick,250);
    } catch(err) {
      reset();
      status.textContent = err.name==="NotAllowedError" ? "Accès au micro refusé. Autorise-le dans le navigateur ou importe une prise." : "Micro indisponible. "+err.message;
    }
  };
  stop.onclick = finish;
  file.onchange = () => {
    if (file.files[0]) preview(file.files[0]);
    file.value = "";
  };
  if (remove) remove.onclick = () => {
    checkpoint();
    slide.recording = null;
    saveDraft();
    renderSlides();
    closeModal();
  };
  use.onclick = async () => {
    if (!take) return;
    busy();
    status.textContent = "Préparation de la prise…";
    const data = new FormData();
    data.append("audio",take,"prise");
    try {
      const recording = await api("/api/studio/recordings",{method:"POST",body:data});
      if (closed || !state.slides.includes(slide)) return;
      checkpoint();
      slide.recording = recording;
      state.options.mode = "voice";
      syncSettings();
      saveDraft();
      renderSlides();
      closeModal();
      toast("Prise ajoutée · mode avec voix activé.");
    } catch (err) {
      reset();
      status.textContent = err.message;
    }
  };
}
