/* Pi Hub - "Open my tabs": a task's pages opened on the PC in one named, coloured Chrome tab group.
   wsBar(kind, id, opts) is the strip on each task screen (Research flow, Factory ticket, mission, Coding agent):
   Open my tabs, and once the task is done, Close tabs / Collapse (only when you tap them, never by itself).
   When a chat tab the task needs isn't open it offers "Open it" (opens the group, waits for the tab to connect,
   then the task carries on) next to the stand-in. wsCard(w) is the assistant's proposed list with an Open them tap.
   It only opens and arranges tabs: nothing is typed or sent into them. Server side: pi/workspace.py. Uses hub.js helpers. */
"use strict";

const wsCache = new Map();          // "kind:id" -> {at, plan}: the screens redraw every few seconds, the plan is asked for at most every 20 s
const wsGet = async (kind, id, fresh) => {
  const k = `${kind}:${id}`, c = wsCache.get(k);
  if (c && !fresh && Date.now() - c.at < 20000) return c.plan;
  const plan = await api(`/api/workspace/plan?kind=${esc(kind)}&id=${esc(id)}&groups=1`);
  wsCache.set(k, { at: Date.now(), plan });
  return plan;
};
const wsSaid = (r) => {
  const n = (r.opened || 0) + (r.reused || 0), bits = [`${n} tab${n === 1 ? "" : "s"} ready in Chrome`];
  if (r.reused) bits.push(`${r.reused} already open`);
  if ((r.refused || []).length) bits.push(`${r.refused.length} refused (${r.refused[0].why})`);
  if ((r.still_missing || []).length) bits.push(`still waiting for ${r.still_missing.map(short).join(", ")}`);
  if (r.carried_on) bits.push(r.carried_on);
  return bits.join(". ") + ".";
};

function wsBar(kind, id, opts) {
  opts = opts || {};
  const box = h("div", { className: "wsbar row tight" });
  const paint = (p) => {
    if (!p) return;
    const done = opts.done != null ? opts.done : p.done;
    const open = btn(`Open my tabs${p.tabs.length ? ` (${p.tabs.length})` : ""}`, "sm", async () => {
      const r = await api("/api/workspace/open", { kind, id }); toast(wsSaid(r), r.errors && r.errors.length ? "bad" : "good", 6000); refresh(true);
    });
    if (!p.tabs.length) open.disabled = true;
    const missing = (p.missing || []).length ? h("div", { className: "row tight wsmissing" }, tag("Tab not open", "warn"),
      h("span", { className: "muted small", textContent: `${p.missing.map(short).join(", ")} ${p.missing.length === 1 ? "isn't" : "aren't"} open in Chrome. ${kind === "ticket" ? "A stand-in from the crew takes its turn, or" : "It is skipped, or"}` }),
      btn("Open it", "sm main", async (b) => {
        b.textContent = "Opening and waiting…";
        const r = await api("/api/workspace/open", { kind, id, carry_on: true }); toast(wsSaid(r), (r.still_missing || []).length ? "bad" : "good", 7000); refresh(true);
        if (opts.after) opts.after();
      })) : null;
    const shut = (mode) => btn(mode === "collapse" ? "Collapse" : "Close tabs", "sm ghost", async () => {
      const r = await api("/api/workspace/close", { kind, id, mode }); const n = (r.done || []).reduce((a, x) => a + (x.tabs || 0), 0);
      toast(mode === "collapse" ? "Tab group collapsed" : `Closed ${n} tab${n === 1 ? "" : "s"}`, "good"); refresh(true);
    });
    const after = done && p.group_open ? [h("span", { className: "muted small", textContent: "Done. Its tab group is still open:" }), shut("close"), shut("collapse")]
      : p.group_open ? [shut("collapse"), shut("close")] : [];
    fill(box, open, after, p.note ? h("span", { className: "muted small", textContent: p.note }) : null, missing);
  };
  const refresh = async (fresh) => { try { paint(await wsGet(kind, id, fresh)); } catch (e) { fill(box, h("span", { className: "muted small", textContent: "Tabs: " + e.message })); } };
  const c = wsCache.get(`${kind}:${id}`);
  if (c) paint(c.plan);
  refresh(false);
  if (opts.links) box.append(wsLinks(id, () => refresh(true)));
  return box;
}

/* A mission's own links (they go into its tab group with the Resource Vault links for the project) */
function wsLinks(project, changed) {
  const wrap = h("details", { className: "fold wslinks" }, h("summary", { textContent: "Links for this mission" }));
  const list = h("div", { className: "col", style: "gap:4px" }), url = h("input", { className: "field grow", placeholder: "https://…", maxLength: 2000 });
  const name = h("input", { className: "field", placeholder: "Name (optional)", maxLength: 120 });
  const draw = (links) => fill(list, links.length ? links.map((l) => h("div", { className: "row tight" }, h("span", { className: "grow small", textContent: l.title || l.url }),
    btn("Remove", "sm ghost", async () => { draw((await api("/api/workspace/links/delete", { id: l.id })).links); changed(); }))) : h("span", { className: "muted small", textContent: "None yet. Resource Vault links filed under this project are added too." }));
  const add = btn("Add link", "sm", async () => { if (!url.value.trim()) return toast("Paste an address first", "bad"); draw((await api("/api/workspace/links", { project, url: url.value, title: name.value })).links); url.value = name.value = ""; changed(); });
  wrap.ontoggle = async () => { if (wrap.open) { try { draw((await api(`/api/workspace/links?project=${esc(project)}`)).links); } catch (e) { fail(e); } } };
  wrap.append(list, h("div", { className: "row" }, url, name, add));
  return wrap;
}

/* The assistant proposed tabs for a task: the list, and Open them (or that they already opened) */
function wsCard(w) {
  const box = h("div", { className: "card flat wscard" });
  const draw = () => fill(box, h("div", { className: "row tight" }, tag("Tabs", "acc"), h("b", { className: "grow", textContent: w.title })),
    h("ul", { className: "small" }, w.tabs.map((t) => h("li", { textContent: t.label && t.label !== t.url ? `${t.label} · ${t.url}` : t.url }))),
    (w.refused || []).length ? h("div", { className: "muted small", textContent: `Left out: ${w.refused.map((x) => x.url).join(", ")} (${w.refused[0].why})` }) : null,
    w.error ? h("div", { className: "small", style: "color:var(--bad)", textContent: w.error }) : null,
    w.opened ? h("div", { className: "muted small", textContent: w.said || "Opened on the PC." })
      : w.dropped ? h("div", { className: "muted small", textContent: "Not opened." })
      : h("div", { className: "row" }, btn("Open them", "main sm", async () => { const r = await api("/api/workspace/open", { kind: "assistant", id: w.id }); w.opened = true; w.said = wsSaid(r); toast(w.said, "good", 6000); draw(); }),
        btn("No thanks", "sm ghost", async () => { await api("/api/workspace/drop", { id: w.id }); w.dropped = true; draw(); })));
  draw();
  return box;
}

document.head.append(h("style", { textContent: ".wsbar{margin-top:6px;align-items:center;flex-wrap:wrap}.wsbar .wsmissing{flex-basis:100%}.wscard ul{margin:4px 0 6px 18px;padding:0}.wslinks{flex-basis:100%}" }));

/* ---------- Tabs app (extension 0.4.1): spotlight, groups (sleep / lock / save), saved sessions, rules, leftovers ----------
   Rules come first and apply the moment they're saved. Only leftover tabs (no rule matched) can be shown to the Pi's own
   model, and only when you tap "Suggest groups"; nothing moves until you confirm. Only http(s) tabs; nothing is typed. */
const TAB_COLORS = ["grey", "blue", "red", "yellow", "green", "pink", "purple", "cyan", "orange"];
const tabsUi = { q: "", leftovers: null, suggestion: null };

function openTabsApp() {
  openSheet("tabs", "Tabs", async (body, tools) => {
    if (typeof allApps === "function") tools.append(allApps());
    const live = () => sheetName === "tabs";
    const section = (title, ...kids) => h("div", { className: "card flat tabs-sec" }, h("h3", { textContent: title }), ...kids);
    const say = (e) => toast(e.message || String(e), "bad");
    const note = (text) => h("span", { className: "muted small", textContent: text });
    const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

    /* spotlight: title and address only, tap to bring it forward on the PC */
    const q = h("input", { className: "field grow", type: "search", placeholder: "Find an open tab (title or address)", value: tabsUi.q, autocomplete: "off", ariaLabel: "Find an open tab" });
    const hits = h("div", { className: "col", style: "gap:4px" });
    let timer = null;
    const focus = async (t) => { try { await api("/api/workspace/focus", { profile: t.profile, id: t.id }); toast("Brought forward on the PC", "good"); } catch (e) { say(e); } };
    const search = async () => {
      tabsUi.q = q.value;
      try {
        const r = await api(`/api/workspace/spotlight?q=${esc(q.value)}`);
        if (!live()) return;
        fill(hits, r.tabs.length ? r.tabs.map((t) => h("button", { type: "button", className: "tabs-hit", onclick: () => focus(t) },
          h("b", { textContent: t.title || t.host }), note(`${t.host}${t.group ? " · " + t.group : ""}${t.asleep ? " · asleep" : ""}`)))
          : note(q.value ? "No open tab matches." : "Type to search your open tabs."));
      } catch (e) { fill(hits, note(e.message)); }
    };
    q.oninput = () => { clearTimeout(timer); timer = setTimeout(search, 250); };

    /* PiHub groups on the PC */
    const groupsBox = h("div", { className: "col", style: "gap:6px" });
    const loadGroups = async () => {
      let gs = [];
      try { gs = (await api("/api/workspace/groups")).groups || []; } catch (e) { return fill(groupsBox, note(e.message)); }
      if (!live()) return;
      fill(groupsBox, gs.length ? gs.map((g) => {
        const name = g.title.replace(/^PiHub · /, "");
        const sleep = btn("Sleep", "sm", async () => {
          try { const d = ((await api("/api/workspace/sleep", { title: g.title, profile: g.profile })).done || [])[0] || {}; toast(d.error || `${plural(d.slept || 0, "tab")} asleep (still open)`, d.error ? "bad" : "good"); loadGroups(); } catch (e) { say(e); }
        });
        const lock = btn(g.locked ? "Unlock" : "Lock", "sm", async () => { try { await api("/api/workspace/lock", { title: g.title, profile: g.profile, locked: !g.locked }); loadGroups(); } catch (e) { say(e); } });
        const save = btn("Save as session", "sm", async () => {
          const n = prompt("Name this session", name); if (!n) return;
          try { const r = await api("/api/workspace/sessions/save", { title: g.title, name: n, color: g.color, profile: g.profile }); toast(`Saved ${plural(r.pages, "page")} as "${r.name}"`, "good"); loadSessions(); } catch (e) { say(e); }
        });
        return h("div", { className: "row tight tabs-group" }, h("span", { className: "dot", style: `background:${g.color}` }), h("b", { className: "grow", textContent: `${name} (${g.tabs})` }),
          g.locked ? tag("Locked", "warn") : null, g.asleep ? tag(`${g.asleep} asleep`) : null, sleep, lock, save);
      }) : note("No PiHub tab groups open on the PC."));
    };

    /* saved sessions */
    const sessBox = h("div", { className: "col", style: "gap:6px" });
    const loadSessions = async () => {
      let ss = [];
      try { ss = (await api("/api/workspace/sessions")).sessions; } catch (e) { return fill(sessBox, note(e.message)); }
      if (!live()) return;
      fill(sessBox, ss.length ? ss.map((s) => h("div", { className: "row tight" }, h("span", { className: "dot", style: `background:${s.color}` }), h("span", { className: "grow", textContent: `${s.name} · ${plural(s.pages.length, "page")}` }),
        btn("Reopen", "sm main", async () => { try { const r = await api("/api/workspace/sessions/open", { id: s.id }); toast(wsSaid(r), "good"); loadGroups(); } catch (e) { say(e); } }),
        btn("Delete", "sm ghost", async () => { if (!await holdOk(`Delete the session "${s.name}"?`)) return; await api("/api/workspace/sessions/delete", { id: s.id }).catch(say); loadSessions(); })))
        : note("Save a group above to reopen it later."));
    };

    /* rules: the settings for sorting */
    const rulesBox = h("div", { className: "col", style: "gap:4px" });
    const pat = h("input", { className: "field grow", placeholder: "github.com  or  docs.google.com/document*", autocomplete: "off", ariaLabel: "Site or address pattern" });
    const gname = h("input", { className: "field", placeholder: "Group name", maxLength: 40, ariaLabel: "Group name" });
    const color = h("select", { className: "field", ariaLabel: "Group colour" }, TAB_COLORS.map((c) => new Option(c, c)));
    color.value = "blue";
    const drawRules = (rs) => fill(rulesBox, rs.length ? rs.map((r) => h("div", { className: "row tight" }, h("span", { className: "dot", style: `background:${r.color}` }), h("code", { className: "grow", textContent: r.pattern }), h("span", { textContent: "→ " + r.title }),
      btn("Remove", "sm ghost", async () => { try { drawRules((await api("/api/workspace/rules/delete", { id: r.id })).rules); } catch (e) { say(e); } })))
      : note("No rules yet. A rule puts every tab from a site (or address pattern) into a named group."));
    const addRule = btn("Add rule", "sm main", async () => {
      try {
        const r = await api("/api/workspace/rules", { pattern: pat.value, title: gname.value, color: color.value });
        drawRules(r.rules); pat.value = "";
        if (r.applied) { toast(`Rule saved. ${plural(r.applied.grouped, "tab")} sorted.`, "good"); tabsUi.leftovers = r.applied.leftovers; tabsUi.suggestion = null; drawLeft(); loadGroups(); }
        else toast(r.note || "Rule saved", "good");
      } catch (e) { say(e); }
    });

    /* leftovers: no rule matched; AI only if you ask, and only a suggestion */
    const leftBox = h("div", { className: "col", style: "gap:4px" });
    const applySuggestion = async (remember) => {
      try {
        const r = await api("/api/workspace/suggest/apply", { groups: tabsUi.suggestion, remember });
        toast(`${plural(r.grouped, "tab")} grouped${remember ? ", rules saved" : ""}`, "good");
        tabsUi.suggestion = null; tabsUi.leftovers = null; if (r.rules) drawRules(r.rules); drawLeft(); loadGroups();
      } catch (e) { say(e); }
    };
    const drawLeft = () => {
      const left = tabsUi.leftovers, sug = tabsUi.suggestion;
      if (!left) return fill(leftBox, note("Tap Sort my tabs now to apply your rules."));
      if (sug) return fill(leftBox, sug.length ? [note("Suggested by the Pi's own model. Nothing has moved yet."),
        ...sug.map((g) => h("div", { className: "card flat" }, h("b", { textContent: g.title }), h("ul", { className: "small" }, g.tabs.map((t) => h("li", { textContent: `${t.title || t.host} (${t.host})` }))))),
        h("div", { className: "row" }, btn("Group them", "sm main", () => applySuggestion(false)), btn("Group them and make rules", "sm", () => applySuggestion(true)),
          btn("No thanks", "sm ghost", () => { tabsUi.suggestion = null; drawLeft(); }))]
        : [note("The model had no suggestion."), btn("OK", "sm", () => { tabsUi.suggestion = null; drawLeft(); })]);
      fill(leftBox, left.length ? [note(`${plural(left.length, "tab")} no rule matched:`),
        h("ul", { className: "small" }, left.slice(0, 15).map((t) => h("li", { textContent: `${t.title || t.host} (${t.host})` }))),
        h("div", { className: "row" }, btn("Suggest groups", "sm", async (b) => { b.textContent = "Thinking…"; try { tabsUi.suggestion = (await api("/api/workspace/suggest", { tabs: left })).groups; } catch (e) { say(e); } drawLeft(); }),
          note("Shows only these tabs' titles and sites to the Pi's own model."))]
        : note("Every web tab matched a rule (or is in your own group)."));
    };
    const sortNow = btn("Sort my tabs now", "sm main", async (b) => {
      b.disabled = true;
      try { const r = await api("/api/workspace/tidy", {}); tabsUi.leftovers = r.leftovers; tabsUi.suggestion = null; toast(`${plural(r.grouped, "tab")} sorted by your rules`, "good"); drawLeft(); loadGroups(); } catch (e) { say(e); }
      b.disabled = false;
    });

    fill(body,
      section("Find a tab", h("div", { className: "row nowrap" }, q), hits),
      section("PiHub groups", groupsBox, note("Sleep frees a group's memory without closing it. A locked group is never closed by Pi Hub.")),
      section("Saved sessions", sessBox),
      section("Rules", note("Rules run first and apply as soon as you save one. A site matches its subdomains; use * in an address pattern."),
        rulesBox, h("div", { className: "row" }, pat, gname, color, addRule)),
      section("Sort", h("div", { className: "row" }, sortNow), leftBox));
    try { drawRules((await api("/api/workspace/rules")).rules); } catch (e) { fill(rulesBox, note(e.message)); }
    drawLeft(); search(); loadGroups(); loadSessions();
  });
}
if (typeof APPS !== "undefined") APPS.push(["tabs", "Tabs", "Find, sort, sleep, lock and save your PC's Chrome tabs", "#60a5fa", '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 9h18M8 5v4"/>', () => openTabsApp()]);
document.head.append(h("style", { textContent: ".tabs-sec{margin-bottom:10px}.tabs-sec ul{margin:4px 0 6px 18px;padding:0}.tabs-hit{display:flex;flex-direction:column;align-items:flex-start;text-align:left;background:none;border:1px solid var(--line,#3334);border-radius:8px;padding:6px 8px;color:inherit;cursor:pointer}.tabs-group{align-items:center;flex-wrap:wrap}.tabs-sec .dot{width:10px;height:10px;border-radius:50%;display:inline-block;flex:none}" }));
