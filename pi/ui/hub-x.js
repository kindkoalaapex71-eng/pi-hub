/* Pi Hub - the cartoon layer (loaded last). The illustrated Home, realm banners, little sounds, swipe-back,
   and the apps: timer, whiteboard, focus sounds, habits, quick note, converter, breathe, pick for me.
   It ends by starting the app. */
"use strict";

/* ---------- small sounds (they follow the Chime switch, except a timer, which always rings) ---------- */
const audio = () => { const ac = chime.ac || (chime.ac = new (window.AudioContext || window.webkitAudioContext)()); if (ac.state === "suspended") ac.resume(); return ac; };
function blip(from, to, vol, len) {
  try { const ac = audio(), o = ac.createOscillator(), g = ac.createGain(), t = ac.currentTime; o.type = "sine"; o.frequency.setValueAtTime(from, t); o.frequency.exponentialRampToValueAtTime(to, t + len * 0.8);
    g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(0.0001, t + len); o.connect(g).connect(ac.destination); o.start(t); o.stop(t + len + 0.02); } catch (e) {}
}
const tap = (big) => { if (store.get("sound", "1") === "1" && store.get("taps", "1") === "1") big ? blip(420, 900, 0.07, 0.16) : blip(760, 540, 0.04, 0.07); };
addEventListener("pointerdown", (e) => { if (e.target.closest && e.target.closest("button, .card.pick")) tap(false); }, true);

/* ---------- swipe in from the left edge to go back ---------- */
const swipeEl = h("div", { id: "swipe", textContent: "‹" }); $("stage").append(swipeEl);
let swipe = null;
addEventListener("pointerdown", (e) => { const b = $("stage").getBoundingClientRect(); swipe = e.clientX - b.left < 28 * (b.width / 1280) && route.length && !sheetName ? { x: e.clientX, y: e.clientY } : null; }, true);
addEventListener("pointermove", (e) => { if (swipe) swipeEl.style.transform = `translateX(${Math.min(0, -60 + (e.clientX - swipe.x) * 0.7)}px)`; }, true);
addEventListener("pointerup", (e) => { if (!swipe) return; const dx = e.clientX - swipe.x, dy = Math.abs(e.clientY - swipe.y); swipe = null; swipeEl.style.transform = ""; if (dx > 90 && dy < 90) { tap(true); back(); } }, true);

/* ---------- Home: hello, what needs you, the ask box, and the four realm cards ---------- */
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
let entering = false;
let homeArrange = false;
const WORLD_KEY = "worldsDiscovered";
function worldsDiscovered() { try { return new Set(JSON.parse(store.get(WORLD_KEY, "[]"))); } catch (e) { return new Set(); } }
function recordWorldDiscovery(realm) {
  const seen = worldsDiscovered(); if (!REALMS[realm] || seen.has(realm)) return;
  seen.add(realm); store.set(WORLD_KEY, JSON.stringify([...seen]));
  document.querySelectorAll(`.realm2[data-realm="${realm}"]`).forEach((card) => card.classList.add("visited"));
  const all = Object.keys(REALMS).every((k) => seen.has(k));
  document.querySelectorAll(".realms").forEach((grid) => grid.classList.toggle("worldwalker", all));
  if (all && seen.size === Object.keys(REALMS).length) { party(true); toast("Worldwalker badge unlocked", "good", 6500); }
  else toast(`${REALMS[realm]} discovered · ${seen.size} of 4 worlds`, "good", 3500);
}
function orderedHomeRealms() {
  const all = Object.keys(REALMS);
  try { const saved = JSON.parse(store.get("homeRealmOrder", "[]")); return [...saved.filter((k) => all.includes(k)), ...all.filter((k) => !saved.includes(k))]; }
  catch (e) { return all; }
}
function enableHomeReorder(container, selector, storageKey) {
  let moving = null;
  const key = (el) => el.dataset.homeOrder;
  const save = () => store.set(storageKey, JSON.stringify([...container.querySelectorAll(selector)].map(key)));
  container.addEventListener("pointerdown", (e) => {
    if (!homeArrange || e.button > 0) return;
    const card = e.target.closest(selector); if (!card || card.parentElement !== container) return;
    moving = card; card.classList.add("dragging");
    try { card.setPointerCapture(e.pointerId); } catch (err) {}
    e.preventDefault();
  });
  container.addEventListener("pointermove", (e) => {
    if (!moving) return;
    const over = document.elementFromPoint(e.clientX, e.clientY)?.closest(selector);
    if (!over || over === moving || over.parentElement !== container) return;
    const b = over.getBoundingClientRect(), after = e.clientX > b.left + b.width / 2;
    container.insertBefore(moving, after ? over.nextSibling : over);
  });
  const finish = () => { if (!moving) return; moving.classList.remove("dragging"); moving = null; save(); };
  container.addEventListener("pointerup", finish); container.addEventListener("pointercancel", finish);
}
function restoreHomeOrder(container, selector, storageKey) {
  try {
    const order = JSON.parse(store.get(storageKey, "[]")), children = [...container.querySelectorAll(selector)], byKey = new Map(children.map((x) => [x.dataset.homeOrder, x]));
    const arranged = [...order.filter((id) => byKey.has(id)).map((id) => byKey.get(id)), ...children.filter((x) => !order.includes(x.dataset.homeOrder))];
    container.append(...arranged);
  } catch (e) {}
}
/* The card grows to fill the screen, then the realm appears underneath it. */
function enterRealm(el, k, parts) {
  const to = parts || [k];
  if (homeArrange) return;
  if (calm || !el) return go(...to);
  if (entering) return; entering = true; tap(true);
  const stage = $("stage"), sb = stage.getBoundingClientRect(), s = sb.width / 1280, b = el.getBoundingClientRect();
  const p = h("div", { id: "portal", className: `portal-${k}` }, h("img", { src: `art-${k}.webp`, alt: "" }));
  const shape = { school: "5px 22px 22px 5px", research: "4px", office: "16px", coding: "3px" }[k] || "22px";
  Object.assign(p.style, { left: (b.left - sb.left) / s + "px", top: (b.top - sb.top) / s + "px", width: b.width / s + "px", height: b.height / s + "px", borderRadius: shape });
  stage.append(p); void p.offsetWidth;
  Object.assign(p.style, { left: "0px", top: "0px", width: "1280px", height: "720px", borderRadius: "0px" }); p.classList.add("open");
  setTimeout(() => { go(...to); setTimeout(() => { p.style.opacity = "0"; setTimeout(() => { p.remove(); entering = false; }, 320); }, 140); }, 400);
}
function tilt(el) {
  const set = (e) => {
    if (homeArrange) return;
    const b = el.getBoundingClientRect(), x = Math.min(1, Math.max(0, (e.clientX - b.left) / b.width)), y = Math.min(1, Math.max(0, (e.clientY - b.top) / b.height)), st = el.style;
    st.setProperty("--ry", `${(x - 0.5) * 14}deg`); st.setProperty("--rx", `${(0.5 - y) * 9}deg`); st.setProperty("--mx", `${x * 100}%`); st.setProperty("--my", `${y * 100}%`);
    st.setProperty("--px", `${(0.5 - x) * 16}px`); st.setProperty("--py", `${(0.5 - y) * 10}px`);
  };
  const rest = () => { el.classList.remove("live", "down"); for (const p of ["--rx", "--ry", "--px", "--py"]) el.style.removeProperty(p); };
  el.addEventListener("pointermove", (e) => { el.classList.add("live"); set(e); });
  el.addEventListener("pointerdown", (e) => { el.classList.add("live", "down"); set(e); });
  el.addEventListener("pointerup", () => el.classList.remove("down"));
  el.addEventListener("pointerleave", rest); el.addEventListener("pointercancel", rest);
}
function realmCard(k, i, stats, jumps) {
  stats[k] = h("span", { className: "stat", textContent: " " }); jumps[k] = h("div", { className: "jump" });
  const r = rng(hash(k)), stars = Array.from({ length: 5 }, () => h("i", { className: "tw", style: `left:${8 + r() * 84}%;top:${4 + r() * 48}%;animation-delay:${(-r() * 3.4).toFixed(2)}s` }));
  const el = h("div", { className: "realm2 " + k, role: "button", tabIndex: 0, ariaLabel: `Open ${REALMS[k]}` },
    h("div", { className: "clip" }, h("img", { className: "pic", src: `art-${k}.webp`, alt: "", draggable: false }), stars),
    h("div", { className: "body" }, h("span", { className: "k", textContent: `0${i + 1} · Realm` }), h("h2", { textContent: REALMS[k] }), h("p", { textContent: REALM_LINE[k] }), stats[k], jumps[k]));
  el.style.setProperty("--i", i); el.dataset.realm = k; tilt(el);
  if (worldsDiscovered().has(k)) el.classList.add("visited");
  el.onclick = () => { if (!homeArrange) enterRealm(el, k); };
  el.onkeydown = (e) => { if (!homeArrange && e.target === el && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); enterRealm(el, k); } };
  return el;
}
function openDiscoveries() {
  const seen = worldsDiscovered(), unlocked = Object.keys(REALMS).every((k) => seen.has(k));
  openSheet("discoveries", "World discoveries", (body) => {
    const glow = store.get("worldGlow", "0") === "1";
    const worlds = Object.keys(REALMS).map((k) => h("div", { className: "world-discovery " + (seen.has(k) ? "found" : "waiting") },
      h("img", { src: `art-${k}.webp`, alt: "" }), h("div", {}, h("b", { textContent: REALMS[k] }), h("span", { textContent: seen.has(k) ? "World discovered" : "Visit this world to discover it" }))));
    fill(body, h("div", { className: "card accent" }, lab("Explorer progress"), h("h2", { textContent: unlocked ? "Worldwalker badge unlocked" : `${seen.size} of 4 worlds discovered` }),
      h("div", { className: "muted", textContent: unlocked ? "Your map is complete. You can turn the constellation glow on or off any time." : "Every realm you visit adds a mark to your map. No streaks, timers, or pressure." }),
      unlocked ? btn(`Constellation glow: ${glow ? "On" : "Off"}`, "sm", async () => { store.set("worldGlow", glow ? "0" : "1"); closeSheet(); render(); openDiscoveries(); }) : null),
      h("div", { className: "grid two" }, worlds));
  }, { full: true });
}

let repoNames = { at: 0, names: [] };
VIEWS.home = async (r, show) => {
  homeArrange = false; document.body.classList.remove("home-arranging");
  const hr = new Date().getHours(), hello = hr < 5 ? "Up late" : hr < 12 ? "Good morning" : hr < 17 ? "Good afternoon" : "Good evening";
  const day = new Date().toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" });
  const needs = h("div", { className: "needs2" }), sub = h("div", { className: "sub", textContent: day }), stats = {}, jumps = {};
  const mode = { v: store.get("askMode", "do") };
  const input = h("input", { placeholder: ASK_HINT[mode.v], autocomplete: "off", enterKeyHint: "go", ariaLabel: "Ask the assistant" });
  const run = () => { const t = input.value.trim(); if (!t) return input.focus(); input.value = ""; openAssistant(t, mode.v); };
  input.onkeydown = (e) => { if (e.key === "Enter") run(); };
  const order = orderedHomeRealms(), cards = order.map((k) => realmCard(k, Object.keys(REALMS).indexOf(k), stats, jumps)), cardOf = (k) => cards.find((card) => card.dataset.realm === k);
  const jump = (k, list) => fill(jumps[k], list.map(([text, parts]) => h("button", { type: "button", textContent: text, title: text, onclick: (e) => { e.stopPropagation(); enterRealm(cardOf(k), k, parts); } })), h("button", { type: "button", className: "go", textContent: "›", ariaLabel: `Open ${REALMS[k]}` }));
  jump("school", [["Classes", ["school"]], ["School pages", ["school", SP]]]); jump("research", [["Projects", ["research"]]]); jump("office", [["HQ", ["office", "hq"]], ["Coco", ["office", "coco"]], ["Grants", ["office", "grants"]]]); jump("coding", [["Repos and My PC", ["coding"]]]);
  const grid = h("div", { className: "realms" + (Object.keys(REALMS).every((k) => worldsDiscovered().has(k)) && store.get("worldGlow", "0") === "1" ? " world-glow" : "") }, cards);
  enableHomeReorder(grid, ".realm2", "homeRealmOrder");
  enableHomeReorder(needs, ".chip2[data-home-order]", "homeChipOrder");
  const resetLayout = btn("Reset", "sm ghost", async () => {
    store.set("homeRealmOrder", "[]"); store.set("homeChipOrder", "[]"); grid.replaceChildren(...Object.keys(REALMS).map((k) => cardOf(k)));
    arrangeHint.hidden = true; resetLayout.hidden = true; homeArrange = false; grid.classList.remove("arrange"); needs.classList.remove("arrange");
    document.body.classList.remove("home-arranging"); arrangeButton.textContent = "Arrange home"; arrangeButton.setAttribute("aria-pressed", "false"); if (typeof stickyReset === "function") stickyReset("home-needs"); paint();
  });
  resetLayout.hidden = true;
  const arrangeHint = h("span", { className: "arrange-hint", hidden: true, textContent: "Drag worlds to reorder them. Your layout saves automatically." });
  const arrangeButton = btn("Arrange home", "sm", async () => {
    homeArrange = !homeArrange; document.body.classList.toggle("home-arranging", homeArrange); grid.classList.toggle("arrange", homeArrange); needs.classList.toggle("arrange", homeArrange);
    arrangeButton.textContent = homeArrange ? "Save layout" : "Arrange home"; arrangeButton.setAttribute("aria-pressed", String(homeArrange));
    resetLayout.hidden = !homeArrange; arrangeHint.hidden = !homeArrange;
    if (!homeArrange) { if (typeof stickyReset === "function") stickyReset("home-needs"); paint(); }
  });
  const discoveryCount = worldsDiscovered().size;
  show(h("div", { className: "hello2" }, h("button", { type: "button", className: "buddy", title: "Open the assistant", ariaLabel: "Open the assistant", onclick: () => openAssistant() }), h("div", { className: "say" }, h("h1", { textContent: hello }), sub), needs),
    h("div", { className: "askbar" }, seg([["do", "Do it"], ["find", "Find"], ["teach", "Teach me"]], mode.v, (v) => { mode.v = v; store.set("askMode", v); input.placeholder = ASK_HINT[v]; input.focus(); }), input, btn("Go", "main", async () => run())),
    h("div", { className: "world-toolbar" }, h("div", {}, lab("Choose your world"), h("span", { className: "muted small", textContent: "Each world has its own tools, rhythm and discoveries." })),
      typeof timeBarsTile === "function" ? timeBarsTile() : null, h("span", { className: "grow" }), arrangeHint, resetLayout, arrangeButton, btn(`Discoveries ${discoveryCount}/4`, "sm ghost", async () => openDiscoveries())), grid);
  const paint = async () => {
    if (homeArrange) return;
    let now;
    try { now = await api("/api/now"); } catch (e) { return fill(needs, h("div", { className: "chip2 calm" }, h("span", {}, h("b", { textContent: e.message })))); }
    const out = [], need = (k, title, color, fn, id) => { const item = h("button", { type: "button", className: "chip2", style: `--nc:${color}`, title, onclick: () => { if (!homeArrange) fn(); } }, h("i"), h("span", {}, h("small", { textContent: k }), h("b", { textContent: title }))); item.dataset.homeOrder = `${k}|${title}`; item.dataset.stick = id || `${k}|${title}`; out.push(item); };
    const n = pending.length + pcPending.length;
    if (n) need("Waiting for your OK", `${n} message${n > 1 ? "s" : ""} to check`, "#fbbf24", openReview, "review");
    for (const f of now.flows) need(f.label || (f.status === "review" ? "Check and send" : f.status === "running" ? "Team is working" : f.status === "failed" ? "Didn't finish" : "Answers are in"), f.question, f.state === "needs_you" && f.status !== "review" || f.state === "failed" ? "#f87171" : f.status === "running" ? "#74ab92" : "#2ee6a0", () => go("research", f.project, "ask", f.id), `flow:${f.id}`);
    for (const d of now.deadlines) need(d.late ? dueWords(d) : `Due ${dueWords(d)}`, d.title, d.late ? "#f87171" : "#ff8a5c", () => go("school", d.project, "due"), `due:${d.id ?? d.title}`);
    if (now.school_due && now.school_due.count) need("From your school pages", now.school_due.count > 1 ? `${now.school_due.count} things due soon` : now.school_due.next, "#ff8a5c", () => go("school", SP, "due"), "school_due");
    for (const e of now.events.slice(0, 3)) need(e.all_day ? "Today" : `Today ${String(e.start || "").slice(11, 16)}`, e.summary || "Event", "#f5b13a", () => go("office", "today"));
    for (const t of now.tasks) need("Doing now", t.title, "#f5b13a", () => go("office", "tasks"), `task:${t.id ?? t.title}`);
    for (const t of now.factory || []) need(t.state === "ready" ? `Ready to merge · ${t.repo}` : `Factory needs you · ${t.repo}`, `#${t.id} ${t.title}`, t.state === "ready" ? "#2ee6a0" : "#fb7185", () => go("coding", t.repo, "factory"), `factory:${t.id}`);
    try { for (const p of (await api("/api/study/due")).projects.filter((x) => x.kind === "school").slice(0, 2)) need("Review", `${p.due} card${p.due > 1 ? "s" : ""} in ${p.project}`, "#ff8a5c", () => go("school", p.project, "study"), `review:${p.project}`); } catch (e) {}
    try { const left = (await api("/api/habits?day=" + today())).habits.filter((x) => !x.done).length; if (left) need("Habits", `${left} left today`, "#2ee6a0", openHabits, "habits"); } catch (e) {}
    try { const q = (await off("inbox")).cards.length; if (q) need("Kind Koalas HQ", `The team has ${q} question${q > 1 ? "s" : ""}`, "#f5b13a", () => go("office", "hq"), "hq"); } catch (e) {}
    try {
      const missions = (await api("/api/missions")).missions.filter((m) => m.status === "active").slice(0, 2);
      for (const m of missions) {
        const progress = m.total ? Math.round(m.finished / m.total * 100) : 0;
        need(m.blocked ? "Mission needs attention" : "Mission progress", `${m.project} · ${m.blocked ? `${m.blocked} blocked` : `${progress}% complete`}`, m.blocked ? "#fb7185" : "#a78bfa", () => { store.set("briefingProject", m.project); openBriefings(); }, `mission:${m.project}`);
      }
    } catch (e) {}
    if (now.inbox) need("Inbox", `${now.inbox} thing${now.inbox > 1 ? "s" : ""} to file`, "#f5b13a", () => go("office", "inbox"), "inbox");
    if (new Date().getDay() === 0) need("This week", "Your recap is ready", "#a78bfa", openRecap);
    if (route.length) return;                                   // moved on while this was loading
    needs.classList.toggle("many", out.length > 3);
    const calmChip = () => fill(needs, h("div", { className: "chip2 calm" }, h("i"), h("span", {}, h("b", { textContent: "Nothing needs you right now" }))));
    fill(needs, out); restoreHomeOrder(needs, ".chip2[data-home-order]", "homeChipOrder");
    if (typeof stickyPlace === "function") { if (!stickyPlace("home-needs", needs, [...needs.children], calmChip)) calmChip(); }     // chips keep their slot (hub-sticky.js)
    else if (!out.length) calmChip();
    sub.textContent = out.length ? `${day} · ${out.length} thing${out.length > 1 ? "s" : ""} for you` : `${day} · all clear`;
    const due = now.deadlines.length; stats.school.textContent = due ? `${due} due soon` : "Nothing due soon";
    const ready = now.flows.filter((f) => f.status === "done").length, working = now.flows.filter((f) => f.status === "running").length;
    stats.research.textContent = ready ? `${ready} answer${ready > 1 ? "s" : ""} ready` : working ? "Team is working" : "Ask a question";
    stats.office.textContent = status.office ? "Coco is in" : "Office is closed"; stats.coding.textContent = status.hub ? "PC is on" : "PC is off";
  };
  /* Shortcuts on the cards: your two most pressing classes, your two freshest projects, your repos. */
  const shortcuts = async () => {
    try {
      const [s, re] = await Promise.all([api("/api/project-cards?kind=school"), api("/api/project-cards?kind=research")]); if (route.length) return;
      const cls = s.projects.slice().sort((a, b) => (a.next ? a.next.due : 9e12) - (b.next ? b.next.due : 9e12) || (b.when || 0) - (a.when || 0)).slice(0, 2);
      jump("school", cls.length ? cls.map((p) => [p.name, ["school", p.name]]) : [["Add a class", ["school"]]]);
      const pr = re.projects.slice().sort((a, b) => (b.unread || 0) - (a.unread || 0) || (b.when || 0) - (a.when || 0)).slice(0, 2);
      jump("research", pr.length ? pr.map((p) => [p.name, ["research", p.name, "ask"]]) : [["Start a project", ["research"]]]);
    } catch (e) {}
    try {
      if (status.hub && Date.now() - repoNames.at > 300000) repoNames = { at: Date.now(), names: (await api("/api/code/repos")).repos.map((p) => p.name) };
      if (!route.length && repoNames.names.length) jump("coding", repoNames.names.slice(0, 2).map((n) => [n, ["coding", n]]));
    } catch (e) {}
  };
  await paint(); shortcuts(); onState = paint; every(30000, paint);
};

/* ---------- a banner on each realm's first page ---------- */
const hero = (k) => h("div", { className: "hero " + k }, h("div", { className: "t" }, h("span", { className: "k", textContent: `0${Object.keys(REALMS).indexOf(k) + 1} · Realm` }), h("h1", { textContent: REALMS[k] }), h("p", { textContent: REALM_LINE[k] })), h("img", { src: `art-${k}.webp`, alt: "" }));
for (const k of ["school", "research", "coding"]) {
  const inner = VIEWS[k];
  VIEWS[k] = (r, show) => inner(r, r.length === 1 ? (...kids) => show(hero(k), ...kids)
    : k === "coding" && r[2] === "changes" ? (...kids) => show(...kids, h("div", { className: "row" }, btn("See uncommitted changes line by line", "", async () => openDiff(r[1], "")), h("span", { className: "muted", textContent: "Tap a commit to see what it changed." })))
    : show);
}

/* ---------- Coding > Changes: tap a commit to read its diff (drawn by diff2html, loaded on first use) ---------- */
const loaded = {};
const loadLib = (src) => loaded[src] || (loaded[src] = new Promise((ok, bad) => {
  const el = src.endsWith(".css") ? h("link", { rel: "stylesheet", href: src }) : h("script", { src });
  el.onload = ok; el.onerror = () => { delete loaded[src]; bad(new Error("A piece of the screen didn't load. Try again.")); }; document.head.append(el);
}));
function openDiff(repo, commit) {
  openSheet("diff", commit ? `Commit ${commit}` : "Not committed yet", async (body, tools) => {
    let side = store.get("diffSide", "line-by-line");
    fill(body, h("div", { className: "row", style: "justify-content:center;flex:1" }, h("span", { className: "dot live", style: "color:var(--acc)" }), h("span", { className: "muted", textContent: "Loading…" })));
    const [d] = await Promise.all([api(`/api/code/repos/${esc(repo)}/diff?commit=${esc(commit)}`), loadLib("vendor/diff2html/diff2html.min.css"), loadLib("vendor/diff2html/diff2html.min.js")]);
    if (sheetName !== "diff") return;
    if (!d.diff.includes("diff --git")) return fill(body, empty(commit ? "Nothing to show for this commit" : "Nothing changed in tracked files", commit ? "" : "New files that git isn't tracking yet are listed on the Changes page."));
    const box = h("div", { className: "diffbox" });
    const paint = () => { box.innerHTML = Diff2Html.html(d.diff, { drawFileList: true, matching: "lines", outputFormat: side, colorScheme: "dark" }); };
    fill(tools, seg([["line-by-line", "One column"], ["side-by-side", "Side by side"]], side, (v) => { side = v; store.set("diffSide", v); paint(); }));
    fill(body, d.cut ? h("div", { className: "muted", textContent: "This change is very large, so only the first part is shown." }) : null, box); paint();
  }, { full: true });
}
view.addEventListener("click", (e) => { const row = e.target.closest(".commit"); if (row && route[0] === "coding" && route[2] === "changes" && row.querySelector("code")) openDiff(route[1], row.querySelector("code").textContent.trim()); });

/* ---------- maths: formulas written as $...$, \(...\) or \[...\] are drawn properly (KaTeX, loaded on first use) ---------- */
const MATH = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\((.+?)\\\)|\$([^$\n]{1,160}?)\$/g;
const looksMath = (m) => m[4] === undefined || (/[\\^_=]/.test(m[4]) && !/^\s|\s$/.test(m[4]));      // a lone $...$ must look like maths, so "$5 and $10" is left alone
function typeset(root) {
  const nodes = [], walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const n = walk.currentNode, p = n.parentElement; if (p && !p.closest(".katex, .mathx, .out, .diffbox, code, textarea, input, select, option, script, style") && n.nodeValue.length > 3 && /[$\\]/.test(n.nodeValue)) nodes.push(n); }
  for (const n of nodes) {
    const text = n.nodeValue, parts = []; let at = 0, m; MATH.lastIndex = 0;
    while ((m = MATH.exec(text))) { if (!looksMath(m)) continue; parts.push(text.slice(at, m.index), { tex: m[1] || m[2] || m[3] || m[4], block: m[1] !== undefined || m[2] !== undefined }); at = m.index + m[0].length; }
    if (!parts.length) continue;
    parts.push(text.slice(at));
    loadLib("vendor/katex/katex.min.css"); loadLib("vendor/katex/katex.min.js").then(() => {
      if (!n.parentNode) return;
      n.replaceWith(...parts.filter((x) => x !== "").map((x) => typeof x === "string" ? x : h("span", { className: "mathx" + (x.block ? " block" : ""), title: x.tex, innerHTML: katex.renderToString(x.tex, { displayMode: x.block, throwOnError: false, output: "html" }) })));
    }).catch(() => {});
  }
}
let mathQueued = false;
const queueMath = () => { if (mathQueued) return; mathQueued = true; requestAnimationFrame(() => { mathQueued = false; for (const id of ["view", "sheetBody", "reader"]) typeset($(id)); }); };
for (const id of ["view", "sheetBody", "reader"]) new MutationObserver(queueMath).observe($(id), { childList: true, subtree: true, characterData: true });

/* ---------- top bar and dock extras ---------- */
const tmPill = h("button", { type: "button", id: "tmPill", className: "toppill", title: "Timer", onclick: () => openTimer() }, h("i"), h("span", { textContent: "0:00" }));
$("lPc").before(tmPill);
if ($("dkAsk")) $("dkAsk").prepend(h("img", { className: "peek", src: "art-buddy.webp", alt: "" }));      // the dock's Assistant button moved into the top pill (hub-island.js)

/* ---------- Apps ---------- */
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const svg = (d) => `<svg viewBox="0 0 24 24">${d}</svg>`;
const APPS = [
  ["briefings", "Project Briefings", "The goal, latest context and the next move", "#38bdf8", '<path d="M5 4h14v16H5zM8 8h8M8 12h8M8 16h5"/>', () => openBriefings()],
  ["missions", "Mission Control", "Goals, milestones and blockers in one place", "#a78bfa", '<path d="M4 19V5m0 14h16M8 15l3-4 3 2 5-7"/><circle cx="8" cy="15" r="1"/><circle cx="11" cy="11" r="1"/>', () => openMissions()],
  ["ideas", "Idea Lab", "Hatch ideas, breed the strong ones", "#ff7a59", '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.5 1 2.5h6c0-1 .3-1.8 1-2.5A6 6 0 0 0 12 3z"/>', () => openIdeas()],
  ["learn", "LearnHarness", "A tutor that teaches step by step", "#22d3ee", '<path d="M3 9l9-4 9 4-9 4-9-4zM7 11v5c2.5 2 7.500 2 10 0v-5M21 9v6"/>', () => openLearn()],
  ["timer", "Timer", "Countdown and stopwatch", "#f5b13a", '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6"/>', () => openTimer()],
  ["logins", "Logins", "Sign in to school and your accounts", "#2ee6a0", '<circle cx="8" cy="14" r="4"/><path d="M11 11l8-8M16 6l3 3M14 8l2 2"/>', () => openLogins()],
  ["graph", "Graph", "Draw any equation, drag and zoom", "#22d3ee", '<path d="M4 4v16h16M7 15c3 0 3-8 6-8s3 6 6 6"/>', () => openGraph()],
  ["board", "Whiteboard", "Sketch it with your finger", "#38bdf8", '<path d="M4 20l1-4L16 5l3 3L8 19l-4 1zM14 7l3 3"/>', () => openBoard()],
  ["habits", "Habits", "Tick off your daily few", "#2ee6a0", '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/>', () => openHabits()],
  ["note", "Quick note", "Catch a thought before it goes", "#fbbf24", '<path d="M6 3h9l4 4v14H6zM14 3v5h5M9 13h6M9 17h4"/>', () => openNote()],
  ["sounds", "Focus sounds", "Rain, wind and deep hum", "#a78bfa", '<path d="M4 10v4M8 6v12M12 9v6M16 4v16M20 10v4"/>', () => openSounds()],
  ["calc", "Calculator", "Quick sums", "#fb7185", '<rect x="5" y="3" width="14" height="18" rx="3"/><path d="M8 7h8M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01M16 16h.01"/>', () => openCalc()],
  ["convert", "Converter", "Units, weights, temperature", "#34d399", '<path d="M4 8h13l-3-3M20 16H7l3 3"/>', () => openConvert()],
  ["breathe", "Breathe", "One calm minute", "#7ee3ff", '<path d="M3 9h10a3 3 0 1 0-3-3M3 14h14a3 3 0 1 1-3 3M3 19h6"/>', () => openBreathe()],
  ["sprint", "Focus Sprint", "A focused work block with a clean finish", "#fb923c", '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6M19 5l2 2"/>', () => openSprint()],
  ["journal", "Daily Journal", "A quiet place to catch the day", "#f472b6", '<path d="M5 4h14v16H5zM8 8h8M8 12h8M8 16h5"/>', () => openJournal()],
  ["flashcards", "Flashcards", "Make a deck and practice at your pace", "#60a5fa", '<path d="M5 5h12v14H5zM8 8h12v14H8"/><path d="M8 10h6M8 13h6"/>', () => openFlashcards()],
  ["videos", "Video Portal", "A tiny theater for your YouTube worlds", "#f43f5e", '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3z"/>', () => openVideoPortal()],
  ["photos", "Photo Studio", "Polish, crop and color your photos", "#f59e0b", '<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9" r="1.5"/><path d="m21 15-5-5L5 20"/>', () => openPhotoStudio()],
  ["stars", "Star Forge", "Tap the sky and make a constellation", "#c4b5fd", '<path d="m12 2 2.3 6.7L21 11l-6.7 2.3L12 20l-2.3-6.7L3 11l6.7-2.3z"/><path d="m19 14 1.2 3.3L23 18l-2.8 1-1.2 3-1.1-3-2.9-1 2.9-.7z"/>', () => openStarForge()],
  ["pick", "Pick for me", "Coin, dice, or your own list", "#f472b6", '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M9 9h.01M15 9h.01M12 12h.01M9 15h.01M15 15h.01"/>', () => openPick()],
  ["recap", "This week", "What you did, what's coming", "#818cf8", '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M9 3v4M15 3v4"/>', () => openRecap()],
];
const allApps = () => btn("All apps", "sm ghost", async () => openApps());

/* Project briefing: a quick read across the project's AI brief and live work. */
function openBriefings() {
  openSheet("briefings", "Project Briefings", (body, tools) => {
    tools.append(allApps());
    const wrap = h("div", { className: "col", style: "gap:14px" }), projectPick = h("select", { className: "field", "aria-label": "Choose project" });
    fill(body, projectPick, wrap);
    let current = "", busy = false;
    const renderBrief = async (name) => {
      current = name;
      const d = await api("/api/project-briefing?project=" + esc(name));
      if (!wrap.isConnected || current !== name) return;
      const counts = d.counts || {};
      const refreshButton = btn(busy ? "Refreshing…" : "Refresh AI brief", "sm main", async () => {
          if (busy) return;
          busy = true; renderBrief(name).catch(fail);
          const before = d.brief_updated || 0;
          try {
            await api("/api/brain/refresh", { project: name });
            toast("Brief refresh queued", "good");
            for (let i = 0; i < 15; i++) {
              await new Promise((resolve) => setTimeout(resolve, 2000));
              const fresh = await api("/api/project-briefing?project=" + esc(name));
              if (fresh.brief_updated && fresh.brief_updated > before) { busy = false; await renderBrief(name); return; }
            }
            busy = false; await renderBrief(name); toast("Still working. Check back in a moment.", "");
          } catch (e) { busy = false; fail(e); }
        });
      refreshButton.disabled = busy || !counts.notes;
      refreshButton.title = counts.notes ? "Summarize this project's saved notes" : "Add a project note before refreshing the AI brief";
      const top = h("div", { className: "brief-hero" }, h("div", {}, lab((d.kind || "general") + " project"), h("h1", { textContent: name }), h("p", { textContent: d.goal || "A clear, current view of this project's work." })), refreshButton);
      const metrics = h("div", { className: "brief-metrics" },
        [[String(counts.open_items || 0), "Open items", "#38bdf8"], [String(counts.blocked || 0), "Blocked", "#fb7185"], [String(counts.deadlines || 0), "Open deadlines", "#fbbf24"], [String(counts.flags || 0), "Conflicts", "#fb7185"], [String(counts.notes || 0), "Saved notes", "#34d399"]]
          .map(([value, label, color]) => h("div", { className: "brief-metric" }, h("b", { textContent: value, style: `color:${color}` }), h("span", { textContent: label }))));
      const next = h("div", { className: "card accent", style: "gap:6px" }, lab(counts.blocked ? "Needs attention" : "Recommended next step"), h("h2", { textContent: d.next_step }));
      const ai = d.brief ? h("div", { className: "brief-copy", textContent: d.brief }) : counts.notes ? empty("The AI brief is ready to write", "The Organizer will summarize this project's saved notes.",
        btn("Write the first brief", "main sm", async () => { refreshButton.click(); })) : empty("Add a project note first", "The Organizer builds this brief from notes saved to the project.");
      const openWork = d.items.length ? d.items.map((x) => h("div", { className: "line" }, tag(x.status, x.status === "blocked" ? "bad" : "acc"), h("div", { className: "t" }, h("b", { textContent: x.title }), x.blocked_reason ? h("span", { textContent: "Blocked: " + x.blocked_reason }) : null))) : [empty("No open mission items", "Start a mission and add milestones or tasks to see the plan here.", btn("Open Mission Control", "sm main", async () => openMissions()))];
      const due = d.deadlines.length ? d.deadlines.map((x) => h("div", { className: "line" }, h("div", { className: "days" }, String(x.days ?? "—"), h("small", { textContent: x.late ? "LATE" : x.days === 0 ? "TODAY" : "DAYS" })), h("div", { className: "t" }, h("b", { textContent: x.title }), h("span", { textContent: `${x.kind} · ${new Date(x.due * 1000).toLocaleDateString([], { month: "short", day: "numeric" })}` })))) : [empty("No upcoming project deadlines", "Deadlines added to this project will appear here.")];
      const timeline = [
        ...(d.events || []).map((x) => ({ ...x, kind: "Mission" })),
        ...(d.notes || []).map((x) => ({ text: String(x.text || "").replace(/\s+/g, " ").slice(0, 200), created: x.created, kind: x.kind || "Note" })),
        ...(d.flows || []).map((x) => ({ text: `${x.question} · ${x.status}`, created: x.updated, kind: "Research" })),
      ].sort((a, b) => b.created - a.created).slice(0, 8);
      fill(wrap, top, metrics, next, h("div", { className: "grid two" }, h("div", { className: "card" }, h("div", { className: "row" }, h("h2", { className: "grow", textContent: "Project brief" }), d.brief_updated ? tag("Updated " + ago(d.brief_updated)) : null), ai),
        h("div", { className: "card" }, h("h2", { textContent: "Plan and deadlines" }), openWork, due)),
        h("div", { className: "card" }, h("div", { className: "row" }, h("h2", { className: "grow", textContent: "Recent activity" }), tag(`${timeline.length} recent`)),
          timeline.length ? timeline.map((x) => h("div", { className: "line" }, tag(x.kind), h("div", { className: "t" }, h("b", { textContent: x.text || "Update" }), h("span", { textContent: ago(x.created) })))) : empty("Nothing recent", "Notes, research answers and mission updates will show up here.")));
    };
    api("/api/projects").then((r) => {
      const projects = r.projects || ["General"];
      projectPick.replaceChildren(...projects.map((p) => new Option(p, p)));
      projectPick.value = projects.includes(store.get("briefingProject", "")) ? store.get("briefingProject", "") : projects[0];
      projectPick.onchange = () => { store.set("briefingProject", projectPick.value); renderBrief(projectPick.value).catch(fail); };
      renderBrief(projectPick.value).catch(fail);
    }).catch(fail);
  }, { full: true });
}

/* Mission Control: project goals, milestones, blockers and a shared activity trail. */
function openMissions() {
  openSheet("missions", "Mission Control", (body, tools) => {
    tools.append(allApps());
    const content = h("div", { className: "col", style: "gap:14px" });
    fill(body, content);
    const paint = async (project) => {
      const [data, catalog] = await Promise.all([api("/api/missions"), api("/api/projects")]);
      if (!content.isConnected) return;
      const missions = data.missions || [], byName = Object.fromEntries(missions.map((m) => [m.project, m]));
      const projectPick = h("select", { className: "field grow" }, new Option("Create a new project…", "__new__"));
      (catalog.projects || []).filter((p) => !byName[p]).forEach((p) => projectPick.append(new Option(`Use existing: ${p}`, p)));
      const projectName = h("input", { className: "field grow", placeholder: "New project name", maxLength: 80 });
      const projectKind = h("select", { className: "field" }); ["general", "research", "school"].forEach((k) => projectKind.append(new Option(k[0].toUpperCase() + k.slice(1), k)));
      const newProjectFields = h("div", { className: "row" }, projectName, projectKind);
      projectPick.onchange = () => { newProjectFields.hidden = projectPick.value !== "__new__"; };
      const goalInput = h("input", { className: "field", placeholder: "What does success look like?", maxLength: 500 });
      const startForm = h("div", { className: "card", style: "gap:10px" }, h("h2", { textContent: "Start a mission" }), projectPick, newProjectFields, goalInput,
        btn("Create mission", "main", async () => {
          const name = projectPick.value === "__new__" ? projectName.value.trim() : projectPick.value, goal = goalInput.value.trim();
          if (!name) return toast("Give the project a name", "bad");
          if (projectPick.value === "__new__") await api("/api/projects", { name, kind: projectKind.value });
          await api("/api/missions", { project: name, goal });
          toast("Mission started", "good"); await paint(name);
        }));
      const cards = missions.length ? missions.map((m) => {
        const pct = m.total ? Math.round(m.finished / m.total * 100) : 0;
        return h("button", { type: "button", className: "card pick", style: "text-align:left;gap:8px", onclick: () => paint(m.project) },
          h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: m.project }), tag(m.status, m.status === "done" ? "ok" : m.status === "paused" ? "warn" : "acc")),
          h("div", { className: "muted", textContent: m.goal || "No goal set yet" }),
          h("div", { className: "row tight" }, tag(`${pct}% milestones`), m.blocked ? tag(`${m.blocked} blocked`, "bad") : null, tag(`${m.open} open`),
            h("span", { className: "muted", textContent: m.last_event ? `${m.last_event.text} · ${ago(m.last_event.created)}` : "No activity yet" })));
      }) : [empty("No missions yet", "Give a project a clear goal, then track the milestones and blockers that move it forward.")];
      if (!project || !byName[project]) { fill(content, startForm, h("h2", { textContent: "Your missions" }), h("div", { className: "grid two" }, cards)); return; }
      const detail = await api("/api/mission?project=" + esc(project));
      const m = detail.mission, items = detail.items || [], events = detail.events || [], total = items.filter((x) => x.kind === "milestone").length, done = items.filter((x) => x.kind === "milestone" && x.status === "done").length;
      const title = h("input", { className: "field grow", value: m.goal, placeholder: "What does success look like?", maxLength: 500 });
      const saveGoal = btn("Save goal", "main sm", async () => { await api("/api/mission/update", { project, goal: title.value }); toast("Goal saved", "good"); paint(project); });
      const itemTitle = h("input", { className: "field grow", placeholder: "Name a milestone or task", maxLength: 160 });
      const kind = h("select", { className: "field" }, new Option("Milestone", "milestone"), new Option("Task", "task"));
      const add = btn("Add", "main", async () => { if (!itemTitle.value.trim()) return toast("Name the item first", "bad"); await api("/api/mission/items", { project, title: itemTitle.value, kind: kind.value }); itemTitle.value = ""; paint(project); });
      itemTitle.onkeydown = (e) => { if (e.key === "Enter") add.click(); };
      const statusBtn = (label, value, cls) => btn(label, cls || "sm", async () => { await api("/api/mission/update", { project, status: value }); toast(`Mission ${value}`, "good"); paint(project); });
      const itemCards = items.length ? items.map((it) => h("div", { className: "card flat", style: "gap:8px" },
        h("div", { className: "row nowrap" }, tag(it.kind === "milestone" ? "Milestone" : "Task", it.kind === "milestone" ? "acc" : ""), h("b", { className: "grow", textContent: it.title }), tag(it.status, it.status === "blocked" ? "bad" : it.status === "done" ? "ok" : "")),
        it.blocked_reason ? h("div", { className: "warnline", textContent: "Blocked: " + it.blocked_reason }) : null,
        h("div", { className: "row tight" }, it.status !== "done" ? btn(it.status === "blocked" ? "Clear blocker" : "Mark done", "sm main", async () => {
          if (it.status === "blocked") await api(`/api/mission/items/${it.id}`, { status: "open" });
          else { await api(`/api/mission/items/${it.id}`, { status: "done" }); if (it.kind === "milestone") { chime(); party(true); toast("Milestone reached", "good"); } }
          paint(project);
        }) : btn("Reopen", "sm", async () => { await api(`/api/mission/items/${it.id}`, { status: "open" }); paint(project); }),
        it.status === "open" ? btn("Flag blocker", "sm danger", async () => { const why = prompt("What is blocking this?"); if (why && why.trim()) { await api(`/api/mission/items/${it.id}`, { status: "blocked", reason: why }); paint(project); } }) : null))
      ) : [empty("No milestones or tasks", "Add a milestone to show progress, then break it into tasks.")];
      const updateText = h("input", { className: "field grow", placeholder: "Record a decision, progress note or next step", maxLength: 500 });
      const post = btn("Add update", "main sm", async () => { if (!updateText.value.trim()) return toast("Write an update first", "bad"); await api("/api/mission/updates", { project, text: updateText.value }); updateText.value = ""; paint(project); });
      updateText.onkeydown = (e) => { if (e.key === "Enter") post.click(); };
      let pcTasks = [];
      try { pcTasks = (await api("/api/pc/tasks")).tasks || []; } catch (e) {}
      const runTask = async (task) => {
        if (task.confirm && !await holdOk(`Run "${task.name}" on your PC?`)) return;
        const inputs = {};
        for (const spec of task.inputs || []) {
          const value = prompt(spec.label || spec.name);
          if (value === null) return;
          inputs[spec.name] = value;
        }
        const run = await api(`/api/pc/tasks/${encodeURIComponent(task.id)}/run`, { inputs });
        await api("/api/mission/updates", { project, text: `Started approved PC task: ${task.name} (run ${run.id})` });
        toast(`${task.name} started on your PC`, "good");
        for (let i = 0; i < 30; i++) {
          await new Promise((resolve) => setTimeout(resolve, 2000));
          const runs = (await api("/api/pc/runs")).runs || [], latest = runs.find((r) => r.id === run.id);
          if (latest && latest.status !== "running") {
            const output = String(latest.output || latest.status).replace(/\s+/g, " ").slice(0, 220);
            await api("/api/mission/updates", { project, text: `PC task ${latest.status}: ${task.name}${output ? ` — ${output}` : ""}` });
            toast(`${task.name}: ${latest.status}`, latest.status === "done" ? "good" : "bad"); paint(project); return;
          }
        }
        await api("/api/mission/updates", { project, text: `PC task still running: ${task.name} (run ${run.id})` });
        paint(project);
      };
      fill(content,
        h("div", { className: "row" }, btn("← All missions", "sm", async () => paint()), h("h1", { className: "grow", textContent: project }), tag(m.status, "acc"), m.status !== "done" ? statusBtn(m.status === "paused" ? "Resume" : "Pause", m.status === "paused" ? "active" : "paused", "sm") : statusBtn("Reopen", "active", "sm")),
        h("div", { className: "card", style: "gap:10px" }, lab("Mission goal"), h("div", { className: "row" }, title, saveGoal), h("div", { className: "muted small", textContent: total ? `${done} of ${total} milestones complete` : "Add milestones to track progress." }),
          total ? h("div", { style: `height:8px;border-radius:8px;background:var(--line);overflow:hidden` }, h("div", { style: `height:100%;width:${Math.round(done / total * 100)}%;background:var(--ok);border-radius:8px` })) : null,
          h("div", { className: "row" }, statusBtn("Mark mission complete", "done", "sm main"))),
        typeof wsBar === "function" ? h("div", { className: "card", style: "gap:6px" }, lab("Tabs for this mission"), wsBar("mission", project, { done: m.status === "done", links: true })) : null,
        h("div", { className: "row" }, itemTitle, kind, add), h("div", { className: "grid two" }, itemCards),
        pcTasks.length ? h("div", { className: "card", style: "gap:10px" }, lab("Run an approved PC task"), h("div", { className: "muted small", textContent: "These are the tasks already allowed in your PC hub. Tasks marked for confirmation ask before they run." }),
          h("div", { className: "row" }, pcTasks.map((t) => btn(`Run ${t.name}`, "sm", async () => runTask(t))))) : null,
        h("div", { className: "card", style: "gap:10px" }, lab("Project update"), h("div", { className: "row" }, updateText, post), h("h2", { textContent: "Activity" }), events.length ? events.map((ev) => h("div", { className: "line" }, h("div", { className: "days", textContent: ago(ev.created) }), h("div", { className: "t", textContent: ev.text }))) : empty("No activity", "Milestone changes and notes will be recorded here.")));
    };
    paint().catch(fail);
  }, { full: true });
}

function openApps() {
  openSheet("apps", "Apps", (body) => {
    const live = { timer: tm.on ? fmt(tmLeft()) : "", sounds: sound.kind ? "On" : "" };
    const search = h("input", { type: "search", className: "field app-search", placeholder: "Find an app…", ariaLabel: "Search apps" });
    const grid = h("div", { className: "appgrid" }, APPS.map(([id, name, why, color, icon, open], i) => h("button", { type: "button", className: "app", style: `--ac:${color};--i:${i}`, onclick: open },
      h("span", { className: "ic", innerHTML: svg(icon) }), h("b", { textContent: name }), h("span", { textContent: why }), live[id] ? h("i", { className: "on", textContent: live[id] }) : null)));
    APPS.forEach(([id, name, why], i) => { grid.children[i].dataset.search = `${id} ${name} ${why}`.toLowerCase(); });
    search.oninput = () => { const q = search.value.trim().toLowerCase(); for (const card of grid.children) card.hidden = q && !card.dataset.search.includes(q); };
    const flip = (label, key) => { const b = btn(`${label}: ${store.get(key, "1") === "1" ? "on" : "off"}`, "sm", async () => { store.set(key, store.get(key, "1") === "1" ? "0" : "1"); b.textContent = `${label}: ${store.get(key, "1") === "1" ? "on" : "off"}`; chime(); }); return b; };
    fill(body, search, grid,
      h("div", { className: "setrow" }, flip("Chime", "sound"), flip("Tap sounds", "taps"), (() => { const b = btn(`Keyboard: ${kb.on() ? "on" : "off"}`, "sm", async () => { store.set("kb", kb.on() ? "0" : "1"); b.textContent = `Keyboard: ${kb.on() ? "on" : "off"}`; chime(); }); b.title = "The on-screen keyboard that pops up when you tap a text box"; return b; })(), btn("Connect", "sm", async () => { location.href = "/connectors"; }), btn("Classic screen", "sm ghost", async () => { location.href = "/classic"; })));
  });
}

/* Timer: keeps counting with the sheet closed (it shows in the top bar) and always rings. */
const tm = { on: false, end: 0, left: 300, total: 300, swOn: false, swStart: 0, swAcc: 0, paint: null };
const fmt = (s) => { s = Math.max(0, Math.ceil(s)); const m = Math.floor(s / 60); return (m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}` : String(m)) + ":" + String(s % 60).padStart(2, "0"); };
const tmLeft = () => tm.on ? Math.max(0, (tm.end - Date.now()) / 1000) : tm.left;
setInterval(() => {
  if (tm.on && tmLeft() <= 0) {
    tm.on = false; tm.left = tm.total; wake();
    for (const at of [0, 600, 1200]) setTimeout(() => { blip(880, 880, 0.16, 0.3); setTimeout(() => blip(1175, 1175, 0.16, 0.4), 150); }, at);
    toast("Time's up", "good", 9000); party(true);
  }
  tmPill.classList.toggle("on", tm.on && sheetName !== "timer"); if (tm.on) tmPill.lastChild.textContent = fmt(tmLeft());
  if (sheetName === "timer" && tm.paint) tm.paint();
}, 250);
function openTimer() {
  openSheet("timer", "Timer", (body, tools) => {
    let mode = "timer";
    const out = h("output"), small = h("small"), dial = h("div", { className: "dial" }, h("div", {}, out, small));
    const start = btn("Start", "main", async () => {
      if (mode === "timer") { if (tm.on) { tm.left = tmLeft(); tm.on = false; } else { if (tm.left <= 0) tm.left = tm.total; tm.end = Date.now() + tm.left * 1000; tm.on = true; } }
      else if (tm.swOn) { tm.swAcc += Date.now() - tm.swStart; tm.swOn = false; } else { tm.swStart = Date.now(); tm.swOn = true; }
      paint();
    });
    const reset = btn("Reset", "", async () => { if (mode === "timer") { tm.on = false; tm.left = tm.total; } else { tm.swOn = false; tm.swAcc = 0; } paint(); });
    const presets = h("div", { className: "row", style: "justify-content:center" }, [1, 5, 10, 15, 25, 45].map((m) => btn(`${m} min`, "sm", async () => { tm.total = tm.left = m * 60; tm.on = false; paint(); })),
      btn("+1 min", "sm", async () => { if (tm.on) tm.end += 60000; else tm.left += 60; tm.total += 60; paint(); }));
    const paint = () => {
      if (mode === "timer") { const l = tmLeft(); out.textContent = fmt(l); dial.style.setProperty("--p", tm.total ? (l / tm.total) * 100 : 0); small.textContent = tm.on ? "Counting down" : l < tm.total ? "Paused" : "Ready"; start.textContent = tm.on ? "Pause" : "Start"; }
      else { const el = (tm.swAcc + (tm.swOn ? Date.now() - tm.swStart : 0)) / 1000; out.textContent = `${fmt(Math.floor(el))}.${Math.floor((el * 10) % 10)}`; dial.style.setProperty("--p", ((el % 60) / 60) * 100); small.textContent = tm.swOn ? "Running" : el ? "Stopped" : "Ready"; start.textContent = tm.swOn ? "Stop" : "Start"; }
    };
    tm.paint = paint; tools.append(allApps());
    fill(body, h("div", { className: "center" }, seg([["timer", "Timer"], ["sw", "Stopwatch"]], mode, (v) => { mode = v; presets.style.visibility = v === "timer" ? "" : "hidden"; paint(); }), dial, presets, h("div", { className: "row" }, start, reset)));
    paint();
  });
}

/* Whiteboard: draw with a finger; the sketch stays until you clear it, and can go to your inbox as a picture. */
const wb = { data: store.get("board", "") };
function openBoard() {
  openSheet("board", "Whiteboard", (body, tools) => {
    const PAPER = "#fbfaf4", cv = h("canvas", { width: 1196, height: 500 }), cx = cv.getContext("2d"), undo = [];
    let color = "#1c2942", size = 6, last = null, pts = [], pen = null;
    import(new URL("vendor/perfect-freehand/index.mjs", document.baseURI).href).then((m) => (pen = m.getStroke || m.default)).catch(() => {});
    cx.fillStyle = PAPER; cx.fillRect(0, 0, cv.width, cv.height); cx.lineCap = cx.lineJoin = "round";
    if (wb.data) { const im = new Image(); im.onload = () => cx.drawImage(im, 0, 0); im.src = wb.data; }
    const pos = (e) => { const b = cv.getBoundingClientRect(); return [(e.clientX - b.left) * cv.width / b.width, (e.clientY - b.top) * cv.height / b.height]; };
    const keep = () => { try { wb.data = cv.toDataURL("image/png"); store.set("board", wb.data); } catch (e) {} };
    const snap = () => { undo.push(cx.getImageData(0, 0, cv.width, cv.height)); if (undo.length > 12) undo.shift(); };
    cv.onpointerdown = (e) => { try { cv.setPointerCapture(e.pointerId); } catch (err) {} snap(); last = pos(e); pts = [[last[0], last[1], e.pressure || .5]]; cx.fillStyle = color; cx.beginPath(); cx.arc(last[0], last[1], size / 2, 0, 7); cx.fill(); };
    cv.onpointermove = (e) => { if (!last) return; const p = pos(e); cx.strokeStyle = color; cx.lineWidth = size; cx.beginPath(); cx.moveTo(last[0], last[1]); cx.lineTo(p[0], p[1]); cx.stroke(); last = p; pts.push([p[0], p[1], e.pressure || .5]); };
    cv.onpointerup = cv.onpointercancel = () => { if (!last) return; last = null;
      if (pen && pts.length > 2 && color !== PAPER && undo.length) { try { const o = pen(pts, { size: size * 1.7, thinning: .5, smoothing: .6, streamline: .45, simulatePressure: true });
        if (o.length > 2) { cx.putImageData(undo[undo.length - 1], 0, 0); cx.fillStyle = color; cx.beginPath(); cx.moveTo(o[0][0], o[0][1]); for (let i = 1; i < o.length; i++) cx.quadraticCurveTo(o[i][0], o[i][1], (o[i][0] + o[(i + 1) % o.length][0]) / 2, (o[i][1] + o[(i + 1) % o.length][1]) / 2); cx.closePath(); cx.fill(); } } catch (e) {} }
      keep(); };
    const inks = ["#1c2942", "#e5484d", "#f5a524", "#1f9d57", "#2456d6", "#8b5cf6"], dots = h("div", { className: "row" });
    const pick = (c, s) => { color = c; if (s) size = s; for (const b of dots.children) b.setAttribute("aria-pressed", String(b.dataset.c === c)); };
    for (const c of inks) dots.append(Object.assign(h("button", { type: "button", className: "swatch", style: `background:${c};color:${c}`, ariaLabel: "Pen colour", onclick: () => pick(c, size > 14 ? 6 : size) }), {})), dots.lastChild.dataset.c = c;
    tools.append(allApps());
    fill(body, h("div", { className: "board-wrap" }, cv, h("div", { className: "row nowrap" }, dots,
      seg([["3", "Thin"], ["6", "Medium"], ["13", "Thick"]], "6", (v) => { size = Number(v); if (color === PAPER) pick(inks[0]); }),
      btn("Eraser", "sm", async () => pick(PAPER, 34)), h("span", { className: "grow" }),
      btn("Undo", "sm", async () => { const im = undo.pop(); if (im) { cx.putImageData(im, 0, 0); keep(); } else toast("Nothing to undo"); }),
      btn("Clear", "sm danger", async () => { snap(); cx.fillStyle = PAPER; cx.fillRect(0, 0, cv.width, cv.height); keep(); }),
      btn("Send to inbox", "sm main", async () => { const blob = await new Promise((ok) => cv.toBlob(ok, "image/png")); await api("/api/inbox/photo?caption=" + esc("Whiteboard sketch"), blob, true); toast("Saved. It's in your Office inbox, ready to file.", "good"); }))));
    pick(color);
  }, { full: true });
}

/* Focus sounds: made on the spot (no files), and they keep playing while you work. */
const sound = { kind: "", nodes: [], master: null, vol: Number(store.get("vol", "0.5")) };
function soundStop() { for (const n of sound.nodes) { try { if (n.stop) n.stop(); } catch (e) {} try { n.disconnect(); } catch (e) {} } sound.nodes = []; sound.kind = ""; sound.master = null; }
function soundPlay(kind) {
  soundStop();
  const ac = audio(), keep = (n) => (sound.nodes.push(n), n);
  const master = keep(ac.createGain()); master.gain.value = sound.vol; master.connect(ac.destination); sound.master = master;
  const noise = (brown) => { const buf = ac.createBuffer(1, ac.sampleRate * 3, ac.sampleRate), d = buf.getChannelData(0); let l = 0; for (let i = 0; i < d.length; i++) { const w = Math.random() * 2 - 1; if (brown) { l = (l + 0.02 * w) / 1.02; d[i] = l * 3.5; } else d[i] = w; } const s = keep(ac.createBufferSource()); s.buffer = buf; s.loop = true; s.start(); return s; };
  const filt = (type, f, q) => { const n = keep(ac.createBiquadFilter()); n.type = type; n.frequency.value = f; if (q) n.Q.value = q; return n; };
  const gain = (v) => { const g = keep(ac.createGain()); g.gain.value = v; return g; };
  const lfo = (rate, depth, param) => { const o = keep(ac.createOscillator()), g = gain(depth); o.frequency.value = rate; o.connect(g).connect(param); o.start(); };
  if (kind === "rain") { const g = gain(0.3); noise(false).connect(filt("highpass", 900)).connect(filt("lowpass", 7000)).connect(g).connect(master); lfo(0.13, 0.07, g.gain); noise(true).connect(filt("lowpass", 300)).connect(gain(0.5)).connect(master); }
  if (kind === "deep") noise(true).connect(filt("lowpass", 420)).connect(gain(1.2)).connect(master);
  if (kind === "wind") { const bp = filt("bandpass", 500, 0.6), g = gain(0.9); noise(true).connect(bp).connect(g).connect(master); lfo(0.07, 260, bp.frequency); lfo(0.11, 0.35, g.gain); }
  if (kind === "space") { for (const [f, v] of [[55, 0.22], [82.5, 0.14], [110.4, 0.08], [164.8, 0.04]]) { const o = keep(ac.createOscillator()), g = gain(v); o.frequency.value = f; o.connect(g).connect(master); o.start(); lfo(0.05 + f / 2000, v * 0.5, g.gain); } noise(true).connect(filt("lowpass", 180)).connect(gain(0.4)).connect(master); }
  sound.kind = kind;
}
function openSounds() {
  openSheet("sounds", "Focus sounds", (body, tools) => {
    const grid = h("div", { className: "soundgrid" });
    const paint = () => { for (const b of grid.children) b.setAttribute("aria-pressed", String(b.dataset.k === sound.kind)); };
    for (const [k, name] of [["rain", "Rain"], ["wind", "Wind"], ["deep", "Deep rumble"], ["space", "Space hum"]]) grid.append(h("button", { type: "button", className: "snd", onclick: () => { sound.kind === k ? soundStop() : soundPlay(k); paint(); } }, h("span", { className: "eq" }, h("i"), h("i"), h("i"), h("i")), name)), grid.lastChild.dataset.k = k;
    const vol = h("input", { type: "range", className: "vol", min: 0, max: 1, step: 0.02, value: sound.vol, ariaLabel: "Volume", oninput: () => { sound.vol = Number(vol.value); store.set("vol", String(sound.vol)); if (sound.master) sound.master.gain.value = sound.vol; } });
    tools.append(allApps());
    fill(body, grid, h("div", { className: "card flat" }, lab("Volume"), vol), h("div", { className: "muted", textContent: "Tap a sound to start it, tap again to stop. It keeps playing after you close this." }));
    paint();
  });
}

/* Habits: a few small things, ticked once a day. The streak survives until you miss a whole day. */
function openHabits() {
  openSheet("habits", "Habits", async (body, tools) => {
    tools.append(allApps());
    const list = h("div", { className: "col" }), name = h("input", { className: "field", placeholder: "A small daily thing, like \"Read 20 minutes\"", maxLength: 60 });
    const tick = '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7"/></svg>';
    const load = async () => {
      const d = await api("/api/habits?day=" + today()); if (sheetName !== "habits") return;
      fill(list, d.habits.length ? d.habits.map((x) => h("div", { className: "habit" + (x.done ? " done" : "") },
        h("button", { type: "button", className: "tick", innerHTML: tick, ariaLabel: x.done ? "Untick" : "Tick", onclick: async () => { try { const r = await api(`/api/habits/${x.id}/toggle`, { day: today() }); if (r.done) tap(true); await load(); if (r.done && sheetName === "habits" && !list.querySelector(".habit:not(.done)")) party(true); if (!route.length && onState) onState(); } catch (e) { fail(e); } } }),
        h("div", { className: "grow" }, h("b", { textContent: x.title }), h("span", { textContent: x.streak ? `${x.streak} day${x.streak > 1 ? "s" : ""} in a row` : "Not started yet" })),
        h("div", { className: "wk", title: "The last 7 days" }, x.week.map((y) => h("i", { className: y ? "y" : "" }))),
        (() => { const b = btn("Remove", "sm ghost", async () => { if (b.textContent === "Remove") { b.textContent = "Sure?"; setTimeout(() => (b.textContent = "Remove"), 3000); return; } await api(`/api/habits/${x.id}/delete`, {}); await load(); }); return b; })()))
        : empty("No habits yet", "Add one or two small things you want to do every day."));
    };
    const add = btn("Add", "main", async () => { await api("/api/habits", { title: name.value }); name.value = ""; await load(); });
    name.onkeydown = (e) => { if (e.key === "Enter") add.click(); };
    fill(body, list, h("div", { className: "row nowrap" }, name, add));
    await load();
  });
}

/* Quick note: one thought, saved where it belongs. */
function openNote() {
  openSheet("note", "Quick note", async (body, tools) => {
    tools.append(allApps());
    const text = h("textarea", { className: "field", placeholder: "Type the thought. It's saved as a note you can find later.", style: "min-height:190px" }), where = h("select", { className: "field", ariaLabel: "Where to save it" }, h("option", { textContent: "General" }));
    fill(body, text, h("div", { className: "row nowrap" }, lab("Save in"), where, h("span", { className: "grow" }), btn("Save note", "main", async () => {
      if (!text.value.trim()) return text.focus();
      await api("/api/notes", { project: where.value, text: text.value.trim() }); text.value = ""; toast(`Saved in ${where.value}`, "good"); tap(true);
    })));
    setTimeout(() => text.focus(), 350);
    try { const [s, r] = await Promise.all([api("/api/project-cards?kind=school"), api("/api/project-cards?kind=research")]); for (const p of [...s.projects, ...r.projects]) where.append(h("option", { textContent: p.name })); } catch (e) {}
  });
}

/* Converter */
const UNITS = {
  Length: { mm: 0.001, cm: 0.01, m: 1, km: 1000, inch: 0.0254, foot: 0.3048, yard: 0.9144, mile: 1609.344 },
  Weight: { mg: 1e-6, g: 0.001, kg: 1, oz: 0.028349523, lb: 0.45359237 },
  Volume: { mL: 0.001, L: 1, tsp: 0.00492892, tbsp: 0.0147868, cup: 0.2365882, "fl oz": 0.0295735, gallon: 3.785412 },
  Time: { second: 1, minute: 60, hour: 3600, day: 86400, week: 604800 },
  Data: { byte: 1, KB: 1e3, MB: 1e6, GB: 1e9, TB: 1e12 },
  Temp: { "°C": 0, "°F": 0, K: 0 },
};
function convert(kind, v, from, to) {
  if (kind !== "Temp") return v * UNITS[kind][from] / UNITS[kind][to];
  const c = from === "°C" ? v : from === "°F" ? (v - 32) * 5 / 9 : v - 273.15;
  return to === "°C" ? c : to === "°F" ? c * 9 / 5 + 32 : c + 273.15;
}
function openConvert() {
  openSheet("convert", "Converter", (body, tools) => {
    let kind = store.get("convKind", "Length"); if (!UNITS[kind]) kind = "Length";
    const amount = h("input", { className: "field", type: "number", inputMode: "decimal", value: "1", ariaLabel: "Amount" }), out = h("input", { className: "field", readOnly: true, ariaLabel: "Result" });
    const from = h("select", { className: "field", ariaLabel: "From" }), to = h("select", { className: "field", ariaLabel: "To" });
    const calc = () => { const v = Number(amount.value); if (amount.value === "" || !Number.isFinite(v)) return (out.value = ""); const r = convert(kind, v, from.value, to.value); out.value = Number.isFinite(r) ? String(+r.toPrecision(8)) : ""; };
    const units = () => { const names = Object.keys(UNITS[kind]); for (const sel of [from, to]) fill(sel, names.map((n) => h("option", { textContent: n }))); to.value = names[1]; calc(); };
    amount.oninput = from.onchange = to.onchange = calc;
    tools.append(allApps());
    fill(body, seg(Object.keys(UNITS).map((k) => [k, k]), kind, (v) => { kind = v; store.set("convKind", v); units(); }),
      h("div", { className: "conv" }, amount, h("span", { className: "eqs", textContent: "=" }), out, from, btn("Swap", "sm", async () => { const a = from.value; from.value = to.value; to.value = a; calc(); }), to));
    units();
  });
}

/* Breathe: in for 4, hold for 4, out for 6. */
function openBreathe() {
  openSheet("breathe", "Breathe", (body, tools) => {
    const orb = h("i"), word = h("div", { className: "bigword", textContent: "Tap start and follow the circle" }), count = h("div", { className: "muted", textContent: "In for 4, hold for 4, out for 6" });
    let on = false, n = 0, t = null;
    const step = (phase) => {
      if (!on || sheetName !== "breathe") return;
      const [text, scale, ms] = [["Breathe in", 2.2, 4000], ["Hold", 2.2, 4000], ["Breathe out", 1, 6000]][phase];
      word.textContent = text; orb.style.transitionDuration = ms + "ms"; orb.style.transform = `scale(${scale})`; if (phase === 0) count.textContent = `Breath ${++n}`;
      t = setTimeout(() => step((phase + 1) % 3), ms);
    };
    const b = btn("Start", "main", async () => {
      on = !on; b.textContent = on ? "Stop" : "Start"; clearTimeout(t);
      if (on) { n = 0; step(0); } else { word.textContent = n ? `Nice. ${n} slow breath${n > 1 ? "s" : ""}.` : "Tap start and follow the circle"; orb.style.transitionDuration = "1s"; orb.style.transform = ""; }
    });
    tools.append(allApps());
    fill(body, h("div", { className: "center" }, h("div", { className: "breath" }, orb), word, count, b));
  });
}

/* Focus Sprint: launch a work or rest block from the shared timer. */
function openSprint() {
  openSheet("sprint", "Focus Sprint", (body, tools) => {
    let minutes = 25;
    const choices = h("div", { className: "sprint-choices" });
    const paint = () => fill(choices, [15, 25, 50].map((n) => btn(`${n} min`, n === minutes ? "main" : "", async () => { minutes = n; paint(); })));
    const soundCheck = h("label", { className: "sprint-sound" }, h("input", { type: "checkbox" }), h("span", { textContent: "Play rain sounds while I focus" }));
    const start = btn("Start focus sprint", "main", async () => {
      tm.on = false; tm.total = tm.left = minutes * 60; tm.end = Date.now() + tm.left * 1000; tm.on = true;
      if (soundCheck.firstChild.checked) soundPlay("rain");
      tap(true); toast(`${minutes}-minute sprint started`, "good"); openTimer();
    });
    const rest = btn("Start a 5-minute break", "sm", async () => { tm.on = false; tm.total = tm.left = 5 * 60; tm.end = Date.now() + tm.left * 1000; tm.on = true; toast("Break started", "good"); openTimer(); });
    tools.append(allApps()); paint();
    fill(body, h("div", { className: "sprint-panel" }, h("div", { className: "sprint-orbit", textContent: "FOCUS" }),
      h("h2", { textContent: "One thing at a time." }), h("p", { className: "muted", textContent: "Choose a block, settle in, and let the timer hold the time for you." }),
      choices, soundCheck, h("div", { className: "row" }, start, rest)));
  });
}

/* Daily Journal: private local entries, organized by date on this device. */
function openJournal() {
  openSheet("journal", "Daily Journal", (body, tools) => {
    tools.append(allApps());
    const key = "journalEntries", date = h("input", { className: "field", type: "date", value: today(), ariaLabel: "Journal date" });
    const mood = h("select", { className: "field", ariaLabel: "How are you feeling?" }, ...[["", "Choose a mood (optional)"], ["bright", "Bright"], ["steady", "Steady"], ["tired", "Tired"], ["stretched", "Stretched"], ["curious", "Curious"]].map(([v, label]) => h("option", { value: v, textContent: label })));
    const text = h("textarea", { className: "field journal-paper", placeholder: "What stood out today? What do you want to remember?", maxLength: 5000 });
    const status = h("span", { className: "muted small" });
    const entries = () => { try { return JSON.parse(store.get(key, "{}")); } catch (e) { return {}; } };
    const load = () => { const entry = entries()[date.value] || {}; text.value = entry.text || ""; mood.value = entry.mood || ""; status.textContent = entry.text ? `Saved for ${date.value}` : "No entry for this day yet"; };
    date.onchange = load;
    const save = btn("Save entry", "main", async () => {
      if (!date.value) return date.focus();
      const all = entries(); all[date.value] = { text: text.value, mood: mood.value, updated: Date.now() };
      store.set(key, JSON.stringify(all)); status.textContent = `Saved for ${date.value}`; tap(true); toast("Journal entry saved", "good"); history();
    });
    const recent = h("div", { className: "journal-history" });
    const history = () => {
      const all = entries(), days = Object.keys(all).filter((d) => all[d]?.text?.trim()).sort().reverse().slice(0, 7);
      fill(recent, h("div", { className: "lab", textContent: "Recent entries" }), days.length ? days.map((d) => h("button", { type: "button", className: "journal-entry", onclick: () => { date.value = d; load(); } }, h("b", { textContent: d }), h("span", { textContent: `${all[d].mood ? `${all[d].mood} · ` : ""}${all[d].text.slice(0, 90)}` }))) : h("p", { className: "muted small", textContent: "Your saved days will show up here." }));
    };
    fill(body, h("div", { className: "journal-layout" }, h("div", { className: "journal-editor" }, h("div", { className: "row" }, date, mood), text, h("div", { className: "row" }, status, h("span", { className: "grow" }), save)), recent));
    load(); history();
  }, { full: true });
}

/* Flashcards: lightweight personal decks stored locally and practiced at your pace. */
function openFlashcards() {
  openSheet("flashcards", "Flashcards", (body, tools) => {
    tools.append(allApps());
    const key = "personalFlashcards", read = () => { try { const v = JSON.parse(store.get(key, "[]")); return Array.isArray(v) ? v : []; } catch (e) { return []; } };
    let cards = read(), deck = [...cards], index = 0, revealed = false, known = 0;
    const front = h("input", { className: "field", placeholder: "Front: a question or term", maxLength: 180 });
    const back = h("textarea", { className: "field", placeholder: "Back: the answer or explanation", maxLength: 1000 });
    const stage = h("div", { className: "flash-stage" }), progress = h("div", { className: "muted small" });
    const updateDeck = () => { cards = read(); deck = [...cards]; index = 0; revealed = false; known = 0; paintCard(); };
    const paintCard = () => {
      progress.textContent = deck.length ? `Card ${Math.min(index + 1, deck.length)} of ${deck.length} · ${known} known this round` : "No cards in this round";
      if (!deck.length) return fill(stage, empty(cards.length ? "Round complete" : "Your deck is empty", cards.length ? `You knew ${known} of ${cards.length} cards this round. Shuffle to practice again.` : "Add a card below to start your deck."));
      const card = deck[index];
      fill(stage, h("button", { type: "button", className: "flash-card" + (revealed ? " revealed" : ""), onclick: () => { revealed = !revealed; paintCard(); } },
        h("small", { textContent: revealed ? "ANSWER · TAP TO FLIP BACK" : "QUESTION · TAP TO REVEAL" }), h("b", { textContent: revealed ? card.back : card.front })));
      const actions = h("div", { className: "row flash-actions" }, btn("Shuffle", "sm ghost", async () => { deck.sort(() => Math.random() - .5); index = 0; revealed = false; paintCard(); }),
        revealed ? btn("Practice again", "sm", async () => advance(false)) : null,
        revealed ? btn("I know this", "main", async () => advance(true)) : null,
        (() => { const remove = btn("Remove card", "sm ghost", async () => { cards.splice(cards.indexOf(card), 1); store.set(key, JSON.stringify(cards)); updateDeck(); }); return remove; })());
      stage.append(actions);
    };
    const advance = (didKnow) => {
      const card = deck[index]; if (!card) return;
      if (didKnow) known++; deck.splice(index, 1); if (!didKnow) deck.push(card);
      if (index >= deck.length) index = 0; revealed = false; paintCard();
    };
    const add = btn("Add flashcard", "main", async () => {
      const a = front.value.trim(), b = back.value.trim(); if (!a || !b) return toast("Add both sides of the card first");
      cards.push({ id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, front: a, back: b }); store.set(key, JSON.stringify(cards)); front.value = ""; back.value = ""; updateDeck(); tap(true); front.focus();
    });
    front.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); back.focus(); } };
    fill(body, progress, stage, h("div", { className: "card flat flash-add" }, h("div", { className: "lab", textContent: "Build your deck" }), front, back, add));
    paintCard();
  }, { full: true });
}

/* Video Portal: a local watch queue with privacy-enhanced YouTube embeds. */
function openVideoPortal() {
  openSheet("videos", "Video Portal", (body, tools) => {
    tools.append(allApps());
    const key = "videoPortalQueue", read = () => { try { const q = JSON.parse(store.get(key, "[]")); return Array.isArray(q) ? q : []; } catch (e) { return []; } };
    let queue = read(), active = null;
    const address = h("input", { className: "field", placeholder: "Paste a YouTube video or playlist link", inputMode: "url", ariaLabel: "YouTube video or playlist URL" });
    const label = h("input", { className: "field", placeholder: "Give it a name (optional)", maxLength: 80, ariaLabel: "Video name" });
    const player = h("div", { className: "video-player" }, h("div", { className: "video-empty" }, h("span", { textContent: "▶" }), h("b", { textContent: "Your little theater" }), h("span", { textContent: "Pick a mood or add a video to begin." })));
    const list = h("div", { className: "video-queue" });
    const save = () => store.set(key, JSON.stringify(queue));
    const openItem = (item) => {
      active = item;
      const src = item.kind === "playlist"
        ? `https://www.youtube-nocookie.com/embed/videoseries?list=${encodeURIComponent(item.id)}&playsinline=1&rel=0`
        : `https://www.youtube-nocookie.com/embed/${encodeURIComponent(item.id)}?playsinline=1&rel=0`;
      const frame = h("iframe", { className: "video-frame", src, title: item.title || "YouTube video", allow: "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share", allowFullScreen: true, referrerPolicy: "strict-origin-when-cross-origin" });
      fill(player, frame, h("div", { className: "video-now", textContent: `${item.kind === "playlist" ? "PLAYLIST" : "NOW PLAYING"} · ${item.title}` })); paint();
    };
    const paint = () => {
      fill(list, h("div", { className: "row" }, h("b", { className: "grow", textContent: `Your queue · ${queue.length}` }),
        queue.length > 1 ? btn("Shuffle", "sm ghost", async () => { for (let i = queue.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [queue[i], queue[j]] = [queue[j], queue[i]]; } save(); paint(); if (queue[0]) openItem(queue[0]); }) : null,
        queue.length ? btn("Clear", "sm ghost", async () => { queue = []; active = null; save(); fill(player, h("div", { className: "video-empty" }, h("span", { textContent: "▶" }), h("b", { textContent: "Your little theater" }), h("span", { textContent: "Pick a mood or add a video to begin." }))); paint(); }) : null),
        queue.length ? queue.map((item) => h("div", { className: "video-queue-row" + (active && active.id === item.id && active.kind === item.kind ? " playing" : "") },
          h("button", { type: "button", className: "video-queue-play", onclick: () => openItem(item) }, h("span", { className: "video-play-icon", textContent: "▶" }), h("span", {}, h("b", { textContent: item.title }), h("small", { textContent: item.kind === "playlist" ? "YouTube playlist" : "YouTube video" }))),
          btn("Remove", "sm ghost", async () => { queue = queue.filter((x) => x !== item); save(); if (active === item) { active = null; fill(player, h("div", { className: "video-empty" }, h("span", { textContent: "▶" }), h("b", { textContent: "Your little theater" }), h("span", { textContent: "Pick a mood or add a video to begin." }))); } paint(); })))
          : h("div", { className: "muted small", textContent: "Your saved videos and playlists will live here." }));
    };
    const add = btn("Add to queue", "main", async () => {
      let url; try { url = new URL(address.value.trim()); } catch (e) { toast("Paste a full YouTube link first"); address.focus(); return; }
      const host = url.hostname.toLowerCase(), allowed = ["youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com"];
      if (url.protocol !== "https:" || !allowed.includes(host)) return toast("Use a YouTube video or playlist link");
      const video = host === "youtu.be" ? url.pathname.split("/").filter(Boolean)[0] : url.searchParams.get("v") || url.pathname.match(/^\/(?:embed|shorts|live)\/([^/?]+)/)?.[1];
      const playlist = url.searchParams.get("list");
      const kind = video && /^[A-Za-z0-9_-]{11}$/.test(video) ? "video" : !video && playlist && /^[A-Za-z0-9_-]{10,80}$/.test(playlist) ? "playlist" : "";
      const id = kind === "video" ? video : kind === "playlist" ? playlist : "";
      if (!kind) return toast("That link needs a valid video or playlist ID");
      const item = { kind, id, title: label.value.trim() || (kind === "playlist" ? `Playlist ${id.slice(0, 8)}` : `Video ${id}`) };
      if (queue.some((x) => x.kind === kind && x.id === id)) return toast("That one's already in your queue");
      queue.push(item); save(); address.value = ""; label.value = ""; paint(); openItem(item); tap(true);
    });
    address.onkeydown = (e) => { if (e.key === "Enter") add.click(); };
    const moods = [["Study", "lofi study with me"], ["Space out", "space ambient visuals"], ["Cozy", "cozy rainy cabin ambience"], ["Go weird", "surreal experimental short film"]];
    const moodButtons = moods.map(([name, query]) => btn(name, "sm", async () => window.open(`https://www.youtube.com/results?search_query=${encodeURIComponent(query)}`, "_blank", "noopener,noreferrer")));
    fill(body, h("div", { className: "video-portal" },
      h("div", { className: "video-hero" }, h("div", {}, h("span", { className: "lab", textContent: "MOOD-BASED VIDEO EXPLORER" }), h("h2", { textContent: "Pick a portal. Find a rabbit hole." }), h("p", { className: "muted", textContent: "Choose a vibe to search YouTube, then paste any video or playlist link here to build your own watch queue." })), h("div", { className: "video-vortex", textContent: "▶" })),
      h("div", { className: "video-moods" }, moodButtons),
      h("div", { className: "video-add" }, address, label, add),
      h("div", { className: "video-layout" }, h("div", { className: "video-main" }, player), list),
      h("p", { className: "muted small video-privacy", textContent: "Videos play in YouTube’s privacy-enhanced embedded player. Your queue is saved only in this browser. Some videos may not allow embedding." })));
    paint();
  }, { full: true });
}

/* Star Forge: tap a sky to build a small, locally saved constellation. */
function openStarForge() {
  openSheet("stars", "Star Forge", (body, tools) => {
    tools.append(allApps());
    const key = "starForgeMap", names = ["Little Comet", "Blueberry", "Moon Kite", "The Wanderer", "Pi Star", "Quiet Fox", "North Window", "Dream Engine", "Soft Signal", "Tiny Giant"];
    let stars = []; try { const v = JSON.parse(store.get(key, "[]")); if (Array.isArray(v)) stars = v.filter((s) => Number.isFinite(s.x) && Number.isFinite(s.y) && typeof s.name === "string").slice(0, 30); } catch (e) {}
    let clearArmed = false;
    const stage = h("div", { className: "star-forge-sky", role: "group", tabIndex: 0, ariaLabel: "Interactive star map. Tap the sky to place a star." });
    const count = h("span", { className: "muted small" });
    const clear = btn("Clear map", "sm ghost", async () => { if (!clearArmed) { clearArmed = true; clear.textContent = "Tap again to clear"; setTimeout(() => { clearArmed = false; clear.textContent = "Clear map"; }, 3500); return; } stars = []; store.set(key, "[]"); clearArmed = false; clear.textContent = "Clear map"; paint(); });
    const paint = () => {
      count.textContent = `${stars.length} star${stars.length === 1 ? "" : "s"} · ${30 - stars.length} places left`;
      const lines = h("svg", { className: "star-lines", viewBox: "0 0 1000 500", preserveAspectRatio: "none", ariaHidden: "true" });
      for (let i = 1; i < stars.length; i++) lines.append(h("line", { x1: stars[i - 1].x * 10, y1: stars[i - 1].y * 5, x2: stars[i].x * 10, y2: stars[i].y * 5 }));
      stage.replaceChildren(lines, ...stars.map((star) => {
        const dot = btn("✦", "star-node", async () => { dot.classList.remove("spark"); void dot.offsetWidth; dot.classList.add("spark"); });
        dot.addEventListener("click", (e) => e.stopPropagation());
        dot.style.left = `${star.x}%`; dot.style.top = `${star.y}%`; dot.style.setProperty("--star-hue", `hsl(${star.hue || 265}deg 100% 75%)`); dot.setAttribute("aria-label", star.name); dot.title = star.name;
        const point = h("div", { className: "star-point", style: `left:${star.x}%;top:${star.y}%` }, dot, h("span", { textContent: star.name }));
        point.addEventListener("click", (e) => e.stopPropagation()); return point;
      }));
    };
    const placeStar = (x, y) => {
      if (stars.length >= 30) return toast("This sky is full. Clear it to start a fresh map.");
      x = Math.max(3, Math.min(97, x)); y = Math.max(6, Math.min(94, y));
      const taken = new Set(stars.map((s) => s.name)), name = names.find((n) => !taken.has(n)) || `Star ${stars.length + 1}`;
      stars.push({ x, y, name, hue: 225 + Math.floor(Math.random() * 100) }); store.set(key, JSON.stringify(stars)); tap(false); paint();
    };
    stage.onclick = (e) => { const b = stage.getBoundingClientRect(); placeStar((e.clientX - b.left) / b.width * 100, (e.clientY - b.top) / b.height * 100); };
    stage.onkeydown = (e) => { if (e.target === stage && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); placeStar(35 + Math.random() * 30, 35 + Math.random() * 30); } };
    fill(body, h("div", { className: "star-forge" }, h("div", { className: "row" }, h("div", { className: "grow" }, lab("MAKE A SMALL UNIVERSE"), h("p", { className: "muted small", textContent: "Tap anywhere in the sky. Every star and its place will be here when you return." })), count, clear), stage,
      h("div", { className: "muted small", textContent: "Tap a star to make it sparkle. Your constellation is saved on this device." })));
    paint();
  }, { full: true });
}

/* Pick for me */
function openPick() {
  openSheet("pick", "Pick for me", (body, tools) => {
    const out = h("div", { className: "result", textContent: "?" });
    const say = (t, small) => { out.className = "result" + (small ? " small" : ""); void out.offsetWidth; out.classList.add("roll"); out.textContent = t; tap(true); };
    const list = h("textarea", { className: "field", placeholder: "Your own choices, one per line. Like: pizza, tacos, pasta", value: store.get("picks", "") });
    tools.append(allApps());
    fill(body, out, h("div", { className: "row nowrap" }, btn("Flip a coin", "main grow", async () => say(Math.random() < 0.5 ? "Heads" : "Tails")), btn("Roll a die", "main grow", async () => say(String(1 + Math.floor(Math.random() * 6)))), btn("1 to 100", "main grow", async () => say(String(1 + Math.floor(Math.random() * 100))))),
      list, btn("Pick one from my list", "", async () => { const c = list.value.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean); store.set("picks", list.value); if (c.length < 2) return toast("Type at least two choices first"); say(c[Math.floor(Math.random() * c.length)], true); }));
  });
}

/* ---------- start ---------- */
refresh().then(() => { if (route[0] === undefined || route[0] === "office") render(); });
setInterval(refresh, 6000);
render();
