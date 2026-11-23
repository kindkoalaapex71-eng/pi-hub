/* Pi Hub - plus: School pages (your Canvas, schedule docs and class pages, read by the hub), the Graph app,
   the on-screen keyboard, confetti and the assistant's banner. Loads after hub-realms.js and before hub-x.js. */

/* =====================================================  SCHOOL PAGES  ===================================================== */
const SP = "School pages";                                   // the place in School where everything it found lives
const SP_KIND = { canvas: "Canvas", doc: "Google doc", page: "Web page" };
const spDate = (t) => new Date(t * 1000).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
const spTime = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const spChecking = (list) => list.some((s) => s.status === "checking");
const spSummary = (list) => { const n = (k) => list.reduce((a, s) => a + ((s.counts || {})[k] || 0), 0); return [[n("assignment"), "to do"], [n("announcement"), "announcements"], [n("doc") + n("page"), "docs and pages"]].filter((x) => x[0]).map((x) => x.join(" ")).join(" · "); };

function foundLine(d) {
  const n = dueDays(d);
  return h("div", { className: "line found" + (d.late ? " late" : "") + (d.done ? " done" : ""), onclick: () => openFound(d.id), title: "Open it" },
    h("div", { className: "days", style: d.late ? "color:var(--bad)" : n <= 1 && !d.done ? "color:var(--acc)" : "" }, d.done ? "✓" : d.due ? String(Math.abs(n)) : "–",
      h("small", { textContent: d.done ? "HANDED IN" : !d.due ? "NO DATE" : d.late ? (n < 0 ? "DAYS LATE" : "LATE") : n === 0 ? "TODAY" : n === 1 ? "DAY" : "DAYS" })),
    h("div", { className: "t" }, h("b", { textContent: d.title }),
      h("span", { textContent: [d.course || (d.kind === "event" ? "School date" : "School work"), d.due ? `${spDate(d.due)}, ${spTime(d.due)}` : null].filter(Boolean).join(" · ") })),
    h("span", { className: "from", textContent: "›" }));
}

function openFound(id) {
  openSheet("found", "…", async (body) => {
    const it = await api(`/api/school/items/${id}`);
    $("sheetTitle").textContent = it.title;
    fill(body, h("div", { className: "row" }, it.course ? tag(it.course, "acc") : null, tag({ assignment: "School work", announcement: "Announcement", event: "Date", doc: "Doc", page: "Page" }[it.kind] || it.kind),
        it.due ? tag((it.kind === "announcement" ? "Posted " : it.kind === "assignment" ? "Due " : "") + `${spDate(it.due)}, ${spTime(it.due)}`) : null, it.done ? tag("Handed in", "ok") : null),
      it.text ? h("div", { className: "card pre foundtext", textContent: it.text }) : empty("No words on this one", "Only its title and date were posted."),
      h("div", { className: "row" }, it.text ? btn("Reading mode", "sm", async () => openReader([{ title: it.title, text: it.text }], 0)) : null,
        h("span", { className: "muted addr", textContent: it.url || "" })));
  });
}

async function spLoad() { return api("/api/school/pages"); }

/* The card on the School front page. */
function spCard(view, reload) {
  const list = view.sources, busy = spChecking(list), bad = list.filter((s) => s.status === "error");
  if (!list.length) return h("button", { type: "button", className: "card pick spcard new2", onclick: () => go("school", SP, "pages") },
    h("h2", { textContent: "Connect your school pages" }), h("div", { className: "last", textContent: "Add your Canvas or a schedule doc once. It finds every class, what's due and the linked docs by itself." }), h("div", { className: "row tight" }, tag("Set it up", "acc")));
  const last = Math.max(...list.map((s) => s.checked || 0)), work = view.work || { total: 0, done: 0 }, pct = work.total ? work.done / work.total : 0, C = 2 * Math.PI * 44;
  const handed = work.total ? h("div", { className: "oring" }, h("div", { className: "rsvg", innerHTML: `<svg viewBox="0 0 110 110"><circle cx="55" cy="55" r="44" class="bg"/><circle cx="55" cy="55" r="44" class="fg" style="stroke:var(--acc);stroke-dasharray:${C};stroke-dashoffset:${C * (1 - pct)}"/></svg>` }, h("b", { textContent: Math.round(pct * 100) + "%" })),
    h("div", { className: "rl" }, h("div", { className: "big" }, String(work.done), h("small", { textContent: "/" + work.total })), h("span", { className: "k", textContent: "Handed in" }))) : null;
  return h("div", { className: "card spcard" },
    h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: SP }), busy ? h("span", { className: "row tight muted" }, h("span", { className: "dot live", style: "color:var(--acc)" }), "Reading your pages…") : h("span", { className: "muted", textContent: last ? `Checked ${ago(last)}` : "Not checked yet" })),
    h("div", { className: "row nowrap" }, h("div", { className: "last grow", textContent: spSummary(list) || (busy ? "First look. This takes about a minute." : "Nothing found yet.") }), handed),
    bad.length ? h("div", { className: "warnline", textContent: bad[0].error }) : null,
    h("div", { className: "row" }, btn("Open", "sm main", async () => go("school", SP)), btn("Check now", "sm", async () => { await api("/api/school/pages/all/check", {}); reload(); }),
      list.map((s) => tag(s.title || SP_KIND[s.kind], s.status === "error" ? "bad" : ""))));
}

const schoolBefore = VIEWS.school;
VIEWS.school = async (r, show) => {
  const [, cls, page = "due", arg] = r, live = here();
  if (cls && cls !== SP) return schoolBefore(r, show);

  if (!cls) {                                                 // the School front page: your own deadlines and the found work in one list
    const list = scroll(), grid = h("div", { className: "grid two" }), slot = h("div", { className: "spslot" });
    const dueChip = h("span", { className: "countchip calm", hidden: true }), shim = (n, hgt) => Array.from({ length: n }, () => h("div", { className: "skel", style: `height:${hgt}px;flex:none` }));
    show(cols("430px 1fr", col(h("div", { className: "row nowrap needhead" }, h("h1", { className: "grow", textContent: "Coming up" }), dueChip), list), col(h("h1", { textContent: "Classes" }), scroll(slot, grid))));
    fill(list, shim(3, 68)); fill(slot, shim(1, 120));
    let asked = false;
    const load = async () => {
      const [d, c, sp] = await Promise.all([api("/api/deadlines"), api("/api/project-cards?kind=school"), spLoad().catch(() => ({ sources: [], coming_up: [] }))]); if (!live()) return;
      const all = [...d.deadlines.map((x) => [x.due, dueLine(x, load, true)]), ...sp.coming_up.map((x) => [x.due, foundLine(x)])].sort((a, b) => a[0] - b[0]).map((x) => x[1]);
      const late = d.deadlines.filter((x) => x.late).length + sp.coming_up.filter((x) => x.late).length;
      dueChip.hidden = false; dueChip.textContent = all.length ? `${all.length} due${late ? ` · ${late} late` : ""}` : "all clear"; dueChip.classList.toggle("calm", !late);
      fill(list, all.length ? all : empty("Nothing due", sp.sources.length ? "Nothing is due in the next two weeks." : c.projects.length ? "Open a class and add what's due, or connect your school pages." : "Add your first class, or connect your school pages."));
      fill(slot, spCard(sp, load));
      fill(grid, c.projects.map((p) => pickCard(p.name, () => go("school", p.name), h("div", { className: "last", textContent: p.next ? `Next: ${p.next.title}` : p.last_kind === "photo" ? "Last added: a photo" : (p.last || "No notes yet") }),
        h("div", { className: "row tight" }, p.next ? tag(dueWords(p.next), p.next.late ? "bad" : "acc") : tag("nothing due"), tag(`${p.notes} note${p.notes === 1 ? "" : "s"}`)))), newCard("class", () => newProject("school", "school", "class").catch(fail)));
      if (!asked && sp.sources.length) { asked = true; api("/api/school/pages/all/check?stale=1", {}).then((x) => x.started.length && load()).catch(() => {}); }   // opening School refreshes anything older than 3 hours
      if (spChecking(sp.sources)) every(2500, load); else { clearInterval(ticker); ticker = null; }
    };
    return load();
  }

  const view = await spLoad(); if (!live()) return;
  const none = !view.sources.length, tab = none ? "pages" : page === "item" ? "docs" : page;
  setTabs(SP, [["due", "Due"], ["news", "Announcements"], ["docs", "Docs and pages"], ["ask", "Ask"], ["pages", "Pages"]], tab, ["school", SP]);
  if (page === "item" && arg) openFound(arg);

  if (tab === "pages") {
    const link = h("input", { className: "field grow", placeholder: "Paste a link: Canvas, a Google Doc, a class page", autocomplete: "off", inputMode: "url" }), found = h("div", { className: "col", style: "gap:8px" }), list = scroll();
    const paint = (v) => {
      fill(list, v.sources.length ? v.sources.map((s) => h("div", { className: "card" + (s.status === "error" ? " warn" : "") },
        h("div", { className: "row nowrap" }, h("h2", { className: "grow", textContent: s.title || s.url }), tag(SP_KIND[s.kind] || "Page", "acc")),
        h("div", { className: "muted addr", textContent: s.url }),
        s.status === "checking" ? h("div", { className: "row tight" }, h("span", { className: "dot live", style: "color:var(--acc)" }), "Reading it and everything it links to…")
          : s.status === "error" ? h("div", { className: "warnline", textContent: s.error })
          : h("div", { className: "last", textContent: `${spSummary([s]) || "Nothing found on it"} · checked ${ago(s.checked)}` }),
        s.note && s.status !== "checking" ? h("div", { className: "muted small pre", textContent: s.note }) : null,
        h("div", { className: "row" }, btn("Check now", "sm", async () => { await api(`/api/school/pages/${s.id}/check`, {}); load(); }),
          btn("Remove", "sm ghost", async (b) => { if (b.dataset.sure) { await api(`/api/school/pages/${s.id}/delete`, {}); toast("Removed", "good"); return load(); } b.dataset.sure = "1"; b.textContent = "Tap again to remove"; }))))
        : empty("No pages yet", "Add your Canvas first. One link is enough: it finds your classes, what's due, announcements and the docs your teachers link to."));
      if (spChecking(v.sources)) every(2500, load); else { clearInterval(ticker); ticker = null; }
    };
    const load = async () => { const v = await spLoad(); if (live()) paint(v); };
    const add = async (url) => { await api("/api/school/pages", { url }); link.value = ""; toast("Added. Reading it now…", "good"); fill(found); load(); };
    const addBtn = btn("Add", "main", async () => { if (!link.value.trim()) return toast("Paste the link first", "bad"); await add(link.value.trim()); });
    link.onkeydown = (e) => { if (e.key === "Enter") addBtn.click(); };
    const finder = btn("Find them for me", "", async () => {
      const t = (await api("/api/school/find")).tabs; if (!live()) return;
      fill(found, t.length ? [lab("Open in Chrome on your PC right now"), t.map((x) => h("div", { className: "line" }, h("div", { className: "t" }, h("b", { textContent: x.title || x.host }), h("span", { textContent: x.host })), btn("Add", "sm main", async () => add(x.url))))]
        : h("div", { className: "muted", textContent: "No Canvas or Google Docs tabs are open in Chrome on the PC. Open your Canvas there and tap again, or paste a link." }));
    });
    show(cols("430px 1fr", col(h("div", { className: "card" }, lab("Add a page"), h("div", { className: "row nowrap" }, link, addBtn), finder, found),
      h("div", { className: "card quiet" }, lab("How it reads"), h("div", { className: "muted", textContent: "Chrome on your PC opens each page with the sign-in it already has. Nothing is clicked, typed or handed in, and no school password is saved. A copy of what it finds stays on this Pi." }))), col(list)));
    return paint(view);
  }

  if (tab === "ask") {
    const q = h("input", { className: "field grow", placeholder: "e.g. What's due this week? When is the unit test?", autocomplete: "off" }), out = scroll();
    const ask = btn("Ask", "main", async () => { const text = q.value.trim(); if (!text) return toast("Type your question first", "bad");
      fill(out, h("div", { className: "card" }, h("div", { className: "row" }, h("span", { className: "dot live", style: "color:var(--acc)" }), "Looking through your school pages…")));
      const a = await api("/api/school/ask", { text }); if (!live()) return;
      fill(out, h("div", { className: "card accent pop" }, lab(text), h("div", { className: "answer pre", textContent: a.answer }), a.used ? h("span", { className: "muted", textContent: `From the due list and ${a.used} saved page${a.used > 1 ? "s" : ""}` }) : null)); });
    q.onkeydown = (e) => { if (e.key === "Enter") ask.click(); };
    show(h("div", { className: "row nowrap" }, q, ask), h("div", { className: "row" }, ["What's due this week?", "What did my teachers announce?", "What's on the schedule tomorrow?"].map((t) => h("button", { type: "button", className: "tag pickq", textContent: t, onclick: () => { q.value = t; ask.click(); } }))), out);
    return fill(out, empty("Ask your school pages", "Answers come from what was read off your Canvas and docs, so it knows your real dates."));
  }

  const list = scroll();
  show(list);
  if (tab === "due") {
    const all = (await api("/api/school/items?kind=assignment")).items, dates = (await api("/api/school/items?kind=event")).items.filter((x) => x.due && x.due > Date.now() / 1000 - 86400); if (!live()) return;
    const now = Date.now() / 1000, open = all.filter((x) => !x.done).map((x) => ({ ...x, late: !!x.due && x.due < now })), done = all.filter((x) => x.done).slice(0, 8);
    return fill(list, open.length ? open.map(foundLine) : empty("Nothing to hand in", "Canvas has no upcoming work that isn't handed in."), dates.length ? lab("Dates") : null, dates.map(foundLine), done.length ? lab("Handed in") : null, done.map(foundLine));
  }
  const kinds = tab === "news" ? ["announcement"] : ["doc", "page"], rows = [];
  for (const k of kinds) rows.push(...(await api(`/api/school/items?kind=${k}`)).items);
  if (!live()) return;
  if (!rows.length) return fill(list, tab === "news" ? empty("No announcements", "Nothing was posted in the last two weeks.") : empty("No docs or pages yet", "When a class links a schedule doc, a syllabus or a page, it shows up here."));
  fill(list, h("div", { className: "grid two" }, rows.map((x) => pickCard(x.title, () => openFound(x.id), h("div", { className: "last", textContent: x.snippet || "No words, only a title" }),
    h("div", { className: "row tight" }, x.course ? tag(x.course, "acc") : null, tab === "news" ? tag(ago(x.due)) : tag(x.kind === "doc" ? "Doc" : "Page"))))));
};

/* =====================================================  GRAPH (JSXGraph)  ===================================================== */
const GRAPH_INK = ["#ff7a59", "#22d3ee", "#a78bfa", "#2ee6a0"];
function openGraph() {
  openSheet("graph", "Graph", async (body) => {
    const fns = store.get("graphFns", null) || ["x^2 - 3", "sin(x)", "", ""], box = h("div", { id: "jxg", className: "jxgbox graphbox" }), readout = h("div", { className: "muted graphread", textContent: "Drag the dot along the first curve. Pinch or scroll to zoom, drag to move." });
    const fields = fns.map((f, i) => h("input", { className: "field grow", value: f, placeholder: i ? "another one (optional)" : "e.g. x^2 - 3", autocomplete: "off", spellcheck: false }));
    fill(body, cols("330px 1fr", col(lab("y ="), fields.map((f, i) => h("div", { className: "row nowrap" }, h("i", { className: "inkdot", style: `background:${GRAPH_INK[i]}` }), f)),
      h("div", { className: "row" }, ["x^2", "sin(x)", "2x + 1", "sqrt(x)", "1/x", "abs(x)"].map((t) => h("button", { type: "button", className: "tag pickq", textContent: t, onclick: () => { const free = fields.find((f) => !f.value.trim()) || fields[0]; free.value = t; draw(); } }))),
      h("div", { className: "row" }, btn("Reset view", "sm", async () => { board.setBoundingBox([-8, 6, 8, -6]); }), btn("Clear", "sm ghost", async () => { fields.forEach((f) => (f.value = "")); draw(); })), readout), box));
    $("sheetBody").style.padding = "4px 20px 16px";
    await Promise.all([loadCss("vendor/jsxgraph/jsxgraph.css"), loadLib("vendor/jsxgraph/jsxgraphcore.js")]);
    const board = JXG.JSXGraph.initBoard("jxg", { boundingbox: [-8, 6, 8, -6], axis: true, showCopyright: false, showNavigation: false, keepAspectRatio: false,
      pan: { enabled: true, needTwoFingers: false, needShift: false }, zoom: { wheel: true, pinch: true, needShift: false, factorX: 1.2, factorY: 1.2 } });
    let drawn = [];
    const draw = () => {
      board.suspendUpdate(); drawn.forEach((o) => board.removeObject(o)); drawn = []; let first = null;
      fields.forEach((f, i) => { const text = f.value.trim().replace(/(\d)\s*([a-z(])/gi, "$1*$2"); f.classList.remove("badfield"); if (!text) return;
        try { const fn = board.jc.snippet(text, true, "x", true); fn(1); const g = board.create("functiongraph", [fn], { strokeColor: GRAPH_INK[i], strokeWidth: 4, highlight: false }); drawn.push(g); first = first || g; }
        catch (e) { f.classList.add("badfield"); } });
      if (first) { const p = board.create("glider", [1, 0, first], { name: "", size: 7, fillColor: "#fff", strokeColor: GRAPH_INK[fields.findIndex((f) => f.value.trim())], strokeWidth: 3 }); drawn.push(p);
        const say = () => (readout.textContent = `x = ${p.X().toFixed(2)}   y = ${p.Y().toFixed(2)}`); p.on("drag", say); say(); }
      else readout.textContent = "Type something after y = to draw it.";
      board.unsuspendUpdate(); store.set("graphFns", fields.map((f) => f.value));
    };
    fields.forEach((f) => { f.onchange = draw; f.onkeydown = (e) => { if (e.key === "Enter") draw(); }; });
    draw();
  }, { full: true });
}
const cssLoaded = {};
const loadCss = (href) => cssLoaded[href] || (cssLoaded[href] = new Promise((ok) => { const l = h("link", { rel: "stylesheet", href }); l.onload = l.onerror = ok; document.head.append(l); }));

/* =====================================================  CONFETTI (canvas-confetti)  ===================================================== */
function party(big) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  loadLib("vendor/canvas-confetti/confetti.browser.js").then(() => {
    const colors = ["#ff7a59", "#2ee6a0", "#22d3ee", "#fbbf24", "#a78bfa", "#ffffff"];
    confetti({ particleCount: big ? 150 : 70, spread: big ? 100 : 70, startVelocity: big ? 48 : 36, origin: { y: 0.72 }, colors, scalar: 1.1, zIndex: 90 });
  }).catch(() => {});
}
document.addEventListener("click", (e) => { const b = e.target.closest && e.target.closest(".rates .btn"); if (b && /easy/i.test(b.textContent)) party(); }, true);   // an Easy card deserves it

/* =====================================================  ON-SCREEN KEYBOARD (simple-keyboard)  ===================================================== */
const kb = { on: () => store.get("kb", matchMedia("(pointer: coarse)").matches ? "1" : "0") === "1", box: null, lib: null, el: null, hideT: 0 };
const kbTypes = /^(text|search|url|email|tel|number|password|)$/;
const kbWants = (el) => el && !el.readOnly && !el.disabled && ((el.tagName === "INPUT" && kbTypes.test(el.getAttribute("type") || "")) || el.tagName === "TEXTAREA");
function kbSet(el, value) {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, el.maxLength > 0 ? value.slice(0, el.maxLength) : value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}
async function kbShow(el) {
  clearTimeout(kb.hideT); kb.el = el;
  if (!kb.box) {
    kb.box = h("div", { id: "kb" }, h("div", { className: "simple-keyboard" }));
    kb.box.addEventListener("pointerdown", (e) => e.preventDefault());            // keep the typing spot where it is
    kb.box.addEventListener("mousedown", (e) => e.preventDefault());
    $("stage").append(kb.box);
    await Promise.all([loadCss("vendor/simple-keyboard/index.css"), loadLib("vendor/simple-keyboard/index.js")]);
    const rows = (a, b, c) => [a, b, c, "{alt} {space} . {hide}"];
    kb.lib = new window.SimpleKeyboard.default({
      layout: { default: rows("q w e r t y u i o p {bksp}", "a s d f g h j k l {enter}", "{shift} z x c v b n m , ? {shift}"),
        shift: rows("Q W E R T Y U I O P {bksp}", "A S D F G H J K L {enter}", "{shift} Z X C V B N M ! ' {shift}"),
        alt: rows("1 2 3 4 5 6 7 8 9 0 {bksp}", "@ # $ % & * - + = {enter}", "( ) / : ; \" ' ^ _ ~ [ ]") },
      display: { "{bksp}": "⌫", "{enter}": "Enter", "{shift}": "⇧", "{space}": "space", "{alt}": "123", "{hide}": "Hide" },
      layoutName: "default", mergeDisplay: true,
      onChange: (v) => { if (kb.el) kbSet(kb.el, v); },
      onKeyPress: (k) => {
        const name = kb.lib.options.layoutName;
        if (k === "{shift}") return kb.lib.setOptions({ layoutName: name === "shift" ? "default" : "shift" });
        if (k === "{alt}") return kb.lib.setOptions({ layoutName: name === "alt" ? "default" : "alt" });
        if (k === "{hide}") return kbHide(true);
        if (k === "{enter}" && kb.el) {
          if (kb.el.tagName === "TEXTAREA") { kb.lib.setInput(kb.el.value + "\n"); return kbSet(kb.el, kb.el.value + "\n"); }
          kb.el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", bubbles: true, cancelable: true }));
          return setTimeout(() => { if (kb.el && kb.lib) kb.lib.setInput(kb.el.value); }, 60);
        }
        if (name === "shift" && k.length === 1) kb.lib.setOptions({ layoutName: "default" });      // one capital, then back
      },
    });
  }
  if (kb.el !== el) return;
  if (kb.lib) { kb.lib.setInput(el.value); kb.lib.setOptions({ layoutName: !el.value && el.tagName !== "INPUT" ? "shift" : "default" }); }
  kb.box.classList.add("on"); document.body.classList.add("kb-on");
  kbLift(null);
  setTimeout(() => {                                                              // make sure the box you're typing in isn't under the keyboard
    if (kb.el !== el) return;
    try { el.scrollIntoView({ block: "nearest" }); } catch (e) {}
    const scale = $("stage").getBoundingClientRect().width / 1280, top = kb.box.getBoundingClientRect().bottom - kb.box.offsetHeight * scale, over = (el.getBoundingClientRect().bottom + 14 * scale - top) / scale;
    if (over > 0) kbLift(el.closest("#sheet") || $("view"), over);
  }, 260);
}
function kbLift(box, px) { if (kb.lifted && kb.lifted !== box) kb.lifted.style.translate = ""; kb.lifted = box; if (box) box.style.translate = `0 ${-Math.round(px)}px`; }
function kbHide(blur) { if (!kb.box) return; kbLift(null); kb.box.classList.remove("on"); document.body.classList.remove("kb-on"); if (blur && kb.el) kb.el.blur(); kb.el = null; }
document.addEventListener("focusin", (e) => { if (kb.on() && kbWants(e.target)) kbShow(e.target).catch(() => {}); });
document.addEventListener("focusout", () => { kb.hideT = setTimeout(() => { if (!kbWants(document.activeElement)) kbHide(); }, 150); });
document.addEventListener("input", (e) => { if (kb.lib && e.target === kb.el && kb.lib.getInput() !== e.target.value) kb.lib.setInput(e.target.value); });   // a real keyboard typed

/* =====================================================  LOGINS  ===================================================== */
/* Which accounts Chrome on the PC is signed in to. Signing in happens on the real site; no password ever comes here. */
const LOGIN_WORD = { in: ["Signed in", "ok"], out: ["Signed out", "bad"], unknown: ["Couldn't tell", ""] };
function openLogins() {
  openSheet("logins", "Logins", async (body, tools) => {
    const list = h("div", { className: "col", style: "gap:10px" }), note = h("div", { className: "muted" }), name = h("input", { className: "field", placeholder: "Name, e.g. PowerSchool", maxLength: 40, autocomplete: "off", style: "width:220px" }),
      link = h("input", { className: "field grow", placeholder: "Its link, e.g. school.powerschool.com", autocomplete: "off", inputMode: "url" });
    const saved = {};
    const paint = (v) => {
      note.textContent = v.problem || (!v.profiles.length ? "Chrome on your PC isn't connected right now, so it can't check." : v.checked ? `Checked ${ago(v.checked)}` : "Checking…");
      note.className = v.problem ? "warnline" : "muted";
      fill(list, v.logins.map((l) => { const many = v.profiles.length > 1, states = v.profiles.map((p) => [p, l.status[p]]), out = states.filter((s) => s[1] !== "in");
        return h("div", { className: "line login" }, h("div", { className: "t" }, h("b", { textContent: l.name }), h("span", { textContent: l.what || "" })),
          h("div", { className: "row tight" }, states.map(([p, s]) => s ? tag((many ? p + ": " : "") + LOGIN_WORD[s][0], LOGIN_WORD[s][1]) : null)),
          h("div", { className: "row tight" }, (out.length ? out : states.slice(0, 1)).map(([p]) => btn(many ? `Sign in on ${p}` : out.length ? "Sign in" : "Open", out.length ? "sm main" : "sm", async () => {
            await api("/api/logins/open", { key: l.key, profile: p }); toast("Opened in Chrome on your PC. Sign in there, then tap Check again.", "good", 7000); })),
            btn(saved[l.key] ? "Password saved" : "Save password", "sm", async () => openSecret(l)),
            l.custom ? btn("Remove", "sm ghost", async (b) => { if (!b.dataset.sure) { b.dataset.sure = "1"; b.textContent = "Tap again"; return; } await api(`/api/logins/${l.id}/delete`, {}); paint(await api("/api/logins")); }) : null));
      }));
    };
    const check = async () => { note.textContent = "Checking…"; note.className = "muted"; const v = await api("/api/logins/check", {}); if (sheetName === "logins") paint(v); };
    fill(tools, btn("Check again", "sm", check));
    const add = btn("Add", "main", async () => { if (!link.value.trim()) return toast("Paste the site's link first", "bad"); await api("/api/logins", { name: name.value, url: link.value.trim() }); name.value = link.value = ""; toast("Added", "good"); await check(); });
    link.onkeydown = (e) => { if (e.key === "Enter") add.click(); };
    fill(body, h("div", { className: "card quiet" }, h("div", { className: "muted", textContent: "Sign in opens the real sign-in page in Chrome on your PC. Save password keeps a login here, locked with your PIN, so you can look it up or copy it. Once you're signed in, School pages and your chats can use it." })),
      note, list, h("div", { className: "card" }, lab("Add a login"), h("div", { className: "row nowrap" }, name, link, add)),
      h("div", { className: "row" }, btn("Keys and app passwords", "sm", async () => { location.href = "/connectors"; }), h("span", { className: "muted", textContent: "Gmail, calendars and other keys live on the Connect page." })));
    try { Object.assign(saved, (await api("/api/logins/keeper")).boxes); } catch (e) {}
    paint(await api("/api/logins")); await check();
  });
}
{ const viaLink = () => { if (location.hash === "#/logins") { history.replaceState(null, "", "#/"); setTimeout(openLogins, 500); } }; addEventListener("hashchange", viaLink); addEventListener("load", viaLink); }   // the Connect page links here

/* Saved passwords. Locked with your PIN right here (AES-GCM, key stretched from the PIN with PBKDF2), then stored as
   scrambled text. The Pi never gets the PIN or a password. The unlocked key is forgotten after 5 minutes or on reload. */
const keeper = { key: null, until: 0, data: null, META: "_keeper" };
const kb64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))), kun = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
async function keeperKey(pin, salt) { const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pin), "PBKDF2", false, ["deriveKey"]); return crypto.subtle.deriveKey({ name: "PBKDF2", salt, iterations: 600000, hash: "SHA-256" }, base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]); }
async function keeperLock(key, text) { const iv = crypto.getRandomValues(new Uint8Array(12)), ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode(text)); return kb64(iv) + "." + kb64(ct); }
async function keeperOpen(key, box) { const [iv, ct] = box.split("."); return new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: kun(iv) }, key, kun(ct))); }
const keeperLive = () => keeper.key && Date.now() < keeper.until ? keeper.key : (keeper.key = null);
function openSecret(l) {
  openSheet("secret", `Password · ${l.name}`, async (body, tools) => {
    fill(tools, btn("Back to Logins", "sm", async () => openLogins()));
    if (!window.isSecureContext || !crypto.subtle) return fill(body, empty("Not on this screen", "Saved passwords only open on the Pi's own screen, where they can be locked properly."));
    keeper.data = await api("/api/logins/keeper");
    const pinBox = (ph) => h("input", { className: "field", type: "password", placeholder: ph, autocomplete: "off", style: "width:260px" });
    if (!keeper.data.meta) {                                                       // first time: choose the PIN
      const a = pinBox("Choose a PIN (6 or more)"), b = pinBox("Type it again");
      return fill(body, h("div", { className: "card accent" }, h("h2", { textContent: "Set a PIN for saved passwords" }),
        h("div", { className: "muted", textContent: "Every saved password is locked with this PIN before it is stored. Longer is safer: six characters is the least, a short sentence is best. If you forget it, the saved passwords can't be recovered, only wiped." }),
        h("div", { className: "row" }, a, b, btn("Set PIN", "main", async () => { if (a.value.length < 6) return toast("Use at least 6 characters", "bad"); if (a.value !== b.value) return toast("Those two don't match", "bad");
          const salt = crypto.getRandomValues(new Uint8Array(16)), key = await keeperKey(a.value, salt); await api("/api/logins/keeper", { key: keeper.META, box: kb64(salt) + "." + await keeperLock(key, "pihub-ok") });
          keeper.key = key; keeper.until = Date.now() + 300000; toast("PIN set", "good"); openSecret(l); }))));
    }
    if (!keeperLive()) {                                                           // locked: ask for the PIN
      const p = pinBox("Your PIN"), go = btn("Unlock", "main", async () => { const [salt, ...rest] = keeper.data.meta.split("."), key = await keeperKey(p.value, kun(salt));
        try { if (await keeperOpen(key, rest.join(".")) !== "pihub-ok") throw 0; } catch (e) { p.value = ""; return toast("That PIN isn't right", "bad"); }
        keeper.key = key; keeper.until = Date.now() + 300000; openSecret(l); });
      p.onkeydown = (e) => { if (e.key === "Enter") go.click(); };
      fill(body, h("div", { className: "card" }, h("h2", { textContent: "Locked" }), h("div", { className: "row" }, p, go)),
        btn("Forgot the PIN: wipe saved passwords and start over", "sm ghost", async (x) => { if (!x.dataset.sure) { x.dataset.sure = "1"; x.textContent = "Tap again to wipe every saved password"; return; } await api("/api/logins/keeper", { drop: "all" }); keeper.key = null; toast("Wiped", "good"); openSecret(l); }));
      return p.focus();
    }
    let saved = { user: "", pass: "" };
    if (keeper.data.boxes[l.key]) try { saved = JSON.parse(await keeperOpen(keeper.key, keeper.data.boxes[l.key])); } catch (e) {}
    const user = h("input", { className: "field grow", placeholder: "Username or email", autocomplete: "off", value: saved.user || "" }), pass = h("input", { className: "field grow", type: "password", placeholder: "Password", autocomplete: "off", value: saved.pass || "" });
    const copy = (text, what) => navigator.clipboard.writeText(text).then(() => toast(`${what} copied`, "good"), () => toast("Couldn't copy on this screen", "bad"));
    fill(body, h("div", { className: "card" }, lab("Username"), h("div", { className: "row nowrap" }, user, btn("Copy", "sm", async () => copy(user.value, "Username"))),
        lab("Password"), h("div", { className: "row nowrap" }, pass, btn("Show", "sm", async (b) => { const on = pass.type === "password"; pass.type = on ? "text" : "password"; b.textContent = on ? "Hide" : "Show"; }), btn("Copy", "sm", async () => copy(pass.value, "Password"))),
        h("div", { className: "row" }, btn("Save", "main", async () => { keeper.data = await api("/api/logins/keeper", { key: l.key, box: await keeperLock(keeper.key, JSON.stringify({ user: user.value, pass: pass.value })) }); toast("Saved and locked", "good"); }),
          keeper.data.boxes[l.key] ? btn("Forget this one", "sm ghost", async () => { await api("/api/logins/keeper", { drop: "one", key: l.key }); toast("Forgotten", "good"); openSecret(l); }) : null,
          btn("Lock now", "sm", async () => { keeper.key = null; openLogins(); }))),
      h("div", { className: "muted small", textContent: "Locked with your PIN and kept on this Pi only. It stays unlocked for 5 minutes. Signing in still happens on the real site: open it with Sign in, then type or paste this there." }));
  });
}

/* =====================================================  THE ASSISTANT'S BANNER  ===================================================== */
{
  const hero = h("div", { id: "asstHero" }, h("div", { className: "t" }, h("span", { className: "k", textContent: "Your assistant" }), h("b", { textContent: "Do it, find it, or learn it" }),
    h("span", { className: "s", textContent: "It runs things on the hub, searches everything you saved, and writes lessons into Study." })));
  $("sheetBody").before(hero);
  const sheetBefore = openSheet;
  openSheet = function (name, ...rest) { $("sheet").dataset.name = name; return sheetBefore(name, ...rest); };       // lets each sheet be styled by name
}
