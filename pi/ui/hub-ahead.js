/* Pi Hub - Ready for you: what Coco prepared before you asked, Coco's own check-ins, and the heartbeat checklist.
   Ready: each item says what it is, why Coco made it, what it was built from and when, and has Open, Use it (files it
   where it belongs, with Undo), Not this time and Never do this kind. A draft with facts your notes don't back up is
   flagged in yellow, never hidden. Check-ins: every one Coco (or you) put on the list, with Cancel and Snooze.
   Heartbeat: the checklist you can edit, one thing per line, and a log of every look (and what it cost).
   Also: a count on the pill's panel and a card on the morning page ("3 things ready for you").
   Nothing here sends anything anywhere. Server side: pi/ahead.py, pi/pulses.py, pi/heartbeat.py. Uses hub.js helpers. */
"use strict";

const ahead = { tab: "ready", ready: 0 };
const AHEAD_TABS = [["ready", "Ready for you"], ["pulses", "Check-ins"], ["beat", "Heartbeat"], ["set", "Settings"]];
const aheadWho = (by) => ({ "cli:claude": "Claude", "cli:gemini": "Gemini", "cli:codex": "Codex", local: "this Pi", rules: "plain rules" }[by] || by || "Coco");

async function readAhead() {
  try { ahead.ready = (await api("/api/ahead/count")).ready || 0; } catch (e) { ahead.ready = 0; }
}

/* one prepared thing */
function aheadContent(it) {
  const c = it.content || {};
  if (c.text) return h("pre", { className: "ahead-text", textContent: c.text });
  if (c.mistakes) return h("div", { className: "col" }, c.mistakes.map((m) => h("div", { className: "asstline" }, h("b", { textContent: m.question }), h("span", { textContent: `Right answer: ${m.right_answer}` }))));
  if (c.page) {
    const p = c.page, rows = [...(p.late || []).map((x) => `Late: ${x.title}`), ...(p.today || []).map((x) => `Due ${x.when || "today"}: ${x.title}`), ...(p.tomorrow || []).map((x) => `Next day: ${x.title}`)];
    return h("div", { className: "col" }, p.first ? h("b", { textContent: `Start with: ${p.first.text}` }) : null, rows.length ? rows.map((t) => h("span", { textContent: t })) : h("span", { className: "muted", textContent: "Nothing due." }));
  }
  if (c.week) return h("div", { className: "col" }, h("b", { textContent: `Week of ${c.week.range}` }), (c.week.plan || []).map((x) => h("span", { textContent: `${x.text} (${x.when})` })));
  return h("span", { className: "muted", textContent: "Nothing to show." });
}

function aheadAudit(it) {
  const a = it.audit || {};
  if (!a.words) return null;
  const rows = (a.claims || []).filter((x) => x.verdict !== "supported").slice(0, 6).map((x) => h("div", { className: "muted small", textContent: `Not in your notes: ${x.claim}` }));
  return h("div", { className: "card flat " + (a.flag ? "ahead-flag" : "ahead-ok") }, h("b", { textContent: a.flag ? "Check this before you use it" : "Checked against your notes" }), h("div", { className: "small", textContent: a.words }), rows);
}

function aheadCard(it, repaint) {
  const call = async (path, body, said) => { const r = await api(path, body); if (said || r.said) toast(said || r.said, "good"); repaint(); return r; };
  const shown = h("div", { className: "col", hidden: true });
  const open = btn("Open", "", async () => { const r = await api("/api/ahead/open", { id: it.id }); fill(shown, aheadAudit(r.item), aheadContent(r.item)); shown.hidden = !shown.hidden; });
  const acts = [];
  if (it.status === "ready") {
    acts.push(open, btn("Use it", "main", async () => {
      const r = await call("/api/ahead/use", { id: it.id });
      if (it.kind === "mistakes" && typeof openMistakes === "function") openMistakes(it.project, "due");
      else if (it.kind === "morning" && typeof openMorning === "function") openMorning();
      else if (it.kind === "week" && typeof openWeek === "function") openWeek();
      return r;
    }), btn("Not this time", "", () => call("/api/ahead/dismiss", { id: it.id }, "Put away.")),
    btn("Never do this kind", "", async () => { if (await holdOk(`Stop Coco making "${it.label}" for good? You can switch it back on in Settings.`)) return call("/api/ahead/dismiss", { id: it.id, never: true }, "Coco won't make these again."); }));
  } else if (it.status === "used" && it.can_undo) acts.push(btn("Undo", "", () => call("/api/ahead/undo", { id: it.id })));
  else if (it.status === "failed" || it.status === "gave_up") acts.push(btn("Try again", "", () => call("/api/ahead/retry", { id: it.id }, "It's back in the queue.")));
  const state = { ready: ["Ready", "ok"], used: ["Used", ""], failed: ["Will try again", "warn"], gave_up: ["Couldn't make it", "bad"], queued: ["Coming up", ""], working: ["Working on it", ""] }[it.status] || [it.status, ""];
  const flag = it.audit && it.audit.flag && it.status === "ready" ? tag("Check it", "warn") : null;
  return h("div", { className: "card col ahead-item" },
    h("div", { className: "row nowrap" }, h("div", { className: "grow" }, h("h3", { textContent: it.title }), h("div", { className: "muted small", textContent: `${it.label}${it.project ? " · " + it.project : ""}${it.finished ? " · made " + ago(it.finished) : ""}${it.made_by ? " by " + aheadWho(it.made_by) : ""}` })), flag, tag(state[0], state[1])),
    h("div", { textContent: `Why: ${it.why}` }),
    (it.used || []).length ? h("div", { className: "muted small", textContent: "Built from: " + it.used.join("; ") }) : null,
    it.error && it.status !== "ready" ? h("div", { className: "muted small", textContent: it.error }) : null,
    it.where && it.status === "ready" ? h("div", { className: "muted small", textContent: `Use it: ${it.where}. Nothing is sent to anyone.` }) : null,
    acts.length ? h("div", { className: "row tight" }, acts) : null, shown);
}

function aheadAway(a) {
  if (!a || !(a.made.length || a.closed.length || a.raised.length)) return null;
  const bits = [];
  if (a.made.length) bits.push(`made ${a.made.length} thing${a.made.length === 1 ? "" : "s"} for you (${a.made.slice(0, 3).join(", ")})`);
  if (a.closed.length) bits.push(`closed ${a.closed.length} check-in${a.closed.length === 1 ? "" : "s"} that sorted themselves out`);
  if (a.raised.length) bits.push(`flagged ${a.raised.length} that still need you`);
  if (a.beats) bits.push(`went down your heartbeat list ${a.beats} time${a.beats === 1 ? "" : "s"}`);
  return h("div", { className: "card accent col" }, lab("While you were away"), h("div", { textContent: "Coco " + bits.join(", ") + "." }));
}

/* the tabs */
function aheadReady(d, repaint) {
  const ready = d.items.filter((x) => x.status === "ready"), rest = d.items.filter((x) => x.status !== "ready");
  const b = d.budget, left = `Today: ${b.day_left} more can be made, ${b.brain_left} brain call${b.brain_left === 1 ? "" : "s"} left${b.night ? `, ${b.night_left} more tonight` : ""}.`;
  return h("div", { className: "col" }, aheadAway(d.away),
    h("div", { className: "row nowrap" }, h("span", { className: "grow muted", textContent: d.settings.on ? left : "Ready for you is switched off (Settings)." }),
      btn("Look for work now", "sm", async () => { const r = await api("/api/ahead/run", {}); toast(r.turn.why, "good", 5000); repaint(); })),
    ready.length ? ready.map((it) => aheadCard(it, repaint)) : empty("Nothing ready yet", "When the hub is quiet (or overnight), Coco looks at what's coming up and prepares study guides, outlines and briefs from your own notes. They show up here."),
    rest.length ? [lab("Earlier and coming up"), rest.map((it) => aheadCard(it, repaint))] : null);
}

function aheadPulses(list, repaint) {
  const what = h("input", { type: "text", placeholder: "What to check, like: Science fair abstract started?" });
  const whenBox = h("input", { type: "text", placeholder: "When, like: Thursday 4pm" });
  const rep = h("select", {}, [["", "Once"], ["daily", "Every day"], ["weekly", "Every week"]].map(([v, t]) => h("option", { value: v, textContent: t })));
  const add = btn("Add a check-in", "main", async () => { const r = await api("/api/pulses", { what: what.value, when: whenBox.value, repeat: rep.value }); paintList(r.pulses); what.value = whenBox.value = ""; toast("Added.", "good"); });
  const box = h("div", { className: "col" });
  const paintList = (ps) => fill(box, ps.length ? ps.map((p) => h("div", { className: "card col" },
    h("div", { className: "row nowrap" }, h("div", { className: "grow" }, h("b", { textContent: p.title }), h("div", { className: "muted small", textContent: `${p.status === "waiting" ? "Checks " + p.when : { closed: "Closed by itself", raised: "Flagged in Lookout", cancelled: "Cancelled" }[p.status] || p.status} · made by ${p.made_by === "hari" ? "you" : "Coco"}${p.repeat ? " · " + p.repeat : ""}` })),
      p.status === "waiting" || p.status === "raised" ? btn("Snooze a day", "sm", async () => paintList((await api("/api/pulses/snooze", { id: p.id, hours: 24 })).pulses)) : null,
      p.status === "waiting" ? btn("Cancel", "sm", async () => paintList((await api("/api/pulses/cancel", { id: p.id })).pulses)) : null),
    p.why ? h("div", { className: "muted small", textContent: `Why: ${p.why}` }) : null, p.result ? h("div", { className: "small", textContent: p.result }) : null))
    : [empty("No check-ins", "Coco adds them by itself: something prepared but not opened, a deadline not started, a turn-in that failed, a ticket waiting on you.")]);
  paintList(list);
  return h("div", { className: "col" }, h("div", { className: "card col" }, lab("Add your own"), h("div", { className: "row" }, what, whenBox, rep, add)), box);
}

function aheadBeat(v, repaint) {
  const text = h("textarea", { rows: 8, value: v.list, className: "ahead-list" });
  return h("div", { className: "col" },
    h("div", { className: "card col" }, lab("Your heartbeat list (one thing per line)"),
      h("div", { className: "muted small", textContent: "Every 30 minutes while the hub is quiet, Coco goes down this list. Lines it has a rule for are checked for free. Other lines go to the brain only if something changed since the last look. You hear about it only when something matters, in one alert." }),
      text, h("div", { className: "row tight" }, btn("Save", "main", async () => { await api("/api/heartbeat", { list: text.value }); toast("Saved.", "good"); repaint(); }),
        btn("Back to the default list", "", async () => { await api("/api/heartbeat", { list: v.default }); repaint(); }),
        btn("Check now", "", async () => { const r = await api("/api/heartbeat/run", {}); toast(r.beat.found.length ? `${r.beat.found.length} thing(s) to look at` : "All fine.", r.beat.found.length ? "" : "good", 5000); repaint(); })),
      h("div", { className: "col" }, v.rules.map((r) => h("div", { className: "muted small", textContent: `${r.line}: ${r.by === null ? "brain" : r.by}` })))),
    lab(`Recent looks (${v.calls_today} brain call${v.calls_today === 1 ? "" : "s"} today)`),
    v.log.length ? v.log.slice(0, 20).map((b) => h("div", { className: "asstline" }, h("b", { textContent: `${when(b.ts)}: ${b.found.length ? b.found.join("; ") : "all fine"}` }),
      h("span", { textContent: `${b.checked.length} lines checked · ${b.brain_calls} brain call${b.brain_calls === 1 ? "" : "s"}${b.chars ? ` (${b.chars} characters)` : ""}${b.note ? " · " + b.note : ""}` }))) : empty("No looks yet", "The first one happens when the hub has been quiet for a while."));
}

function aheadSettings(d, repaint) {
  const s = d.settings, save = async (ch) => { await api("/api/ahead/settings", ch); toast("Saved.", "good"); repaint(); };
  const num = (key, label, min, max) => { const i = h("input", { type: "number", min, max, value: s[key] }); i.onchange = () => save({ [key]: Number(i.value) }); return h("label", { className: "row nowrap" }, h("span", { className: "grow", textContent: label }), i); };
  const sw = (on, label, fn) => h("label", { className: "row nowrap" }, Object.assign(h("input", { type: "checkbox", checked: on }), { onchange: (e) => fn(e.target.checked) }), h("span", { textContent: label }));
  return h("div", { className: "col" },
    h("div", { className: "card col" }, sw(s.on, "Coco prepares things before you ask", (v) => save({ on: v })),
      num("night_start", "Night starts at (hour, 0-23)", 0, 23), num("night_end", "Night ends at (hour)", 0, 23), num("idle_min", "Wait until the hub has been quiet this many minutes", 5, 240),
      num("max_day", "Most things made in a day", 0, 30), num("max_night", "Most things made in a night", 0, 30), num("brain_calls_day", "Most brain calls a day (things that need the PC's brain)", 0, 20)),
    h("div", { className: "card col" }, lab("What Coco may prepare"),
      d.kinds.map((k) => h("div", { className: "col" }, sw(k.on && !d.never.includes(k.name), `${k.label}${k.brain ? " (uses the PC's brain)" : " (no brain, runs on the Pi)"}`, (v) => save(v ? { kinds: { [k.name]: true }, allow: [k.name] } : { kinds: { [k.name]: false } })),
        d.never.includes(k.name) ? h("div", { className: "muted small", textContent: "You said never. Tick it to allow it again." }) : null,
        d.resting[k.name] ? h("div", { className: "muted small", textContent: d.resting[k.name] }) : null,
        d.stats[k.name] ? h("div", { className: "muted small", textContent: `Used ${d.stats[k.name].used}, put away ${d.stats[k.name].dismissed}` }) : null))),
    h("div", { className: "muted small", textContent: "Prepared things are drafts. Nothing is ever sent, posted, submitted or emailed. Office notes never go to an online brain." }));
}

function openAhead(tab) {
  if (tab) ahead.tab = tab;
  openSheet("ahead", "Ready for you", async (body) => {
    const paint = async () => {
      const bar = h("div", { className: "looktabs" }, AHEAD_TABS.map(([k, t]) => { const b = h("button", { type: "button", className: "looktab", textContent: t + (k === "ready" && ahead.ready ? ` (${ahead.ready})` : ""), onclick: () => { ahead.tab = k; paint(); } }); b.setAttribute("aria-pressed", String(ahead.tab === k)); return b; }));
      let inner;
      if (ahead.tab === "pulses") inner = aheadPulses((await api("/api/pulses")).pulses, paint);
      else if (ahead.tab === "beat") inner = aheadBeat(await api("/api/heartbeat"), paint);
      else { const d = await api("/api/ahead"); ahead.ready = d.ready; inner = ahead.tab === "set" ? aheadSettings(d, paint) : aheadReady(d, paint); }
      if (sheetName !== "ahead") return;
      fill(body, h("div", { className: "lookwrap" }, bar, h("div", { className: "lookbody" }, scroll(h("div", { className: "col nfcleft" }, inner)))));
    };
    await paint();
  });
}

/* the count on the pill's panel */
const basePaintNowAhead = paintNow;
paintNow = function (box) {
  basePaintNowAhead(box); if (!box || !ahead.ready) return;
  box.append(h("div", { className: "island-now look-info" }, h("small", { textContent: "Ready for you" }), h("b", { textContent: `${ahead.ready} thing${ahead.ready === 1 ? "" : "s"} ready for you` }),
    h("div", { className: "island-chips" }, h("button", { type: "button", className: "island-chip main", textContent: "Open", onclick: () => { if (typeof closeAssistantPill === "function") closeAssistantPill(); openAhead("ready"); } }))));
};

/* a card on the morning page, put back if the page redraws */
if (typeof openMorning === "function") {
  const baseOpenMorning = openMorning;
  openMorning = function (...a) {
    const r = baseOpenMorning.apply(this, a);
    const put = () => {
      if (sheetName !== "morning" || !ahead.ready) return;
      const hello = $("sheetBody").querySelector(".dailyhello");
      if (!hello || $("sheetBody").querySelector(".ahead-morning")) return;
      hello.after(h("div", { className: "card col accent ahead-morning" }, lab("Ready for you"), h("div", { className: "dailybig", textContent: `${ahead.ready} thing${ahead.ready === 1 ? "" : "s"} ready for you` }),
        h("div", { className: "row" }, btn("See them", "main", () => openAhead("ready")))));
    };
    const watch = new MutationObserver(() => { if (sheetName !== "morning") watch.disconnect(); else put(); });
    watch.observe($("sheetBody"), { childList: true, subtree: true });
    readAhead().then(put);
    return r;
  };
}

APPS.push(["ahead", "Ready for you", "What Coco prepared before you asked, its check-ins, and your heartbeat list", "#10b981", '<path d="M12 3v3M12 18v3M3 12h3M18 12h3"/><circle cx="12" cy="12" r="5"/>', () => openAhead()]);
document.addEventListener("DOMContentLoaded", () => { try { const g = APP_GROUPS.find((x) => x.name === "Projects") || APP_GROUPS[0]; if (!g.ids.includes("ahead")) g.ids.push("ahead"); } catch (e) {} });
setTimeout(readAhead, 3200); setInterval(readAhead, 60000);
