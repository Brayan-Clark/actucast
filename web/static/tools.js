"use strict";

const toolsNav = $("#tools-nav");
toolsNav.onclick = e => {
  const key = e.target.dataset.jump;
  if (!key) return;
  toolsNav.open=false;
  if (key==="media") return openAssets();
  if (key==="cut") return showTab("cut");
  const [tab,anchor] = {
    voices:["settings","set-voices"], languages:["create","translations-panel"],
    brand:["settings","set-brand"], planning:["news","news-schedule"], usage:["studio","voice-rate"]
  }[key];
  showTab(tab);
  const target = $("#"+anchor);
  if (target.tagName==="DETAILS") target.open=true;
  requestAnimationFrame(()=>{
    target.scrollIntoView({block:"center"});
    target.animate([{outline:"2px solid #ffc53d"},{outline:"2px solid transparent"}],{duration:1500});
  });
};
document.addEventListener("click",e=>{if (!toolsNav.contains(e.target)) toolsNav.open=false;});
document.addEventListener("keydown",e=>{if (e.key==="Escape") toolsNav.open=false;});

action($("#refresh-credits"), async () => {
  const label=$("#account-credits");
  label.textContent="Consultation du compte…";
  try {
    const data=await postJSON("/api/credits",{});
    const fmt=n=>n.toLocaleString("fr-FR");
    label.textContent=`Compte ElevenLabs · ${fmt(data.used)} crédits consommés sur ${fmt(data.limit)}. Solde · ${fmt(data.limit-data.used)}.`;
  } catch(err) { label.textContent=err.message; }
});

action($("#ollama-pull"),async()=>{
  const name=$("#ollama-model").value.trim();
  const label=$("#ollama-info");
  if (!name) return label.textContent="Indique le nom du modèle.";
  if (!confirm("Télécharger "+name+" via Ollama ? Le modèle peut occuper plusieurs Go. Vérifie sa licence et sa compatibilité avec ta machine.")) return;
  label.textContent="Connexion à Ollama…";
  try {
    const response=await postJSON("/api/local-models/pull",{name});
    await followJob(response.job,j=>label.textContent=j.message);
    label.textContent="Modèle disponible. Ouvre Éditer dans la langue voulue.";
  } catch(err) {label.textContent=err.message;}
});

// Un écart de chiffres dans des extraits est un signal de relecture, jamais une preuve.
function compareFigures(articles) {
  const facts = new Map();
  for (const [index,article] of articles.entries()) {
    const plain = (article.title+" "+article.summary).replaceAll("\u202f"," ").replaceAll("\u00a0"," ");
    const matches=plain.matchAll(/\b(\d{1,3}(?: \d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)\s*(%|€|\$|(?:ariary|millions?|milliards?|km|personnes|victimes|morts|blessés|jours|ans)\b)/giu);
    for (const [,number,raw] of matches) {
      const unit=raw.toLowerCase().replace(/s$/,"");
      if (!facts.has(unit)) facts.set(unit,new Map());
      const values=facts.get(unit);
      const value=Number(number.replaceAll(" ","").replace(",","."));
      if (!values.has(value)) values.set(value,new Set());
      values.get(value).add(index);
    }
  }
  const warnings=[];
  for (const [unit,values] of facts) {
    if (values.size<2 || new Set([...values.values()].flatMap(set=>[...set])).size<2) continue;
    warnings.push([...values].map(([n,ids])=>n+" "+unit+" (article "+[...ids].map(i=>i+1).join(", ")+")").join(" / "));
  }
  return warnings.join(" · ");
}

function addSourceReview(container,articles) {
  if (articles.length<2) return;
  const figures = compareFigures(articles);
  const info = document.createElement("p");
  info.className="hint";
  if (figures) {
    info.textContent="Chiffres à vérifier · "+figures+". Vérifie les dates et le contexte.";
    container.append(info);
  }
  const button=document.createElement("button");
  button.className="btn tiny";
  button.textContent="Analyser les écarts avec l’IA";
  const report=document.createElement("p");
  report.className="source-review";
  container.append(button,report);
  action(button,async()=>{
    if (!confirm("Comparer ces extraits avec l’IA configurée ? Des crédits peuvent être consommés.")) return;
    report.textContent="Comparaison des sources…";
    try {
      const data=await postJSON("/api/compare-sources",{articles});
      report.textContent=data.review;
    } catch(err) {report.textContent=err.message;}
  });
}
