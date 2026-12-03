/* Topic threads for the assistant chat. Every question lands in its own thread (a class or project, "Office", or "General"),
   the chat shows one thread at a time, and only that thread's last turns go to the brain as history.
   No brain call decides the topic; the rules are plain and run in this order:
     1. the question looks like office business (Kind Koalas, grants, donors...)        -> "Office"
     2. a class or project name appears in the question                                -> that project
     3. the user is standing on a class or project screen                              -> that project
     4. the user is on an Office screen                                                -> "Office"
     5. it clearly continues the last thread (asked within 10 minutes, starts with
        "and" / "also" / "why" / "more"..., or is very short)                          -> the same thread
     6. otherwise                                                                      -> "General"
   Office and non-office never share a thread. Messages saved before this file existed have no thread and count as "General".
   hub-assistant.js calls these globals behind typeof checks, so the chat still works without this file:
     threadPick(text, where) -> name       threadLog(log, cur) -> list        threadShown(log) -> list
     threadCap(log) -> list                threadBar(repaint) -> element
   Load it after hub-assistant.js. The pure parts are checked in tests/threads_test.js. */
(function () {
  const root = typeof window !== "undefined" ? window : globalThis;
  const GENERAL = "General", OFFICE = "Office", ALL = "All";
  const PER_THREAD = 6;                 // saved messages kept per thread (the chat's own overall cap of 12 still applies on top)
  const WINDOW_MS = 10 * 60 * 1000;     // "asked within about 10 minutes" counts as continuing
  const OFFICE_WORDS = /\b(kind koalas?|koalas?|grants?|donors?|funders?|outreach|nonprofit|non-profit|the office|office agents?)\b/i;
  const CONTINUES = /^\s*(and|also|plus|so|but|then|what about|how about|why|how come|more|explain (that|it|this)|tell me more|go on|continue|again|simpler|can you (explain|say|show)|what does that)\b/i;
  const keepWords = (text) => String(text || "").trim().split(/\s+/).filter(Boolean);

  const thr = (m) => (m && m.thread) || GENERAL;
  const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

  /* ----- pure rules (no browser needed) ----- */
  function findProject(text, names) {
    const t = String(text || ""), hits = [];
    for (const raw of names || []) {
      const n = String(raw || "").trim();
      if (n.length < 2 || n === GENERAL || n === OFFICE) continue;
      const m = new RegExp("(^|[^a-z0-9])" + esc(n).replace(/\s+/g, "\\s+") + "($|[^a-z0-9])", "i").exec(t);
      if (m) hits.push({ n, at: m.index, len: n.length });
    }
    hits.sort((a, b) => b.len - a.len || a.at - b.at);       // the longest name wins ("AP Bio" over "Bio")
    return hits.length ? hits[0].n : "";
  }
  const onOffice = (where) => /^office\b/i.test((where && where.screen) || "");
  const looksOffice = (text) => OFFICE_WORDS.test(String(text || ""));

  /* log is newest first. touch is { thread, at } for the last question asked. */
  function choose(text, where, log, touch, names, now) {
    where = where || {};
    if (looksOffice(text)) return OFFICE;
    const named = findProject(text, [...(names || []), where.project].filter(Boolean));
    if (named) return named;
    if (where.project) return where.project;
    if (onOffice(where)) return OFFICE;
    const last = log && log.length ? thr(log[0]) : "";
    if (last) {
      const recent = touch && touch.thread === last && now - touch.at <= WINDOW_MS;
      const words = keepWords(text);
      if (recent || CONTINUES.test(text) || words.length <= 3) {
        if (last !== OFFICE) return last;                     // an Office thread is only continued from an Office question (rules 1 and 4)
      }
    }
    return GENERAL;
  }

  /* the log, newest first, with at most `per` messages from each thread */
  function capPerThread(log, per) {
    const seen = {}, out = [];
    for (const m of log || []) { const k = thr(m); seen[k] = (seen[k] || 0) + 1; if (seen[k] <= per) out.push(m); }
    return out;
  }
  function summary(log) {            // threads that have messages, most recent first, with counts
    const order = [], count = {};
    for (const m of log || []) { const k = thr(m); if (!count[k]) { count[k] = 0; order.push(k); } count[k]++; }
    return order.map((name) => ({ name, count: count[name] }));
  }

  /* ----- the little bit of state ----- */
  const S = { view: ALL, note: null, names: [], touch: null, bar: null };
  try { S.touch = JSON.parse(store.get("asstThreadTouch", "null")); } catch (e) { S.touch = null; }
  const liveLog = () => (typeof asst !== "undefined" && asst && asst.log) || [];

  async function loadNames() {
    if (typeof api !== "function") return;
    try { const d = await api("/api/projects"); S.names = (d.projects || []).map((p) => (typeof p === "string" ? p : p && p.name)).filter(Boolean); } catch (e) {}
  }

  /* Called when a question is created. Returns its thread and, when the topic changed, switches the view and sets the "New topic" line. */
  function pick(text, where) {
    const log = liveLog(), now = Date.now();
    const thread = choose(text, where, log, S.touch, S.names, now);
    const prev = log.length ? thr(log[0]) : "";
    const onScreen = S.view !== ALL ? S.view : prev;
    S.note = null;
    if (log.length && onScreen && thread !== onScreen) { S.view = thread; S.note = { to: thread, from: onScreen, text: String(text || "") }; }
    else if (S.view !== ALL) S.view = thread;
    S.touch = { thread, at: now };
    try { store.set("asstThreadTouch", JSON.stringify(S.touch)); } catch (e) {}
    return thread;
  }

  /* ----- hooks used by hub-assistant.js ----- */
  const history = (log, cur) => (cur ? (log || []).filter((m) => thr(m) === thr(cur)) : log);
  const cap = (log) => capPerThread(log, PER_THREAD);
  function shown(log) {
    const list = cap(log);
    if (S.view !== ALL && !list.some((m) => thr(m) === S.view)) S.view = ALL;      // that thread was cleared or aged out
    refreshBar(list);
    return S.view === ALL ? list : list.filter((m) => thr(m) === S.view);
  }

  /* ----- the chip row ----- */
  function refreshBar(list) {
    const b = S.bar;
    if (!b || !b.el.isConnected) return;
    const threads = summary(list || cap(liveLog()));
    const chip = (label, active, fn) => { const c = btn(label, "sm" + (active ? " main" : ""), fn); c.style.minHeight = "44px"; c.setAttribute("aria-pressed", active ? "true" : "false"); return c; };
    const go = (name) => { S.view = name; b.repaint(); };
    const kids = [];
    if (threads.length) {
      kids.push(h("div", { className: "row", role: "group", ariaLabel: "Topics" },
        chip("All", S.view === ALL, () => go(ALL)),
        threads.map((t) => chip(`${t.name} ${t.count}`, S.view === t.name, () => go(t.name)))));
      if (S.note && S.view === S.note.to) {
        const n = S.note;
        kids.push(h("div", { className: "row" }, h("span", { className: "muted asstnote", textContent: "New topic: " + n.to }),
          btn("Put it back in " + n.from, "sm", () => {
            const m = liveLog().find((x) => thr(x) === n.to && x.me === n.text);
            if (m) { m.thread = n.from; if (typeof asstKeep === "function") asstKeep(); }
            S.note = null; S.view = n.from; b.repaint();
          })));
      }
      if (S.view !== ALL) kids.push(h("div", { className: "row" }, btn("Clear " + S.view, "sm danger", async () => {
        const name = S.view;
        if (!await holdOk(`Clear everything in ${name}? Your other topics stay.`)) return;
        asst.log = asst.log.filter((m) => thr(m) !== name || m.waiting);
        if (typeof asstKeep === "function") asstKeep();
        S.note = null; S.view = ALL; b.repaint();
      })));
    }
    b.el.replaceChildren(...kids);
  }
  function bar(repaint) {
    loadNames();
    const el = h("div", { className: "col", style: "gap:8px" });
    S.bar = { el, repaint: () => { if (typeof repaint === "function") repaint(); } };
    refreshBar();
    return el;
  }

  root.threadPick = pick; root.threadLog = history; root.threadShown = shown; root.threadCap = cap; root.threadBar = bar;
  if (typeof module !== "undefined" && module.exports) module.exports = { choose, findProject, capPerThread, summary, history, thr, PER_THREAD, WINDOW_MS };
  if (typeof document !== "undefined") setTimeout(loadNames, 2500);
})();
