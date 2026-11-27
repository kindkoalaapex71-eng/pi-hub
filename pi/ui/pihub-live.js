/* Pi Hub live layer. Loaded by every screen (Home and the School, Research, Office and Coding realms).
 *
 * It makes the screens real without changing how they look:
 *   - PC HUB and BRAIN lights follow the Pi app's /api/status.
 *   - "Your second brain" (and Ctrl K) opens the assistant: do things on the hub, find things you saved, learn things.
 *   - The dock's Camera files a photo into notes, Quick Note saves to the Pi, Apps opens every tool (Idea Lab is there).
 *   - Each realm gets a few shortcuts in its top bar (School: Study, Photo, Ask; Research: Notebook, Team; ...).
 *   - Anything that would send or run on your PC waits for a tap: the "Check before it goes" card.
 * The feature views were ported from the classic screen (/classic), so they behave the same.
 */
(() => {
  "use strict";
  if (window.PL) return;
  const REALM = document.body.dataset.plRealm || "home";
  const KIND = { school: "school", research: "research" }[REALM] || "general";
  const BASE = location.protocol.indexOf("http") === 0 ? "" : "http://127.0.0.1:8800";

  /* ---------- small helpers (same as the classic screen) ---------- */
  const h = (tag, props, ...kids) => { const e = Object.assign(document.createElement(tag), props || {}); e.append(...kids.flat(9).filter((k) => k != null && k !== false)); return e; };
  const fill = (el, ...kids) => el.replaceChildren(...kids.flat(9).filter((k) => k != null && k !== false));
  const store = { get(k, d) { try { const v = localStorage.getItem("pihub.pl." + k); return v === null ? d : v; } catch (e) { return d; } }, set(k, v) { try { localStorage.setItem("pihub.pl." + k, v); } catch (e) {} } };
  if (location.hash.startsWith("#token=")) { try { localStorage.setItem("piToken", decodeURIComponent(location.hash.slice(7))); } catch (e) {} history.replaceState(null, "", location.pathname); }
  function plain(msg) {
    msg = String(msg || "").replace(/\s*\([A-Za-z_.]*(Error|Exception|Timeout)[^)]*\)/g, "").trim();
    if (/reach the (hub|pc)|hub error|did not answer/i.test(msg)) return "Can't reach your PC. Check it's on and connected to Tailscale.";
    if (!msg || /[{}<>]|errno|traceback/i.test(msg)) return "Something went wrong. Try again in a moment.";
    return msg;
  }
  function authHeaders() { let t = ""; try { t = localStorage.getItem("piToken") || ""; } catch (e) {} return t ? { Authorization: "Bearer " + t } : {}; }
  async function api(path, body, raw) {
    const opt = { headers: authHeaders() };
    if (body !== undefined) { opt.method = "POST"; opt.body = raw ? body : JSON.stringify(body); opt.headers["Content-Type"] = raw ? (body.type || "application/octet-stream") : "application/json"; }
    let r, data = {};
    try { r = await fetch(BASE + path, opt); } catch (e) { throw new Error("Pi Hub isn't answering. Check the Pi app is running."); }
    try { data = await r.json(); } catch (e) {}
    if (!r.ok) throw new Error(plain(data && data.error));
    return data || {};
  }
  const toastEl = h("div", { id: "pl-toast", role: "status" });
  function toast(text, kind) { toastEl.textContent = text; toastEl.className = kind || ""; toastEl.style.display = "block"; clearTimeout(toast.t); toast.t = setTimeout(() => (toastEl.style.display = "none"), kind === "bad" ? 6000 : 3200); }
  const fail = (e) => toast(e.message, "bad");
  async function busy(b, fn) { if (b.disabled) return; b.disabled = true; try { return await fn(); } catch (e) { fail(e); } finally { b.disabled = false; } }
  const when = (t) => t ? new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
  const btn = (text, cls, fn) => { const b = h("button", { type: "button", className: "btn " + (cls || ""), textContent: text }); b.onclick = () => busy(b, () => fn(b)); return b; };
  const empty = (text) => h("div", { className: "empty", textContent: text });
  const short = (t) => String(t).split("/").slice(1).join("/") || String(t);
  const esc = (s) => encodeURIComponent(s);

  /* ---------- creatures for the Idea Lab (seeded, so an idea always looks the same) ---------- */
  function rng(seed) { let a = seed >>> 0; return () => { a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  function hash(str) { let x = 2166136261; for (const c of str) { x ^= c.charCodeAt(0); x = Math.imul(x, 16777619); } return x >>> 0; }
  const CR_COLORS = ["#ff6b4a", "#ffb703", "#3bb273", "#3a86ff", "#9b5de5", "#f15bb5", "#00b4d8", "#e07a5f", "#d97757"];
  function critter(seed, size) {
    const r = rng(seed), pick = (a) => a[Math.floor(r() * a.length)], col = pick(CR_COLORS);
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

  /* ---------- the panel ---------- */
  const shade = h("div", { id: "pl-shade" });
  const kickEl = h("span", { className: "pl-kick" }), titleEl = h("b"), projSel = h("select", { className: "field", "aria-label": "Project" });
  const closeBtn = h("button", { type: "button", className: "btn sm", textContent: "Close" });
  const body = h("div", { className: "pl-body", tabIndex: -1 });
  const panel = h("aside", { id: "pl", role: "dialog", "aria-modal": "true", "aria-label": "Pi Hub" },
    h("header", { className: "pl-head" }, h("div", { className: "pl-title" }, kickEl, titleEl), projSel, closeBtn), body);
  const waitPill = h("button", { id: "pl-wait", type: "button" });
  let current = "", lastFocus = null;

  const REALM_NAME = { home: "Home", school: "School", research: "Research", office: "Office", coding: "Projects" };
  const PANELS = {
    brain: { title: "Your second brain", project: true },
    apps: { title: "Apps" },
    study: { title: "Study", project: true },
    photo: { title: "Photo to notes", project: true },
    ask: { title: "Ask my notes", project: true },
    note: { title: "Quick note", project: true },
    notebook: { title: "Research notebook", project: true },
    team: { title: "Team and playbooks", project: true },
    inbox: { title: "Inbox" },
    morning: { title: "Today" },
    pc: { title: "My PC" },
    ideas: { title: "Idea Lab", project: true, wide: true },
    review: { title: "Check before it goes" },
  };
  const project = () => projSel.value && projSel.value !== "\u0000new" ? projSel.value : "General";
  let allProjects = [], kinds = {};
  async function loadProjects() {
    try { const r = await api("/api/projects"); allProjects = r.projects || []; kinds = r.kinds || {}; } catch (e) {}
    let mine = allProjects.filter((p) => (kinds[p] || "general") === KIND);
    if (!mine.length) mine = ["General", ...allProjects.filter((p) => p !== "General")];   // nothing of this kind yet: start in General
    const want = store.get("project." + REALM, "");
    fill(projSel, mine.map((n) => new Option(n, n)), new Option("+ New project", "\u0000new"));
    projSel.value = mine.includes(want) ? want : mine[0];
  }
  projSel.onchange = async () => {
    if (projSel.value === "\u0000new") {
      const name = (prompt(`Name the new ${KIND === "general" ? "" : KIND + " "}project`) || "").trim();
      if (name) { try { await api("/api/projects", { name, kind: KIND }); store.set("project." + REALM, name); toast(`${name} made`, "good"); } catch (e) { fail(e); } }
      await loadProjects();
    } else store.set("project." + REALM, projSel.value);
    if (current) LOAD[current]();
  };

  async function open(name) {
    if (!PANELS[name]) return;
    const meta = PANELS[name];
    if (!current) lastFocus = document.activeElement;
    current = name; app = name;
    kickEl.textContent = `${REALM_NAME[REALM]} · ${name === "brain" ? "assistant" : name}`;
    titleEl.textContent = meta.title;
    projSel.hidden = !meta.project;
    panel.classList.toggle("wide", !!meta.wide);
    if (meta.project && !projSel.options.length) await loadProjects();
    fill(body, h("div", { className: "muted", textContent: "Loading…" }));
    panel.classList.add("on"); shade.classList.add("on");
    try { await LOAD[name](); } catch (e) { fill(body, empty(e.message)); }
    const first = body.querySelector("input, textarea, .btn, .tile"); (first || closeBtn).focus({ preventScroll: true });
  }
  function close() {
    if (!current) return;
    clearTimeout(lab.timer); current = ""; app = ""; studyOpen = null;
    panel.classList.remove("on"); shade.classList.remove("on");
    if (lastFocus && lastFocus.focus) lastFocus.focus({ preventScroll: true });
  }
  closeBtn.onclick = close; shade.onclick = close;
  let app = "";   // name kept from the classic screen: which view is open

  /* ---------- status, lights, and things waiting for a tap ---------- */
  let status = {}, tabs = [], pending = [], pcPending = [], wantReview = false;
  function lights() {
    const brainOn = status.brain !== undefined ? status.brain : status.model;
    for (const l of document.querySelectorAll(".light")) {
      const t = l.textContent.trim().toUpperCase();
      if (t.startsWith("PC")) { l.classList.toggle("off", !status.hub); l.title = status.hub ? "Your PC is on and the hub is reachable" : (status._down ? "Can't reach the Pi app" : "Can't see your PC right now"); }
      else if (t.startsWith("BRAIN")) { l.classList.toggle("off", !brainOn); l.title = brainOn ? "The model on this Pi is ready" : "The model on this Pi isn't running yet"; }
    }
  }
  async function refresh() {
    try { status = await api("/api/status"); } catch (e) { status = { _down: true }; }
    lights();
    if (status._down || !status.hub) { pending = []; pcPending = []; paintWait(); return; }
    try {
      const st = await api("/api/hub/state");
      tabs = Object.entries(st.profiles || {}).flatMap(([p, ts]) => ts.map((t) => `${p}/${t.name}`));
      pending = st.pending || []; pcPending = st.pc_pending || [];
      const watches = st.watches || [], done = watches.filter((w) => (st.newly_filed || []).includes(w.id));
      if (done.length) toast(`${done.map((w) => short(w.target)).join(" and ")} finished`, "good");
      if ((st.study_made || []).length) { toast(`${st.study_made.join(" and ")} ready in Study`, "good"); if (current === "study" && !studyOpen) LOAD.study(); }
    } catch (e) { pending = []; pcPending = []; }
    paintWait();
    if (wantReview && (pending.length || pcPending.length)) { wantReview = false; open("review"); }
    else if (current === "review") LOAD.review();
  }
  function paintWait() {
    const n = pending.length + pcPending.length;
    fill(waitPill, `Check before it goes`, h("b", { textContent: String(n) }));
    waitPill.classList.toggle("on", n > 0 && current !== "review");
  }
  waitPill.onclick = () => open("review");
  function speak(text) { if (status.bluetooth && store.get("speak", "1") === "1" && text) api("/api/speak", { text }).catch(() => {}); }

  const LOAD = {};
  LOAD.review = async () => {
    const out = [];
    for (const item of pending) {
      const dests = [].concat(item.to || []).map(short).concat((item.agents || []).map((a) => a + " (Organizer)")).join(", ");
      out.push(h("div", { className: "card flag" }, h("span", { className: "lab", textContent: "Relay" }), h("h3", { textContent: `${item.from ? short(item.from) : "Your words"} → ${dests || "?"}` }),
        item.busy ? h("div", { className: "muted", textContent: "Heads up: that chat was still writing, so this may be cut short." }) : null,
        h("div", { className: "pre", textContent: item.text || "" }),
        h("div", { className: "row" },
          btn("Send", "main grow", async () => { const r = await api(`/api/relay/${item.id}/confirm`, { project: project() }); const bad = (r.results || []).filter((x) => !x.ok);
            toast(bad.length ? `Didn't reach ${bad.map((x) => short(x.to)).join(", ")}` : "Sent. I'll say when the reply is ready.", bad.length ? "bad" : "good"); await refresh(); }),
          btn("Cancel", "", async () => { await api(`/api/relay/${item.id}/cancel`, {}); await refresh(); }))));
    }
    for (const pc of pcPending) {
      out.push(h("div", { className: "card flag" }, h("span", { className: "lab", textContent: "Your PC" }), h("h3", { textContent: `Run "${pc.name}" on your PC?` }),
        h("div", { className: "row" }, btn("Run it", "main grow", async () => { await api(`/api/pc/pending/${pc.id}/run`, {}); toast(`${pc.name} is running`, "good"); await refresh(); }),
          btn("Cancel", "", async () => { await api(`/api/pc/pending/${pc.id}/cancel`, {}); await refresh(); }))));
    }
    fill(body, out.length ? out : empty("Nothing is waiting. Anything that would send a message or run on your PC shows up here first."));
    paintWait();
  };

  /* ---------- the assistant: do, find, teach ---------- */
  const SHORTCUTS = { study: "Study", photo: "Photo to notes", ask: "Ask my notes", notebook: "Notebook", team: "Team", inbox: "Inbox", morning: "Today", pc: "My PC", ideas: "Idea Lab", note: "Quick note" };
  const GO = { school: "pi-hub-realm-school.html", research: "pi-hub-realm-research.html", office: "pi-hub-realm-office.html", coding: "pi-hub-realm-coding.html", home: "pi-hub-home-v6.html" };
  let brainMode = store.get("brainMode", "do"), brainLog = [];
  function localIntent(text) {
    const t = text.toLowerCase().replace(/[.!?]+$/, "").trim();
    const m = t.match(/^(?:open|go to|show(?: me)?|take me to)\s+(?:the\s+|my\s+)?(.+)$/); if (!m) return null;
    const what = m[1].replace(/\s+(realm|page|screen|app)$/, "");
    if (GO[what]) return () => { location.href = GO[what]; };
    if (/^(connect|connectors?|settings)$/.test(what)) return () => { location.href = "/connectors"; };
    const key = Object.keys(SHORTCUTS).find((k) => what === k || what === SHORTCUTS[k].toLowerCase() || (k === "ideas" && /idea/.test(what)) || (k === "pc" && /\bpc\b|computer/.test(what)) || (k === "morning" && /today|morning|day/.test(what)));
    return key ? () => open(key) : null;
  }
  async function brainRun(text, mode) {
    text = String(text || "").trim(); if (!text) return;
    const reply = { me: text, them: "Working on it…" }; brainLog.unshift(reply); paintLog();
    const say = (s) => { reply.them = s; paintLog(); };
    try {
      const nav = mode === "do" ? localIntent(text) : null;
      if (nav) { say("Opening it."); return nav(); }
      if (mode === "find") { const r = await api("/api/ask", { text, project: "" }); say(r.answer || "Nothing saved matches that yet."); return speak(r.answer); }
      if (mode === "teach") {
        const d = await api(`/api/study?project=${esc(project())}`);
        const engine = store.get("studyEngine", "") || (d.engines.find((e) => e.id !== "local") || d.engines[0]).id;
        const r = await api("/api/study/make", { project: project(), kind: "guide", engine, topic: text });
        if (r.status === "confirm") { wantReview = true; await refresh(); return say("It's ready to send to your chat tab. Check it, then tap Send."); }
        return say(`Writing a lesson on "${text}" from what's saved in ${project()}. It lands in Study; I'll say when it's ready.`);
      }
      const a = await api("/api/command", { text, project: project() });
      if (a.action === "relay") { await api("/api/relay", { from: a.from, to: a.to, prefix: a.prefix || "", project: project() }); wantReview = true; say("Getting it ready. Check it, then tap Send."); await refresh(); }
      else if (a.action === "watch") { await api("/api/watch", { target: a.target, project: project() }); say(`Watching ${short(a.target)}. I'll say when it's done.`); }
      else if (a.action === "coco") { say("Asking Coco. This can take up to a minute…"); const r = await api("/api/coco", { text: a.text }); say("Coco: " + r.reply); speak(r.reply); }
      else if (a.action === "note") { await api("/api/notes", { project: project(), text: a.text }); say(`Saved as a note in ${project()}.`); }
      else if (a.action === "ask") { const r = await api("/api/ask", { text: a.text, project: "" }); say(r.answer); speak(r.answer); }
      else if (a.action === "agent") { say(a.reply || "Done."); speak(a.reply); wantReview = true; await refresh(); }
      else { const r = await api("/api/ask", { text, project: "" }); say(a.why ? `${plain(a.why)}\n\nFrom your notes: ${r.answer}` : r.answer); }
    } catch (e) { say(e.message); }
  }
  let logBox = null;
  function paintLog() {
    if (!logBox || current !== "brain") return;
    fill(logBox, brainLog.slice(0, 12).map((r) => [h("div", { className: "card me", textContent: r.me }), h("div", { className: "card them", textContent: r.them })]));
  }
  LOAD.brain = async () => {
    const input = h("input", { className: "field grow", placeholder: "", autocomplete: "off", enterKeyHint: "send" });
    const HINT = { do: "Tell it what to do: \"relay Gemini to Claude\", \"note: ask Ms. Lee about the lab\", \"screenshot my PC\", \"open Study\"",
      find: "Ask about anything you've saved: \"what did the chats say about sleep and memory?\"", teach: "Name a topic to learn: \"the Krebs cycle\", \"how relays work\"" };
    const modes = ["do", "find", "teach"].map((m) => { const b = h("button", { type: "button", className: "btn sm", textContent: { do: "Do it", find: "Find", teach: "Teach me" }[m] }); b.setAttribute("aria-pressed", String(brainMode === m));
      b.onclick = () => { brainMode = m; store.set("brainMode", m); for (const x of modes) x.setAttribute("aria-pressed", String(x === b)); input.placeholder = HINT[m]; input.focus(); }; return b; });
    input.placeholder = HINT[brainMode];
    const go = btn("Go", "main", async () => { const t = input.value; input.value = ""; await brainRun(t, brainMode); });
    input.onkeydown = (e) => { if (e.key === "Enter") go.click(); };
    const mic = micButton((text) => { input.value = text; go.click(); });
    logBox = h("div", { className: "log" });
    const waiting = pending.length + pcPending.length;
    fill(body,
      h("div", { className: "ask" }, h("div", { className: "mode" }, modes), h("div", { className: "row" }, input, mic, go)),
      waiting ? h("button", { type: "button", className: "btn main", textContent: `${waiting} waiting for you to check`, onclick: () => open("review") }) : null,
      logBox,
      brainLog.length ? null : h("span", { className: "lab", textContent: "Or jump to" }),
      brainLog.length ? null : h("div", { className: "tiles" }, Object.entries(SHORTCUTS).map(([k, n]) => h("button", { type: "button", className: "tile", onclick: () => open(k) }, h("b", { textContent: n }), h("span", { textContent: TILE_WHY[k] })))));
    paintLog();
  };

  /* hold to talk (needs a microphone and the voice key on the Pi; hidden otherwise) */
  function micButton(onText) {
    const b = h("button", { type: "button", className: "btn mic", textContent: "Hold to talk" });
    if (!navigator.mediaDevices || !window.MediaRecorder || !status.voice) b.hidden = true;
    let s = null;
    const end = () => { if (s && s.stream) s.stream.getTracks().forEach((t) => t.stop()); b.classList.remove("rec"); };
    b.addEventListener("pointerdown", async (e) => {
      e.preventDefault(); if (s) return; const me = s = { chunks: [], released: false }; b.classList.add("rec");
      try { me.stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (err) { end(); s = null; return toast("Can't hear you. Check the microphone is plugged in.", "bad"); }
      if (me.released) { end(); s = null; return toast("Keep holding while you talk"); }
      me.mr = new MediaRecorder(me.stream); me.t0 = performance.now(); me.mr.ondataavailable = (ev) => me.chunks.push(ev.data);
      me.mr.onstop = async () => { const long = performance.now() - me.t0 >= 500, blob = new Blob(me.chunks, { type: me.mr.mimeType || "audio/webm" }); end(); s = null;
        if (!long) return toast("Keep holding while you talk");
        try { const text = ((await api("/api/transcribe", blob, true)).text || "").trim(); if (text) onText(text); else toast("I didn't hear any words. Try again.", "bad"); } catch (err) { fail(err); } };
      me.mr.start();
    });
    for (const ev of ["pointerup", "pointerleave", "pointercancel"]) b.addEventListener(ev, () => { if (s) { s.released = true; if (s.mr && s.mr.state === "recording") s.mr.stop(); } });
    b.addEventListener("contextmenu", (e) => e.preventDefault());
    return b;
  }

  /* ---------- Apps ---------- */
  const TILE_WHY = { study: "Guides, flashcards, quizzes, mind maps", photo: "Snap the board, file it in a subject", ask: "Answers from what you saved", notebook: "What each project has learned",
    team: "Roles for each chat, step-by-step playbooks", inbox: "Photos, mail and links to sort", morning: "Calendar and what's new", pc: "Run allowed tasks on your PC", ideas: "Hatch, breed and judge ideas", note: "Save a thought to a project",
    brain: "Do, find or learn anything", connect: "Chats, Gmail, calendar, feeds", classic: "The older all-in-one screen" };
  LOAD.apps = async () => {
    const tiles = ["brain", "ideas", "study", "note", "photo", "ask", "notebook", "team", "inbox", "morning", "pc", "connect", "classic"];
    const NAME = { ...SHORTCUTS, brain: "Second brain", connect: "Connect", classic: "Classic screen" };
    fill(body, h("div", { className: "tiles" }, tiles.map((k) => h("button", { type: "button", className: "tile" + (k === "ideas" ? " here" : ""),
      onclick: () => k === "connect" ? (location.href = "/connectors") : k === "classic" ? (location.href = "/classic") : open(k) }, h("b", { textContent: NAME[k] }), h("span", { textContent: TILE_WHY[k] })))));
  };

  /* ---------- Quick note, Ask my notes, Photo to notes ---------- */
  const noteCard = (n) => h("div", { className: "card" }, h("span", { className: "muted", textContent: `${n.kind || "note"} · ${when(n.created)}` }), h("div", { className: "pre", textContent: String(n.text || "").slice(0, 600) + (String(n.text || "").length > 600 ? "…" : "") }));
  async function recentNotes() { try { return (await api(`/api/notes?project=${esc(project())}`)).notes || []; } catch (e) { return []; } }
  LOAD.note = async () => {
    const text = h("textarea", { className: "field", placeholder: `A thought, a to-do, something to remember. Saved in ${project()}.` });
    const save = btn("Save", "main grow", async () => { if (!text.value.trim()) return toast("Write the note first", "bad"); await api("/api/notes", { project: project(), text: text.value.trim() }); toast(`Saved in ${project()}`, "good"); LOAD.note(); });
    text.onkeydown = (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) save.click(); };
    const notes = await recentNotes();
    fill(body, text, h("div", { className: "row" }, save, micButton((t) => { text.value = (text.value ? text.value.trim() + " " : "") + t; })),
      h("span", { className: "lab", textContent: `Recent in ${project()}` }), notes.length ? notes.slice(0, 8).map(noteCard) : empty("Nothing saved here yet."));
  };
  let lastAnswer = null;
  LOAD.ask = async () => {
    const q = h("input", { className: "field grow", placeholder: `Ask anything about ${project()}`, autocomplete: "off" });
    const go = btn("Ask", "main", async () => { if (!q.value.trim()) return toast("Type your question first", "bad"); toast("Looking through your notes…");
      const r = await api("/api/ask", { text: q.value.trim(), project: project() }); lastAnswer = { q: q.value.trim(), a: r.answer, sources: r.sources || [] }; speak(r.answer); LOAD.ask(); });
    q.onkeydown = (e) => { if (e.key === "Enter") go.click(); };
    const notes = await recentNotes();
    fill(body, h("div", { className: "row" }, q, go),
      lastAnswer ? h("div", { className: "card flag" }, h("span", { className: "lab", textContent: lastAnswer.q }), h("div", { className: "pre", textContent: lastAnswer.a }),
        lastAnswer.sources.length ? h("div", { className: "muted", textContent: `From ${lastAnswer.sources.length} saved item${lastAnswer.sources.length > 1 ? "s" : ""}` }) : null) : null,
      h("span", { className: "lab", textContent: `Recent in ${project()}` }), notes.length ? notes.slice(0, 10).map(noteCard) : empty("Nothing saved here yet. Notes, photos and study sources all count."));
  };
  function photoPicker(label, cls, after) {
    const f = h("input", { type: "file", accept: "image/*", capture: "environment", hidden: true });
    f.onchange = async () => { const file = f.files[0]; f.value = ""; if (!file) return; toast("Saving the photo…");
      try { const r = await api("/api/inbox/photo", file, true); await after(r.id); } catch (e) { fail(e); } };
    return h("label", { className: "btn " + cls }, label, f);
  }
  LOAD.photo = async () => {
    const notes = (await recentNotes()).filter((n) => n.kind === "photo");
    fill(body,
      h("div", { className: "card" }, h("h3", { textContent: `Photo into ${project()}` }),
        h("div", { className: "muted", textContent: "Take a picture of the board, a worksheet or a page. It's read on the Pi and filed as a note in this subject, so Study and Ask can use it." }),
        h("div", { className: "row" }, photoPicker("Take or pick a photo", "main grow", async (id) => { await api(`/api/inbox/${id}/file`, { project: project() }); toast(`Filed in ${project()}. Reading it now.`, "good"); LOAD.photo(); }),
          photoPicker("Keep it in the inbox", "", async () => { toast("In the inbox", "good"); refresh(); }))),
      h("span", { className: "lab", textContent: `Photos in ${project()}` }), notes.length ? notes.slice(0, 8).map(noteCard) : empty("No photos here yet."));
  };

  /* ---------- Research notebook ---------- */
  LOAD.notebook = async () => {
    let b; try { b = await api(`/api/brain?project=${esc(project())}`); } catch (e) { return fill(body, empty(e.message)); }
    fill(body,
      (b.flags || []).map((f) => h("div", { className: "card flag" }, h("h3", { textContent: "The chats disagree" }), f.conflicts.map((c) => h("div", { textContent: `${c.point}: ${(c.sides || []).join(" · ")}` })),
        btn("I checked it", "sm", async () => { await api(`/api/flags/${f.id}/resolve`, {}); LOAD.notebook(); }))),
      h("div", { className: "card" }, h("span", { className: "lab", textContent: "Where it stands" }), h("div", { className: "pre", textContent: b.brief || "No brief yet. It's written after notes or replies land in this project." })),
      b.notebook ? h("div", { className: "card" }, h("span", { className: "lab", textContent: "Notebook" }), h("div", { className: "pre", textContent: b.notebook })) : empty("The notebook fills in after each relay or run in this project."),
      h("div", { className: "row" }, btn("Update now", "grow", async () => { await api("/api/brain/refresh", { project: project() }); toast("Queued. It takes a minute or two.", "good"); }),
        h("span", { className: "muted", textContent: b.jobs_waiting ? `${b.jobs_waiting} waiting` : "" })));
  };

  /* ---------- Inbox (photos, mail, voice, links) ---------- */
  LOAD.inbox = async () => {
    let items = []; try { items = (await api("/api/inbox")).items || []; } catch (e) {}
    if (!allProjects.length) await loadProjects();
    const mine = allProjects.length ? allProjects : ["General"];
    const text = h("input", { className: "field grow", placeholder: "Paste a link or jot something to sort later" });
    fill(body,
      h("div", { className: "row" }, text, btn("Add", "", async () => { if (!text.value.trim()) return; await api("/api/inbox/text", { text: text.value.trim(), kind: "text" }); LOAD.inbox(); }),
        photoPicker("Photo", "", async () => { toast("Photo added", "good"); LOAD.inbox(); }), btn("Check Gmail", "", async () => { const r = await api("/api/inbox/gmail", {}); toast(`${r.added} new`, "good"); LOAD.inbox(); })),
      items.length ? items.map((it) => {
        const sel = h("select", { className: "field grow" }, mine.map((n) => new Option(n, n))); sel.value = mine.includes(it.suggested) ? it.suggested : mine[0];
        return h("div", { className: "card" }, h("h3", { textContent: `${{ photo: "Photo", email: "Email", voice: "Voice note", link: "Link" }[it.kind] || "Note"}: ${it.title || "Untitled"}` }),
          h("div", { className: "muted pre", textContent: (it.text || (it.kind === "photo" ? "Photo saved. Add it to a project." : "")).slice(0, 320) }),
          h("div", { className: "row" }, sel, btn("File it", "main", async () => { await api(`/api/inbox/${it.id}/file`, { project: sel.value }); toast(`Filed in ${sel.value}`, "good"); LOAD.inbox(); }),
            btn("Drop", "", async () => { await api(`/api/inbox/${it.id}/drop`, {}); LOAD.inbox(); })));
      }) : empty("Nothing waiting. Snap a photo, or connect Gmail and feeds on the Connect page."),
      h("button", { type: "button", className: "btn", textContent: "Connect Gmail, calendar, feeds, Telegram", onclick: () => { location.href = "/connectors"; } }));
  };

  /* ---------- Today: the morning brief ---------- */
  LOAD.morning = async () => {
    let m = { projects: [], events: [], inbox: 0 };
    try { m = await api(`/api/morning?since=${Number(store.get("seen", 0)) || Date.now() / 1000 - 86400}`); } catch (e) {}
    const sys = status.system || {};
    fill(body,
      h("div", { className: "card" }, h("h3", { textContent: new Date().toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" }) }),
        (m.events || []).length ? m.events.map((e) => h("div", { textContent: `${e.all_day ? "All day" : e.start.slice(11, 16)}  ${e.summary}` })) : h("div", { className: "muted", textContent: "Nothing on the calendar today, or no calendar connected yet." })),
      h("div", { className: "card" }, h("h3", { textContent: "Since you last looked" }),
        (m.projects || []).length ? m.projects.map((p) => h("div", {}, h("b", { textContent: p.project + ": " }), Object.entries(p.counts).map(([k, n]) => `${n} ${k}${n > 1 ? "s" : ""}`).concat(p.findings ? [`${p.findings} new findings`] : [], p.flags ? [`${p.flags} disagreement to check`] : []).join(", "))) : h("div", { className: "muted", textContent: "Nothing new." }),
        btn("Got it", "sm", async () => { store.set("seen", String(Date.now() / 1000)); LOAD.morning(); })),
      h("div", { className: "card" }, h("h3", { textContent: "Waiting for you" }), h("div", { textContent: m.inbox ? `${m.inbox} in the inbox to file` : "Inbox is empty." }),
        m.inbox ? btn("Open inbox", "sm", async () => open("inbox")) : null),
      h("div", { className: "card" }, h("h3", { textContent: "This Pi" }),
        h("div", { textContent: sys.temp_c != null ? `${Math.round(sys.temp_c)}°C · memory ${sys.ram_used_pct ?? "?"}% used · ${sys.disk_free_gb ?? "?"} GB free` : (sys.disk_free_gb != null ? `${sys.disk_free_gb} GB free` : "Running on a PC, not the Pi.") }),
        sys.power_problem ? h("div", { className: "muted", textContent: "The power supply is too weak. Use the official 27 W one." }) : null));
  };

  /* ---------- My PC: allow-listed tasks ---------- */
  LOAD.pc = async () => {
    let tasks = [], runs = [], err = "";
    try { tasks = (await api("/api/pc/tasks")).tasks || []; runs = (await api("/api/pc/runs")).runs || []; } catch (e) { err = e.message; }
    fill(body, err ? h("div", { className: "card flag" }, h("div", { textContent: err }), btn("Wake the PC", "main", async () => toast((await api("/api/pc/wake", {})).message, "good"))) : null,
      tasks.length ? h("div", { className: "grid2" }, tasks.map((t) => { const ins = {}; return h("div", { className: "card" }, h("h3", { textContent: t.name + (t.confirm ? " (asks first)" : "") }), h("div", { className: "muted", textContent: t.description }),
        (t.inputs || []).map((i) => (ins[i.name] = h("input", { className: "field", placeholder: i.label || i.name }))),
        btn("Run", "main", async () => { if (t.confirm && !confirm(`Run "${t.name}" on your PC?`)) return; await api(`/api/pc/tasks/${t.id}/run`, { inputs: Object.fromEntries(Object.entries(ins).map(([k, e]) => [k, e.value])) }); toast(`${t.name} is running`, "good"); setTimeout(() => current === "pc" && LOAD.pc(), 2500); })); })) : (err ? null : empty("No tasks are allowed yet. Add them to hub/tasks.json on your PC.")),
      runs.length ? h("span", { className: "lab", textContent: "Results" }) : null,
      runs.slice(0, 5).map((r) => { const img = r.file ? h("img", { className: "shot", alt: "PC screenshot" }) : null;
        if (img) fetch(`${BASE}/api/pc/runs/${r.id}/screenshot`, { headers: authHeaders() }).then((x) => x.ok ? x.blob() : null).then((b) => { if (b) img.src = URL.createObjectURL(b); });
        return h("div", { className: "card" }, h("h3", { textContent: `${r.name} · ${{ running: "running…", done: "done", failed: "failed" }[r.status] || ""}` }), r.output ? h("div", { className: "pre muted", textContent: r.output.slice(-900) }) : null, img,
          r.status !== "running" ? btn("Save to inbox", "sm", async () => { await api(`/api/pc/runs/${r.id}/inbox`, {}); toast("Saved to the inbox", "good"); }) : null); }));
    if (runs.some((r) => r.status === "running")) setTimeout(() => current === "pc" && LOAD.pc(), 2500);
  };

  /* ---------- Team: roles for each chat, and playbooks ---------- */
  let editing = null, draftSteps = [];
  const ROLE_PRESETS = {
    Researcher: "Research this thoroughly. Prefer primary sources, cite everything, and say how sure you are.",
    Auditor: "Audit this for factual errors, weak methods and unsupported claims. List each problem with a fix.",
    "Fact-checker": "Check every claim. Mark each supported, unsupported or wrong, with a source.",
    Explainer: "Explain this so a high school student can follow it, keeping every key point.",
    Organizer: "Sort this into key findings, open questions and next steps. Keep it short.",
  };
  LOAD.team = async () => {
    const p = esc(project()); let members = [], books = [], runs = [];
    try { members = (await api(`/api/team?project=${p}`)).members || []; books = (await api(`/api/playbooks?project=${p}`)).playbooks || []; runs = (await api(`/api/runs?project=${p}`)).runs || []; } catch (e) {}
    fill(body,
      runs.map((r) => h("div", { className: "card flag" }, h("h3", { textContent: `${r.playbook}: step ${r.step + 1} of ${r.total} is next` }), h("div", { className: "muted", textContent: r.next || "" }),
        h("div", { className: "row" }, btn("Prepare next step", "main grow", async () => { await api(`/api/runs/${r.id}/next`, {}); wantReview = true; await refresh(); LOAD.team(); }), btn("Stop", "", async () => { await api(`/api/runs/${r.id}/stop`, {}); LOAD.team(); })))),
      h("span", { className: "lab", textContent: `Team for ${project()}` }),
      members.length ? h("div", { className: "grid2" }, members.map((m) => h("div", { className: "card" }, h("h3", { textContent: m.name }),
        h("div", { className: "muted", textContent: `${m.kind === "tab" ? short(m.target) : m.kind === "agent" ? "Organizer (on this Pi)" : "Person"}${m.role ? " · " + m.role : ""}` }), h("div", { textContent: m.orders || "No standing orders" }),
        h("div", { className: "row" }, btn("Edit", "sm", async () => { editing = m; LOAD.team(); }), btn("Remove", "sm", async () => { if (confirm(`Remove ${m.name}?`)) { await api(`/api/team/${m.id}/delete`, {}); LOAD.team(); } }))))) : empty("No team yet. Add the first member below."),
      memberForm(),
      h("span", { className: "lab", textContent: "Playbooks" }),
      books.length ? books.map((pb) => { const q = h("input", { className: "field grow", placeholder: "Your question to start with" });
        return h("div", { className: "card" }, h("h3", { textContent: pb.name }), h("div", { className: "muted pre", textContent: pb.labels.map((l, i) => `${i + 1}. ${l}`).join("\n") }),
          h("div", { className: "row" }, q, btn("Run step 1", "main", async () => { if (!q.value.trim()) return toast("Type the question first", "bad"); await api("/api/runs", { playbook: pb.id, question: q.value.trim() }); wantReview = true; await refresh(); LOAD.team(); }),
            btn("Delete", "", async () => { if (confirm(`Delete ${pb.name}?`)) { await api(`/api/playbooks/${pb.id}/delete`, {}); LOAD.team(); } }))); }) : empty("No playbooks yet. Build one below."),
      members.some((m) => m.kind !== "person") ? playbookForm(members.filter((m) => m.kind !== "person")) : null);
  };
  function memberForm() {
    const m = editing || {};
    const name = h("input", { className: "field grow", placeholder: "Name, e.g. Gemini researcher", value: m.name || "" });
    const kind = h("select", { className: "field" }, new Option("A chat tab", "tab"), new Option("The Organizer (AI on this Pi)", "agent"), new Option("A person", "person")); kind.value = m.kind || "tab";
    const target = h("select", { className: "field grow" }, tabs.length ? tabs.map((t) => new Option(short(t), t)) : [new Option("No chats connected yet", "")]); if (m.kind === "tab" && tabs.includes(m.target)) target.value = m.target;
    const role = h("input", { className: "field grow", placeholder: "Role, e.g. auditor", value: m.role || "" });
    const orders = h("textarea", { className: "field", placeholder: "Standing orders: what it should always do", value: m.orders || "" });
    const sync = () => { target.hidden = kind.value !== "tab"; }; kind.onchange = sync; sync();
    return h("div", { className: "card" }, h("h3", { textContent: editing ? `Edit ${m.name}` : "Add a member" }),
      h("div", { className: "chips" }, Object.entries(ROLE_PRESETS).map(([r, text]) => h("button", { type: "button", className: "btn sm", textContent: r, onclick: () => { role.value = r.toLowerCase(); orders.value = text; if (r === "Organizer") { kind.value = "agent"; sync(); } } }))),
      h("div", { className: "row" }, name, kind), h("div", { className: "row" }, target, role), orders,
      h("div", { className: "row" }, btn(editing ? "Save changes" : "Add to the team", "main grow", async () => {
        await api("/api/team", { id: m.id, project: project(), name: name.value, kind: kind.value, target: target.value, role: role.value, orders: orders.value });
        editing = null; toast("Saved", "good"); LOAD.team(); }), editing ? btn("Cancel", "", async () => { editing = null; LOAD.team(); }) : null));
  }
  function playbookForm(members) {
    const pick = new Set(), name = h("input", { className: "field", placeholder: "Playbook name, e.g. Research, then audit" }), instr = h("input", { className: "field grow", placeholder: "Extra instruction for this step (optional)" });
    const who = (ids) => ids.map((id) => (members.find((m) => m.id === id) || {}).name || "?").join(" + ");
    return h("div", { className: "card" }, h("h3", { textContent: "New playbook" }), name, h("span", { className: "lab", textContent: `Step ${draftSteps.length + 1}: who does it` }),
      h("div", { className: "chips" }, members.map((m) => { const b = h("button", { type: "button", className: "btn sm", textContent: m.name }); b.setAttribute("aria-pressed", "false");
        b.onclick = () => { pick.has(m.id) ? pick.delete(m.id) : pick.add(m.id); b.setAttribute("aria-pressed", String(pick.has(m.id))); }; return b; })),
      h("div", { className: "row" }, instr, btn("Add this step", "", async () => { if (!pick.size) return toast("Tap who does this step first", "bad"); draftSteps.push({ members: [...pick], instruction: instr.value.trim() }); LOAD.team(); })),
      draftSteps.length ? h("div", { className: "muted pre", textContent: draftSteps.map((st, i) => `${i + 1}. ${who(st.members)}${st.instruction ? ": " + st.instruction : ""}`).join("\n") }) : null,
      draftSteps.length ? h("div", { className: "row" }, btn("Save playbook", "main grow", async () => { await api("/api/playbooks", { project: project(), name: name.value, steps: draftSteps }); draftSteps = []; toast("Playbook saved", "good"); LOAD.team(); }),
        btn("Start over", "", async () => { draftSteps = []; LOAD.team(); })) : null);
  }

  /* ---------- Study: guides, flashcards, quizzes, mind maps and answers from this project's sources ---------- */
  let studyOpen = null;
  const JOB_WORDS = { guide: "study guide", cards: "flashcards", quiz: "quiz", map: "mind map", answer: "answer" };
  LOAD.study = async () => {
    if (studyOpen) return paintStudyItem();
    let d; try { d = await api(`/api/study?project=${esc(project())}`); } catch (e) { return fill(body, empty(e.message)); }
    const engine = h("select", { className: "field grow" }, d.engines.map((e) => new Option(e.label, e.id)));
    const saved = store.get("studyEngine", ""); engine.value = d.engines.some((e) => e.id === saved) ? saved : d.engines[0].id;
    engine.onchange = () => store.set("studyEngine", engine.value);
    const topic = h("input", { className: "field", placeholder: "Topic to focus on, or your question (needed for Ask)", autocomplete: "off" });
    const make = (kind) => async () => {
      const r = await api("/api/study/make", { project: project(), kind, engine: engine.value, topic: topic.value });
      if (r.status === "confirm") { wantReview = true; await refresh(); toast("Check it, then tap Send", "good"); } else toast(`Making your ${JOB_WORDS[kind]}…`, "good");
      LOAD.study();
    };
    const src = h("textarea", { className: "field", placeholder: "Paste notes, a chapter, an article, or a link to a page" });
    const file = h("input", { type: "file", accept: ".pdf,.docx,.pptx,.txt,.md", hidden: true });
    file.onchange = async () => { const f = file.files[0]; file.value = ""; if (!f) return; toast("Reading the file…");
      try { const r = await api(`/api/study/file?project=${esc(project())}&name=${esc(f.name)}`, f, true); toast(`Added ${f.name} (about ${r.pages} pages)`, "good"); LOAD.study(); } catch (e) { fail(e); } };
    fill(body,
      h("div", { className: "card" }, h("span", { className: "lab", textContent: "Who does the thinking" }), h("div", { className: "row" }, engine),
        d.engines.length === 1 ? h("div", { className: "muted", textContent: "Only the small model on this Pi is available right now. Turn the PC on to use Claude, ChatGPT or Gemini with your own subscription." }) : null,
        topic, h("div", { className: "row" }, btn("Study guide", "main grow", make("guide")), btn("Flashcards", "grow", make("cards")), btn("Quiz", "grow", make("quiz")), btn("Mind map", "grow", make("map")), btn("Ask", "grow", make("answer")))),
      d.jobs.map((j) => h("div", { className: "card" + (j.status === "failed" ? " flag" : "") },
        h("h3", { textContent: { working: `${j.engine} is making your ${JOB_WORDS[j.kind]}…`, confirm: `Your ${JOB_WORDS[j.kind]} is waiting for you to tap Send`, waiting: `${j.engine} is writing your ${JOB_WORDS[j.kind]}…`, failed: `The ${JOB_WORDS[j.kind]} didn't work` }[j.status] || j.status }),
        j.error ? h("div", { className: "muted", textContent: j.error }) : null,
        j.status === "failed" || j.status === "working" ? btn(j.status === "failed" ? "Dismiss" : "Stop", "sm", async () => { await api(`/api/study/job/${j.id}/dismiss`, {}); LOAD.study(); }) : null)),
      d.items.length ? h("span", { className: "lab", textContent: "Your study material" }) : null,
      d.items.length ? h("div", { className: "grid2" }, d.items.map((it) => h("div", { className: "card" }, h("h3", { textContent: it.title }),
        h("div", { className: "muted", textContent: [it.size, `by ${it.made_by}`, when(it.created)].filter(Boolean).join(" · ") }),
        h("div", { className: "row" }, btn("Open", "main grow", async () => { studyOpen = { item: await api(`/api/study/item/${it.id}`), i: 0, flipped: false, score: 0, picked: null, order: null }; LOAD.study(); }),
          btn("Delete", "", async () => { if (confirm(`Delete ${it.title}?`)) { await api(`/api/study/item/${it.id}/delete`, {}); LOAD.study(); } }))))) : null,
      h("div", { className: "card" }, h("span", { className: "lab", textContent: `Sources in ${project()}` }),
        h("div", { textContent: d.sources.count ? `${d.sources.count} sources (about ${Math.max(1, Math.round(d.sources.chars / 1800))} pages). Notes, photos and anything you file here count too.` : "No sources yet. Add one below, take a photo, or file something from the inbox." }),
        src, h("div", { className: "row" }, h("label", { className: "btn grow" }, "Add a file (PDF, Word, PowerPoint, text)", file),
          btn("Add as a source", "", async () => { if (!src.value.trim()) return toast("Paste something first", "bad"); await api("/api/study/source", { project: project(), text: src.value }); toast("Source added", "good"); LOAD.study(); }))));
    if (d.jobs.some((j) => j.status === "working" || j.status === "waiting")) setTimeout(() => current === "study" && !studyOpen && LOAD.study(), 4000);
  };
  function paintStudyItem() {
    const st = studyOpen, it = st.item, back = btn("Back to Study", "", async () => { studyOpen = null; LOAD.study(); });
    if (it.kind === "guide" || it.kind === "answer") {
      return fill(body, h("div", { className: "row" }, back, status.bluetooth ? btn("Read it aloud", "", async () => api("/api/speak", { text: it.content })) : null),
        h("div", { className: "card" }, h("h3", { textContent: it.title }), h("div", { className: "pre", textContent: it.content })));
    }
    if (it.kind === "map") {
      const branch = (n, depth) => h("div", { className: "mm d" + depth }, h("div", { className: "mm-t", textContent: n.title }), (n.children || []).map((k) => branch(k, depth + 1)));
      return fill(body, h("div", { className: "row" }, back), h("div", { className: "card" }, branch(it.content, 0)));
    }
    const list = it.content;
    if (!st.order) st.order = list.map((_, i) => i);
    if (st.i >= st.order.length) {
      return fill(body, h("div", { className: "card flash" }, h("h3", { textContent: it.kind === "quiz" ? `You got ${st.score} of ${list.length}` : `Done. ${list.length} cards` }),
        h("div", { className: "row", style: "justify-content:center" }, btn("Go again", "main", async () => { Object.assign(st, { i: 0, flipped: false, score: 0, picked: null, order: null }); LOAD.study(); }), back)));
    }
    const cur = list[st.order[st.i]], progress = h("span", { className: "muted", textContent: `${st.i + 1} of ${st.order.length}` });
    if (it.kind === "cards") {
      const card = h("div", { className: "card flash" }, h("span", { className: "lab", textContent: st.flipped ? "Answer" : "Question (tap to flip)" }), h("div", { textContent: st.flipped ? cur.a : cur.q }),
        st.flipped && cur.src ? h("span", { className: "muted", textContent: `from ${cur.src}` }) : null);
      card.onclick = () => { st.flipped = !st.flipped; LOAD.study(); };
      return fill(body, h("div", { className: "row" }, back, progress), card,
        h("div", { className: "row" }, btn("Again later", "grow", async () => { st.order.push(st.order[st.i]); st.i++; st.flipped = false; LOAD.study(); }),
          btn("Got it", "main grow", async () => { st.i++; st.flipped = false; LOAD.study(); })));
    }
    fill(body, h("div", { className: "row" }, back, progress), h("div", { className: "card" }, h("h3", { style: "font-size:19px", textContent: cur.q })),
      cur.choices.map((ch, n) => { const b = h("button", { type: "button", className: "btn choice" + (st.picked === null ? "" : n === cur.answer ? " right" : n === st.picked ? " wrong" : ""), textContent: ch });
        b.onclick = () => { if (st.picked !== null) return; st.picked = n; if (n === cur.answer) st.score++; LOAD.study(); }; return b; }),
      st.picked !== null ? h("div", { className: "card" }, h("b", { textContent: st.picked === cur.answer ? "Right." : `Not quite. It's: ${cur.choices[cur.answer]}` }), cur.why ? h("div", { className: "muted", textContent: cur.why }) : null,
        btn("Next", "main", async () => { st.i++; st.picked = null; LOAD.study(); })) : null);
  }

  /* ---------- Idea Lab: the idea board as a mini game (hatch, breed, mutate, win medals) ---------- */
  const lab = { data: null, pick: null, breeding: null, brief: null, timer: null };
  const MEDAL = { gold: "Gold", silver: "Silver", bronze: "Bronze" };
  const labBrain = h("select", { className: "field", "aria-label": "Who does the thinking" });
  labBrain.onchange = () => store.set("ideaEngine", labBrain.value);
  async function labStep(path, bodyData, word) {
    try { await api(path, { ...bodyData, engine: labBrain.value }); toast(word, "good"); } catch (e) { fail(e); }
    LOAD.ideas();
  }
  function generation(i, byId, seen = new Set()) { if (seen.has(i.id)) return 1; seen.add(i.id); return 1 + Math.max(0, ...i.parents.map((x) => byId[x] ? generation(byId[x], byId, seen) : 0)); }
  LOAD.ideas = async () => {
    clearTimeout(lab.timer);
    if (current !== "ideas") return;
    let d; try { d = await api(`/api/ideas?project=${esc(project())}`); } catch (e) { return fill(body, empty(e.message)); }
    if (current !== "ideas") return;
    lab.data = d;
    const keep = labBrain.value || store.get("ideaEngine", "");
    fill(labBrain, d.engines.map((e) => new Option(e.label, e.id)));
    labBrain.value = d.engines.some((e) => e.id === keep) ? keep : d.engines[0].id;
    const byId = Object.fromEntries(d.ideas.map((i) => [i.id, i]));
    const count = (m) => d.ideas.filter((i) => i.medal === m).length;
    const stats = h("div", { className: "lab-stats" }, ["gold", "silver", "bronze"].map((m) => h("span", { className: "medal " + m, textContent: `${MEDAL[m]} ${count(m)}` })),
      h("span", { className: "medal", textContent: `Gen ${Math.max(0, ...d.ideas.map((i) => generation(i, byId)))}` }), h("span", { className: "medal", textContent: `Best ${Math.max(0, ...d.ideas.map((i) => i.score))}/15` }));

    const goal = h("input", { className: "field grow", placeholder: "What is this lab trying to crack? e.g. a science fair project I can finish in 3 months", value: d.goal });
    const hatch = h("input", { className: "field grow", placeholder: "Hatch an idea of your own", autocomplete: "off" });
    const doHatch = async () => { if (!hatch.value.trim()) return toast("Type an idea first", "bad"); await labStep("/api/ideas/seed", { project: project() , text: hatch.value }, "It's hatching…"); };
    hatch.onkeydown = (e) => { if (e.key === "Enter") doHatch(); };
    async function saveGoal() { try { await api("/api/ideas/goal", { project: project(), goal: goal.value }); toast("Goal set. Hatch your first idea.", "good"); } catch (e) { fail(e); } LOAD.ideas(); }
    const top = d.goal
      ? h("div", { className: "row" }, h("button", { type: "button", className: "lab-goal", textContent: "Goal: " + d.goal, title: "Change the goal", onclick: () => { fill(topBox, h("div", { className: "row" }, goal, btn("Save goal", "main", saveGoal))); goal.focus(); } }),
          hatch, btn("Hatch", "main", doHatch), btn("Evolve", "", async () => labStep("/api/ideas/evolve", { project: project() }, "Two strong ones are breeding…")))
      : h("div", { className: "row" }, goal, btn("Start the lab", "main", saveGoal));
    const topBox = h("div", {}, top);

    const i = byId[lab.pick]; let card = null;
    if (d.problem) card = h("div", { className: "card flag" }, h("h3", { textContent: "That didn't work" }), h("div", { className: "muted", textContent: d.problem }),
      btn("OK", "sm", async () => { await api(`/api/ideas/problem/${d.problem_id}/dismiss`, {}); LOAD.ideas(); }));
    else if (lab.brief) card = h("div", { className: "card" }, h("div", { className: "row" }, h("h3", { className: "grow", textContent: lab.brief.title }), btn("Close", "sm", async () => { lab.brief = null; LOAD.ideas(); })), h("div", { className: "pre", textContent: lab.brief.brief }));
    else if (!i) card = d.ideas.length && !lab.breeding ? h("div", { className: "muted", style: "text-align:center", textContent: "Tap a creature to see its idea. Bigger means a better score." }) : null;
    else card = h("div", { className: "card" },
      h("div", { className: "row" }, h("span", { className: "medal " + (i.medal || ""), textContent: `${MEDAL[i.medal] ? MEDAL[i.medal] + " · " : ""}${i.score}/15` }), h("h3", { className: "grow", textContent: i.title })),
      h("div", { textContent: i.text }),
      i.score ? h("div", { className: "muted", textContent: `Original ${i.originality} · Doable ${i.feasibility} · Impact ${i.impact}. ${i.reason}` }) : null,
      h("div", { className: "muted", textContent: i.kind === "cross" ? `Bred from ${i.parents.map((x) => (byId[x] || {}).title || "a released one").join(" × ")}` : i.kind === "branch" ? `Mutated from ${(byId[i.parents[0]] || {}).title || "a released one"}` : `Hatched by ${i.made_by || "you"}` }),
      lab.breeding === i.id ? h("div", { className: "row" }, h("b", { className: "grow", textContent: "Now tap the creature to breed it with." }), btn("Never mind", "sm", async () => { lab.breeding = null; LOAD.ideas(); }))
        : h("div", { className: "row" }, btn("Breed", "sm main", async () => { if (d.ideas.length < 2) return toast("Hatch another idea first", "bad"); lab.breeding = i.id; LOAD.ideas(); }),
          btn("Mutate", "sm", async () => labStep(`/api/ideas/${i.id}/branch`, {}, "Three new takes are hatching…")),
          i.has_brief ? btn("Open brief", "sm", async () => { lab.brief = await api(`/api/ideas/${i.id}/brief`); LOAD.ideas(); }) : btn("Make a brief", "sm", async () => labStep(`/api/ideas/${i.id}/brief`, {}, "Writing the brief…")),
          btn("Release", "sm", async () => { if (confirm(`Release "${i.title}"? It leaves the lab for good.`)) { await api(`/api/ideas/${i.id}/delete`, {}); lab.pick = null; LOAD.ideas(); } })));

    const field = h("div", { className: "lab-field" });
    fill(body, h("div", { className: "row" }, h("span", { className: "lab", textContent: "Thinking with" }), labBrain, h("span", { className: "grow" }), stats), topBox, field, card);
    // lay the creatures out once the field has its real size, so nothing gets clipped
    requestAnimationFrame(() => {
      const n = d.ideas.length + d.working, W = field.clientWidth || 1000, H = (field.clientHeight || 300) - 28;
      const cols = Math.max(1, Math.ceil(Math.sqrt(n * (W / H) / 1.15))), rows = Math.max(1, Math.ceil(n / cols)), cw = W / cols, chh = H / rows;
      const kin = lab.pick && byId[lab.pick] ? new Set([...byId[lab.pick].parents, ...d.ideas.filter((x) => x.parents.includes(lab.pick)).map((x) => x.id)]) : new Set();
      const mons = d.ideas.map((idea, k) => {
        const r = rng(hash("idea" + idea.id)), size = Math.round(Math.max(30, Math.min(chh - 64, cw * 0.7, 50 + idea.score * 5)));
        const m = h("button", { type: "button", className: `mon ${idea.medal || ""}${lab.pick === idea.id ? " picked" : ""}${kin.has(idea.id) ? " kin" : ""}${lab.breeding && lab.breeding !== idea.id ? " target" : ""}`, "aria-label": idea.title },
          h("span", { className: "mon-body", innerHTML: critter(hash("idea" + idea.id), size) }), h("span", { className: "mon-name", textContent: idea.title }),
          h("span", { className: "medal " + (idea.medal || ""), textContent: idea.score ? `${idea.score}/15` : "?" }));
        m.style.left = `${(k % cols) * cw + cw / 2 + (r() - 0.5) * cw * 0.22}px`; m.style.top = `${14 + Math.floor(k / cols) * chh + chh / 2 + (r() - 0.5) * chh * 0.06}px`;
        m.style.animationDelay = `${-r() * 3}s`;
        m.onclick = async () => {
          if (lab.breeding && lab.breeding !== idea.id) { const a = lab.breeding; lab.breeding = null; lab.pick = null; return labStep("/api/ideas/cross", { a, b: idea.id }, "They're breeding…"); }
          lab.pick = lab.pick === idea.id ? null : idea.id; lab.breeding = null; lab.brief = null; LOAD.ideas();
        };
        return m;
      });
      for (let k = 0; k < d.working; k++) { const pos = d.ideas.length + k, e = h("div", { className: "mon" }, h("span", { className: "egg-shell" }), h("span", { className: "mon-name", textContent: "hatching…" }));
        e.style.left = `${(pos % cols) * cw + cw / 2}px`; e.style.top = `${14 + Math.floor(pos / cols) * chh + chh / 2}px`; mons.push(e); }
      fill(field, mons.length ? mons : empty(d.goal ? "The lab is empty. Hatch your first idea above." : "Set a goal to open the lab."));
    });
    if (d.working) lab.timer = setTimeout(LOAD.ideas, 4000);
  };

  /* ---------- hooking into the screen ---------- */
  document.body.append(shade, panel, waitPill, toastEl);
  const isBrainBtn = (el) => el && (el.id === "brainBtn" || /your second brain/i.test(el.textContent || ""));
  // capture phase, so the screen's own "not connected yet" handlers never see these taps
  document.addEventListener("click", (e) => {
    if (panel.contains(e.target) || waitPill.contains(e.target)) return;
    const dock = e.target.closest("[data-d]"), b = e.target.closest("button, a, [role=button]");
    let go = null;
    if (dock && dock.dataset.d === "camera") go = "photo";
    else if (dock && dock.dataset.d === "note") go = "note";
    else if (dock && dock.dataset.d === "apps" && REALM !== "home") go = "apps";
    else if (b && isBrainBtn(b)) go = "brain";
    else if (b && b.id === "planDayBtn") go = "morning";
    else if (b && b.id === "connectBtn") { e.preventDefault(); e.stopImmediatePropagation(); location.href = "/connectors"; return; }
    else if (b && (b.id === "openPc" || b.id === "runBtn")) go = "pc";
    if (!go) return;
    e.preventDefault(); e.stopImmediatePropagation(); open(go);
  }, true);
  window.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) { e.preventDefault(); e.stopImmediatePropagation(); current === "brain" ? close() : open("brain"); return; }
    if (!current) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); if (studyOpen) { studyOpen = null; LOAD.study(); } else close(); return; }
    // while a panel is open, the screen underneath doesn't get keys (1-4, "/", ...) aimed at nothing
    if (!panel.contains(e.target) && !e.ctrlKey && !e.metaKey && !e.altKey) e.stopImmediatePropagation();
  }, true);
  // typing inside the panel reaches the panel's own fields, then stops there instead of bubbling to the screen
  for (const ev of ["keydown", "keyup", "keypress"]) panel.addEventListener(ev, (e) => { if (e.key !== "Escape" && !((e.ctrlKey || e.metaKey) && /^k$/i.test(e.key))) e.stopPropagation(); });

  // realm shortcuts in the top bar
  const CHIPS = { school: [["study", "Study"], ["photo", "Photo"], ["ask", "Ask my notes"]], research: [["notebook", "Notebook"], ["team", "Team"], ["ask", "Ask"]],
    office: [["morning", "Plan my day"], ["inbox", "Inbox"], ["brain", "Assistant"]], coding: [["pc", "My PC"], ["note", "Note"], ["brain", "Assistant"]] }[REALM];
  if (CHIPS) {
    const pcLight = [...document.querySelectorAll(".light")].find((l) => /^PC/i.test(l.textContent.trim()));
    const anchor = pcLight && pcLight.parentElement;
    if (anchor) anchor.parentElement.insertBefore(h("div", { className: "pl-chips" }, CHIPS.map(([k, n]) => h("button", { type: "button", className: "pl-chip", textContent: n, onclick: () => open(k) }))), anchor);
  }

  // Office: Coco's spot in the scene gets its own little creature instead of an emoji
  const cocoSpot = document.querySelector(".coco-scene .koala");
  if (cocoSpot && !cocoSpot.textContent.trim()) { cocoSpot.innerHTML = critter(hash("coco-office"), 52); cocoSpot.querySelector("svg").style.cssText = "--cr:#f59e0b"; }

  window.PL = { open, close, refresh, api, get status() { return status; } };
  refresh(); setInterval(refresh, 8000);
  const want = new URLSearchParams(location.search).get("open"); if (want) open(want);
})();
