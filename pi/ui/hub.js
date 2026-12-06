/* Pi Hub - core: navigation, the top bar and dock, Home, the assistant, Apps, and the tools shared by the realms.
 *
 * One pattern everywhere: a realm opens on big cards (project / class / repo); a card opens a short row of pages.
 * Where you are is the address after the #, e.g.  #/research/Brain%20Imaging/ask  so Back and reload just work.
 * Each realm's screens live in hub-realms.js and register themselves in VIEWS.
 */
"use strict";

/* ---------- small helpers ---------- */
const $ = (id) => document.getElementById(id);
const h = (tag, props, ...kids) => { const e = Object.assign(document.createElement(tag), props || {}); e.append(...kids.flat(9).filter((k) => k != null && k !== false)); return e; };
const fill = (el, ...kids) => { el.replaceChildren(...kids.flat(9).filter((k) => k != null && k !== false)); return el; };
const store = { get(k, d) { try { const v = localStorage.getItem("pihub.hub." + k); return v === null ? d : v; } catch (e) { return d; } }, set(k, v) { try { localStorage.setItem("pihub.hub." + k, v); } catch (e) {} } };
if (location.hash.startsWith("#token=")) { try { localStorage.setItem("piToken", decodeURIComponent(location.hash.slice(7))); } catch (e) {} history.replaceState(null, "", location.pathname); }
const BASE = location.protocol.indexOf("http") === 0 ? "" : "http://127.0.0.1:8800";
const esc = encodeURIComponent;
function plain(msg) {
  msg = String(msg || "").replace(/\s*\([A-Za-z_.]*(Error|Exception|Timeout)[^)]*\)/g, "").trim();
  if (/reach the (hub|pc)|hub error|did not answer/i.test(msg)) return "Can't reach your PC. Check it's on and connected to Tailscale.";
  if (!msg || /[{}<>]|errno|traceback/i.test(msg)) return "Something went wrong. Try again in a moment.";
  return msg;
}
function authHeaders() { let t = ""; try { t = localStorage.getItem("piToken") || ""; } catch (e) {} return t ? { Authorization: "Bearer " + t } : {}; }
async function api(path, body, raw, signal) {
  const opt = { headers: authHeaders() };
  if (signal) opt.signal = signal;
  if (body !== undefined) { opt.method = "POST"; opt.body = raw ? body : JSON.stringify(body); opt.headers["Content-Type"] = raw ? (body.type || "application/octet-stream") : "application/json"; }
  let r, data = {};
  try { r = await fetch(BASE + path, opt); } catch (e) { if (e.name === "AbortError") throw e; throw new Error("Pi Hub isn't answering. Check the Pi app is running."); }
  try { data = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error(plain(data && data.error));
  return data || {};
}
function toast(text, kind, ms) { const t = $("toast"); t.textContent = text; t.className = kind || ""; t.style.display = "block"; clearTimeout(toast.t); toast.t = setTimeout(() => (t.style.display = "none"), ms || (kind === "bad" ? 6000 : 3000)); }
const fail = (e) => toast(e.message, "bad");
async function busy(b, fn) { if (b.disabled) return; b.disabled = true; try { return await fn(); } catch (e) { fail(e); } finally { b.disabled = false; } }
const btn = (text, cls, fn) => { const b = h("button", { type: "button", className: "btn " + (cls || ""), textContent: text }); b.onclick = () => busy(b, () => fn(b)); return b; };
const when = (t) => t ? new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
const ago = (t) => { if (!t) return ""; const s = Date.now() / 1000 - t; return s < 90 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : s < 7 * 86400 ? `${Math.round(s / 86400)} d ago` : new Date(t * 1000).toLocaleDateString([], { month: "short", day: "numeric" }); };
const short = (t) => String(t).split("/").slice(1).join("/") || String(t);
const tag = (text, cls) => h("span", { className: "tag " + (cls || ""), textContent: text });
const lab = (text) => h("span", { className: "lab", textContent: text });
/* An empty screen always says, in one line, what to do first. */
const empty = (title, text, ...actions) => h("div", { className: "empty" }, h("b", { textContent: title }), text ? h("span", { textContent: text }) : null, actions.length ? h("div", { className: "row" }, actions) : null);
/* When the PC is needed but off: say so, and offer to wake it. */
const pcOff = (e) => empty(/PC|hub/i.test(e.message) ? "Your PC is off or out of reach" : "That didn't load", e.message, btn("Wake the PC", "main", async () => toast((await api("/api/pc/wake", {})).message, "good")), btn("Try again", "", async () => render()));
function seg(options, value, onPick) {
  const el = h("div", { className: "seg", role: "group" });
  const paint = (v) => { for (const b of el.children) b.setAttribute("aria-pressed", String(b.dataset.v === v)); };
  for (const [v, text] of options) el.append(h("button", { type: "button", textContent: text, onclick: () => { paint(v); onPick(v); } })), el.lastChild.dataset.v = v;
  paint(value); return el;
}
function chime(up = true) {
  if (store.get("sound", "1") !== "1") return;
  try { const ac = chime.ac || (chime.ac = new (window.AudioContext || window.webkitAudioContext)()); const t0 = ac.currentTime;
    for (const [i, f] of (up ? [660, 880] : [520, 390]).entries()) { const o = ac.createOscillator(), g = ac.createGain(); o.type = "sine"; o.frequency.value = f; g.gain.setValueAtTime(0, t0 + i * 0.13); g.gain.linearRampToValueAtTime(0.12, t0 + i * 0.13 + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t0 + i * 0.13 + 0.45); o.connect(g).connect(ac.destination); o.start(t0 + i * 0.13); o.stop(t0 + i * 0.13 + 0.5); }
  } catch (e) {}
}

/* ---------- creatures (seeded, so the same thing always looks the same) ---------- */
function rng(seed) { let a = seed >>> 0; return () => { a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
function hash(str) { let x = 2166136261; for (const c of str) { x ^= c.charCodeAt(0); x = Math.imul(x, 16777619); } return x >>> 0; }
const CR_COLORS = ["#ff6b4a", "#ffb703", "#3bb273", "#3a86ff", "#9b5de5", "#f15bb5", "#00b4d8", "#e07a5f", "#d97757"];
function critter(seed, size, color) {
  const r = rng(seed), pick = (a) => a[Math.floor(r() * a.length)], col = color || pick(CR_COLORS);
  const type = Math.floor(r() * 5), legs = 2 + Math.floor(r() * 4), e = r(), eyes = e < 0.18 ? 1 : e > 0.9 ? 3 : 2;
  let body;
  if (type === 0) body = `<rect x="9" y="9" width="30" height="25" rx="${(5 + r() * 11).toFixed(1)}"/>`;
  else if (type === 1) { const n = 9 + Math.floor(r() * 5); let d = ""; for (let i = 0; i < n * 2; i++) { const ang = Math.PI * i / n, rad = i % 2 ? 10.5 : 15.5; d += (i ? "L" : "M") + (24 + Math.cos(ang) * rad).toFixed(1) + " " + (21 + Math.sin(ang) * rad).toFixed(1); } body = `<path d="${d}Z" stroke-linejoin="round"/>`; }
  else if (type === 2) body = `<ellipse cx="24" cy="21" rx="${(13 + r() * 3).toFixed(1)}" ry="${(11 + r() * 3).toFixed(1)}"/>`;
  else if (type === 3) body = `<path d="M10 34V20a14 14 0 0 1 28 0v14l-4.7-3-4.6 3-4.7-3-4.7 3-4.6-3z" stroke-linejoin="round"/>`;
  else body = `<path d="M11 14l5-7 4 6h8l4-6 5 7v14a6 6 0 0 1-6 6H17a6 6 0 0 1-6-6z" stroke-linejoin="round"/>`;
  let legsS = ""; for (let i = 0; i < legs; i++) { const x = 14 + (20 / (legs - 1)) * i; legsS += `<path class="cr-leg" style="animation-delay:${i % 2 ? "-.32s" : "0s"}" d="M${x.toFixed(1)} 30v11h${i < legs / 2 ? -3 : 3}"/>`; }
  const ex = eyes === 1 ? [24] : eyes === 2 ? [19, 29] : [16, 24, 32], er = eyes === 3 ? 3 : 4 + r() * 1.3, ey = 19 + r() * 3, look = (r() - 0.5) * 2;
  const eyesS = ex.map((x) => `<g class="cr-eye"><circle class="cr-white" cx="${x}" cy="${ey.toFixed(1)}" r="${er.toFixed(1)}"/><circle class="cr-pupil" cx="${(x + look).toFixed(1)}" cy="${(ey + 0.6).toFixed(1)}" r="${(er * 0.45).toFixed(1)}"/></g>`).join("");
  const ant = r() < 0.45 ? `<path class="cr-leg" d="M24 9V4.5"/><circle class="cr-dot" cx="24" cy="3.5" r="2.2"/>` : "";
  return `<svg class="critter" viewBox="0 0 48 48" width="${size}" height="${size}" style="--cr:${col}" aria-hidden="true"><g>${legsS}</g>${ant}<g class="cr-body">${body}</g>${eyesS}</svg>`;
}
const creature = (seed, size, color) => h("span", { className: "mon-body", innerHTML: critter(hash(String(seed)), size, color) });

/* ---------- navigation ---------- */
const REALMS = { school: "School", research: "Research", office: "Office", coding: "Projects" };          // the key stays "coding"; it shows as Projects (software and hardware)
const VIEWS = {};                       // realm -> async (route) => void, filled in by hub-realms.js
const view = $("view");
let route = [], renderId = 0, paintedId = -1, ticker = null, onState = null, lastRealm = "home";
const parse = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
const go = (...parts) => { const next = "#/" + parts.filter((p) => p != null && p !== "").map(esc).join("/"); if (location.hash === next) render(); else location.hash = next; };
const every = (ms, fn) => { clearInterval(ticker); ticker = setInterval(fn, ms); };
/* A view calls show(...) to put its content on screen; if you've already moved on, it does nothing. */
function painter() { const mine = renderId; return (...kids) => { if (mine !== renderId) return false; paintedId = mine; fill(view, ...kids); view.classList.remove("in"); void view.offsetWidth; view.classList.add("in"); return true; }; }
let tabAt = { base: "", i: -1 };
function setTabs(title, pages, current, base) {
  /* which way did you move along the tab row? the page slides in from that side (hub-motion.css) */
  const tb = (base || []).join("/"), ti = (pages || []).findIndex(([key]) => key === current);
  view.dataset.dir = ti >= 0 && tb === tabAt.base && tabAt.i >= 0 && ti !== tabAt.i ? (ti > tabAt.i ? "fwd" : "back") : "";
  if (ti >= 0) tabAt = { base: tb, i: ti };
  fill($("tabs"), title ? h("span", { className: "title", textContent: title }) : null,
    (pages || []).map(([key, name, badge]) => h("button", { type: "button", className: "tab" + (key === current ? " on" : ""), onclick: () => go(...base, key) }, name, badge ? h("b", { textContent: String(badge) }) : null)),
    /* every class, project, repo and the office gets the tutor, in that realm's colours */
    title && base && LEARN_REALMS.includes(base[0]) ? h("button", { type: "button", className: "tab learn", title: "Learn it step by step with LearnHarness", onclick: () => openLearn(base[0], base[0] === "office" ? "" : title) }, "Learn") : null);
}
function setCrumbs() {
  const out = [], r = route;
  if (REALMS[r[0]]) out.push([REALMS[r[0]], [r[0]]]);
  if (r[0] !== "office" && r[1]) out.push([r[1], [r[0], r[1], r[2]].filter(Boolean)]);
  fill($("crumbs"), out.flatMap(([name, to], i) => [i ? h("span", { textContent: "/" }) : null, h("button", { type: "button", textContent: name, onclick: () => go(...to) })]));
}
async function render() {
  route = parse(); renderId++; clearInterval(ticker); ticker = null; onState = null;
  const realm = REALMS[route[0]] ? route[0] : "home";
  const realmChanged = realm !== lastRealm, mine0 = renderId;
  if (realm !== lastRealm) { document.body.classList.remove("enter"); void document.body.offsetWidth; document.body.classList.add("enter"); lastRealm = realm; }
  if (realm !== "home") document.body.classList.remove("home-arranging");
  const swap = () => { document.body.dataset.realm = realm; setCrumbs(); setTabs("", [], "", []); };
  /* a new realm cross-fades in (backdrop and top bar); the same realm, an old browser or "less motion" swaps at once */
  if (realmChanged && document.startViewTransition && !matchMedia("(prefers-reduced-motion: reduce)").matches) { document.documentElement.dataset.nav = realm === "home" ? "out" : "in"; try { await document.startViewTransition(swap).updateCallbackDone; } catch (e) { swap(); } if (mine0 !== renderId) return; }
  else swap();
  if (realm !== "home" && typeof recordWorldDiscovery === "function") recordWorldDiscovery(realm);
  $("dkHome").classList.toggle("on", realm === "home");
  const mine = renderId;                 // a page that takes a moment says so, instead of leaving the last page up
  setTimeout(() => { if (mine === renderId && paintedId !== mine) fill(view, h("div", { className: "row", style: "justify-content:center;flex:1" }, h("span", { className: "dot live", style: "color:var(--acc)" }), h("span", { className: "muted", textContent: "Loading…" }))); }, 250);
  try { await (VIEWS[realm] || VIEWS.home)(route, painter()); } catch (e) { painter()(pcOff(e)); }
}
function back() {
  const r = route;
  if (!r.length) return;
  if (r[0] === "office") return go();
  if (r.length >= 4) return go(r[0], r[1], r[2]);
  if (r.length >= 2) return go(r[0]);
  go();
}
window.addEventListener("hashchange", render);
$("brand").onclick = $("dkHome").onclick = () => go();
$("dkBack").onclick = back;

/* ---------- fit any screen ---------- */
function fit() { const s = Math.min(innerWidth / 1280, innerHeight / 720); $("stage").style.transform = `scale(${s})`; }
addEventListener("resize", fit); fit();

/* ---------- sheets ---------- */
let sheetName = "";
function openSheet(name, title, paint, opts = {}) {
  sheetName = name; $("sheetTitle").textContent = title; fill($("sheetTools")); fill($("sheetBody")); $("sheetBody").style.padding = "";
  $("sheet").classList.toggle("full", !!opts.full); $("sheet").classList.add("on"); $("shade").classList.add("on");
  Promise.resolve(paint($("sheetBody"), $("sheetTools"))).catch((e) => fill($("sheetBody"), pcOff(e)));
}
/* Flashcards or a quiz as an Anki import file (pi/study.py anki_text). In Anki: File > Import, pick the file. */
async function ankiDownload(it) {
  const r = await fetch(BASE + `/api/study/item/${it.id}/anki.txt`, { headers: authHeaders() });
  if (!r.ok) { let m = ""; try { m = (await r.json()).error; } catch (e) {} toast(m || "Couldn't make the Anki file", "bad"); return; }
  const a = h("a", { href: URL.createObjectURL(await r.blob()), download: (it.title || "cards").replace(/[^A-Za-z0-9 _-]+/g, "").slice(0, 60) + ".txt" });
  document.body.append(a); a.click(); a.remove();
  toast("Saved. In Anki: File > Import, then pick the file", "good", 6000);
}
function closeSheet() { if (!sheetName) return; sheetName = ""; clearTimeout(labState.timer); $("sheet").classList.remove("on"); $("shade").classList.remove("on"); paintBanner(); }
$("sheetClose").onclick = $("shade").onclick = closeSheet;
addEventListener("keydown", (e) => {
  if (e.key === "Escape") { if ($("reader").classList.contains("on")) closeReader(); else if (sheetName) closeSheet(); else back(); }
  if ((e.ctrlKey || e.metaKey) && /^k$/i.test(e.key)) { e.preventDefault(); if (sheetName === "assistant") closeSheet(); else if (!sheetName && typeof toggleAssistantPill === "function") toggleAssistantPill(true, false); }
  const target = e.target, typing = target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
  if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !typing && !sheetName && typeof openAssistantPill === "function") { e.preventDefault(); openAssistantPill(true, false); }
});

/* ---------- status, lights, things waiting, pings ---------- */
let status = {}, chatTabs = [], pending = [], pcPending = [], wantReview = false;
async function refresh() {
  try { status = await api("/api/status"); } catch (e) { status = { _down: true }; }
  const brainOn = status.brain !== undefined ? status.brain : status.model;
  $("lPc").classList.toggle("off", !status.hub); $("lPc").title = status.hub ? "Your PC is on and reachable" : "Can't see your PC right now";
  $("lBrain").classList.toggle("off", !brainOn); $("lBrain").title = brainOn ? "The model on this Pi is ready" : "The model on this Pi isn't running";
  let st = null;
  if (!status._down && status.hub) { try { st = await api("/api/hub/state"); } catch (e) {} }
  if (st) {
    chatTabs = Object.entries(st.profiles || {}).flatMap(([p, ts]) => ts.map((t) => `${p}/${t.name}`));
    pending = st.pending || []; pcPending = st.pc_pending || [];
    if ((st.flows_done || []).length) { chime(); flowDone(st.flows_done[0]); }
    if ((st.study_made || []).length) { chime(); toast(`${st.study_made.join(" and ")} ready in Study`, "good"); }
    if (typeof relayNeeds === "function") relayNeeds(st);       /* held or uncertain relay replies: Retry / Skip / Cancel (hub-relay-safe.js) */
  } else { pending = []; pcPending = []; }
  paintBanner();
  if (wantReview && (pending.length || pcPending.length)) { wantReview = false; openReview(); }
  else if (sheetName === "review") openReview();
  if (onState) try { onState(st); } catch (e) {}
}
let bannerGo = null;
function paintBanner() {
  const n = pending.length + pcPending.length, b = $("banner");
  if (n && sheetName !== "review") { fill(b, "Check before it goes", h("b", { textContent: `${n} waiting` })); bannerGo = openReview; b.classList.add("on"); }
  else if (bannerGo === openReview || !bannerGo) { b.classList.remove("on"); bannerGo = null; }
}
async function flowDone(fid) {
  try { const f = (await api(`/api/flows/${fid}`)).flow; const b = $("banner"), stuck = f.state === "needs_you" || f.state === "failed";
    fill(b, `${stuck ? (f.state === "failed" ? "Didn't finish" : "Needs you") : "Answers are in"}: ${f.question.slice(0, 70)}`, h("b", { textContent: stuck ? "Look" : "Read" })); b.classList.add("on");
    bannerGo = () => { b.classList.remove("on"); bannerGo = null; go("research", f.project, "ask", f.id); };
    setTimeout(() => { if (bannerGo && bannerGo !== openReview) { b.classList.remove("on"); bannerGo = null; paintBanner(); } }, 20000);
  } catch (e) {}
}
$("banner").onclick = () => bannerGo && bannerGo();
function openReview() {
  openSheet("review", "Check before it goes", (body) => {
    const out = [];
    for (const item of pending) {
      const dests = [].concat(item.to || []).map(short).concat((item.agents || []).map((a) => a + " (Organizer)")).join(", ");
      out.push(h("div", { className: "card accent" }, lab("Message"), h("h3", { textContent: `${item.from ? short(item.from) : "Your words"} to ${dests || "?"}` }),
        item.busy ? h("div", { className: "muted", textContent: "Heads up: that chat was still writing, so this may be cut short." }) : null,
        h("div", { className: "pre", style: "max-height:240px;overflow:auto", textContent: item.text || "" }),
        h("div", { className: "row" }, btn("Send", "main grow", async () => { const r = await api(`/api/relay/${item.id}/confirm`, {}); const bad = (r.results || []).filter((x) => !x.ok);
          const unsure = (r.results || []).filter((x) => x.ok && x.delivery === "uncertain");
          toast(bad.length ? `Didn't reach ${bad.map((x) => short(x.to)).join(", ")}` : unsure.length ? `Typed, but not sure it was sent in ${unsure.map((x) => short(x.to)).join(", ")}. Check the tab.` : "Sent. I'll tell you when the reply is ready.", bad.length || unsure.length ? "bad" : "good"); await refresh(); }),
          btn("Cancel", "", async () => { await api(`/api/relay/${item.id}/cancel`, {}); await refresh(); }))));
    }
    for (const pc of pcPending) out.push(h("div", { className: "card accent" }, lab("Your PC"), h("h3", { textContent: `Run "${pc.name}" on your PC?` }),
      h("div", { className: "row" }, btn("Run it", "main grow", async () => { await api(`/api/pc/pending/${pc.id}/run`, {}); toast(`${pc.name} is running`, "good"); await refresh(); }), btn("Cancel", "", async () => { await api(`/api/pc/pending/${pc.id}/cancel`, {}); await refresh(); }))));
    fill(body, out.length ? out : empty("Nothing is waiting", "Anything that would send a message or run on your PC shows up here first."));
  });
}
function tickClock() { $("clock").textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }); }
setInterval(tickClock, 10000); tickClock();

/* ---------- idle clock: a calm screen when nobody's using it; dims at night ---------- */
let idleAt = Date.now();
let IDLE_AFTER = Number(new URLSearchParams(location.search).get("idle") || 180) * 1000;           // hub-screencare.js sets these two from its settings
let nightNow = (d) => d.getHours() >= 22 || d.getHours() < 6;
function wake() { idleAt = Date.now(); if ($("idle").classList.contains("on")) { $("idle").classList.remove("on"); refresh(); } }
for (const ev of ["pointerdown", "keydown", "wheel"]) addEventListener(ev, wake, true);
setInterval(async () => {
  const idle = $("idle"), now = new Date();
  if (idle.classList.contains("on")) { $("idleTime").textContent = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }); idle.classList.toggle("night", nightNow(now)); return; }
  if (Date.now() - idleAt < IDLE_AFTER || sheetName === "review") return;
  $("idleTime").textContent = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  $("idleDay").textContent = now.toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" });
  let next = ""; try { const d = (await api("/api/now")).deadlines[0]; if (d) next = `NEXT DUE · ${d.title} · ${dueWords(d)}`.toUpperCase(); } catch (e) {}
  $("idleNext").textContent = next; idle.classList.toggle("night", nightNow(now)); idle.classList.add("on");
}, 5000);
const dueDays = (d) => Math.floor((d.due * 1000 - new Date().setHours(0, 0, 0, 0)) / 864e5);      // whole days from today, in this screen's own time zone
const dueWords = (d) => { const n = dueDays(d); return d.late ? (n < 0 ? `${-n} day${n === -1 ? "" : "s"} late` : "late") : n <= 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} days`; };

/* ---------- Home ---------- */
const ART = {
  school: `<div class="art"></div><i class="sticky" style="left:22px;top:26px;background:#ffe08a;transform:rotate(-5deg)"></i><i class="sticky" style="right:26px;top:54px;background:#a8d5ff;transform:rotate(4deg)"></i><i class="sticky" style="left:78px;top:112px;background:#b9eccb;transform:rotate(-2deg);width:84px;height:72px"></i>`,
  research: `<div class="art"></div><svg class="draw" viewBox="0 0 290 330" preserveAspectRatio="none" fill="none" stroke="#2ee6a0"><g opacity=".5"><ellipse cx="145" cy="92" rx="86" ry="58"/><ellipse cx="145" cy="92" rx="62" ry="40"/><ellipse cx="145" cy="92" rx="36" ry="22"/></g><path class="wave" stroke-width="2" d="M0 170h44l10-34 14 62 12-44 10 16h36l10-26 12 48 10-22h132"/><g fill="#2ee6a0" stroke="none"><circle cx="118" cy="80" r="3.5"/><circle cx="170" cy="104" r="3.5"/><circle cx="150" cy="70" r="2.5"/></g></svg>`,
  office: `<div class="art"></div><svg class="draw" viewBox="0 0 290 330" preserveAspectRatio="none"><rect x="150" y="30" width="112" height="92" rx="8" fill="#1b2740" stroke="#44372a" stroke-width="3"/><path d="M150 76h112M206 30v92" stroke="#44372a" stroke-width="3"/><circle cx="232" cy="52" r="7" fill="#f6e7c1" opacity=".8"/><g class="lamp"><path d="M40 150l34-84 34 84z" fill="#f5a524" opacity=".16"/><path d="M58 66h32l10 26H48z" fill="#f5a524"/></g><path d="M74 92v60M56 152h36" stroke="#b1a28d" stroke-width="4" stroke-linecap="round"/><rect x="0" y="152" width="290" height="6" fill="#44372a"/></svg>`,
  coding: `<div class="art"></div><svg class="draw" viewBox="0 0 290 330" preserveAspectRatio="none"><rect x="24" y="26" width="242" height="150" rx="12" fill="#16112a" stroke="#302757" stroke-width="2"/><g stroke-width="7" stroke-linecap="round"><path d="M44 54h66" stroke="#b99cf5"/><path d="M60 76h110" stroke="#7fe0e6"/><path d="M60 98h72" stroke="#8ce8b0"/><path d="M60 120h130" stroke="#b99cf5" opacity=".6"/><path d="M44 142h40" stroke="#f5c97b"/></g><rect class="caret" x="92" y="134" width="9" height="16" fill="#ece7fb"/></svg>`,
};
const REALM_LINE = { school: "Deadlines, notes and study, class by class.", research: "Ask your AI team. Read what they found.", office: "Kind Koalas HQ: Coco, the team, grants and volunteers.", coding: "Software and hardware builds: repos, devices, your PC." };
VIEWS.home = async (r, show) => {
  const hr = new Date().getHours(), hello = hr < 5 ? "Up late" : hr < 12 ? "Good morning" : hr < 17 ? "Good afternoon" : "Good evening";
  let now = { deadlines: [], flows: [], inbox: 0, tasks: [], events: [] };
  const needs = h("div", { className: "needs" }), stats = {};
  const mode = { v: store.get("askMode", "do") };
  const input = h("input", { placeholder: ASK_HINT[mode.v], autocomplete: "off", enterKeyHint: "go", "aria-label": "Ask the assistant" });
  const run = () => { const t = input.value.trim(); if (!t) return input.focus(); input.value = ""; openAssistant(t, mode.v); };
  input.onkeydown = (e) => { if (e.key === "Enter") run(); };
  const tiles = h("div", { className: "realms" }, Object.keys(REALMS).map((k) => {
    stats[k] = h("span", { className: "stat", textContent: " " });
    return h("button", { type: "button", className: "realm " + k, onclick: () => go(k), innerHTML: ART[k] }, h("span", { className: "k", textContent: `0${Object.keys(REALMS).indexOf(k) + 1}` }), h("h2", { textContent: REALMS[k] }), h("p", { textContent: REALM_LINE[k] }), stats[k]);
  }));
  show(h("div", { className: "hello" }, h("h1", { textContent: hello }), h("span", { textContent: new Date().toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" }) })),
    needs,
    h("div", { className: "askbar" }, seg([["do", "Do it"], ["find", "Find"], ["teach", "Teach me"]], mode.v, (v) => { mode.v = v; store.set("askMode", v); input.placeholder = ASK_HINT[v]; input.focus(); }), input, btn("Go", "main", async () => run())),
    tiles);
  const paint = async () => {
    try { now = await api("/api/now"); } catch (e) { return fill(needs, h("div", { className: "need calm" }, h("b", { textContent: e.message }))); }
    const cards = [], need = (k, title, sub, color, fn) => cards.push(h("button", { type: "button", className: "need", style: `--nc:${color}`, onclick: fn }, h("span", { className: "k", textContent: k }), h("b", { textContent: title }), h("span", { textContent: sub })));
    const n = pending.length + pcPending.length;
    if (n) need("Waiting for your OK", `${n} message${n > 1 ? "s" : ""} to check before ${n > 1 ? "they go" : "it goes"}`, "Tap to review", "#fbbf24", openReview);
    for (const f of now.flows) need(f.label || (f.status === "review" ? "Check and send" : f.status === "running" ? "Team is working" : f.status === "failed" ? "Didn't finish" : "Answers are in"), f.question, f.project, f.state === "needs_you" && f.status !== "review" || f.state === "failed" ? "#f87171" : f.status === "running" ? "#74ab92" : "#2ee6a0", () => go("research", f.project, "ask", f.id));
    for (const d of now.deadlines) need(d.late ? dueWords(d) : `Due ${dueWords(d)}`, d.title, d.project, d.late ? "#f87171" : "#5b8cff", () => go("school", d.project, "due"));
    for (const e of now.events.slice(0, 3)) need(e.all_day ? "Today" : `Today ${String(e.start || "").slice(11, 16)}`, e.summary || "Event", "Calendar", "#f5a524", () => go("office", "today"));
    if (now.inbox) need("Inbox", `${now.inbox} thing${now.inbox > 1 ? "s" : ""} to file`, "Office", "#f5a524", () => go("office", "inbox"));
    for (const t of now.tasks) need("Doing now", t.title, "Office tasks", "#f5a524", () => go("office", "tasks"));
    if (new Date().getDay() === 0) need("This week", "Your weekly recap is ready", "Sunday", "#b99cf5", openRecap);
    fill(needs, cards.length ? cards : h("div", { className: "need calm" }, h("b", { textContent: "Nothing needs you right now." }), h("span", { textContent: "Deadlines, replies and things waiting for your OK show up here." })));
    const due = now.deadlines.length; stats.school.textContent = due ? `${due} due soon` : "Nothing due soon";
    const ready = now.flows.filter((f) => f.status === "done").length, working = now.flows.filter((f) => f.status === "running").length;
    stats.research.textContent = ready ? `${ready} answer${ready > 1 ? "s" : ""} ready` : working ? "Team is working" : "Ask a question";
    stats.office.textContent = status.office ? "Coco is in" : "Office is closed"; stats.coding.textContent = status.hub ? "PC is on" : "PC is off";
  };
  await paint(); onState = paint; every(30000, paint);
};

/* ---------- the assistant: do, find, teach ---------- */
const ASK_HINT = { do: "Tell it what to do: \"relay Gemini to Claude\", \"note: ask Ms. Lee about the lab\", \"open research\"", find: "Search everything you've saved, or ask a question about it", teach: "Name a topic and it writes you a lesson" };
const assistant = { mode: "do", log: [] };
function localIntent(text) {
  const t = text.toLowerCase().replace(/[.!?]+$/, "").trim(), m = t.match(/^(?:open|go to|show(?: me)?|take me to)\s+(?:the\s+|my\s+)?(.+)$/); if (!m) return null;
  const what = m[1].replace(/\s+(realm|page|screen|app)$/, "");
  if (REALMS[what]) return () => go(what);
  if (/^(projects?|builds?|hardware)$/.test(what)) return () => go("coding");          // the realm is shown as Projects
  if (what === "home") return () => go();
  if (/^(connect|connectors?|settings)$/.test(what)) return () => { location.href = "/connectors"; };
  if (/idea/.test(what)) return openIdeas;
  if (/inbox|tasks|today|coco/.test(what)) return () => go("office", what.match(/inbox|tasks|today|coco/)[0]);
  if (/\bpc\b|computer/.test(what)) return () => go("coding");
  if (/calc/.test(what)) return openCalc;
  return null;
}
function openAssistant(text, mode) {
  if (mode) assistant.mode = mode;
  openSheet("assistant", "Assistant", async (body) => {
    const input = h("input", { className: "field grow", placeholder: ASK_HINT[assistant.mode], autocomplete: "off", enterKeyHint: "go" });
    let classes = []; try { classes = (await api("/api/projects")).projects || []; } catch (e) {}
    const where = h("select", { className: "field", title: "Which class or project to learn from" }, (classes.length ? classes : ["General"]).map((n) => new Option(n, n)));
    where.value = classes.includes(store.get("teachIn", "")) ? store.get("teachIn", "") : where.value; where.onchange = () => store.set("teachIn", where.value);
    where.hidden = assistant.mode !== "teach";
    const log = h("div", { className: "col" });
    const paintLog = () => fill(log, assistant.log.slice(0, 8).map((r) => [h("div", { className: "msg me", textContent: r.me }), r.hits && r.hits.length ? h("div", { className: "col", style: "gap:6px" }, r.hits.slice(0, 8).map((x) => h("button", { type: "button", className: "hit", onclick: () => {
        if (x.appId) { const app = APPS.find((a) => a[0] === x.appId); if (app) { closeSheet(); app[5](); } return; }
        if (x.go) { closeSheet(); go(...x.go.split("/")); }
      } }, tag(x.type), h("span", { className: "t" }, h("b", { textContent: x.title }), h("span", { textContent: x.sub }))))) : null, h("div", { className: "msg them", textContent: r.them })]),
      assistant.log.length ? null : empty("One place to do, find and learn", "Do it runs things on the hub. Find searches everything you saved. Teach me writes a lesson into Study."));
    const ask = async (t) => {
      t = String(t || "").trim(); if (!t) return;
      const r = { me: t, them: "Working on it…" }; assistant.log.unshift(r); paintLog();
      const say = (s) => { r.them = s; if (sheetName === "assistant") paintLog(); };
      try {
        const nav = assistant.mode === "do" ? localIntent(t) : null;
        if (nav) { say("Opening it."); closeSheet(); return nav(); }
        if (assistant.mode === "find") {
          const [saved, ans] = await Promise.all([api(`/api/search?q=${esc(t)}`).catch(() => ({ results: [] })), api("/api/ask", { text: t, project: "" }).catch(() => ({ answer: "" }))]);
          const q = t.toLowerCase(), apps = APPS.filter(([id, name, why]) => `${id} ${name} ${why}`.toLowerCase().includes(q)).map(([id, name, why]) => ({ type: "App", title: name, sub: why, appId: id }));
          let moments = []; try { moments = appMoments().filter((m) => `${m.title} ${m.text} ${m.app}`.toLowerCase().includes(q)).map((m) => ({ type: "Saved moment", title: m.title, sub: m.text.slice(0, 180), appId: m.app })); } catch (e) {}
          r.hits = [...apps, ...moments, ...(saved.results || [])].slice(0, 12);
          return say(r.hits.length ? `${apps.length} matching app${apps.length === 1 ? "" : "s"}, ${moments.length} saved moment${moments.length === 1 ? "" : "s"}, and saved notes or pages are shown above.` : ans.answer || "Nothing saved matches that yet.");
        }
        if (assistant.mode === "teach") {
          const d = await api(`/api/study?project=${esc(where.value)}`), engine = store.get("studyEngine", "") || (d.engines.find((e) => e.id !== "local") || d.engines[0]).id;
          const made = await api("/api/study/make", { project: where.value, kind: "guide", engine, topic: t });
          if (made.status === "confirm") { wantReview = true; await refresh(); return say("It's ready to send to your chat tab. Check it, then tap Send."); }
          return say(`Writing a lesson on "${t}" from what's saved in ${where.value}. It lands in that class's Study page, and I'll ping you when it's ready.`);
        }
        const a = await api("/api/command", { text: t, project: "General" });
        if (a.action === "relay") { await api("/api/relay", { from: a.from, to: a.to, prefix: a.prefix || "", project: "General" }); wantReview = true; say("Getting it ready. Check it, then tap Send."); await refresh(); }
        else if (a.action === "watch") { await api("/api/watch", { target: a.target, project: "General" }); say(`Watching ${short(a.target)}. I'll tell you when it's done.`); }
        else if (a.action === "coco") { say("Asking Coco. This can take up to a minute…"); say("Coco: " + (await api("/api/coco", { text: a.text })).reply); chime(); }
        else if (a.action === "note") { await api("/api/notes", { project: "General", text: a.text }); say("Saved as a note."); }
        else if (a.action === "ask") say((await api("/api/ask", { text: a.text, project: "" })).answer);
        else if (a.action === "agent") { say(a.reply || "Done."); wantReview = true; await refresh(); }
        else say((a.why ? plain(a.why) + "\n\n" : "") + "From your notes: " + (await api("/api/ask", { text: t, project: "" })).answer);
      } catch (e) { say(e.message); }
    };
    const goBtn = btn("Go", "main", async () => { const t = input.value; input.value = ""; await ask(t); });
    input.onkeydown = (e) => { if (e.key === "Enter") goBtn.click(); };
    fill(body, h("div", { className: "row nowrap" }, seg([["do", "Do it"], ["find", "Find"], ["teach", "Teach me"]], assistant.mode, (v) => { assistant.mode = v; where.hidden = v !== "teach"; input.placeholder = ASK_HINT[v]; input.focus(); }), where), h("div", { className: "row nowrap" }, input, goBtn), log);
    paintLog(); input.focus(); if (text) ask(text);
  });
}
/* ---------- Apps: the Idea Lab and small extras ---------- */
function openApps() {
  openSheet("apps", "Apps", (body) => {
    const tile = (name, why, fn, star) => h("button", { type: "button", className: "tile" + (star ? " star" : ""), onclick: fn }, h("b", { textContent: name }), h("span", { textContent: why }));
    fill(body, h("div", { className: "tiles" },
      tile("Idea Lab", "Hatch ideas, breed the strong ones, win medals", openIdeas, true), tile("LearnHarness", "An AI tutor that teaches hard things step by step", () => openLearn(), true), tile("Calculator", "Quick sums", openCalc), tile("This week", "What you did and what's coming", openRecap),
      tile("Connect", "Chats, Gmail, calendar, feeds, settings", () => { location.href = "/connectors"; }), tile(store.get("sound", "1") === "1" ? "Sound is on" : "Sound is off", "Chime when replies land", () => { store.set("sound", store.get("sound", "1") === "1" ? "0" : "1"); chime(); openApps(); }),
      typeof radiant === "object" ? tile(radiant.label(), "Calm moving backdrops. Tap to change. Off when your system asks for less motion.", () => { radiant.cycle(); openApps(); }) : null,
      tile("Classic screen", "The older all-in-one screen", () => { location.href = "/classic"; })));
  });
}
$("dkApps").onclick = () => sheetName === "apps" ? closeSheet() : openApps();

/* ---------- LearnHarness: the AI tutor running on the PC, shown full screen ---------- */
const LEARN_REALMS = ["school", "research", "coding", "office"];
const LEARN_START = { school: (t) => `Help me understand this in ${t}: `, research: (t) => `Help me understand this part of ${t}: `, coding: (t) => `Help me understand how ${t} works: `, office: () => "" };
function openLearn(realm, about) {
  if (!LEARN_REALMS.includes(realm)) realm = LEARN_REALMS.includes(document.body.dataset.realm) ? document.body.dataset.realm : "school";
  const topic = about ? LEARN_START[realm](about) : "";
  const q = "/api/learn?realm=" + realm + (topic ? "&topic=" + encodeURIComponent(topic) : "");
  openSheet("learn", "LearnHarness · " + (REALMS[realm] || realm), async (body, tools) => {
    let d = await api(q);
    for (let i = 0; i < 45 && d.url && !d.up && d.starting && sheetName === "learn"; i++) {   // the PC hub is starting it
      fill(body, empty("Starting your tutor", "Your PC is starting LearnHarness. This takes a few seconds the first time."));
      await new Promise((done) => setTimeout(done, 2000));
      d = await api(q);
    }
    if (sheetName !== "learn") return;
    if (d.error) return fill(body, empty("LearnHarness can't start yet", d.error, btn("Try again", "main", () => openLearn(realm, about))));
    if (!d.url) return fill(body, empty("LearnHarness isn't set up", "Add its address under Connect > Settings > LearnHarness, or set the PC hub address first.", btn("Open Connect", "main", () => { location.href = "/connectors"; })));
    if (!d.up) return fill(body, empty("Can't reach LearnHarness", `It runs on your PC at ${d.url}. Make sure the PC and its hub are on, then try again.`, btn("Try again", "main", () => openLearn(realm, about))));
    const src = d.open || d.url;
    const frame = h("iframe", { src, title: "LearnHarness", allow: "microphone; clipboard-read; clipboard-write; fullscreen", style: "flex:1;width:100%;min-height:0;border:0;border-radius:14px;background:#fff" });
    fill(tools, btn("New lesson", "sm", () => { frame.src = d.url + "/chat/new"; }), btn("Practice", "sm", () => { frame.src = d.url + "/chat/new?mode=practice"; }), btn("My lessons", "sm", () => { frame.src = d.url + "/"; }));
    body.style.padding = "0 12px 12px"; fill(body, frame);
  }, { full: true });
}
function openRecap() {
  openSheet("recap", "This week", async (body) => {
    const r = await api("/api/recap");
    fill(body, h("div", { className: "card" }, lab("The last 7 days"), r.lines.map((l) => h("div", { textContent: l }))),
      h("div", { className: "card" }, lab("Coming up"), r.ahead.length ? r.ahead.map((d) => h("div", { className: "row" }, tag(dueWords(d), d.late ? "bad" : "acc"), h("b", { textContent: d.title }), h("span", { className: "muted", textContent: d.project }))) : h("div", { className: "muted", textContent: "Nothing due in the next 7 days." })));
  });
}
function openCalc() {
  openSheet("calc", "Calculator", (body) => {
    let cur = "0", prev = null, op = null, fresh = true; const out = h("output", { textContent: "0" });
    const show = () => { out.textContent = cur.length > 14 ? Number(cur).toPrecision(10) : cur; };
    const calc = (a, b, o) => o === "+" ? a + b : o === "-" ? a - b : o === "×" ? a * b : b === 0 ? NaN : a / b;
    const press = (k) => {
      if (/^\d$/.test(k)) { cur = fresh || cur === "0" ? k : cur + k; fresh = false; }
      else if (k === ".") { if (fresh) { cur = "0."; fresh = false; } else if (!cur.includes(".")) cur += "."; }
      else if (k === "C") { cur = "0"; prev = op = null; fresh = true; }
      else if (k === "±") cur = String(-Number(cur));
      else if (k === "%") cur = String(Number(cur) / 100);
      else { if (op && !fresh) { const v = calc(prev, Number(cur), op); cur = Number.isFinite(v) ? String(+v.toPrecision(12)) : "Error"; } prev = Number(cur); op = k === "=" ? null : k; fresh = true; }
      show();
    };
    fill(body, h("div", { className: "calc" }, out, ["C", "±", "%", "÷", "7", "8", "9", "×", "4", "5", "6", "-", "1", "2", "3", "+", "0", ".", "="].map((k) => h("button", { type: "button", className: "btn" + ("÷×-+=".includes(k) ? " main" : ""), textContent: k, style: k === "0" ? "grid-column:span 2" : "", onclick: () => press(k) }))));
  });
}

/* ---------- Idea Lab: the idea board as a mini game (hatch, breed, mutate, win medals) ---------- */
const labState = { pick: null, breeding: null, brief: null, timer: null, project: "" };
const MEDAL = { gold: "Gold", silver: "Silver", bronze: "Bronze" };
function openIdeas() {
  openSheet("ideas", "Idea Lab", async (body, tools) => {
    let all = []; try { all = (await api("/api/projects")).projects || []; } catch (e) {}
    if (!all.length) all = ["General"];
    const board = h("select", { className: "field", "aria-label": "Board" }, all.map((n) => new Option(n, n))), brain = h("select", { className: "field", "aria-label": "Who does the thinking" });
    board.value = all.includes(store.get("labBoard", "")) ? store.get("labBoard", "") : all[0];
    board.onchange = () => { store.set("labBoard", board.value); labState.pick = labState.breeding = labState.brief = null; load(); }; brain.onchange = () => store.set("ideaEngine", brain.value);
    fill(tools, board, brain);
    const step = async (path, data, word) => { try { await api(path, { ...data, engine: brain.value }); toast(word, "good"); } catch (e) { fail(e); } load(); };
    const gen = (i, byId, seen = new Set()) => { if (seen.has(i.id)) return 1; seen.add(i.id); return 1 + Math.max(0, ...i.parents.map((x) => byId[x] ? gen(byId[x], byId, seen) : 0)); };
    async function load() {
      clearTimeout(labState.timer); if (sheetName !== "ideas") return;
      const project = board.value; let d; try { d = await api(`/api/ideas?project=${esc(project)}`); } catch (e) { return fill(body, pcOff(e)); }
      if (sheetName !== "ideas") return;
      const keep = brain.value || store.get("ideaEngine", ""); fill(brain, d.engines.map((e) => new Option(e.label, e.id))); brain.value = d.engines.some((e) => e.id === keep) ? keep : d.engines[0].id;
      const byId = Object.fromEntries(d.ideas.map((i) => [i.id, i])), count = (m) => d.ideas.filter((i) => i.medal === m).length;
      const stats = h("div", { className: "lab-stats" }, ["gold", "silver", "bronze"].map((m) => h("span", { className: "medal " + m, textContent: `${MEDAL[m]} ${count(m)}` })), h("span", { className: "medal", textContent: `Gen ${Math.max(0, ...d.ideas.map((i) => gen(i, byId)))}` }), h("span", { className: "medal", textContent: `Best ${Math.max(0, ...d.ideas.map((i) => i.score))}/15` }));
      const goal = h("input", { className: "field grow", placeholder: "What is this lab trying to crack? e.g. a science fair project I can finish in 3 months", value: d.goal }), hatch = h("input", { className: "field grow", placeholder: "Hatch an idea of your own", autocomplete: "off" });
      const doHatch = async () => { if (!hatch.value.trim()) return toast("Type an idea first", "bad"); await step("/api/ideas/seed", { project, text: hatch.value }, "It's hatching…"); };
      hatch.onkeydown = (e) => { if (e.key === "Enter") doHatch(); };
      const saveGoal = async () => { try { await api("/api/ideas/goal", { project, goal: goal.value }); toast("Goal set. Hatch your first idea.", "good"); } catch (e) { fail(e); } load(); };
      const topBox = h("div", {});
      fill(topBox, d.goal ? h("div", { className: "row nowrap" }, h("button", { type: "button", className: "lab-goal", textContent: "Goal: " + d.goal, title: "Change the goal", onclick: () => { fill(topBox, h("div", { className: "row nowrap" }, goal, btn("Save goal", "main", saveGoal))); goal.focus(); } }), hatch, btn("Hatch", "main", doHatch), btn("Evolve", "", async () => step("/api/ideas/evolve", { project }, "Two strong ones are breeding…")), stats)
        : h("div", { className: "row nowrap" }, goal, btn("Start the lab", "main", saveGoal)));
      const i = byId[labState.pick]; let card = null;
      if (d.problem) card = h("div", { className: "card accent" }, h("h3", { textContent: "That didn't work" }), h("div", { className: "muted", textContent: d.problem }), btn("OK", "sm", async () => { await api(`/api/ideas/problem/${d.problem_id}/dismiss`, {}); load(); }));
      else if (labState.brief) card = h("div", { className: "card" }, h("div", { className: "row" }, h("h3", { className: "grow", textContent: labState.brief.title }), btn("Close", "sm", async () => { labState.brief = null; load(); })), h("div", { className: "pre", style: "max-height:200px;overflow:auto", textContent: labState.brief.brief }));
      else if (i) card = h("div", { className: "card" }, h("div", { className: "row" }, h("span", { className: "medal " + (i.medal || ""), textContent: `${MEDAL[i.medal] ? MEDAL[i.medal] + " · " : ""}${i.score}/15` }), h("h3", { className: "grow", textContent: i.title })), h("div", { textContent: i.text }),
        i.score ? h("div", { className: "muted", textContent: `Original ${i.originality} · Doable ${i.feasibility} · Impact ${i.impact}. ${i.reason}` }) : null,
        labState.breeding === i.id ? h("div", { className: "row" }, h("b", { className: "grow", textContent: "Now tap the creature to breed it with." }), btn("Never mind", "sm", async () => { labState.breeding = null; load(); }))
          : h("div", { className: "row" }, btn("Breed", "sm main", async () => { if (d.ideas.length < 2) return toast("Hatch another idea first", "bad"); labState.breeding = i.id; load(); }), btn("Mutate", "sm", async () => step(`/api/ideas/${i.id}/branch`, {}, "Three new takes are hatching…")),
            i.has_brief ? btn("Open brief", "sm", async () => { labState.brief = await api(`/api/ideas/${i.id}/brief`); load(); }) : btn("Make a brief", "sm", async () => step(`/api/ideas/${i.id}/brief`, {}, "Writing the brief…")),
            btn("Release", "sm danger", async () => { if (await holdOk(`Release "${i.title}"? It leaves the lab for good.`)) { await api(`/api/ideas/${i.id}/delete`, {}); labState.pick = null; load(); } })));
      const field = h("div", { className: "lab-field" });
      fill(body, topBox, field, card);
      requestAnimationFrame(() => {
        const n = d.ideas.length + d.working, W = field.clientWidth || 1100, H = (field.clientHeight || 300) - 28, cols = Math.max(1, Math.ceil(Math.sqrt(n * (W / H) / 1.15))), rows = Math.max(1, Math.ceil(n / cols)), cw = W / cols, ch = H / rows;
        const kin = labState.pick && byId[labState.pick] ? new Set([...byId[labState.pick].parents, ...d.ideas.filter((x) => x.parents.includes(labState.pick)).map((x) => x.id)]) : new Set();
        const mons = d.ideas.map((idea, k) => {
          const rr = rng(hash("idea" + idea.id)), size = Math.round(Math.max(30, Math.min(ch - 64, cw * 0.7, 50 + idea.score * 5)));
          const m = h("button", { type: "button", className: `mon ${idea.medal || ""}${labState.pick === idea.id ? " picked" : ""}${kin.has(idea.id) ? " kin" : ""}${labState.breeding && labState.breeding !== idea.id ? " target" : ""}`, "aria-label": idea.title }, creature("idea" + idea.id, size), h("span", { className: "mon-name", textContent: idea.title }), h("span", { className: "medal " + (idea.medal || ""), textContent: idea.score ? `${idea.score}/15` : "?" }));
          m.style.left = `${(k % cols) * cw + cw / 2 + (rr() - 0.5) * cw * 0.22}px`; m.style.top = `${14 + Math.floor(k / cols) * ch + ch / 2}px`; m.style.animationDelay = `${-rr() * 3}s`;
          m.onclick = () => { if (labState.breeding && labState.breeding !== idea.id) { const a = labState.breeding; labState.breeding = labState.pick = null; return step("/api/ideas/cross", { a, b: idea.id }, "They're breeding…"); } labState.pick = labState.pick === idea.id ? null : idea.id; labState.breeding = labState.brief = null; load(); };
          return m;
        });
        for (let k = 0; k < d.working; k++) { const pos = d.ideas.length + k, e = h("div", { className: "mon" }, h("span", { className: "egg-shell" }), h("span", { className: "mon-name", textContent: "hatching…" })); e.style.left = `${(pos % cols) * cw + cw / 2}px`; e.style.top = `${14 + Math.floor(pos / cols) * ch + ch / 2}px`; mons.push(e); }
        fill(field, mons.length ? mons : h("div", { className: "muted", style: "position:absolute;inset:0;display:grid;place-items:center", textContent: d.goal ? "The lab is empty. Hatch your first idea above." : "Set a goal to open the lab." }));
      });
      if (d.working) labState.timer = setTimeout(load, 4000);
    }
    load();
  }, { full: true });
}

/* ---------- shared tools used inside the realms ---------- */
const noteTitle = (n) => (String(n.text || "").split(/\n/).find((l) => l.trim()) || "Note").slice(0, 80);
let noteCard = (n) => h("div", { className: "card flat" + (String(n.text || "").length > 520 ? " tap" : ""), onclick: String(n.text || "").length > 520 ? () => openReader([{ title: noteTitle(n), text: String(n.text) }], 0) : null }, h("div", { className: "row" }, tag({ reply: "Chat reply", photo: "Photo", source: "Source", relay: "Sent", email: "Email", voice: "Voice", link: "Link", agent: "Organizer" }[n.kind] || "Note"), h("span", { className: "muted", textContent: when(n.created) })),
  h("div", { className: "pre", textContent: String(n.text || "").slice(0, 520) + (String(n.text || "").length > 520 ? "…" : "") }));
function filePicker(label, cls, accept, onFile, capture) {
  const f = h("input", { type: "file", accept, hidden: true }); if (capture) f.setAttribute("capture", "environment");
  f.onchange = async () => { const file = f.files[0]; f.value = ""; if (!file) return; try { await onFile(file); } catch (e) { fail(e); } };
  return h("label", { className: "btn " + cls }, label, f);
}
/* Add to a project's memory: typed text or a link, a file, or a photo. */
function addSources(project, done, placeholder) {
  const text = h("textarea", { className: "field", placeholder: placeholder || "Type or paste notes, an article, or a link to a page" });
  return h("div", { className: "card" }, text, h("div", { className: "row" },
    btn("Save", "main grow", async () => { if (!text.value.trim()) return toast("Type or paste something first", "bad"); await api("/api/study/source", { project, text: text.value }); text.value = ""; toast("Saved", "good"); done(); }),
    filePicker("Photo", "", "image/*", async (file) => { toast("Saving the photo…"); const r = await api("/api/inbox/photo", file, true); await api(`/api/inbox/${r.id}/file`, { project }); toast("Photo filed. Reading it now.", "good"); done(); }, true),
    filePicker("File", "", ".pdf,.docx,.pptx,.txt,.md", async (file) => { toast("Reading the file…"); const r = await api(`/api/study/file?project=${esc(project)}&name=${esc(file.name)}`, file, true); toast(`Added ${file.name} (about ${r.pages} pages)`, "good"); done(); })));
}
/* Study: guides, flashcards, quizzes, mind maps from a project's notes and sources. */
const JOB_WORDS = { guide: "study guide", cards: "flashcards", quiz: "quiz", map: "mind map", answer: "answer" };
function studyTool(box, project, isCurrent) {
  let open = null;
  const load = async () => {
    if (!isCurrent()) return;
    if (open) return item();
    let d; try { d = await api(`/api/study?project=${esc(project)}`); } catch (e) { return fill(box, pcOff(e)); }
    if (!isCurrent()) return;
    const engine = h("select", { className: "field" }, d.engines.map((e) => new Option(e.label, e.id))), saved = store.get("studyEngine", "");
    engine.value = d.engines.some((e) => e.id === saved) ? saved : (d.engines.find((e) => e.id === "cli:claude") || d.engines[0]).id; engine.onchange = () => store.set("studyEngine", engine.value);
    const topic = h("input", { className: "field grow", placeholder: "Focus on a topic (optional)", autocomplete: "off" });
    const make = (kind) => async () => { const r = await api("/api/study/make", { project, kind, engine: engine.value, topic: topic.value });
      if (r.status === "confirm") { wantReview = true; await refresh(); toast("Check it, then tap Send", "good"); } else toast(`Making your ${JOB_WORDS[kind]}…`, "good"); load(); };
    fill(box,
      d.sources.count ? h("div", { className: "card" }, h("div", { className: "row nowrap" }, topic, engine),
        h("div", { className: "row" }, btn("Study guide", "main grow", make("guide")), btn("Flashcards", "grow", make("cards")), btn("Quiz", "grow", make("quiz")), btn("Mind map", "grow", make("map"))),
        h("div", { className: "muted", textContent: `Made from ${d.sources.count} note${d.sources.count > 1 ? "s" : ""} and sources in ${project} (about ${Math.max(1, Math.round(d.sources.chars / 1800))} pages).` + (d.engines.length === 1 ? " Only the small model on this Pi is available; turn the PC on for Claude." : "") }))
        : empty("Add notes first", `Study material is made from what's saved in ${project}. Add notes, a photo or a file on the Notes page.`, btn("Go to Notes", "main", async () => go(route[0], route[1], "notes"))),
      d.review && d.review.due ? h("div", { className: "card accent" }, h("div", { className: "row nowrap" }, h("div", { className: "grow" }, h("h3", { textContent: `${d.review.due} card${d.review.due > 1 ? "s" : ""} to review` }), h("div", { className: "muted", textContent: "The ones you're about to forget. A minute now saves relearning later." })),
        btn("Review now", "main", async () => { const r = await api(`/api/study/due?project=${esc(project)}`); if (!r.cards.length) return load(); open = { item: { kind: "cards", title: "Review", content: r.cards }, i: 0, flipped: false, score: 0, picked: null, order: null }; load(); })))
        : d.review && d.review.next ? h("div", { className: "muted", textContent: (() => { const m = Math.max(1, Math.round(d.review.next - Date.now() / 1000) / 60); return `Next cards to review in ${m < 60 ? Math.round(m) + " min" : m < 1440 ? Math.round(m / 60) + " h" : Math.round(m / 1440) + " day" + (Math.round(m / 1440) > 1 ? "s" : "")}.`; })() }) : null,
      typeof studyPlusRow === "function" ? studyPlusRow(project) : null,      /* Mistakes notebook (hub-study-plus.js) */
      d.jobs.map((j) => h("div", { className: "card" + (j.status === "failed" ? " accent" : "") }, h("div", { className: "row" }, j.status === "failed" ? null : h("span", { className: "dot live", style: "color:var(--acc)" }),
        h("h3", { className: "grow", textContent: { working: `${j.engine} is making your ${JOB_WORDS[j.kind]}…`, confirm: `Your ${JOB_WORDS[j.kind]} is waiting for you to tap Send`, waiting: `${j.engine} is writing your ${JOB_WORDS[j.kind]}…`, failed: `The ${JOB_WORDS[j.kind]} didn't work` }[j.status] || j.status }),
        j.status === "failed" || j.status === "working" ? btn(j.status === "failed" ? "Dismiss" : "Stop", "sm", async () => { await api(`/api/study/job/${j.id}/dismiss`, {}); load(); }) : null), j.error ? h("div", { className: "muted", textContent: j.error }) : null)),
      d.items.length ? h("div", { className: "grid two" }, d.items.map((it) => h("div", { className: "card" }, h("div", { className: "row" }, tag(JOB_WORDS[it.kind] || it.kind, "acc"), h("span", { className: "muted", textContent: [it.size, it.made_by].filter(Boolean).join(" · ") })), h("h3", { textContent: it.title }),
        h("div", { className: "row" }, btn("Open", "main grow", async () => { open = { item: await api(`/api/study/item/${it.id}`), i: 0, flipped: false, score: 0, picked: null, order: null }; load(); }), it.kind === "cards" && typeof openRecite === "function" ? btn("Recite", "", async () => openRecite(project, await api(`/api/study/item/${it.id}`))) : null, it.kind === "cards" || it.kind === "quiz" ? btn("Anki", "", () => ankiDownload(it)) : null, btn("Delete", "danger", async () => { if (await holdOk(`Delete ${it.title}?`)) { await api(`/api/study/item/${it.id}/delete`, {}); load(); } }))))) : null);
    if (d.jobs.some((j) => j.status === "working" || j.status === "waiting")) setTimeout(() => !open && load(), 4000);
  };
  function item() {
    const st = open, it = st.item, backB = btn("Back to Study", "", async () => { open = null; load(); });
    if (it.kind === "guide" || it.kind === "answer") return fill(box, h("div", { className: "row" }, backB, btn("Explain simpler", "", async (b) => { b.textContent = "Rewriting…"; const r = await api("/api/explain", { text: it.content }); it.content = r.text; load(); }), btn("Reading mode", "", async () => openReader([{ title: it.title, text: it.content }], 0))), h("div", { className: "card" }, h("h2", { textContent: it.title }), h("div", { className: "answer pre", textContent: it.content })));
    if (it.kind === "map") { const branch = (n, depth) => h("div", { className: "mm d" + depth }, h("div", { className: "mm-t", textContent: n.title }), (n.children || []).map((k) => branch(k, depth + 1))); return fill(box, h("div", { className: "row" }, backB), h("div", { className: "card" }, branch(it.content, 0))); }
    const list = it.content; if (!st.order) st.order = list.map((_, i) => i);
    if (st.i >= st.order.length) return fill(box, h("div", { className: "card flash pop" }, h("h2", { textContent: it.kind === "quiz" ? `You got ${st.score} of ${list.length}` : `Done. ${list.length} cards` }), h("div", { className: "row" }, btn("Go again", "main", async () => { Object.assign(st, { i: 0, flipped: false, score: 0, picked: null, order: null }); load(); }), backB)));
    const cur = list[st.order[st.i]], progress = h("span", { className: "muted", textContent: `${st.i + 1} of ${st.order.length}` });
    if (it.kind === "cards") { const card = h("div", { className: "card flash" + (st.flipped ? " back" : "") }, lab(st.flipped ? "Answer · how well did you know it?" : "Question · tap to flip"), h("div", { textContent: st.flipped ? cur.a : cur.q })); card.onclick = () => { st.flipped = !st.flipped; load(); };
      /* Each rating is remembered (spaced review): the harder a card was, the sooner it comes back. */
      const rate = ([rating, text, cls]) => btn(text, cls + " grow", async () => { const n = st.order[st.i]; api(`/api/study/item/${cur.item || it.id}/rate`, { i: cur.i !== undefined ? cur.i : n, rating }).catch(fail); if (rating === "again") st.order.push(n); st.i++; st.flipped = false; load(); });
      return fill(box, h("div", { className: "row" }, backB, progress), card, st.flipped ? h("div", { className: "row nowrap rates" }, [["again", "Again", "r-again"], ["hard", "Hard", "r-hard"], ["good", "Good", "r-good"], ["easy", "Easy", "r-easy"]].map(rate)) : h("div", { className: "row" }, btn("Show the answer", "main grow", async () => { st.flipped = true; load(); }))); }
    fill(box, h("div", { className: "row" }, backB, progress), h("div", { className: "card" }, h("h2", { textContent: cur.q })),
      cur.choices.map((ch, n) => { const b = h("button", { type: "button", className: "btn choice" + (st.picked === null ? "" : n === cur.answer ? " right" : n === st.picked ? " wrong" : ""), textContent: ch }); b.onclick = () => { if (st.picked !== null) return; st.picked = n; if (n === cur.answer) st.score++; else if (it.id) api("/api/study/mistake", { item: it.id, i: st.order[st.i], picked: n }).catch(() => null); load(); }; return b; }),
      st.picked !== null ? h("div", { className: "card" }, h("b", { textContent: st.picked === cur.answer ? "Right." : `Not quite. It's: ${cur.choices[cur.answer]}` }), cur.why ? h("div", { className: "muted", textContent: cur.why }) : null, btn("Next", "main", async () => { st.i++; st.picked = null; load(); })) : null);
  }
  return load();
}
/* My PC: the tasks you've allowed on your PC. */
async function pcTool(box, isCurrent) {
  let tasks = [], runs = [];
  try { tasks = (await api("/api/pc/tasks")).tasks || []; runs = (await api("/api/pc/runs")).runs || []; } catch (e) { if (isCurrent()) fill(box, pcOff(e)); return; }
  if (!isCurrent()) return;
  fill(box, tasks.length ? tasks.map((t) => { const ins = {}; return h("div", { className: "card flat" }, h("div", { className: "row nowrap" }, h("div", { className: "grow" }, h("h3", { textContent: t.name }), h("div", { className: "muted", textContent: t.description })),
    btn(t.confirm ? "Ask, then run" : "Run", "main sm", async () => { if (t.confirm && !await holdOk(`Run "${t.name}" on your PC?`)) return; await api(`/api/pc/tasks/${t.id}/run`, { inputs: Object.fromEntries(Object.entries(ins).map(([k, e]) => [k, e.value])) }); toast(`${t.name} is running`, "good"); setTimeout(() => pcTool(box, isCurrent), 2500); })),
    (t.inputs || []).map((i) => (ins[i.name] = h("input", { className: "field", placeholder: i.label || i.name })))); }) : empty("No tasks allowed yet", "Add them to hub/tasks.json on your PC."),
    runs.slice(0, 3).map((r) => { const img = r.file ? h("img", { alt: "PC screenshot", style: "max-width:100%;border-radius:8px;border:1px solid var(--line)" }) : null;
      if (img) fetch(`${BASE}/api/pc/runs/${r.id}/screenshot`, { headers: authHeaders() }).then((x) => x.ok ? x.blob() : null).then((b) => { if (b) img.src = URL.createObjectURL(b); });
      return h("div", { className: "card flat" }, h("div", { className: "row" }, tag({ running: "Running", done: "Done", failed: "Failed" }[r.status] || r.status, r.status === "failed" ? "bad" : r.status === "done" ? "ok" : "acc"), h("b", { textContent: r.name })), r.output ? h("div", { className: "out", textContent: r.output.slice(-700) }) : null, img); }));
  if (runs.some((r) => r.status === "running")) setTimeout(() => pcTool(box, isCurrent), 2500);
}

/* ---------- reading mode: one answer at a time, big text ---------- */
function closeReader() { $("reader").classList.remove("on"); }
function openReader(pages, at, terms) {
  const el = $("reader"); let i = at || 0, x0 = null;
  const paint = () => { const p = pages[i];
    fill(el, h("div", { className: "row" }, h("div", { className: "grow" }, lab(`${i + 1} of ${pages.length}`), h("h1", { textContent: p.title })), btn("Close", "", async () => closeReader())),
      h("div", { className: "body" }, withTerms(p.text, terms, "answer big pre")),
      h("div", { className: "row", style: "justify-content:center" }, btn("Previous", "", async () => { if (i > 0) { i--; paint(); } }), btn("Next", "main", async () => { if (i < pages.length - 1) { i++; paint(); } else closeReader(); })));
    el.querySelector(".body").scrollTop = 0; };
  el.onpointerdown = (e) => { x0 = e.clientX; }; el.onpointerup = (e) => { if (x0 === null) return; const dx = e.clientX - x0; x0 = null; if (Math.abs(dx) > 120) { i = Math.max(0, Math.min(pages.length - 1, i + (dx < 0 ? 1 : -1))); paint(); } };
  paint(); el.classList.add("on");
}
/* Text with the hard words underlined; tap one for a one-line meaning. */
function withTerms(text, terms, cls) {
  const el = h("div", { className: cls || "answer pre" }), list = (terms || []).filter((t) => t.word && t.word.length > 2);
  if (!list.length) { el.textContent = text; return el; }
  const re = new RegExp("(" + list.map((t) => t.word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).sort((a, b) => b.length - a.length).join("|") + ")", "gi"), seen = new Set();
  for (const part of String(text).split(re)) {
    const t = list.find((x) => x.word.toLowerCase() === part.toLowerCase());
    if (t && !seen.has(t.word.toLowerCase())) { seen.add(t.word.toLowerCase()); el.append(h("button", { type: "button", className: "term", textContent: part, onclick: () => toast(`${t.word}: ${t.meaning}`, "", 8000) })); }
    else el.append(part);
  }
  return el;
}
