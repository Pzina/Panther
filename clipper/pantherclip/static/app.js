"use strict";
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const app = $("#app");
let cfg, timer, view = 0;

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mmss = s => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60; return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s % 60).padStart(2, "0"); };
const opt = (list, cur) => list.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(cur ?? "") ? "selected" : ""}>${esc(l)}</option>`).join("");
const pct = v => Math.round((v || 0) * 100);

const LENGTH = { auto: "Automatique (15 à 90 s)", "0-30": "Moins de 30 s", "30-60": "30 à 60 s", "60-90": "60 à 90 s", "90-180": "90 s à 3 min" };
const GENRE = { auto: "Détection automatique", podcast: "Podcast, interview", tutoriel: "Tutoriel, formation", discours: "Conférence, discours", vlog: "Vlog, face caméra", gaming: "Jeu vidéo, stream", webinaire: "Webinaire, partage d'écran", sport: "Sport, motivation", actu: "Actualité, débat" };
const LAYOUT = { auto: "Automatique, plan par plan", fill: "Plein cadre", fit: "Image entière, fond flou", split: "Deux personnes", three: "Trois personnes", four: "Quatre personnes", screen: "Écran + visage", gameplay: "Jeu 70 / visage 30" };
const LANG = [["", "Détection automatique"], ["fr", "Français"], ["en", "Anglais"], ["es", "Espagnol"], ["de", "Allemand"], ["it", "Italien"], ["pt", "Portugais"], ["ar", "Arabe"], ["nl", "Néerlandais"]];
const CRIT = { hook: "Accroche", flow: "Déroulé", value: "Valeur", trend: "Tendance" };
const STAGE = { queued: "En attente", import: "Import", transcription: "Transcription", analyse: "Choix des clips", ready: "Prêt", error: "Erreur" };

async function api(path, method = "GET", body, raw) {
  const r = await fetch("/api" + path, { method, headers: body && !raw ? { "Content-Type": "application/json" } : {}, body: raw ? body : body && JSON.stringify(body) });
  if (!r.ok) { let m = "Erreur " + r.status; try { const d = (await r.json()).detail; if (typeof d === "string") m = d; } catch { } throw new Error(m); }
  return r.json();
}
function toast(m) { const t = $("#toast"); t.textContent = m; t.classList.add("on"); clearTimeout(t.h); t.h = setTimeout(() => t.classList.remove("on"), 4500); }
const guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message); } };

function tplGrid(cur) {
  return `<div class="tpls">${cfg.templates.map(t => `<button type="button" class="tpl" data-tpl="${t.id}" aria-pressed="${t.id === cur}"><img src="/api/templates/${t.id}.webp" alt="" loading="lazy"><span>${esc(t.label)}</span></button>`).join("")}</div>`;
}
function bindTpl(root, cb) {
  $$("[data-tpl]", root).forEach(b => b.onclick = () => { $$("[data-tpl]", root).forEach(x => x.setAttribute("aria-pressed", x === b)); cb(b.dataset.tpl); });
}

/* ---------- consignes de montage */
function briefField(text, keep) {
  return `<div class="brief"><label class="f"><span>Consignes de montage (facultatif)</span>
    <textarea name="brief" rows="5" maxlength="6000" placeholder="Ex. : Pas d'emojis. Clips de moins de 30 secondes. Commencer par l'action la plus forte.">${esc(text)}</textarea></label>
    <p class="muted small">Une phrase ou un brief complet, dans la langue de votre choix. Laissez vide pour garder le format de base.${cfg.settings.claude ? "" : " Sans Claude, seules les demandes simples sont comprises (emojis, sous-titres, couleurs, durée, format, rythme…) ; la traduction et les briefs détaillés demandent de le connecter dans les Réglages."}</p>
    ${keep ? `<label class="check small"><input type="checkbox" id="keep" ${text ? "checked" : ""}><span>Garder ces consignes pour les prochaines vidéos</span></label>` : ""}</div>`;
}
function briefReport(p) {
  const P = p.plan, li = a => `<ul>${a.map(x => `<li>${esc(x)}</li>`).join("")}</ul>`;
  return `<details class="panel report" ${P?.ignored.length ? "open" : ""}><summary>${P ? `Consignes : ${P.applied.length} prise${P.applied.length > 1 ? "s" : ""} en compte${P.ignored.length ? `, ${P.ignored.length} non appliquée${P.ignored.length > 1 ? "s" : ""}` : ""}` : "Ajouter des consignes de montage"}</summary>
    ${P ? `<div class="two">${P.applied.length ? `<div><h3>Pris en compte</h3>${li(P.applied)}</div>` : ""}${P.ignored.length ? `<div><h3>Non appliqué</h3>${li(P.ignored)}</div>` : ""}</div>` : ""}
    <form id="rebrief">${briefField(p.opts.brief || "")}<div class="row"><button>Refaire les clips</button>${cfg.settings.claude ? `<label class="check small"><span>Analyse</span><select name="engine">${opt([["auto", "Claude"], ["local", "Locale"]], p.opts.engine)}</select></label>` : ""}<span class="muted small">Remplace les clips de ce projet, y compris vos modifications. La vidéo n'est pas retranscrite.</span></div></form></details>`;
}

/* ---------- accueil */
async function home(me) {
  const S = cfg.settings.clip;
  let file = null, template = S.template;
  app.innerHTML = `
  <div class="intro"><h1>Une longue vidéo, plusieurs clips prêts à publier</h1>
    <p class="muted">Les meilleurs passages sont repérés, notés, recadrés et sous-titrés. Tout est traité sur votre ordinateur${cfg.settings.claude ? ", sauf la transcription et vos consignes, envoyées à Claude pour choisir les passages" : ""}.</p></div>
  <form class="panel import">
    <div class="drop"><input type="text" name="src" aria-label="Lien ou chemin de la vidéo" placeholder="Lien YouTube, Twitch, Vimeo… ou chemin d'un fichier" autocomplete="off">
      <button type="button" id="pick">Choisir un fichier</button><input type="file" id="file" accept="video/*,.mkv" hidden>
      <p class="hint muted small" id="hint">Vous pouvez aussi déposer une vidéo ici. N'utilisez que des vidéos dont vous avez les droits.</p></div>
    <div class="opts">
      <label class="f"><span>Durée des clips</span><select name="length">${opt(Object.entries(LENGTH))}</select></label>
      <label class="f"><span>Genre</span><select name="genre">${opt(Object.entries(GENRE))}</select></label>
      <label class="f"><span>Format</span><select name="aspect">${opt(cfg.aspects.map(a => [a, a]), S.aspect)}</select></label>
      <label class="f"><span>Langue parlée</span><select name="language">${opt(LANG)}</select></label>
      <label class="f"><span>Nombre de clips</span><select name="count">${opt([[0, "Automatique"], [3, "3"], [5, "5"], [10, "10"], [20, "20"], [30, "30"]])}</select></label>
      <label class="f"><span>Analyse</span><select name="engine">${cfg.settings.claude ? opt([["auto", "Claude"], ["local", "Locale"]]) : opt([["auto", "Locale (Claude non connecté)"]])}</select></label>
      <label class="f"><span>Analyser à partir de</span><input type="text" name="start" placeholder="0:00" inputmode="numeric"></label>
      <label class="f"><span>Jusqu'à</span><input type="text" name="end" placeholder="fin de la vidéo" inputmode="numeric"></label>
      <label class="f wide"><span>Moments recherchés (facultatif)</span><input type="text" name="prompt" maxlength="500" placeholder="Ex. : les passages où il parle d'argent, les moments drôles"></label>
    </div>
    ${briefField(localStorage.brief || "", true)}
    <div><p class="lab" style="margin-bottom:8px">Style des sous-titres</p>${tplGrid(template)}</div>
    <div class="row"><button class="main" id="go">Créer les clips</button><span class="muted small" id="state"></span></div>
  </form>
  <h2>Mes projets</h2><div class="cards" id="cards"></div>`;
  const form = $("form", app), drop = $(".drop"), src = form.src;
  bindTpl(form, t => template = t);
  const choose = f => { file = f; if (f) { src.value = ""; $("#hint").textContent = `Fichier choisi : ${f.name} (${(f.size / 1e6).toFixed(0)} Mo)`; } };
  $("#pick").onclick = () => $("#file").click();
  $("#file").onchange = e => choose(e.target.files[0]);
  drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); if (e.dataTransfer.files[0]) choose(e.dataTransfer.files[0]); };
  src.oninput = () => { if (src.value) file = null; };
  const secs = v => { const p = v.trim().split(":").map(Number); if (p.some(isNaN)) throw new Error("Heure invalide : utilisez 12:30 ou 1:05:00."); return p.reduce((a, b) => a * 60 + b, 0); };
  form.onsubmit = async e => {
    e.preventDefault();
    const v = src.value.trim(), go = $("#go");
    if (!v && !file) { toast("Indiquez un lien ou choisissez un fichier."); return src.focus(); }
    go.disabled = true;
    try {
      const o = Object.fromEntries(new FormData(form)); delete o.src;
      if ($("#keep").checked && o.brief.trim()) localStorage.brief = o.brief; else localStorage.removeItem("brief");
      Object.assign(o, { template, start: secs(o.start), end: secs(o.end) });
      const body = { opts: o };
      if (file) body.upload = await send(file, p => { const s = $("#state"); if (s) s.textContent = `Import du fichier : ${pct(p)} %`; });
      else if (/^https?:\/\//.test(v)) body.url = v; else body.path = v;
      const p = await api("/projects", "POST", body);
      location.hash = "#/p/" + p.id;
    } catch (err) { toast(err.message); go.disabled = false; $("#state").textContent = ""; }
  };
  const list = async () => {
    const ps = await api("/projects"); if (me !== view) return;
    $("#cards").innerHTML = ps.length ? ps.map(p => `<a class="card" href="#/p/${p.id}"><div class="pic" ${p.duration ? `style="background-image:url(/api/projects/${p.id}/poster)"` : ""}></div>
      <div class="in"><b>${esc(p.title)}</b><span class="muted small">${p.status === "ready" ? `${p.clips} clip${p.clips > 1 ? "s" : ""}, meilleur indice ${p.best}` : p.status === "error" ? `<span class="err">Erreur</span>` : `${STAGE[p.status]} ${p.status === "queued" ? "" : pct(p.progress) + " %"}`}</span></div>
      <button class="del small" data-del="${p.id}">Supprimer</button></a>`).join("") : `<p class="muted">Aucun projet pour l'instant.</p>`;
    $$("[data-del]").forEach(b => b.onclick = guard(async e => { e.preventDefault(); if (confirm("Supprimer ce projet et ses clips ?")) { await api("/projects/" + b.dataset.del, "DELETE"); await list(); } }));
    if (ps.some(p => !["ready", "error"].includes(p.status))) timer = setTimeout(guard(list), 2500);
  };
  await list();
}
function send(file, on) {
  return new Promise((ok, ko) => {
    const x = new XMLHttpRequest(); x.open("PUT", "/api/uploads?name=" + encodeURIComponent(file.name));
    x.upload.onprogress = e => on(e.loaded / e.total);
    x.onload = () => { let r = {}; try { r = JSON.parse(x.responseText); } catch { } x.status < 300 ? ok(r.upload) : ko(new Error(r.detail || "Import impossible.")); };
    x.onerror = () => ko(new Error("Import interrompu.")); x.send(file);
  });
}

/* ---------- projet */
async function project(me, id) {
  const p = await api("/projects/" + id); if (me !== view) return;
  if (p.status !== "ready") {
    const order = ["import", "transcription", "analyse"], at = order.indexOf(p.status);
    app.innerHTML = `<div class="head"><h1>${esc(p.title || "Nouveau projet")}</h1></div>` + (p.status === "error"
      ? `<div class="panel" style="display:grid;gap:14px;max-width:720px"><p class="err">${esc(p.error)}</p><div class="row"><button class="main" id="retry">Relancer</button><a class="btn" href="#/">Retour</a></div></div>`
      : `<div class="steps">${order.map((s, i) => `<div class="step ${i > at ? "todo" : ""}"><span>${{ import: "Import de la vidéo", transcription: "Transcription mot à mot", analyse: "Choix et notation des passages" }[s]}</span><span>${i < at ? "Terminé" : i === at ? (s === "analyse" ? "En cours" : pct(p.progress) + " %") : ""}</span><div class="meter"><i style="width:${i < at ? 100 : i === at ? Math.max(3, pct(p.progress)) : 0}%"></i></div></div>`).join("")}
        <p class="muted small">Vous pouvez quitter cette page, le traitement continue. La première transcription télécharge aussi le modèle vocal.</p></div>`);
    if (p.status === "error") $("#retry").onclick = guard(async () => { await api(`/projects/${id}/retry`, "POST"); route(); });
    else timer = setTimeout(guard(() => project(me, id)), 1500);
    return;
  }
  app.innerHTML = `<div class="head"><div><h1>${esc(p.title)}</h1><p class="muted">${p.clips.length} clip${p.clips.length > 1 ? "s" : ""} sur ${mmss(p.info.duration)} de vidéo, notés par ${p.engine === "claude" ? "Claude" : "l'analyse locale"}</p></div>
    <a class="btn" id="zip" href="/api/projects/${id}/zip">Tout télécharger</a></div>
    ${p.warning ? `<p class="err small">${esc(p.warning)}</p>` : ""}
    ${briefReport(p)}
    ${p.clips.map(c => `<article class="clip" id="c-${c.id}"><div><div class="score">${c.score}<small>indice de viralité, sur 99</small></div></div>
      <div class="vid" style="aspect-ratio:${c.settings.aspect.replace(":", "/")}"></div>
      <div class="body"><h2>${esc(c.title)}</h2>
        <p class="muted small">De ${mmss(c.start)} à ${mmss(c.end)}<span class="dur"></span></p>
        <div class="row acts"></div>
        <div class="grades">${Object.entries(CRIT).map(([k, l]) => `<div class="grade ${c.scores[k] >= 75 ? "hi" : c.scores[k] < 45 ? "lo" : ""}"><b>${esc(c.grades[k])}</b><strong class="small">${l}</strong><p class="muted small">${esc(c.why[k])}</p></div>`).join("")}</div>
        <p class="txt">${esc(c.text)}</p>
        <p class="small">${esc(c.description)} <span class="tags">${esc(c.hashtags.join(" "))}</span></p></div></article>`).join("")}`;
  $("#rebrief").onsubmit = guard(async e => {
    e.preventDefault(); if (!confirm("Refaire tous les clips de ce projet avec ces consignes ?")) return;
    await api(`/projects/${id}/brief`, "POST", { brief: e.target.brief.value, engine: e.target.engine?.value }); route();
  });
  const seen = {};
  const paint = q => q.clips.forEach(c => {
    const el = $("#c-" + c.id), r = c.render, box = $(".vid", el), url = `/api/projects/${id}/clips/${c.id}`, busy = ["queued", "running", "idle"].includes(r.status);
    const key = r.status + r.version; $(".dur", el).textContent = r.version ? `, ${mmss(r.duration)} après montage` : "";
    if (busy && seen[c.id] === key) { const i = $(".meter i", box); if (i) i.style.width = pct(r.progress) + "%"; return; }
    if (seen[c.id] === key) return; seen[c.id] = key;
    box.innerHTML = r.status === "done" ? `<video controls playsinline preload="none" poster="${url}/thumb?v=${r.version}" src="${url}/video?v=${r.version}"></video>`
      : r.status === "error" ? `<p class="wait err small">${esc(r.error)}</p>`
        : `<div class="wait"><span class="small muted">${r.status === "running" ? "Montage en cours" : "En attente de montage"}</span><div class="meter"><i style="width:${pct(r.progress)}%"></i></div></div>`;
    $(".acts", el).innerHTML = `${r.status === "done" ? `<a class="btn main" href="${url}/video?download=1">Télécharger</a>` : ""}<a class="btn" href="#/p/${id}/c/${c.id}">Modifier</a>${r.status === "error" ? `<button data-re>Relancer le montage</button>` : ""}<button class="ghost" data-copy>Copier la légende</button>`;
    $("[data-copy]", el).onclick = guard(async () => { await navigator.clipboard.writeText(`${c.title}\n\n${c.description}\n\n${c.hashtags.join(" ")}`); toast("Légende copiée."); });
    const re = $("[data-re]", el); if (re) re.onclick = guard(async () => { await api(`/projects/${id}/clips/${c.id}/render`, "POST"); loop(); });
  });
  const loop = async () => {
    clearTimeout(timer); const q = await api("/projects/" + id); if (me !== view) return; paint(q);
    if (q.clips.some(c => ["queued", "running", "idle"].includes(c.render.status))) timer = setTimeout(guard(loop), 1500);
  };
  await loop();
}

/* ---------- éditeur */
async function editor(me, pid, cid) {
  const base = `/projects/${pid}/clips/${cid}`;
  const [p, W] = await Promise.all([api("/projects/" + pid), api(base + "/words")]); if (me !== view) return;
  const clip = p.clips.find(c => c.id === cid);
  if (!clip) throw new Error("Clip introuvable.");
  const d = { title: clip.title, hook: clip.hook, i0: clip.i0, i1: clip.i1, settings: { ...clip.settings }, edits: structuredClone(clip.edits), ...(clip.translation ? { lines: clip.translation.lines.map(l => l.text) } : {}) };
  const S = d.settings, kws = new Set(clip.keywords);
  let sel = null, t = 1.2, word = null, dirty = false, mode = "apercu", version = clip.render.version;
  const word0 = i => W.words[i - W.from], ed = i => d.edits[i] || {};
  const off = i => ed(i).off ?? (word0(i).filler && S.remove_fillers), kw = i => ed(i).kw ?? kws.has(i), emo = i => "emoji" in ed(i) ? ed(i).emoji : clip.emojis[i];
  const sw = (k, l) => `<label class="sw"><span>${l}</span><input type="checkbox" data-s="${k}" ${S[k] ? "checked" : ""}></label>`;

  app.innerHTML = `<div class="head"><div><a href="#/p/${pid}" class="muted small">Retour aux clips</a><h1>${esc(clip.title)}</h1></div>
    <div class="row"><span class="muted small" id="st"></span><button class="main" id="save">Enregistrer et exporter</button></div></div>
  <div class="ed">
    <div class="stage"><div class="vid" id="screen"></div>
      <input type="range" id="seek" min="0" max="${clip.render.duration || 30}" step="0.05" value="${t}" aria-label="Position dans le clip">
      <div class="row small"><span id="time" class="muted"></span><button id="flip" class="small" hidden>Voir la vidéo exportée</button></div></div>
    <div class="panel" style="padding:0"><div class="tools row" id="tools"></div><div class="words" id="words"></div></div>
    <div class="side">
      <section><h3>Accroche</h3>${sw("hook_on", "Afficher l'accroche")}
        <textarea data-d="hook" maxlength="160" aria-label="Texte de l'accroche">${esc(d.hook)}</textarea>
        <div class="two"><label class="f"><span>Style</span><select data-s="hook_style">${opt(cfg.hooks.map(h => [h.id, h.label]), S.hook_style)}</select></label>
        <label class="f"><span>Durée</span><select data-s="hook_seconds" data-num>${opt([...new Set([3, 5, 8, S.hook_seconds || 5])].sort((a, b) => a - b).map(n => [n, n + " s"]).concat([[0, "Tout le clip"]]), S.hook_seconds)}</select></label></div></section>
      <section><h3>Mise en page</h3>
        <div class="two"><label class="f"><span>Format</span><select data-s="aspect">${opt(cfg.aspects.map(a => [a, a]), S.aspect)}</select></label>
        <label class="f"><span>Disposition</span><select data-s="layout">${opt(cfg.layouts.map(l => [l, LAYOUT[l]]), S.layout)}</select></label></div>
        <label class="sw"><span>Cadrage manuel</span><input type="checkbox" id="manual" ${S.crop_x != null ? "checked" : ""}></label>
        <input type="range" id="cropx" min="0" max="1" step="0.01" value="${S.crop_x ?? 0.5}" ${S.crop_x == null ? "disabled" : ""} aria-label="Position horizontale du cadrage">
        ${sw("auto_zoom", "Zooms automatiques")}${cfg.settings.has_logo ? sw("logo", "Afficher le logo") : ""}</section>
      <section><h3>Montage</h3>${clip.teaser ? sw("cold_open", "Ouvrir sur le moment le plus fort") : ""}
        <label class="f"><span>Rythme</span><select data-s="pace">${opt([["normal", "Normal"], ["rapide", "Rapide"]], S.pace)}</select></label>${sw("remove_pauses", "Supprimer les silences")}${sw("remove_fillers", "Supprimer les « euh »")}</section>
      <section><h3>Sous-titres</h3>${sw("captions", "Afficher les sous-titres")}${tplGrid(S.template)}
        <div class="two"><label class="f"><span>Police</span><select data-s="font">${opt([["", "Celle du style"], ...cfg.fonts.map(f => [f, f])], S.font)}</select></label>
        <label class="f"><span>Mots affichés</span><select data-s="max_words" data-num>${opt([["", "Selon le style"], ...[...new Set([1, 2, 3, 4, 5, 7, S.max_words || 7])].sort((a, b) => a - b).map(n => [n, n])], S.max_words)}</select></label>
        <label class="f"><span>Couleur du texte</span><input type="color" data-s="caption_color"></label>
        <label class="f"><span>Mot prononcé</span><input type="color" data-s="highlight_color"></label></div>
        <label class="f"><span>Taille</span><input type="range" data-s="caption_size" data-num min="0.6" max="1.6" step="0.05" value="${S.caption_size}"></label>
        <label class="sw"><span>Position manuelle</span><input type="checkbox" id="ypos" ${S.caption_y != null ? "checked" : ""}></label>
        <input type="range" id="capy" min="0.1" max="0.92" step="0.01" value="${S.caption_y ?? 0.7}" ${S.caption_y == null ? "disabled" : ""} aria-label="Hauteur des sous-titres">
        ${sw("keywords", "Mots-clés en couleur")}${sw("emojis", "Emojis")}</section>
      ${clip.translation ? `<section><h3>Traduction</h3>${sw("translate", "Sous-titres traduits")}${d.lines.map((l, n) => `<textarea data-line="${n}" rows="2" maxlength="400" aria-label="Phrase traduite ${n + 1}">${esc(l)}</textarea>`).join("")}</section>` : ""}
    </div></div>`;

  let ctl, deb;
  const preview = (delay = 260) => { clearTimeout(deb); deb = setTimeout(shoot, delay); };
  async function shoot() {
    if (me !== view || mode !== "apercu") return;
    ctl?.abort(); const mine = ctl = new AbortController(), box = $("#screen"); box.classList.add("load");
    try {
      const r = await fetch(`/api${base}/preview?t=${t}${word != null ? "&word=" + word : ""}`, { method: "POST", signal: mine.signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) });
      if (!r.ok) throw new Error((await r.json()).detail || "Aperçu impossible.");
      const blob = await r.blob(); if (me !== view || ctl !== mine || mode !== "apercu") return;
      const len = +r.headers.get("X-Duration"); t = +r.headers.get("X-Time");
      $("#seek").max = len; $("#seek").value = t; $("#time").textContent = `${mmss(t)} sur ${mmss(len)}`;
      const img = new Image(); img.alt = "Aperçu du clip"; img.src = URL.createObjectURL(blob); img.onload = () => URL.revokeObjectURL(img.src);
      box.style.aspectRatio = S.aspect.replace(":", "/"); box.replaceChildren(img);
    } catch (e) { if (e.name !== "AbortError") toast(e.message); return; } finally { if (ctl === mine) box.classList.remove("load"); }
  }
  const touch = delay => { dirty = true; $("#flip").hidden = true; $("#st").textContent = "Modifications non exportées"; if (mode !== "apercu") show("apercu"); preview(delay); };
  function show(m) {
    mode = m; $("#flip").hidden = !version || dirty; $("#flip").textContent = m === "apercu" ? "Voir la vidéo exportée" : "Revenir à l'aperçu"; $("#seek").disabled = m !== "apercu";
    if (m === "video") { $("#screen").style.aspectRatio = clip.settings.aspect.replace(":", "/"); $("#screen").innerHTML = `<video controls autoplay playsinline src="/api${base}/video?v=${version}"></video>`; } else preview(0);
  }
  $("#flip").onclick = () => show(mode === "apercu" ? "video" : "apercu");
  $("#seek").oninput = e => { t = +e.target.value; word = null; preview(120); };

  /* transcription */
  function words() {
    $("#words").innerHTML = W.words.map((w, k) => {
      const i = W.from + k, inn = i >= d.i0 && i <= d.i1, s = sel && i >= sel[0] && i <= sel[1], e = inn && S.emojis && emo(i);
      return `<span class="w ${inn ? "" : "out"} ${inn && off(i) ? "off" : ""} ${inn && S.keywords && kw(i) ? "kw" : ""} ${s ? "sel" : ""}" data-i="${i}">${esc(ed(i).w || w.w)}${e ? " " + e : ""}</span>`;
    }).join(" ");
    const T = $("#tools"), b = (a, l) => `<button data-a="${a}">${l}</button>`;
    if (!sel) { T.innerHTML = `<span class="muted small">Cliquez sur un mot pour le modifier. Maj + clic pour en choisir plusieurs.</span>`; return; }
    const [a, z] = sel, inside = a >= d.i0 && z <= d.i1, one = a === z;
    T.innerHTML = (inside ? b("off", off(a) ? "Rétablir" : "Couper") + (one ? b("edit", "Corriger") : "") + b("kw", kw(a) ? "Retirer la couleur" : "Mettre en couleur") + (one ? b("emoji", emo(a) ? "Changer l'emoji" : "Ajouter un emoji") : "") : "")
      + (a <= d.i1 ? b("start", "Commencer ici") : "") + (z >= d.i0 ? b("end", "Finir ici") : "");
    $$("[data-a]", T).forEach(x => x.onclick = () => act(x.dataset.a));
  }
  const put = (i, o) => d.edits[i] = { ...ed(i), ...o };
  function act(a) {
    const [x, z] = sel, range = Array.from({ length: z - x + 1 }, (_, k) => x + k);
    if (a === "off") { const v = !off(x); range.forEach(i => put(i, { off: v })); }
    if (a === "kw") { const v = !kw(x); range.forEach(i => put(i, { kw: v })); }
    if (a === "start") d.i0 = x;
    if (a === "end") d.i1 = z;
    if (a === "edit") {
      const el = $(`[data-i="${x}"]`), inp = document.createElement("input"); inp.type = "text"; inp.value = ed(x).w || word0(x).w; inp.maxLength = 60; inp.style.width = "11em"; inp.setAttribute("aria-label", "Mot corrigé");
      let done = false; const fin = ok => { if (done) return; done = true; if (ok && inp.value.trim()) put(x, { w: inp.value.trim() }); words(); if (ok) touch(); };
      inp.onkeydown = e => { e.stopPropagation(); if (e.key === "Enter") fin(true); if (e.key === "Escape") fin(false); }; inp.onblur = () => fin(true);
      el.replaceWith(inp); inp.focus(); inp.select(); return;
    }
    if (a === "emoji") {
      const T = $("#tools"); T.innerHTML = `<div class="emo" style="width:100%">${emo(x) ? `<button data-e="" class="small" style="font-size:13px">Aucun</button>` : ""}${cfg.emojis.map(e => `<button data-e="${e}">${e}</button>`).join("")}</div>`;
      $$("[data-e]", T).forEach(b => b.onclick = () => { put(x, { emoji: b.dataset.e || null }); words(); touch(); }); return;
    }
    words(); touch();
  }
  $("#words").onclick = e => {
    const el = e.target.closest("[data-i]"); if (!el) return; const i = +el.dataset.i;
    sel = e.shiftKey && sel ? [Math.min(sel[0], i), Math.max(sel[1], i)] : sel && sel[0] === i && sel[1] === i ? null : [i, i];
    words(); if (i >= d.i0 && i <= d.i1) { word = i; if (mode !== "apercu") show("apercu"); preview(80); }
  };
  keys = e => { if (sel && ["Delete", "Backspace"].includes(e.key) && !/INPUT|TEXTAREA|SELECT/.test(e.target.tagName) && sel[0] >= d.i0 && sel[1] <= d.i1) { e.preventDefault(); act("off"); } };

  /* réglages */
  const side = $(".side"), tplColors = () => { const T = cfg.templates.find(x => x.id === S.template); $("[data-s=caption_color]").value = (S.caption_color || T.color).toLowerCase(); $("[data-s=highlight_color]").value = (S.highlight_color || T.highlight).toLowerCase(); };
  tplColors();
  $$("[data-s]", side).forEach(el => el.addEventListener(["range", "color"].includes(el.type) ? "input" : "change", () => {
    S[el.dataset.s] = el.type === "checkbox" ? el.checked : el.value === "" ? null : "num" in el.dataset ? +el.value : el.value; words(); touch();
  }));
  $("[data-d=hook]").oninput = e => { d.hook = e.target.value; t = Math.min(t, 1.2); word = null; touch(); };
  $$("[data-line]", side).forEach(el => el.oninput = () => { d.lines[+el.dataset.line] = el.value; touch(); });
  bindTpl(side, id => { S.template = id; S.caption_color = S.highlight_color = null; tplColors(); touch(); });
  const manual = (box, range, key) => { $(box).onchange = e => { $(range).disabled = !e.target.checked; S[key] = e.target.checked ? +$(range).value : null; touch(); }; $(range).oninput = e => { S[key] = +e.target.value; touch(); }; };
  manual("#manual", "#cropx", "crop_x"); manual("#ypos", "#capy", "caption_y");

  $("#save").onclick = guard(async () => { await api(base, "PATCH", { ...d, render: true }); dirty = false; watch(); });
  async function watch() {
    clearTimeout(timer); const c = (await api("/projects/" + pid)).clips.find(c => c.id === cid); if (me !== view) return;
    const r = c.render, busy = ["queued", "running"].includes(r.status);
    if (!dirty) $("#st").textContent = busy ? (r.status === "queued" ? "En attente de montage" : `Montage : ${pct(r.progress)} %`) : r.status === "error" ? r.error : "";
    if (busy) timer = setTimeout(guard(watch), 1000);
    else if (r.version > version) { version = r.version; clip.settings = c.settings; if (!dirty) { show("video"); toast("Clip exporté."); } }
  }
  words(); show("apercu"); if (["queued", "running"].includes(clip.render.status)) watch();
}
let keys = null; addEventListener("keydown", e => keys?.(e));

/* ---------- réglages */
function settings() {
  const s = cfg.settings, D = $("#settings");
  D.innerHTML = `<form method="dialog"><h2>Réglages</h2>
    <label class="f"><span>Clé API Anthropic (analyse par Claude)</span><input type="password" name="key" autocomplete="off" placeholder="${s.has_key ? "Clé enregistrée, laissez vide pour la garder" : "sk-ant-…"}">
      <span class="small">${s.claude_problem ? esc(s.claude_problem) + " L'analyse locale est utilisée." : s.claude ? "Claude est connecté." : "Sans Claude, l'analyse locale choisit et note les clips : gratuite, mais moins fine."} La clé reste sur cet ordinateur. L'utilisation est facturée par Anthropic.</span></label>
    ${s.has_key ? `<label class="sw"><span>Supprimer la clé enregistrée</span><input type="checkbox" name="rmkey"></label>` : ""}
    <label class="f"><span>Précision de la transcription</span><select name="whisper_model">${opt([["auto", "Automatique"], ["base", "Rapide"], ["small", "Équilibrée"], ["medium", "Précise, lente sans carte graphique"], ["large-v3-turbo", "Maximale"]], s.whisper_model)}</select></label>
    <label class="f"><span>Cookies pour les vidéos qui exigent une connexion</span><select name="cookies_browser">${opt([["", "Aucun"], ["chrome", "Chrome"], ["firefox", "Firefox"], ["edge", "Edge"], ["safari", "Safari"], ["brave", "Brave"]], s.cookies_browser)}</select></label>
    <div class="two"><label class="f"><span>Logo (PNG)</span><input type="file" name="logo" accept="image/*"></label>
    <label class="f"><span>Position du logo</span><select name="logo_position">${opt(["haut-droite", "haut-gauche", "bas-droite", "bas-gauche"].map(x => [x, x.replace("-", " à ")]), s.logo_position)}</select></label></div>
    ${s.has_logo ? `<label class="sw"><span>Retirer le logo actuel</span><input type="checkbox" name="rmlogo"></label>` : ""}
    <label class="f"><span>Style de sous-titres par défaut</span><select name="template">${opt(cfg.templates.map(t => [t.id, t.label]), s.clip.template)}</select></label>
    <div class="row"><button class="main" value="ok">Enregistrer</button><button value="no" formnovalidate>Annuler</button></div></form>`;
  const f = $("form", D);
  D.onclose = guard(async () => {
    if (D.returnValue !== "ok") return;
    const ch = { whisper_model: f.whisper_model.value, cookies_browser: f.cookies_browser.value, logo_position: f.logo_position.value, clip: { template: f.template.value } };
    if (f.key.value.trim()) ch.anthropic_api_key = f.key.value.trim(); else if (f.rmkey?.checked) ch.anthropic_api_key = "";
    if (f.logo.files[0]) await api("/logo", "POST", f.logo.files[0], true); else if (f.rmlogo?.checked) await api("/logo", "DELETE");
    cfg.settings = await api("/settings", "PUT", ch); toast("Réglages enregistrés."); if (location.hash.length < 3) route();
  });
  D.returnValue = ""; D.showModal();
}
$("#open-settings").onclick = settings;

async function route() {
  clearTimeout(timer); keys = null; const me = ++view, m = location.hash.match(/^#\/p\/(\w+)(?:\/c\/(\w+))?/);
  try { cfg ??= await api("/config"); if (!m) await home(me); else if (m[2]) await editor(me, m[1], m[2]); else await project(me, m[1]); }
  catch (e) { if (me === view) app.innerHTML = `<div class="panel"><p class="err">${esc(e.message)}</p><p><a href="#/">Retour à l'accueil</a></p></div>`; }
}
addEventListener("hashchange", () => { scrollTo(0, 0); route(); }); route();
