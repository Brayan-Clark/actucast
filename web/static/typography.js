"use strict";

const typeRoles = {
  subtitle:["Sous-titres","Le journal de Madagascar","#ffffff"],
  center:["Texte centré","À la une","#ffffff"],
  title:["Titres et bandeaux","Antananarivo","#ffffff"],
  highlight:["Mise en avant","67,3 %","#ffffff"],
  karaoke:["Mot actif du karaoké","Madagascar","#facc15"]
};

function styleText(node,role,styles) {
  const spec=styles[role] || {};
  node.style.fontFamily=spec.font && META.fonts.includes(spec.font) ? '"'+spec.font+'"' : "";
  node.style.color=spec.color || "";
  node.style.setProperty("--type-scale",(spec.size || 100)/100);
}

function badgeStyle(node,spec,vertical=false) {
  const shape=spec.shape || "glass", edge=spec.border || "#ffc53d";
  const position=spec.position && spec.position!=="auto" ? spec.position : vertical?"center":"right";
  const alpha=Math.round((spec.opacity??82)*2.55).toString(16).padStart(2,"0");
  node.style.background=shape==="plain" ? "transparent" : (spec.background || "#0a0a14")+alpha;
  node.style.border=shape==="plain" ? "none" : ".055em solid "+edge;
  node.style.boxShadow=shape==="glass" ? "0 0 .55em "+edge+"85" : "none";
  node.style.textShadow=shape==="plain" ? "0 2px 5px #000" : "none";
  node.style.borderRadius=shape==="pill" ? "999px" : shape==="glass" ? ".27em" : "0";
  node.style.left=position==="left" ? "6%" : position==="center" ? "50%" : "auto";
  node.style.right=position==="right" ? "6%" : "auto";
  node.style.transform=position==="center" ? "translate(-50%,-50%)" : "translateY(-50%)";
}

function badgeSettings(rows,draft,slide) {
  const section=document.createElement("div");
  section.className="badge-panel";
  section.innerHTML=`<div class="badge-stage"><strong></strong></div>
    <div class="badge-fields">
      <label>Style<select id="badge-shape"><option value="glass">Verre lumineux</option><option value="pill">Pilule</option><option value="block">Rectangle</option><option value="plain">Texte seul</option></select></label>
      <label>Position<select id="badge-position"><option value="auto">Automatique</option><option value="left">À gauche</option><option value="center">Au centre</option><option value="right">À droite</option></select></label>
      <label>Animation<select id="badge-animation"><option value="pop">Rebond</option><option value="fade">Fondu</option><option value="none">Aucune</option></select></label>
      <label>Fond<input type="color" id="badge-background"></label>
      <label>Contour<input type="color" id="badge-border"></label>
      <label>Opacité du fond <output></output><input type="range" min="0" max="100" id="badge-opacity"></label>
    </div>`;
  rows.append(section);
  const sample=$("strong",section);
  sample.textContent=slide?.highlight || "67,3 %";
  if (slide?.media?.kind==="image" && /^\/media\//.test(slide.media.url)) {
    const image=new Image();
    image.src=slide.media.url;
    $(".badge-stage",section).prepend(image);
  }
  function paintBadge(animate=false) {
    const spec=draft.highlight || {};
    styleText(sample,"highlight",draft);
    badgeStyle(sample,spec,state.options.formats[0]==="9:16");
    $("output",section).textContent=(spec.opacity??82)+" %";
    for (const k of ["background","border","opacity"]) $("#badge-"+k,section).disabled=spec.shape==="plain";
    if (animate) {
      sample.getAnimations().forEach(a=>a.cancel());
      if (spec.animation!=="none") sample.animate(spec.animation==="fade" ? [{opacity:0},{opacity:1}] :
        [{scale:".7",opacity:0},{scale:"1.06",opacity:1},{scale:"1"}],{duration:450});
    }
  }
  for (const [k,v] of Object.entries({shape:"glass",position:"auto",animation:"pop",background:"#0a0a14",border:"#ffc53d",opacity:82})) {
    const input=$("#badge-"+k,section);
    input.value=draft.highlight?.[k]??v;
    input.oninput=()=>{
      (draft.highlight??={})[k]=k==="opacity"?+input.value:input.value;
      paintBadge(k==="animation" || k==="shape");
    };
  }
  paintBadge();
  return paintBadge;
}

function textSettings(slide=null,focusBadge=false) {
  if (slide instanceof Event) slide=null;
  const o=state.options;
  let draft=structuredClone(o.typography || {});
  const box=modal(`<h3>Polices, tailles et couleurs</h3>
    <p class="hint">Styles du projet · les tailles suivent le format vidéo. Le contour par défaut suit le thème au rendu.</p>
    <div class="type-rows"></div>
    <div class="studio-actions">
      <button class="btn ghost" id="type-reset">Revenir au thème</button>
      <button class="btn" id="type-cancel">Annuler</button>
      <button class="btn primary" id="type-save">Appliquer au projet</button>
    </div>`);
  const rows=$(".type-rows",box);
  function paint() {
    rows.replaceChildren();
    for (const [key,[name,sample,fallback]] of Object.entries(typeRoles)) {
      const spec=draft[key] || {};
      const row=document.createElement("div");
      row.className="type-row";
      row.dataset.role=key;
      row.innerHTML=`<div><b>${name}</b><div class="type-sample">${sample}</div></div>
        ${key==="karaoke" ? '<small>Suit la police et la taille du texte.</small>' :
        `<select aria-label="Police · ${name}"></select><label><input type="range" aria-label="Taille · ${name}" min="60" max="160" step="5"><output></output></label>`}
        <input type="color" aria-label="Couleur · ${name}">
        <button class="btn tiny" title="Rétablir le thème pour ce texte" aria-label="Réinitialiser · ${name}">↶</button>`;
      rows.append(row);
      const paintBadge=key==="highlight" ? badgeSettings(rows,draft,slide || state.slides.find(s=>s.highlight)) : null;
      const font=$("select",row), size=$('[type=range]',row), color=$('[type=color]',row);
      function preview() {
        const current=draft[key] || {};
        styleText($(".type-sample",row),key,draft);
        if (size) $("output",row).textContent=size.value+" %";
        paintBadge?.();
        color.title=current.color || "Couleur du thème";
      }
      if (font) {
        font.add(new Option("Police du thème",""));
        for (const family of META.fonts) font.add(new Option(family,family));
        font.value=spec.font || "";
        size.value=spec.size || 100;
        font.oninput=()=>{ (draft[key]??={}).font=font.value; preview(); };
        size.oninput=()=>{ (draft[key]??={}).size=+size.value; preview(); };
      }
      color.value=spec.color || fallback;
      color.oninput=()=>{ (draft[key]??={}).color=color.value; preview(); };
      $("button",row).onclick=()=>{ delete draft[key];paint(); };
      preview();
    }
  }
  paint();
  if (focusBadge) $(".type-row[data-role=highlight]",rows).scrollIntoView({block:"start"});
  $("#type-reset").onclick=()=>{draft={};paint();};
  $("#type-cancel").onclick=closeModal;
  $("#type-save").onclick=()=>{
    if (state.options!==o) return closeModal();
    checkpoint();
    o.typography=draft;
    closeModal();
    saveDraft();
    checkpoint();
  };
}
$("#text-settings").onclick=textSettings;
