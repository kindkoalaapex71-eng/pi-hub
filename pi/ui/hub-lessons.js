/* Pi Hub - Lessons. A topic becomes a short lesson you play hands-on: most steps ask you to try something first
   (pick, type a number, fill a gap, put in order, sort, move a slider on a graph), the Pi checks it, then the step
   explains. Wrong answers get their own explanation and another try; "Show me" is always there. Misses go in the
   mistakes notebook, practice sets bring them back, and XP, a daily goal and a streak count your own work; a path of topics for a class; and pin-by-pin wiring walkthroughs on a drawn breadboard.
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
      else { const [d, st] = await Promise.all([api(lesQ("/api/lessons")), api("/api/lessons/stats").catch(() => null)]); page = lesLibrary(d, st); }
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
function lesRing(done, need) {
  const f = Math.max(0, Math.min(1, done / need)), R = 22, C = 2 * Math.PI * R;
  const svg = svgEl("svg", { viewBox: "0 0 56 56", class: "les-ring", role: "img", "aria-label": `Daily goal ${Math.round(f * 100)} percent` });
  svg.append(svgEl("circle", { cx: 28, cy: 28, r: R, class: "les-ring-bg" }));
  svg.append(svgEl("circle", { cx: 28, cy: 28, r: R, class: "les-ring-fg", "stroke-dasharray": `${(f * C).toFixed(1)} ${C.toFixed(1)}`, transform: "rotate(-90 28 28)" }));
  return svg;
}
function lesStats(st) {
  if (!st) return null;
  const g = st.goal, lv = st.level, met = g.met;
  const vs = st.last_week ? (st.week >= st.last_week ? `ahead of last week (${st.last_week})` : `${st.last_week - st.week} behind last week`) : "first week counted";
  return h("div", { className: "card les-stats row nowrap" },
    h("div", { className: "row nowrap les-goal" }, lesRing(met ? 1 : Math.max(g.lessons, g.problems / g.need_problems), 1),
      h("div", { className: "col tight" }, h("b", { textContent: met ? "Daily goal done" : "Daily goal" }),
        h("span", { className: "les-mute", textContent: met ? `${g.problems} problems today` : `A lesson, or ${g.need_problems - g.problems} more problems` }))),
    h("div", { className: "les-big-num" }, h("b", { textContent: String(st.streak.days) }), h("span", { textContent: "day streak" + (st.streak.freezes ? ` · ${st.streak.freezes} freeze${st.streak.freezes > 1 ? "s" : ""}` : "") })),
    h("div", { className: "col tight grow les-level" }, h("b", { textContent: `Level ${lv.level}` }), h("div", { className: "les-meter" }, h("i", { style: `width:${Math.min(100, (lv.into / lv.need) * 100).toFixed(1)}%` })),
      h("span", { className: "les-mute", textContent: `${st.week} XP this week, ${vs}` })),
    btn("Badges", "", () => openSheet("lesbadges", "Badges", (body) => fill(body, h("div", { className: "les-badges" }, st.badges.map((b) =>
      h("div", { className: "card col" + (b.have ? "" : " les-locked") }, h("b", { textContent: b.name }), h("span", { className: "les-mute", textContent: b.what }), tag(b.have ? "Earned" : "Not yet", b.have ? "ok" : ""))))))));
}
function lesLibrary(d, st) {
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
  const practise = d.lessons.length ? btn(les.project ? `Practice ${les.project}` : "Practice", "", () => {
    if (!les.project) { toast("Pick a class above to practise it.", "bad"); return; }
    lesPractice({ project: les.project }).catch((e) => toast(e.message, "bad"));
  }) : null;
  return h("div", { className: "les-scroll col" }, lesStats(st), make, practise ? h("div", { className: "row" }, practise, h("span", { className: "les-mute", textContent: "5 questions from your lessons, the ones you missed first." })) : null,
    lesJobCards(d.jobs, ["lesson"]), list);
}
function lesCard(l) {
  const started = !l.done && l.pos > 0;
  const status = l.done ? tag(l.total ? `Done, ${l.score} of ${l.total} right` : "Done", "ok") : started ? tag(`Stopped at step ${l.pos + 1} of ${l.count}`, "warn") : tag("Not done", "");
  return h("div", { className: "card col les-card" }, h("b", { className: "les-title", textContent: l.title }),
    h("div", { className: "row tight" }, status, h("span", { className: "les-mute", textContent: `${l.count} steps${l.predicts ? `, ${l.predicts} to try` : ""}` })),
    h("div", { className: "row" }, btn(started ? "Keep going" : l.done ? "Play again" : "Play", "main", () => lesOpen(l.id)),
      btn("Delete", "", async () => { if (!await holdOk(`Delete the lesson "${l.title}"?`)) return; await api("/api/lessons/delete", { id: l.id }); toast("Deleted.", "good"); lesPaint(); })));
}

/* ---------- player: try first, then the explanation. The Pi grades (pi/lessonplay.py); the screen never has the answers. ---------- */
const lesSound = {
  on: localStorage.getItem("lesMute") !== "1", ctx: null,
  play(kind) {
    if (!this.on) return;
    try {
      this.ctx = this.ctx || new (window.AudioContext || window.webkitAudioContext)();
      const notes = kind === "right" ? [[660, 0], [880, 0.09]] : kind === "done" ? [[523, 0], [659, 0.1], [784, 0.2], [1047, 0.3]] : [[220, 0]];
      for (const [f, at] of notes) {
        const o = this.ctx.createOscillator(), g = this.ctx.createGain(), t = this.ctx.currentTime + at;
        o.type = kind === "wrong" ? "triangle" : "sine"; o.frequency.value = f;
        g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.18, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + (kind === "wrong" ? 0.35 : 0.22));
        o.connect(g).connect(this.ctx.destination); o.start(t); o.stop(t + 0.4);
      }
    } catch (e) { /* no sound on this screen */ }
  },
};
function lesConfetti() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const box = h("div", { className: "les-confetti", ariaHidden: "true" });
  const colors = ["var(--acc)", "var(--ok)", "#f59e0b", "#f472b6", "#22d3ee"];
  for (let i = 0; i < 40; i++) {
    box.append(h("i", { style: `left:${Math.random() * 100}%;background:${colors[i % colors.length]};animation-delay:${(Math.random() * 0.25).toFixed(2)}s;--dx:${(Math.random() * 160 - 80).toFixed(0)}px;--r:${(Math.random() * 720 - 360).toFixed(0)}deg` }));
  }
  document.body.append(box);
  setTimeout(() => box.remove(), 1800);
}

/* a tiny safe formula reader for graphs and sliders: numbers, x, one variable, + - * / ^ ( ) and a few functions */
const LES_FN = { sqrt: Math.sqrt, sin: Math.sin, cos: Math.cos, tan: Math.tan, abs: Math.abs, log: Math.log10, ln: Math.log, exp: Math.exp, round: Math.round, min: Math.min, max: Math.max };
function lesFormula(src) {
  const toks = String(src || "").toLowerCase().match(/\d+\.?\d*|\.\d+|[a-z]+|[-+*/^(),]/g) || [];
  let i = 0;
  const peek = () => toks[i], take = () => toks[i++];
  const atom = () => {
    const t = take();
    if (t === undefined) throw new Error("end");
    if (t === "(") { const v = expr(); take(); return v; }
    if (t === "-") { const v = power(); return (s) => -v(s); }
    if (/^[\d.]/.test(t)) { const n = Number(t); return () => n; }
    if (t === "pi") return () => Math.PI;
    if (t === "e") return () => Math.E;
    if (LES_FN[t]) {
      take(); const args = [expr()]; while (peek() === ",") { take(); args.push(expr()); } take();
      return (s) => LES_FN[t](...args.map((a) => a(s)));
    }
    return (s) => (t in s ? s[t] : NaN);
  };
  const power = () => { const b = atom(); if (peek() === "^") { take(); const e = power(); return (s) => Math.pow(b(s), e(s)); } return b; };
  const term = () => {
    let v = power();
    for (;;) {
      const t = peek();
      if (t === "*" || t === "/") { take(); const r = power(), l = v; v = t === "*" ? (s) => l(s) * r(s) : (s) => l(s) / r(s); }
      else if (t !== undefined && (/^[\d.a-z(]/.test(t)) && t !== ",") { const r = power(), l = v; v = (s) => l(s) * r(s); }   // 2x, 3(x+1)
      else return v;
    }
  };
  const expr = () => {
    let v = term();
    while (peek() === "+" || peek() === "-") { const t = take(), r = term(), l = v; v = t === "+" ? (s) => l(s) + r(s) : (s) => l(s) - r(s); }
    return v;
  };
  try { const f = expr(); return i === toks.length ? f : null; } catch (e) { return null; }
}
function lesGraph(g, vars, yFix) {
  const W = 600, H = 340, [x0, x1] = g.x || [-10, 10];
  const fns = (g.fns || []).map(lesFormula).filter(Boolean);
  const ys = [];
  const sample = (f, s) => { const out = []; for (let k = 0; k <= 160; k++) { const x = x0 + (x1 - x0) * k / 160; const y = f({ ...s, x }); out.push([x, y]); if (Number.isFinite(y)) ys.push(y); } return out; };
  const lines = fns.map((f) => sample(f, vars || {}));
  for (const p of g.points || []) ys.push(p[1]);
  let [y0, y1] = yFix || [Math.min(...ys, 0), Math.max(...ys, 0)];
  if (!Number.isFinite(y0) || !Number.isFinite(y1)) [y0, y1] = [-10, 10];
  if (y1 - y0 < 1e-6) { y0 -= 1; y1 += 1; }
  const pad = (y1 - y0) * 0.08; y0 -= pad; y1 += pad;
  const X = (x) => ((x - x0) / (x1 - x0)) * W, Y = (y) => H - ((y - y0) / (y1 - y0)) * H;
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, class: "les-graph", role: "img", "aria-label": "Graph of " + (g.fns || []).join(", ") });
  svg.append(svgEl("rect", { x: 0, y: 0, width: W, height: H, class: "les-g-bg" }));
  if (x0 < 0 && x1 > 0) svg.append(svgEl("line", { x1: X(0), y1: 0, x2: X(0), y2: H, class: "les-g-axis" }));
  if (y0 < 0 && y1 > 0) svg.append(svgEl("line", { x1: 0, y1: Y(0), x2: W, y2: Y(0), class: "les-g-axis" }));
  lines.forEach((pts, n) => {
    let d = "", pen = false;
    for (const [x, y] of pts) {
      if (!Number.isFinite(y) || y < y0 - (y1 - y0) || y > y1 + (y1 - y0)) { pen = false; continue; }
      d += (pen ? "L" : "M") + X(x).toFixed(1) + " " + Y(y).toFixed(1); pen = true;
    }
    svg.append(svgEl("path", { d, class: "les-g-line les-g-" + n }));
  });
  for (const [px, py] of g.points || []) {
    svg.append(svgEl("circle", { cx: X(px), cy: Y(py), r: 8, class: "les-g-pt" }));
    const t = svgEl("text", { x: X(px) + 12, y: Y(py) - 10, class: "les-g-lab" }); t.textContent = `(${px}, ${py})`; svg.append(t);
  }
  const lab = (x, y, s, anchor) => { const t = svgEl("text", { x, y, class: "les-g-lab", "text-anchor": anchor || "start" }); t.textContent = s; svg.append(t); };
  lab(6, H - 8, String(x0)); lab(W - 6, H - 8, String(x1), "end");
  lab(6, 18, (+y1.toFixed(2)).toString()); lab(6, H - 28, (+y0.toFixed(2)).toString());
  return svg;
}

async function lesOpen(id) {
  const d = await api("/api/lessons/play?id=" + esc(id));
  const L = d.lesson;
  les.view = { kind: "play", lesson: L, steps: L.steps, pos: L.pos < L.steps.length ? L.pos : 0, res: L.settled || {}, draft: {}, tried: {}, hinted: {},
    result: null, before: d.stats, gained: 0 };
  lesPaint();
}
async function lesPractice(opts) {
  const p = await api("/api/lessons/practice", opts);
  les.view = { kind: "play", practice: p.id, lesson: { title: "Practice", steps: p.items }, steps: p.items, pos: 0, res: {}, draft: {}, tried: {}, hinted: {},
    result: null, before: null, gained: 0, from: opts };
  lesPaint();
}
function lesSave(v) { if (!v.practice) api("/api/lessons/progress", { id: v.lesson.id, pos: v.pos }).catch(() => null); }
async function lesGo(v, pos) {
  const n = v.steps.length;
  if (pos >= n) {
    try {
      v.result = v.practice ? await api("/api/lessons/practice/finish", { id: v.practice }) : await api("/api/lessons/finish_play", { id: v.lesson.id });
    } catch (e) { toast(e.message, "bad"); return; }
    v.pos = n; if (!v.practice && v.result.xp !== undefined) v.gained = v.result.xp; lesSound.play("done"); lesConfetti();
  } else { v.pos = Math.max(0, pos); lesSave(v); }
  lesPaint();
}
const lesHas = (a, d) => {
  if (d === undefined || d === null) return false;
  if (a.kind === "multi") return d.length > 0;
  if (a.kind === "number" || a.kind === "blank") return String(d).trim() !== "";
  if (a.kind === "sort") return d.every((x) => x !== null && x !== undefined);
  return true;
};
function lesStartDraft(a) {
  if (a.kind === "multi") return [];
  if (a.kind === "order") return a.items.map((x) => x.i);
  if (a.kind === "sort") return a.items.map(() => null);
  if (a.kind === "slider") return a.var.start;
  return undefined;
}
async function lesCheck(v, show) {
  const key = String(v.pos), s = v.steps[v.pos], a = s.ask;
  let resp = v.draft[key];
  if (a.kind === "sort") { const byI = []; a.items.forEach((it, k) => { byI[it.i] = resp[k]; }); resp = byI; }   // the Pi wants them in its own order
  try {
    const body = v.practice ? { id: s.lesson, step: s.step, mode: "practice", run: v.practice } : { id: v.lesson.id, step: v.pos, pos: v.pos };
    const r = await api("/api/lessons/check", { ...body, response: show ? null : resp, show: !!show });
    v.res[key] = r; v.gained += r.xp || 0;
    if (!r.right && !show && a.kind === "choice") { (v.tried[key] = v.tried[key] || new Set()).add(resp); delete v.draft[key]; }
    lesSound.play(r.right ? "right" : "wrong");
  } catch (e) { toast(e.message, "bad"); }
  lesPaint();
}
function lesBar(v) {
  const n = v.steps.length;
  return h("div", { className: "les-bar", role: "progressbar", ariaLabel: "Lesson progress", ariaValueMin: 0, ariaValueMax: n, ariaValueNow: Math.min(v.pos, n) },
    v.steps.map((_, i) => h("i", { className: i < v.pos ? "on" : i === v.pos ? "now" : "" })));
}
function lesPlayer(v) {
  const L = v.lesson, n = v.steps.length;
  const mute = btn(lesSound.on ? "Sound on" : "Sound off", "sm", () => { lesSound.on = !lesSound.on; localStorage.setItem("lesMute", lesSound.on ? "0" : "1"); lesPaint(); });
  const close = h("button", { type: "button", className: "les-x", ariaLabel: "Close the lesson", textContent: "×", onclick: () => { les.view = null; lesPaint(); } });
  const top = h("div", { className: "row nowrap les-playtop" }, close, lesBar(v), h("span", { className: "les-xp", textContent: `${v.gained} XP` }), mute);
  if (v.pos >= n) return [top, lesEnd(v)];
  const s = v.steps[v.pos], key = String(v.pos), a = s.ask, r = v.res[key];
  if (a && v.draft[key] === undefined && lesStartDraft(a) !== undefined) v.draft[key] = lesStartDraft(a);
  const settled = !a || (r && r.done);
  const stage = h("div", { className: "les-stage les-play" + (a && !settled ? " les-trying" : "") }, lesStepView(s, v));
  return [top, stage, lesActions(v, s, a, r, settled)];
}
function lesStepView(s, v) {
  const key = String(v.pos), a = s.ask, r = v.res[key];
  const out = [];
  const roleWord = { hook: "Try this", check: "Check yourself", recap: "Recap" }[s.role] || (v.practice ? s.title : "");
  if (roleWord) out.push(lab(roleWord));
  if (a) {
    out.push(h("h3", { className: "les-q", textContent: a.ask }));
    out.push(lesInput(a, v, key, r && r.done ? r : null));
  }
  if (!a || (r && r.done)) {
    if (s.say) out.push(h("p", { className: "les-say", textContent: s.say }));
    if (s.show) out.push(lesShow(s.show));
  }
  return out;
}
function lesActions(v, s, a, r, settled) {
  const key = String(v.pos), last = v.pos === v.steps.length - 1;
  const back = btn("Back", "les-big", () => lesGo(v, v.pos - 1)); back.disabled = v.pos === 0;
  let banner = null;
  if (a && r) {
    if (r.right) banner = h("div", { className: "les-banner ok", role: "status" }, h("b", { textContent: r.tries > 1 ? "Got it" : "Right" }), h("span", { textContent: r.why || "" }));
    else if (r.done) banner = h("div", { className: "les-banner bad", role: "status" }, h("b", { textContent: "The answer" }), h("span", { textContent: `${r.words}. ${r.why || ""}`.trim() }));
    else banner = h("div", { className: "les-banner warn", role: "status" }, h("b", { textContent: "Not quite" }), h("span", { textContent: (r.note || "Have another look.") + (r.left ? " One more try." : "") }));
  } else if (a && v.hinted[key] && a.hint) banner = h("div", { className: "les-banner hint", role: "status" }, h("b", { textContent: "Hint" }), h("span", { textContent: a.hint }));
  if (settled) {
    const go = btn(last ? (v.practice ? "Finish practice" : "Finish") : "Continue", "main les-big les-go", () => lesGo(v, v.pos + 1));
    setTimeout(() => go.focus({ preventScroll: true }), 0);
    return h("div", { className: "les-actions" }, banner, h("div", { className: "row nowrap" }, back, h("div", { className: "grow" }), go));
  }
  const check = btn("Check", "main les-big les-go", () => lesCheck(v, false));
  check.disabled = !lesHas(a, v.draft[key]);
  const left = [back];
  if (a.hint && s.role !== "check" && !v.practice && !v.hinted[key]) left.push(btn("Hint", "les-big", () => { v.hinted[key] = true; lesPaint(); }));
  if (r && !r.done) left.push(btn("Show me", "les-big", () => lesCheck(v, true)));
  return h("div", { className: "les-actions" }, banner, h("div", { className: "row nowrap" }, ...left, h("div", { className: "grow" }), check));
}

function lesInput(a, v, key, done) {
  const set = (val) => { v.draft[key] = val; lesPaint(); };
  const d = v.draft[key];
  if (a.kind === "choice" || a.kind === "multi") {
    const tried = v.tried[key] || new Set();
    const right = done ? (Array.isArray(done.answer) ? done.answer : [done.answer]) : [];
    return h("div", { className: "les-choices" + (a.choices.length > 4 ? " six" : "") }, a.kind === "multi" ? lab("Pick all that fit") : null, a.choices.map((c, i) => {
      const on = a.kind === "multi" ? (d || []).includes(i) : d === i;
      const cls = "btn choice" + (on ? " picked" : "") + (done && right.includes(i) ? " right" : "") + (done && on && !right.includes(i) ? " wrong" : "") + (!done && tried.has(i) ? " tried" : "");
      const b = h("button", { type: "button", className: cls, textContent: c, ariaPressed: String(on) });
      b.disabled = !!done || tried.has(i);
      b.onclick = () => set(a.kind === "multi" ? (on ? d.filter((x) => x !== i) : [...(d || []), i]) : i);
      return b;
    }));
  }
  if (a.kind === "number") {
    const val = d === undefined ? "" : String(d);
    const show = h("div", { className: "les-numshow" + (done ? (done.right ? " right" : " wrong") : "") }, h("span", { textContent: val || " " }), a.unit ? h("small", { textContent: a.unit }) : null);
    if (done) return h("div", { className: "col" }, show, done.right ? null : h("span", { className: "les-mute", textContent: "Answer: " + done.words }));
    const key1 = (k) => btn(k === "del" ? "⌫" : k, "les-key", () => set(k === "del" ? val.slice(0, -1) : k === "-" ? (val.startsWith("-") ? val.slice(1) : "-" + val) : (val + k).slice(0, 14)));
    const pad = h("div", { className: "les-keypad" }, ["7", "8", "9", "4", "5", "6", "1", "2", "3", "-", "0", ".", "/", "del"].map(key1));
    return h("div", { className: "les-numwrap" }, show, pad);
  }
  if (a.kind === "blank") {
    const [before, after] = a.text.split(/_{3,}/);
    const box = h("input", { className: "field les-gap" + (done ? (done.right ? " right" : " wrong") : ""), value: d || "", maxLength: 60, ariaLabel: "The missing word", autocomplete: "off" });
    box.disabled = !!done;
    box.oninput = () => { v.draft[key] = box.value; const c = document.querySelector(".les-go"); if (c) c.disabled = !box.value.trim(); };
    box.onkeydown = (e) => { if (e.key === "Enter" && box.value.trim()) lesCheck(v, false); };
    if (!done) setTimeout(() => box.focus({ preventScroll: true }), 0);
    return h("div", { className: "col" }, h("p", { className: "les-blank" }, before || "", box, after || ""), done && !done.right ? h("span", { className: "les-mute", textContent: done.words }) : null);
  }
  if (a.kind === "order") {
    const order = done && done.right !== undefined ? (done.right ? d : done.answer) : d;
    const text = (i) => a.items.find((x) => x.i === i).t;
    const sel = v.pick && v.pick.key === key ? v.pick.at : null;
    return h("ol", { className: "les-order" }, order.map((i, at) => {
      const move = (to) => { const o = [...d]; [o[at], o[to]] = [o[to], o[at]]; v.pick = null; set(o); };
      const row = h("li", { className: "les-orow" + (sel === at ? " sel" : "") + (done ? (done.right ? " right" : "") : "") },
        h("button", { type: "button", className: "les-otext", textContent: text(i), disabled: !!done, ariaLabel: `${text(i)}, place ${at + 1}. Tap, then tap another to swap.`,
          onclick: () => { if (sel === null) { v.pick = { key, at }; lesPaint(); } else if (sel === at) { v.pick = null; lesPaint(); } else move(sel); } }),
        done ? null : btn("↑", "les-arrow", () => move(at - 1)), done ? null : btn("↓", "les-arrow", () => move(at + 1)));
      const [up, down] = row.querySelectorAll(".les-arrow");
      if (up) up.disabled = at === 0; if (down) down.disabled = at === order.length - 1;
      if (up) up.ariaLabel = `Move ${text(i)} up`; if (down) down.ariaLabel = `Move ${text(i)} down`;
      return row;
    }));
  }
  if (a.kind === "sort") {
    const want = done ? a.items.map((it) => done.answer[it.i]) : null;
    return h("div", { className: "les-sort" }, a.items.map((it, k) => h("div", { className: "les-srow" },
      h("span", { className: "les-stext", textContent: it.t }),
      h("div", { className: "les-seg" }, a.buckets.map((b, bi) => {
        const on = d[k] === bi;
        const cls = "btn" + (on ? " picked" : "") + (want && want[k] === bi ? " right" : "") + (want && on && want[k] !== bi ? " wrong" : "");
        const x = h("button", { type: "button", className: cls, textContent: b, ariaPressed: String(on) });
        x.disabled = !!done;
        x.onclick = () => { const o = [...d]; o[k] = bi; set(o); };
        return x;
      })))));
  }
  if (a.kind === "slider") {
    const val = Number(d);
    const shown = done && done.answer !== null && done.answer !== undefined && !done.right ? Number(done.answer) : val;
    const out = h("output", { className: "les-sval", textContent: `${a.var.name} = ${+shown.toFixed(4)}` });
    const range = h("input", { type: "range", className: "les-slider", min: a.var.min, max: a.var.max, step: a.var.step, value: shown, ariaLabel: a.var.name });
    range.disabled = !!done;
    let graph = null, yFix = null;
    if (a.plot) {
      const f = lesFormula(a.plot), ys = [];
      if (f) for (const kv of [a.var.min, a.var.max, a.var.start]) for (let k = 0; k <= 40; k++) { const y = f({ x: a.x[0] + (a.x[1] - a.x[0]) * k / 40, [a.var.name]: kv }); if (Number.isFinite(y)) ys.push(y); }
      for (const p of a.points || []) ys.push(p[1]);
      yFix = ys.length ? [Math.min(...ys, 0), Math.max(...ys, 0)] : null;
      graph = h("div", { className: "les-graphbox" }, lesGraph({ fns: [a.plot], points: a.points, x: a.x }, { [a.var.name]: shown }, yFix));
    }
    range.oninput = () => {
      v.draft[key] = Number(range.value);
      out.textContent = `${a.var.name} = ${+Number(range.value).toFixed(4)}`;
      if (graph) fill(graph, lesGraph({ fns: [a.plot], points: a.points, x: a.x }, { [a.var.name]: Number(range.value) }, yFix));
    };
    return h("div", { className: "les-slidewrap" + (graph ? " two" : "") }, graph, h("div", { className: "col les-slidectl" }, out, range,
      h("div", { className: "row nowrap les-mute" }, h("span", { textContent: String(a.var.min) }), h("div", { className: "grow" }), h("span", { textContent: String(a.var.max) })),
      a.goal ? null : h("span", { className: "les-mute", textContent: "Move it and watch what changes. Then tap Check." })));
  }
  return null;
}
function lesShow(s) {
  if (s.kind === "text") return h("p", { className: "card flat les-text", textContent: s.text });
  if (s.kind === "list") return h("ul", { className: "card flat les-list" }, s.items.map((x) => h("li", { textContent: x })));
  if (s.kind === "recap") return h("div", { className: "card les-recap col" }, lab("Remember"), h("ul", { className: "les-list" }, s.items.map((x) => h("li", { textContent: x }))));
  if (s.kind === "code") return h("pre", { className: "les-code" }, h("code", { textContent: s.text }));
  if (s.kind === "math") return h("div", { className: "les-math" }, s.lines.map((x) => h("div", { textContent: x })));
  if (s.kind === "graph") return h("div", { className: "les-graphbox" }, lesGraph(s));
  if (s.kind === "table") return h("div", { className: "les-tablebox" }, h("table", { className: "les-table" },
    h("thead", {}, h("tr", {}, s.rows[0].map((x) => h("th", { textContent: x })))), h("tbody", {}, s.rows.slice(1).map((r) => h("tr", {}, r.map((x) => h("td", { textContent: x })))))));
  if (s.kind === "compare") return h("div", { className: "les-compare" }, [s.left, s.right].map((side) => h("div", { className: "card flat col" },
    side.title ? h("b", { textContent: side.title }) : null, h("ul", { className: "les-list" }, side.items.map((x) => h("li", { textContent: x }))))));
  return null;
}
function lesEnd(v) {
  const r = v.result || { right: 0, total: 0 }, L = v.lesson, st = r.stats;
  const newBadges = st && v.before ? st.badges.filter((b) => b.have && !(v.before.badges.find((x) => x.key === b.key) || {}).have) : [];
  const line = r.total ? `${r.right} of ${r.total} right first try.` : "Nothing to answer in this one.";
  const lv = st && st.level;
  return h("div", { className: "les-stage les-end col" },
    h("h2", { textContent: v.practice ? "Practice done" : "Lesson done" }),
    h("p", { className: "les-say", textContent: line }),
    h("div", { className: "row les-endstats" },
      h("div", { className: "les-big-num" }, h("b", { textContent: `+${v.practice ? v.gained : (r.xp || 0)}` }), h("span", { textContent: "XP" })),
      st ? h("div", { className: "les-big-num" }, h("b", { textContent: String(st.streak.days) }), h("span", { textContent: st.streak.days === 1 ? "day streak" : "day streak" })) : null,
      r.mastery !== undefined && r.mastery !== null ? h("div", { className: "les-big-num" }, h("b", { textContent: Math.round(r.mastery * 100) + "%" }), h("span", { textContent: "mastered" })) : null),
    lv ? h("div", { className: "col les-level" }, h("span", { className: "les-mute", textContent: `Level ${lv.level}: ${lv.into} of ${lv.need} XP to level ${lv.level + 1}` }),
      h("div", { className: "les-meter" }, h("i", { style: `width:${Math.min(100, (lv.into / lv.need) * 100).toFixed(1)}%` }))) : null,
    st && !st.goal.met ? h("p", { className: "les-mute", textContent: `Daily goal: finish a lesson or answer ${st.goal.need_problems} problems. You've answered ${st.goal.problems} today.` }) : null,
    newBadges.length ? h("div", { className: "row" }, newBadges.map((b) => tag("New badge: " + b.name, "ok"))) : null,
    h("div", { className: "row" },
      v.practice ? btn("Practice 5 more", "main les-big", () => lesPractice(v.from).catch((e) => toast(e.message, "bad")))
        : btn("Practice 5", "main les-big", () => lesPractice({ lesson: L.id }).catch((e) => toast(e.message, "bad"))),
      v.practice ? null : btn("Play again", "les-big", () => lesOpen(L.id)),
      v.practice ? null : btn("To notes", "les-big", async () => { const x = await api("/api/lessons/to_notes", { id: L.id }); toast(x.said || "Saved to your notes.", "good"); }),
      btn("Back to lessons", "les-big", () => { les.view = null; lesPaint(); })));
}
addEventListener("keydown", (e) => {
  if (sheetName !== "lessons" || !les.view || !/^(play|wire)$/.test(les.view.kind)) return;
  const t = e.target; if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
  const v = les.view;
  if (v.kind === "wire") {
    const n = v.guide.steps.length;
    if (e.key === "ArrowRight" && v.pos < n - 1) { e.preventDefault(); v.pos += 1; lesPaint(); }
    if (e.key === "ArrowLeft" && v.pos > 0) { e.preventDefault(); v.pos -= 1; lesPaint(); }
    return;
  }
  const n = v.steps.length, s = v.steps[v.pos], r = v.res[String(v.pos)];
  const settled = v.pos < n && (!s.ask || (r && r.done));
  if ((e.key === "ArrowRight" || e.key === "Enter") && settled) { e.preventDefault(); lesGo(v, v.pos + 1); }
  else if (e.key === "Enter" && v.pos < n && s.ask && lesHas(s.ask, v.draft[String(v.pos)])) { e.preventDefault(); lesCheck(v, false); }
  if (e.key === "ArrowLeft" && v.pos > 0 && v.pos < n) { e.preventDefault(); lesGo(v, v.pos - 1); }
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
  return h("li", { className: "les-node card col les-" + n.status + (n.current ? " les-current" : "") },
    h("div", { className: "row nowrap" }, h("span", { className: "les-dot", textContent: String(i + 1) }), h("b", { className: "grow les-title", textContent: n.title }),
      n.current ? tag("You're here", "acc") : null, making ? tag("Making", "acc") : tag(word, cls), n.status === "done" && n.total ? h("span", { className: "les-mute", textContent: `${n.score} of ${n.total} right` }) : null),
    n.mastery !== null && n.mastery !== undefined ? h("div", { className: "row nowrap les-mastery" }, h("div", { className: "les-meter grow" }, h("i", { style: `width:${Math.round(n.mastery * 100)}%` })),
      h("span", { className: "les-mute", textContent: `${Math.round(n.mastery * 100)}% mastered` })) : null,
    h("div", { className: "row" }, main, up, down, btn("Rename", "", () => { les.renaming = n.id; lesPaint(); }),
      btn("Remove", "", async () => { if (!await holdOk(`Take "${n.title}" off the path? Its lesson stays in your library.`)) return; await api("/api/lessons/path/remove", { id: n.id }); lesPaint(); })));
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
      btn("Delete", "", async () => { if (!await holdOk(`Delete the guide "${g.title}"?`)) return; await api("/api/lessons/wiring/delete", { id: g.id }); toast("Deleted.", "good"); lesPaint(); }))));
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
        btn("Remove", "", async () => { if (!await holdOk(`Remove step ${i + 1}?`)) return; await save(g.steps.filter((_, j) => j !== i)); v.edit = null; lesPaint(); })));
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
