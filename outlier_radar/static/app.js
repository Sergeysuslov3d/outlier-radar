"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
let S = null;            // last /api/state
let offset = 0, channel = null, polling = null, wasRunning = false;

const api = async (path, body) => {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  });
  return r.json();
};
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const short = n => n == null ? "?" : n >= 1e9 ? (n / 1e9).toFixed(n >= 1e10 ? 0 : 1) + "B" : n >= 1e6 ? (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + "M"
  : n >= 1e3 ? (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + "K" : String(n);
const ago = t => {
  if (!t) return "";
  const d = (Date.now() / 1000 - t) / 86400;
  return d < 1 ? "today" : d < 2 ? "yesterday" : d < 30 ? Math.floor(d) + " days ago" : d < 365 ? Math.floor(d / 30) + " mo ago" : (d / 365).toFixed(1).replace(".0", "") + " yr ago";
};
const dur = s => { if (!s) return ""; const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(x).padStart(2, "0"); };
const toast = msg => { const t = $("#toast"); t.textContent = msg; t.classList.remove("hidden"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.add("hidden"), 3500); };
const heat = r => r >= 50 ? "h5" : r >= 20 ? "h4" : r >= 10 ? "h3" : r >= 5 ? "h2" : "h1";

// broken thumbnails and avatars: hide them (no inline onerror, the page forbids inline scripts)
document.addEventListener("error", e => { if (e.target.tagName === "IMG") e.target.style.visibility = "hidden"; }, true);

// ---------- tabs ----------
function tab() { return (location.hash || "#outliers").slice(1); }
function showTab() {
  const t = tab();
  $$("nav a").forEach(a => a.classList.toggle("active", a.dataset.tab === t));
  const grid = t === "outliers" || t === "favorites";
  $("#tab-outliers").classList.toggle("hidden", !grid);
  $("#tab-blocked").classList.toggle("hidden", t !== "blocked");
  $("#tab-settings").classList.toggle("hidden", t !== "settings");
  $(".scan").classList.toggle("hidden", t === "favorites");
  $(".filters").classList.toggle("hidden", t === "favorites");
  if (grid) { channel = null; load(); }
  if (t === "blocked") loadBlocked();
  if (t === "settings") fillSettings();
}
window.addEventListener("hashchange", showTab);

// ---------- state ----------
async function refresh() {
  S = await api("/api/state");
  const used = S.quotaUsed, max = S.settings.dailyQuota || 10000;
  $("#quotaBar").style.width = Math.min(100, used / max * 100) + "%";
  $("#quotaBar").className = used / max > 0.9 ? "warn" : "";
  $("#quotaText").textContent = `${used.toLocaleString()} / ${max.toLocaleString()} units`;
  $("#nFav").textContent = S.counts.favorites || "";
  $("#onboard").classList.toggle("hidden", S.hasKey);
  const pages = +$("#pages").value;
  $("#costHint").textContent = `This search costs about ${100 * pages} units plus ~2 per new channel. ` +
    `Your database: ${S.counts.channels.toLocaleString()} channels, ${S.counts.videos.toLocaleString()} outliers.`;
  const sel = $("#fLang"), cur = sel.value;
  sel.innerHTML = `<option value="">All</option>` + S.langs.map(l => `<option value="${esc(l.code)}">${esc(l.name)} (${l.n})</option>`).join("");
  sel.value = cur;
  showJob();
  return S;
}

function showJob() {
  const j = S.job;
  const box = $("#job");
  if (!j.running && !j.log.length) { box.classList.add("hidden"); return; }
  box.classList.remove("hidden");
  const what = j.kind === "search" ? `“${j.query}”` : j.kind === "channels" ? "your channels" : "rescan";
  $("#jobTitle").textContent = j.running ? `Scanning ${what}: ${j.done} / ${j.total || "?"} channels, ${j.found} outliers`
    : (j.error ? j.error + " " : "Finished. ") + `${j.done} channels, ${j.found} outliers, ${j.units} units.`;
  $("#jobBar").style.width = (j.total ? j.done / j.total * 100 : j.running ? 5 : 100) + "%";
  $("#stop").classList.toggle("hidden", !j.running);
  $("#jobSummary").textContent = j.log[j.log.length - 1] || "";
  $("#jobLog").textContent = j.log.join("\n");
  if (j.running && !polling) polling = setInterval(tick, 1500);
  if (!j.running && polling) { clearInterval(polling); polling = null; }
  if (wasRunning && !j.running) load();
  wasRunning = j.running;
}
let ticks = 0;
async function tick() { await refresh(); if (++ticks % 4 === 0) load(true); }

// ---------- outliers ----------
function params() {
  const p = new URLSearchParams();
  if (tab() === "favorites") p.set("fav", "1");
  else if (channel) p.set("ch", channel.id);
  else {
    const set = (k, el) => { if ($(el).value) p.set(k, $(el).value); };
    set("minRatio", "#fRatio"); set("minViews", "#fViews"); set("maxSubs", "#fSubs"); set("maxAge", "#fAge");
    set("minLen", "#fLen"); set("lang", "#fLang"); set("q", "#fQ");
  }
  p.set("sort", channel ? "ratio" : $("#fSort").value);
  return p;
}

async function load(keepScroll) {
  if (!keepScroll) offset = 0;
  const p = params();
  p.set("offset", keepScroll ? 0 : offset);
  p.set("limit", keepScroll ? Math.max(60, offset + 60) : 60);
  const r = await api("/api/videos?" + p);
  $("#csv").href = "/api/export.csv?" + params();
  const html = r.rows.map(card).join("");
  if (keepScroll || offset === 0) $("#grid").innerHTML = html; else $("#grid").insertAdjacentHTML("beforeend", html);
  const shown = $$("#grid .vcard").length;
  $("#total").textContent = r.total ? `${r.total.toLocaleString()} videos` + (channel ? ` from ${channel.name}` : "") : "";
  $("#more").classList.toggle("hidden", shown >= r.total);
  $("#chanBar").classList.toggle("hidden", !channel);
  if (channel) $("#chanBar").innerHTML = `All stored outliers of <b>${esc(channel.name)}</b> <button class="ghost" id="chanBack">Back to all</button>`;
  const empty = $("#empty");
  empty.classList.toggle("hidden", r.total > 0);
  if (!r.total) empty.innerHTML = tab() === "favorites" ? "No favorites yet. Press ☆ on a video to keep it here."
    : !S?.counts.videos ? "Nothing here yet. Search a topic above and Outlier Radar will scan the channels it finds."
    : "No videos match these filters. Try a lower multiplier or fewer filters.";
}

function card(v) {
  // every value below comes from YouTube (anyone can name a video or channel): always escaped
  const url = esc(`https://www.youtube.com/watch?v=${encodeURIComponent(v.id)}`);
  const handle = String(v.chHandle || "");
  const ch = esc(handle.startsWith("@") ? `https://www.youtube.com/@${encodeURIComponent(handle.slice(1))}`
    : `https://www.youtube.com/channel/${encodeURIComponent(v.ch)}`);
  return `<article class="vcard" data-id="${esc(v.id)}" data-ch="${esc(v.ch)}" data-chname="${esc(v.chName)}">
    <a class="thumb" href="${url}" target="_blank" rel="noopener"><img loading="lazy" src="${esc(v.thumb || `https://i.ytimg.com/vi/${encodeURIComponent(v.id)}/hqdefault.jpg`)}" alt="">
      <span class="ratio ${heat(v.ratio)}">${v.ratio >= 100 ? Math.round(v.ratio) : Number(v.ratio).toFixed(1).replace(".0", "")}x</span>
      ${v.seconds ? `<span class="dur">${dur(v.seconds)}</span>` : ""}</a>
    <div class="meta">
      <a class="title" href="${url}" target="_blank" rel="noopener" title="${esc(v.title)}">${esc(v.title)}</a>
      <div class="ch"><img loading="lazy" src="${esc(v.avatar)}" alt=""><a href="${ch}" target="_blank" rel="noopener">${esc(v.chName)}</a>
        <span class="muted">${short(v.subs)} subs</span></div>
      <div class="stats"><b>${short(v.views)}</b> views <span class="muted">vs ${short(v.median)} usual · ${ago(v.published)}</span></div>
      <div class="acts">
        <button class="ic fav ${v.fav ? "on" : ""}" title="Favorite">${v.fav ? "★" : "☆"}</button>
        <button class="ic chan" title="All outliers of this channel">Channel</button>
        <button class="ic like" title="Search YouTube for this video's topic">Similar</button>
        <button class="ic block" title="Never show this channel">Block</button>
      </div>
    </div></article>`;
}

$("#grid").addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b) return;
  const c = b.closest(".vcard");
  if (b.classList.contains("fav")) {
    const on = !b.classList.contains("on");
    await api("/api/favorite", { vid: c.dataset.id, on });
    b.classList.toggle("on", on); b.textContent = on ? "★" : "☆";
    if (!on && tab() === "favorites") c.remove();
    refresh();
  } else if (b.classList.contains("block")) {
    await api("/api/block", { ch: c.dataset.ch, on: true });
    $$(`.vcard[data-ch="${CSS.escape(c.dataset.ch)}"]`).forEach(x => x.remove());
    toast(`${c.dataset.chname} blocked. Undo it in the Blocked tab.`);
  } else if (b.classList.contains("chan")) {
    channel = { id: c.dataset.ch, name: c.dataset.chname }; load(); scrollTo(0, 0);
  } else if (b.classList.contains("like")) {
    const t = c.querySelector(".title").textContent;
    $("#query").value = t.replace(/[^\p{L}\p{N}' ]+/gu, " ").replace(/\s+/g, " ").trim().split(" ").slice(0, 6).join(" ");
    location.hash = "#outliers"; setMode("search"); scrollTo(0, 0); $("#query").focus();
  }
});
$("#chanBar").addEventListener("click", e => { if (e.target.id === "chanBack") { channel = null; load(); } });
$("#more").onclick = () => { offset += 60; load(); };
$$(".filters select").forEach(s => s.onchange = () => load());
let qt; $("#fQ").oninput = () => { clearTimeout(qt); qt = setTimeout(load, 300); };

// ---------- scanning ----------
function setMode(m) {
  $$(".mode").forEach(b => b.classList.toggle("active", b.dataset.mode === m));
  $$(".mode-body").forEach(b => b.classList.toggle("hidden", b.dataset.mode !== m));
}
$$(".mode").forEach(b => b.onclick = () => setMode(b.dataset.mode));
async function scan(body) {
  const btns = $$(".scan button.primary");
  btns.forEach(b => b.disabled = true);
  const r = await api("/api/scan", body).finally(() => btns.forEach(b => b.disabled = false));
  if (r.error) return toast(r.error);
  wasRunning = true; await refresh();
}
$("#go").onclick = () => scan({ kind: "search", query: $("#query").value, days: $("#days").value, order: $("#order").value, pages: $("#pages").value });
$("#query").onkeydown = e => { if (e.key === "Enter") $("#go").click(); };
$("#pages").onchange = refresh;
$("#goCh").onclick = () => scan({ kind: "channels", list: $("#chList").value });
$("#goRe").onclick = () => scan({ kind: "rescan" });
$("#stop").onclick = () => api("/api/stop", {});

// ---------- blocked ----------
async function loadBlocked() {
  const rows = await api("/api/blocked");
  $("#blockedList").innerHTML = rows.length ? rows.map(c => `<div class="item"><img src="${esc(c.avatar || "")}" alt="">
    <a href="https://www.youtube.com/channel/${esc(c.id)}" target="_blank" rel="noopener">${esc(c.name || c.id)}</a>
    <span class="muted">${short(c.subs)} subs</span><button class="ghost" data-ch="${esc(c.id)}">Unblock</button></div>`).join("")
    : `<p class="muted">No blocked channels.</p>`;
}
$("#blockedList").addEventListener("click", async e => {
  if (!e.target.dataset.ch) return;
  await api("/api/block", { ch: e.target.dataset.ch, on: false }); loadBlocked(); refresh();
});

// ---------- settings ----------
function fillSettings() {
  const s = S.settings;
  $("#keyState").textContent = S.hasKey ? `A key ending in ${S.keyHint.slice(1)} is saved. Paste a new one to replace it.` : "No key saved yet.";
  $("#sQuota").value = s.dailyQuota; $("#sMinSubs").value = s.minSubs;
  const present = new Set(S.langs.map(l => l.code));
  const codes = Object.keys(S.allLangs).filter(c => c !== "?").sort((a, b) => (present.has(b) - present.has(a)) || S.allLangs[a].localeCompare(S.allLangs[b]));
  $("#sLangs").innerHTML = codes.map(c => `<label><input type="checkbox" value="${c}" ${s.langs.includes(c) ? "checked" : ""}> ${esc(S.allLangs[c])}</label>`).join("");
  $("#sTopics").innerHTML = Object.entries(S.topics).map(([k, l]) => `<label><input type="checkbox" value="${k}" ${s.hiddenTopics.includes(k) ? "checked" : ""}> ${esc(l)}</label>`).join("");
  $("#scans").innerHTML = S.scans.length ? S.scans.map(x => `<div class="item"><span>${new Date(x.t * 1000).toLocaleString()}</span>
    <b>${esc(x.kind)}</b> <span>${esc(x.query || "")}</span><span class="muted">${x.channels} channels, ${x.outliers} outliers, ${x.units} units ${x.error ? "· " + esc(x.error) : ""}</span></div>`).join("")
    : `<p class="muted">No scans yet.</p>`;
  $("#ver").textContent = "Outlier Radar v" + S.version;
}
async function saveSettings(extra = {}) {
  await api("/api/settings", {
    dailyQuota: +$("#sQuota").value, minSubs: +$("#sMinSubs").value,
    langs: $$("#sLangs input:checked").map(i => i.value), hiddenTopics: $$("#sTopics input:checked").map(i => i.value), ...extra
  });
  await refresh(); toast("Saved");
}
$("#tab-settings").addEventListener("change", e => { if (e.target.id !== "sKey") saveSettings(); });
$("#sKeySave").onclick = async () => { await saveSettings({ apiKey: $("#sKey").value }); $("#sKey").value = ""; fillSettings(); };
$("#obSave").onclick = async () => {
  const k = $("#obKey").value.trim(); if (!k) return;
  await api("/api/settings", { apiKey: k }); $("#obKey").value = ""; await refresh(); toast("Key saved. Search a topic to start.");
  $("#query").focus();
};

refresh().then(showTab);
