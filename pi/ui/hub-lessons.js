/* Pi Hub - Lessons. A topic becomes a short lesson you play one step at a time, with a "guess first" question
   before some reveals; a path of topics for a class; and pin-by-pin wiring walkthroughs on a drawn breadboard.
   Server side: pi/lessons.py (routes under /api/lessons). The brain only picks from a fixed set of things this file
   knows how to draw; everything is set with textContent, never as HTML. Brain work runs in the background and this
   file checks on it every few seconds, so you can keep using the hub while it thinks.
   Globals for other screens: openLessons(project), openWiring(project). */
"use strict";

const les = { tab: "lessons", project: "", projects: null, view: null, watching: {}, poll: null, hidden: new Set(), renaming: null };
const LES_TABS = [["lessons", "Lessons"], ["path", "Path"], ["wiring", "Wiring"]];
const LES_NODE = { new: ["Not started", ""], ready: ["Lesson ready", "acc"], done: ["Done", "ok"] };
let lesBody = null;

/* ---------- background jobs: watch them, say when they're done ---------- */
function lesJobLabel(j) {
  if (j.kind === "path") return `Topics for ${j.project}`;
  if (j.kind === "wiring") return `The wiring draft for "${j.topic}"`;
  return `Your lesson on "${j.topic}"`;
}
function lesWatch(j) { if (!j || j.status !== "working") return; les.watching[j.id] = lesJobLabel(j); lesPollSoon(); }
function lesPollSoon() { if (!les.poll) les.poll = setTimeout(lesPollRun, 4000); }
async function lesPollRun() {
  les.poll = null;
  let changed = false;
  for (const id of Object.keys(les.watching)) {
    let j; try { j = (await api("/api/lessons/job?id=" + esc(id))).job; } catch (e) { continue; }
    if (j.status === "working") continue;
    const label = les.watching[id]; delete les.watching[id]; changed = true;
    if (j.status === "ready") toast(`${label} is ready.${j.said ? " " + j.said : ""}`, "good", 6000);
    else toast(j.error || "That didn't work. Try again.", "bad", 9000);
  }
  if (changed && sheetName === "lessons" && !les.view) lesPaint();
  if (Object.keys(les.watching).length) lesPollSoon();
}
function lesWatchAll(list) { for (const j of list || []) lesWatch(j); }

/* ---------- the sheet ---------- */
function openLessons(project, tab) {
  if (typeof project === "string") les.project = project;
  les.tab = tab || "lessons"; les.view = null; les.renaming = null;
  openSheet("lessons", "Lessons", async (body) => { lesBody = body; await lesPaint(); }, { full: true });
}
function openWiring(project) { openLessons(project, "wiring"); }

async function lesLoadProjects() {
  if (les.projects) return;
  try { les.projects = (await api("/api/projects")).projects || []; } catch (e) { les.projects = []; }
}
function lesPicker() {
  const names = [...new Set([...(les.projects || []), ...(les.project ? [les.project] : [])])];
  const sel = h("select", { className: "field", ariaLabel: "Which class or project" }, h("option", { value: "", textContent: "All classes and projects" }),
    names.map((n) => h("option", { value: n, textContent: n })));
  sel.value = les.project;
  sel.onchange = () => { les.project = sel.value; les.renaming = null; lesPaint(); };
  return sel;
}
function lesTabs() {
  return h("div", { className: "looktabs" }, LES_TABS.map(([k, t]) => {
    const b = h("button", { type: "button", className: "looktab", textContent: t, onclick: () => { les.tab = k; les.renaming = null; lesPaint(); } });
    b.setAttribute("aria-pressed", String(les.tab === k)); return b;
  }));
}
function lesBrainLine(b) {
  if (!b) return null;
  if (!b.set) return h("p", { className: "les-mute", textContent: "No brain is set up, so new ones can't be made right now. Everything you've saved or made by hand still works." });
  return h("p", { className: "les-mute", textContent: `Brain: ${b.name}. On a Pi this can take a minute or two; you can keep using the hub meanwhile.` });
}
const lesQ = (base) => base + (les.project ? (base.includes("?") ? "&" : "?") + "project=" + esc(les.project) : "");

async function lesPaint() {
  if (sheetName !== "lessons" || !lesBody) return;
  let inner;
  try {
    const v = les.view;
    if (v && v.kind === "play") inner = lesPlayer(v);
    else if (v && v.kind === "wire") inner = wirePlayer(v);
    else if (v && v.kind === "wedit") inner = wireEditor(v);
    else {
      await lesLoadProjects();
      let page;
      if (les.tab === "path") page = les.project ? lesPath(await api("/api/lessons/path?project=" + esc(les.project))) : empty("Pick a class first", "A path is a list of topics for one class. Choose the class above.");
      else if (les.tab === "wiring") page = wireList(await api(lesQ("/api/lessons/wiring")));
      else page = lesLibrary(await api(lesQ("/api/lessons")));
      inner = [h("div", { className: "row les-top" }, lesTabs(), h("div", { className: "grow" }), lesPicker()), page];
    }
  } catch (e) {
    inner = empty("That didn't load", e.message, btn("Try again", "", () => lesPaint()));
  }
  if (sheetName !== "lessons") return;
  fill(lesBody, h("div", { className: "les" }, inner));
}

/* ---------- library ---------- */
async function lesMake(topic, project, node) {
  const r = await api("/api/lessons/make", { topic, project, node: node || null });
  lesWatch(r.job);
  toast("Making it. You can keep using the hub; I'll tell you when it's ready.", "good", 5000);
  lesPaint();
}
function lesJobCards(list, kinds) {
  return (list || []).filter((j) => kinds.includes(j.kind) && !les.hidden.has(j.id) && j.status !== "ready").map((j) => j.status === "working"
    ? h("div", { className: "card flat row nowrap" }, h("div", { className: "les-spin", ariaHidden: "true" }), h("span", { className: "grow", textContent: `Making: ${j.kind === "path" ? "topics for " + j.project : j.topic}` }), tag("Working", "acc"))
    : h("div", { className: "card flat col" }, h("div", { className: "row nowrap" }, tag("Didn't work", "bad"), h("b", { className: "grow", textContent: j.kind === "path" ? `Topics for ${j.project}` : j.topic })),
      h("span", { textContent: j.error || "Something went wrong." }),
      h("div", { className: "row" }, j.kind === "lesson" ? btn("Try again", "", async () => { les.hidden.add(j.id); await lesMake(j.topic, j.project, j.node); }) : null,
        btn("OK", "", () => { les.hidden.add(j.id); lesPaint(); }))));
}
function lesLibrary(d) {
  lesWatchAll(d.jobs);
  const topic = h("input", { className: "field grow", type: "text", placeholder: "A topic, like: how fractions divide", maxLength: 200, ariaLabel: "Lesson topic" });
  const go = btn("Make a lesson", "main", async () => { const t = topic.value.trim(); if (!t) { toast("Type a topic first.", "bad"); return; } await lesMake(t, les.project); });
  topic.onkeydown = (e) => { if (e.key === "Enter") go.click(); };
  const make = h("div", { className: "card col" }, h("b", { textContent: les.project ? `New lesson for ${les.project}` : "New lesson" }),
    h("div", { className: "row nowrap" }, topic, go), lesBrainLine(d.brain),
    les.project ? h("p", { className: "les-mute", textContent: "A few of this class's recent notes help the brain stay on track." }) : null);
  const groups = {};
  for (const l of d.lessons) (groups[l.project || ""] = groups[l.project || ""] || []).push(l);
  const names = Object.keys(groups).sort((a, b) => (a === "") - (b === "") || a.localeCompare(b));
  const list = names.length ? names.map((n) => h("div", { className: "col" }, lab(n || "No class"), h("div", { className: "les-grid" }, groups[n].map(lesCard))))
    : [empty("No lessons yet", "Type a topic above and the brain makes a short lesson you can play step by step.")];
  return h("div", { className: "les-scroll col" }, make, lesJobCards(d.jobs, ["lesson"]), list);
}
function lesCard(l) {
  const started = !l.done && l.pos > 0;
  const status = l.done ? tag(l.total ? `Done, ${l.score} of ${l.total} right` : "Done", "ok") : started ? tag(`Stopped at step ${l.pos + 1} of ${l.count}`, "warn") : tag("Not done", "");
  return h("div", { className: "card col les-card" }, h("b", { className: "les-title", textContent: l.title }),
    h("div", { className: "row tight" }, status, h("span", { className: "les-mute", textContent: `${l.count} steps${l.predicts ? `, ${l.predicts} to guess` : ""}` })),
    h("div", { className: "row" }, btn(started ? "Keep going" : l.done ? "Play again" : "Play", "main", () => lesOpen(l.id)),
      btn("Delete", "", async () => { if (!confirm(`Delete the lesson "${l.title}"?`)) return; await api("/api/lessons/delete", { id: l.id }); toast("Deleted.", "good"); lesPaint(); })));
}

/* ---------- player ---------- */
async function lesOpen(id) {
  const L = (await api("/api/lessons/get?id=" + esc(id))).lesson;
  les.view = { kind: "play", lesson: L, pos: L.pos < L.steps.length ? L.pos : 0, answers: L.answers || {}, result: null };
  lesPaint();
}
function lesSave(v) { api("/api/lessons/progress", { id: v.lesson.id, pos: v.pos, answers: v.answers }).catch(() => null); }
async function lesGo(v, pos) {
  const n = v.lesson.steps.length;
  if (pos >= n) { v.result = await api("/api/lessons/finish", { id: v.lesson.id, answers: v.answers }); v.pos = n; }
  else { v.pos = Math.max(0, pos); lesSave(v); }
  lesPaint();
}
function lesPlayer(v) {
  const L = v.lesson, n = L.steps.length;
  const top = h("div", { className: "row nowrap les-top" }, btn("Back to lessons", "", () => { les.view = null; lesPaint(); }),
    h("h3", { className: "grow les-title", textContent: L.title }), L.made_by ? tag(`Made by ${L.made_by}`, "") : null);
  if (v.pos >= n) return [top, lesEnd(v)];
  const count = h("span", { className: "les-count", textContent: `Step ${v.pos + 1} of ${n}` });
  const scrub = h("input", { type: "range", className: "les-scrub grow", min: 0, max: n - 1, step: 1, value: v.pos, ariaLabel: "Jump to a step" });
  scrub.oninput = () => { count.textContent = `Step ${Number(scrub.value) + 1} of ${n}`; };
  scrub.onchange = () => lesGo(v, Number(scrub.value));
  const back = btn("Back", "les-big", () => lesGo(v, v.pos - 1)); back.disabled = v.pos === 0;
  const next = btn(v.pos === n - 1 ? "Finish" : "Next", "main les-big", () => lesGo(v, v.pos + 1));
  return [top, h("div", { className: "les-stage" }, lesStep(L.steps[v.pos], v)), h("div", { className: "row nowrap les-controls" }, back, scrub, count, next)];
}
function lesStep(s, v) {
  const p = s.predict, key = String(v.pos), picked = v.answers[key];
  const out = [];
  if (p) {
    out.push(h("div", { className: "card tint col les-ask" }, lab("Guess first"), h("b", { className: "les-q", textContent: p.ask }),
      h("div", { className: "les-choices" }, p.choices.map((c, i) => {
        const done = picked !== undefined;
        const b = h("button", { type: "button", className: "btn choice" + (done && i === p.answer ? " right" : done && i === picked ? " wrong" : ""), textContent: c });
        b.disabled = done; b.onclick = () => { v.answers[key] = i; lesSave(v); lesPaint(); };
        return b;
      }))));
    if (picked === undefined) { out.push(h("p", { className: "les-mute", textContent: "Tap your guess to see the answer. Or tap Next to skip it." })); return out; }
    out.push(h("div", { className: "row nowrap les-verdict" }, tag(picked === p.answer ? "Right" : "Not quite", picked === p.answer ? "ok" : "bad"),
      h("span", { textContent: (picked === p.answer ? "" : `It's "${p.choices[p.answer]}". `) + (p.why || "") })));
  }
  out.push(h("p", { className: "les-say", textContent: s.say }));
  if (s.show) out.push(lesShow(s.show));
  return out;
}
function lesShow(s) {
  if (s.kind === "text") return h("p", { className: "card flat les-text", textContent: s.text });
  if (s.kind === "list") return h("ul", { className: "card flat les-list" }, s.items.map((x) => h("li", { textContent: x })));
  if (s.kind === "code") return h("pre", { className: "les-code" }, h("code", { textContent: s.text }));
  if (s.kind === "math") return h("div", { className: "les-math" }, s.lines.map((x) => h("div", { textContent: x })));
  if (s.kind === "table") return h("div", { className: "les-tablebox" }, h("table", { className: "les-table" },
    h("thead", {}, h("tr", {}, s.rows[0].map((x) => h("th", { textContent: x })))), h("tbody", {}, s.rows.slice(1).map((r) => h("tr", {}, r.map((x) => h("td", { textContent: x })))))));
  if (s.kind === "compare") return h("div", { className: "les-compare" }, [s.left, s.right].map((side) => h("div", { className: "card flat col" },
    side.title ? h("b", { textContent: side.title }) : null, h("ul", { className: "les-list" }, side.items.map((x) => h("li", { textContent: x }))))));
  return null;
}
function lesEnd(v) {
  const r = v.result || { right: 0, total: 0 };
  const L = v.lesson;
  return h("div", { className: "les-stage les-end col" }, h("h2", { textContent: "That's the lesson." }),
    h("p", { className: "les-say", textContent: r.total ? `You got ${r.right} of ${r.total} guesses right.` : "No guesses in this one." }),
    h("div", { className: "row" },
      btn("Play again", "main les-big", () => { v.answers = {}; v.result = null; lesGo(v, 0); }),
      btn("To notes", "les-big", async () => { const x = await api("/api/lessons/to_notes", { id: L.id }); toast(x.said || "Saved to your notes.", "good"); }),
      btn("Back to lessons", "les-big", () => { les.view = null; lesPaint(); })));
}
addEventListener("keydown", (e) => {
  if (sheetName !== "lessons" || !les.view || !/^(play|wire)$/.test(les.view.kind)) return;
  const t = e.target; if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
  const v = les.view, n = v.kind === "play" ? v.lesson.steps.length : v.guide.steps.length;
  if (e.key === "ArrowRight" && v.pos < n) { e.preventDefault(); if (v.kind === "play") lesGo(v, v.pos + 1); else { v.pos = Math.min(n - 1, v.pos + 1); lesPaint(); } }
  if (e.key === "ArrowLeft" && v.pos > 0) { e.preventDefault(); if (v.kind === "play") lesGo(v, v.pos - 1); else { v.pos -= 1; lesPaint(); } }
});

/* ---------- a class's path ---------- */
function lesPath(d) {
  lesWatchAll(d.jobs);
  const asking = (d.jobs || []).some((j) => j.kind === "path" && j.status === "working");
  const add = h("input", { className: "field grow", type: "text", placeholder: "Add a topic by hand, like: Balancing equations", maxLength: 60, ariaLabel: "New topic" });
  const addBtn = btn("Add topic", "main", async () => { const t = add.value.trim(); if (!t) { toast("Type a topic first.", "bad"); return; } await api("/api/lessons/path/add", { project: les.project, title: t }); lesPaint(); });
  add.onkeydown = (e) => { if (e.key === "Enter") addBtn.click(); };
  const suggest = btn(asking ? "Asking the brain..." : d.path.length ? "Suggest more topics" : "Suggest topics", "", async () => {
    const r = await api("/api/lessons/path/suggest", { project: les.project }); lesWatch(r.job); toast("Asking the brain for topics. You can keep using the hub.", "good"); lesPaint();
  });
  suggest.disabled = asking || (d.brain && !d.brain.set);
  const head = h("div", { className: "card col" }, h("b", { textContent: `Path for ${les.project}` }), h("div", { className: "row nowrap" }, add, addBtn, suggest),
    h("p", { className: "les-mute", textContent: "The brain looks at this class's notes and what's due. You can add, rename, move and remove topics yourself." }), lesBrainLine(d.brain));
  const nodes = d.path.map((n, i) => lesNode(n, i, d.path.length, d.jobs));
  return h("div", { className: "les-scroll col" }, head, lesJobCards(d.jobs, ["path"]),
    nodes.length ? h("ol", { className: "les-path" }, nodes) : empty("No topics yet", "Add one above, or let the brain suggest a path from your notes."));
}
function lesNode(n, i, len, jobs) {
  const making = (jobs || []).some((j) => j.kind === "lesson" && j.node === n.id && j.status === "working");
  const move = async (step) => { await api("/api/lessons/path/move", { id: n.id, step }); lesPaint(); };
  if (les.renaming === n.id) {
    const box = h("input", { className: "field grow", type: "text", value: n.title, maxLength: 60, ariaLabel: "Topic name" });
    const save = btn("Save", "main", async () => { await api("/api/lessons/path/rename", { id: n.id, title: box.value }); les.renaming = null; lesPaint(); });
    box.onkeydown = (e) => { if (e.key === "Enter") save.click(); };
    setTimeout(() => box.focus(), 0);
    return h("li", { className: "les-node card col" }, h("div", { className: "row nowrap" }, h("span", { className: "les-dot", textContent: String(i + 1) }), box, save,
      btn("Cancel", "", () => { les.renaming = null; lesPaint(); })));
  }
  const [word, cls] = LES_NODE[n.status] || LES_NODE.new;
  const main = n.lesson_id ? btn(n.status === "done" ? "Play again" : "Open lesson", "main", () => lesOpen(n.lesson_id))
    : btn(making ? "Making..." : "Make lesson", "main", () => lesMake(n.title, les.project, n.id));
  if (making) main.disabled = true;
  const up = btn("Up", "", () => move(-1)); up.disabled = i === 0; up.ariaLabel = `Move ${n.title} up`;
  const down = btn("Down", "", () => move(1)); down.disabled = i === len - 1; down.ariaLabel = `Move ${n.title} down`;
  return h("li", { className: "les-node card col les-" + n.status },
    h("div", { className: "row nowrap" }, h("span", { className: "les-dot", textContent: String(i + 1) }), h("b", { className: "grow les-title", textContent: n.title }),
      making ? tag("Making", "acc") : tag(word, cls), n.status === "done" && n.total ? h("span", { className: "les-mute", textContent: `${n.score} of ${n.total} right` }) : null),
    h("div", { className: "row" }, main, up, down, btn("Rename", "", () => { les.renaming = n.id; lesPaint(); }),
      btn("Remove", "", async () => { if (!confirm(`Take "${n.title}" off the path? Its lesson stays in your library.`)) return; await api("/api/lessons/path/remove", { id: n.id }); lesPaint(); })));
}

/* ---------- wiring guides ---------- */
function wireList(d) {
  lesWatchAll(d.jobs);
  const ask = h("input", { className: "field grow", type: "text", placeholder: "What you're building, like: LED on GPIO17 with a 220 ohm resistor", maxLength: 200, ariaLabel: "What you're building" });
  const draft = btn("Draft it", "main", async () => {
    const t = ask.value.trim(); if (!t) { toast("Say what you're building first.", "bad"); return; }
    const r = await api("/api/lessons/wiring/draft", { project: les.project, ask: t }); lesWatch(r.job);
    toast("Drafting it. You can keep using the hub; I'll tell you when it's ready.", "good", 5000); lesPaint();
  });
  if (d.brain && !d.brain.set) draft.disabled = true;
  ask.onkeydown = (e) => { if (e.key === "Enter") draft.click(); };
  const make = h("div", { className: "card col" }, h("b", { textContent: "New wiring guide" }), h("div", { className: "row nowrap" }, ask, draft),
    h("div", { className: "row" }, btn("Type one by hand", "", () => { les.view = { kind: "wedit", guide: { id: null, title: "", steps: [], project: les.project }, edit: null }; lesPaint(); }),
      h("span", { className: "les-mute grow", textContent: "Brain drafts can be wrong. Always check them before you power anything." })), lesBrainLine(d.brain));
  const cards = d.guides.map((g) => h("div", { className: "card col les-card" }, h("b", { className: "les-title", textContent: g.title }),
    h("div", { className: "row tight" }, tag(g.label, g.drafted_by ? "warn" : ""), h("span", { className: "les-mute", textContent: `${g.count} step${g.count === 1 ? "" : "s"}${g.project ? ", " + g.project : ""}` })),
    h("div", { className: "row" }, btn("Walk through", "main", () => wireOpen(g.id, "wire")), btn("Edit", "", () => wireOpen(g.id, "wedit")),
      btn("Delete", "", async () => { if (!confirm(`Delete the guide "${g.title}"?`)) return; await api("/api/lessons/wiring/delete", { id: g.id }); toast("Deleted.", "good"); lesPaint(); }))));
  return h("div", { className: "les-scroll col" }, make, lesJobCards(d.jobs, ["wiring"]),
    cards.length ? h("div", { className: "les-grid" }, cards) : empty("No wiring guides yet", "Type one by hand step by step, or let the brain draft one from a sentence."));
}
async function wireOpen(id, kind) {
  const g = (await api("/api/lessons/wiring/get?id=" + esc(id))).guide;
  les.view = { kind, guide: g, pos: 0, edit: null }; lesPaint();
}
function wireCheckLine(g) { return g.check ? h("div", { className: "les-warn", role: "note" }, h("b", { textContent: g.label + ". " }), h("span", { textContent: g.check })) : null; }

/* the breadboard: columns a-e and f-j, rows 1-30, a + and - rail along the top and the bottom */
const BB = { P: 26, X0: 48, rails: { "T+": 24, "T-": 48, "B-": 402, "B+": 426 }, W: 48 + 29 * 26 + 30, H: 446 };
const bbX = (row) => BB.X0 + (row - 1) * BB.P;
const bbY = (col) => { const i = "abcdefghij".indexOf(col.toLowerCase()); return i < 5 ? 100 + i * BB.P : 248 + (i - 5) * BB.P; };
function svgEl(tagName, attrs, text) { const e = document.createElementNS("http://www.w3.org/2000/svg", tagName); for (const k in attrs || {}) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; return e; }
function bbHole(at) { const m = /^([A-J])(\d+)$/i.exec(at || ""); return m ? { col: m[1].toLowerCase(), row: Number(m[2]) } : null; }
function bbRails(at) { return at === "+" ? ["T+", "B+"] : at === "-" ? ["T-", "B-"] : [at]; }
function breadboard(step) {
  const svg = svgEl("svg", { viewBox: `0 0 ${BB.W} ${BB.H}`, class: "bb", role: "img", "aria-label": step ? `Breadboard: ${step.part} from ${step.from} to ${step.to}` : "Breadboard" });
  svg.append(svgEl("rect", { x: 4, y: 4, width: BB.W - 8, height: BB.H - 8, rx: 14, class: "bb-board" }), svgEl("rect", { x: 30, y: 214, width: BB.W - 50, height: 24, rx: 4, class: "bb-gap" }));
  const ends = step ? [[step.from, step.from_kind], [step.to, step.to_kind]] : [];
  const holes = ends.filter(([, k]) => k === "hole").map(([a]) => bbHole(a)).filter(Boolean);
  const railsOn = new Set(ends.filter(([, k]) => k === "rail").flatMap(([a]) => bbRails(a)));
  for (const hl of holes) {                     /* the five holes joined under the board, lightly */
    const top = "abcde".includes(hl.col);
    svg.append(svgEl("rect", { x: bbX(hl.row) - 11, y: (top ? 100 : 248) - 11, width: 22, height: 4 * BB.P + 22, rx: 8, class: "bb-strip" }));
  }
  for (const [name, y] of Object.entries(BB.rails)) {
    const plus = name.endsWith("+");
    svg.append(svgEl("line", { x1: 36, y1: y, x2: BB.W - 20, y2: y, class: (plus ? "bb-rail-p" : "bb-rail-n") + (railsOn.has(name) ? " bb-rail-on" : "") }),
      svgEl("text", { x: 16, y: y + 5, class: "bb-lab" + (plus ? " bb-p" : " bb-n") }, plus ? "+" : "-"));
    for (let r = 1; r <= 30; r++) svg.append(svgEl("circle", { cx: bbX(r), cy: y, r: 4, class: "bb-hole" }));
  }
  for (const r of [1, 5, 10, 15, 20, 25, 30]) for (const y of [80, 378]) svg.append(svgEl("text", { x: bbX(r), y, class: "bb-num", "text-anchor": "middle" }, String(r)));
  for (const col of "abcdefghij") {
    svg.append(svgEl("text", { x: 22, y: bbY(col) + 5, class: "bb-lab", "text-anchor": "middle" }, col));
    for (let r = 1; r <= 30; r++) svg.append(svgEl("circle", { cx: bbX(r), cy: bbY(col), r: 5, class: "bb-hole" }));
  }
  /* where each drawable end sits; a rail end lines up with the hole at the other end */
  const pts = ends.map(([a, k], i) => {
    if (k === "hole") { const hl = bbHole(a); return hl ? { x: bbX(hl.row), y: bbY(hl.col), at: a } : null; }
    if (k !== "rail") return null;
    const other = ends[1 - i] && ends[1 - i][1] === "hole" ? bbHole(ends[1 - i][0]) : null;
    const opts = bbRails(a), pick = opts.length > 1 && other && !"abcde".includes(other.col) ? opts[1] : opts[0];
    return { x: other ? bbX(other.row) : bbX(1), y: BB.rails[pick], at: a };
  });
  if (pts[0] && pts[1]) svg.append(svgEl("line", { x1: pts[0].x, y1: pts[0].y, x2: pts[1].x, y2: pts[1].y, class: "bb-wire" }));
  pts.forEach((p, i) => { if (p) svg.append(svgEl("circle", { cx: p.x, cy: p.y, r: 10, class: "bb-on" }), svgEl("text", { x: p.x, y: p.y - 15, class: "bb-tip", "text-anchor": "middle" }, i ? "to" : "from")); });
  return svg;
}
function wirePlayer(v) {
  const g = v.guide, n = g.steps.length;
  const top = h("div", { className: "row nowrap les-top" }, btn("Back to guides", "", () => { les.view = null; lesPaint(); }),
    h("h3", { className: "grow les-title", textContent: g.title }), tag(g.label, g.drafted_by ? "warn" : ""), btn("Edit", "", () => { les.view = { kind: "wedit", guide: g, edit: null }; lesPaint(); }));
  if (!n) return [top, wireCheckLine(g), empty("No steps yet", "Add the first step in Edit.")];
  const s = g.steps[Math.min(v.pos, n - 1)];
  const endWords = (at, k) => k === "hole" ? `hole ${at}` : k === "rail" ? (bbRails(at).length > 1 ? `the ${at} rail` : `the ${at[1]} rail on the ${at[0] === "T" ? "top" : "bottom"}`) : at;
  const off = [[s.from, s.from_kind, "From"], [s.to, s.to_kind, "To"]].filter(([, k]) => k === "label");
  const count = h("span", { className: "les-count", textContent: `Step ${v.pos + 1} of ${n}` });
  const scrub = h("input", { type: "range", className: "les-scrub grow", min: 0, max: n - 1, step: 1, value: v.pos, ariaLabel: "Jump to a step" });
  scrub.oninput = () => { count.textContent = `Step ${Number(scrub.value) + 1} of ${n}`; };
  scrub.onchange = () => { v.pos = Number(scrub.value); lesPaint(); };
  const back = btn("Back", "les-big", () => { v.pos -= 1; lesPaint(); }); back.disabled = v.pos === 0;
  const next = btn(v.pos === n - 1 ? "Done" : "Next", "main les-big", () => { if (v.pos === n - 1) { les.view = null; lesPaint(); } else { v.pos += 1; lesPaint(); } });
  return [top, wireCheckLine(g),
    h("div", { className: "les-wire" }, h("div", { className: "les-boardbox" }, breadboard(s)),
      h("div", { className: "col les-wirestep" }, h("b", { className: "les-part", textContent: s.part }),
        h("p", { className: "les-say", textContent: `From ${endWords(s.from, s.from_kind)} to ${endWords(s.to, s.to_kind)}.` }),
        off.length ? h("div", { className: "col" }, off.map(([at, , w]) => h("div", { className: "les-off" }, lab(`${w}, off the board`), h("span", { textContent: at })))) : null,
        s.note ? h("p", { className: "card flat les-text", textContent: s.note }) : null)),
    h("div", { className: "row nowrap les-controls" }, back, scrub, count, next)];
}
function wireEditor(v) {
  const g = v.guide;
  const title = h("input", { className: "field grow", type: "text", value: g.title || "", placeholder: "Guide name, like: Blink an LED", maxLength: 80, ariaLabel: "Guide name" });
  const save = async (steps) => {
    const r = await api("/api/lessons/wiring/save", { id: g.id, project: g.project || les.project, title: title.value, steps: steps.map((s) => ({ part: s.part, from: s.from, to: s.to, note: s.note })) });
    v.guide = r.guide; return r.guide;
  };
  const editing = v.edit != null ? g.steps[v.edit] : null;
  const f = (ph, val, label) => h("input", { className: "field", type: "text", placeholder: ph, value: val || "", maxLength: label === "Note" ? 200 : 60, ariaLabel: label });
  const part = f("Part or wire, like: 220 ohm resistor", editing && editing.part, "Part"), from = f("From, like: E12", editing && editing.from, "From"),
    to = f("To, like: Pi GPIO17 (pin 11)", editing && editing.to, "To"), note = f("Tip (optional), like: long leg goes here", editing && editing.note, "Note");
  const put = btn(editing ? "Save step" : "Add step", "main", async () => {
    const s = { part: part.value, from: from.value, to: to.value, note: note.value };
    const steps = g.steps.slice(); if (editing) steps[v.edit] = s; else steps.push(s);
    await save(steps); v.edit = null; lesPaint();
  });
  const rows = g.steps.map((s, i) => {
    const up = btn("Up", "", async () => { const st = g.steps.slice(); [st[i - 1], st[i]] = [st[i], st[i - 1]]; await save(st); lesPaint(); }); up.disabled = i === 0;
    const down = btn("Down", "", async () => { const st = g.steps.slice(); [st[i + 1], st[i]] = [st[i], st[i + 1]]; await save(st); lesPaint(); }); down.disabled = i === g.steps.length - 1;
    return h("li", { className: "card flat col" + (v.edit === i ? " accent" : "") }, h("div", { className: "row nowrap" }, h("span", { className: "les-dot", textContent: String(i + 1) }),
      h("span", { className: "grow", textContent: `${s.part}: ${s.from} to ${s.to}${s.note ? " (" + s.note + ")" : ""}` })),
      h("div", { className: "row" }, up, down, btn("Edit", "", () => { v.edit = i; lesPaint(); }),
        btn("Remove", "", async () => { if (!confirm(`Remove step ${i + 1}?`)) return; await save(g.steps.filter((_, j) => j !== i)); v.edit = null; lesPaint(); })));
  });
  return [h("div", { className: "row nowrap les-top" }, btn("Back to guides", "", () => { les.view = null; lesPaint(); }), title,
      btn("Save name", "", async () => { await save(g.steps); toast("Saved.", "good"); lesPaint(); }),
      btn("Walk through", "main", async () => { const saved = g.id ? g : await save(g.steps); les.view = { kind: "wire", guide: saved, pos: 0 }; lesPaint(); })),
    wireCheckLine(g),
    h("div", { className: "les-scroll col" },
      h("div", { className: "card col" }, h("b", { textContent: editing ? `Change step ${v.edit + 1}` : "Add a step" }),
        h("div", { className: "les-form" }, part, from, to, note), h("div", { className: "row" }, put, editing ? btn("Cancel", "", () => { v.edit = null; lesPaint(); }) : null),
        h("p", { className: "les-mute", textContent: "Holes are a letter and a number, like E12 (columns a to j, rows 1 to 30). Rails are + and -, or T+ / B- for the top or bottom one. Anything else, like Pi GPIO17 (pin 11) or Arduino D7, shows as a label." })),
      rows.length ? h("ol", { className: "les-steps col" }, rows) : empty("No steps yet", "Add the first part or wire above.")) ];
}

/* ---------- the app tile ---------- */
APPS.push(["lessons", "Lessons", "Short lessons you play step by step, a path for each class, and wiring walkthroughs", "#6366f1",
  '<path d="M4 5h11a3 3 0 0 1 3 3v11H7a3 3 0 0 1-3-3z"/><path d="M10 9.5v5l4-2.5z"/>', () => openLessons()]);
document.addEventListener("DOMContentLoaded", () => { try { const g = APP_GROUPS.find((x) => x.name === "School") || APP_GROUPS.find((x) => x.name === "Projects") || APP_GROUPS[0]; if (!g.ids.includes("lessons")) g.ids.push("lessons"); } catch (e) {} });
setTimeout(async () => { try { lesWatchAll((await api("/api/lessons/jobs")).jobs.filter((j) => j.status === "working")); } catch (e) {} }, 4500);
