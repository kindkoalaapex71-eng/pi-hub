/* Pi Hub - lookout. The hub keeps watch and speaks up first: checks every few minutes, the brain's second look a few
   times a day, rules you write that run by themselves, a night shift, and a goal coach. What it finds shows on the pill
   and as cards in the pill's panel; anything urgent takes over the screen until you answer it. The Lookout app has it
   all: what's flagged, your rules, watched pages, goals, the night shift and a log of everything the hub did by itself.
   Server side: pi/watcher.py. Loaded after hub-patterns.js. */
const look = { now: { on: true, alerts: [], pop: [], count: 0 }, tab: "now", edit: null, popped: 0 };
const LOOK_LEVEL = { urgent: ["Needs you now", "bad"], heads: ["Heads up", "warn"], info: ["For later", ""] };
const lookWhen = (ts) => new Date(ts * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });

async function readLookout() {
  let d; try { d = await api("/api/lookout/now"); } catch (e) { return; }
  look.now = d;
  const a = d.alerts[0];
  islandShow("lookout", a ? { first: a.level === "urgent" ? 0.1 : a.level === "heads" ? 0.4 : 0.7, kind: "ask", text: isleShort(a.title, 40), sub: d.count > 1 ? `and ${d.count - 1} more` : "Tap to see it", run: () => openAssistantPill(false, false) } : null);
  island.assistant.rev = (island.assistant.rev || 0) + 1; paintIsland();
  if (d.pop[0] && d.pop[0].id !== look.popped) showLookPop(d.pop[0]);
}

/* the button on an alert: some kinds change something on the Pi, the rest open the right place */
async function lookDo(a) {
  const act = a.act || {};
  try {
    if (act.remember || act.deadline || act.rule) { const r = await api("/api/lookout/act", { id: a.id }); toast(r.said || "Done", "good"); }
    else {
      await api("/api/lookout/alert", a.src === "checks" ? { id: a.id, answer: "later", mins: 120 } : { id: a.id, answer: "done" });
      closeLookPop(); closeAssistantPill();
      if (act.cmd) openAssistant(act.cmd); else if (act.go) { closeSheet(); go(...act.go); } else if (act.url) window.open(act.url, "_blank", "noopener"); else if (act.app) openLookout(act.app);
    }
  } catch (e) { toast(e.message, "bad"); }
  closeLookPop(); readLookout();
}
async function lookAnswer(a, answer, mins) {
  try { await api("/api/lookout/alert", { id: a.id, answer, mins }); } catch (e) { toast(e.message, "bad"); }
  if (answer === "stop") toast("Okay, no more of those. You can turn them back on in Lookout.", "good");
  readLookout();
}

/* urgent: the whole screen, until you answer */
function closeLookPop() { const box = $("lookPop"); if (box) box.hidden = true; }
function showLookPop(a) {
  look.popped = a.id; api("/api/lookout/alert", { id: a.id, answer: "popped" }).catch(() => null);
  let box = $("lookPop");
  if (!box) {
    box = h("div", { id: "lookPop", className: "lookpop" }); box.setAttribute("role", "alertdialog"); box.setAttribute("aria-modal", "true"); box.setAttribute("aria-labelledby", "lookPopTitle");
    box.addEventListener("keydown", (e) => { if (e.key === "Escape") closeLookPop(); });
    document.body.append(box);
  }
  const main = a.act && a.act.label ? btn(a.act.label, "main", () => lookDo(a)) : null;
  fill(box, h("div", { className: "lookpop-card" }, h("span", { className: "lookpop-tag", textContent: "Needs you now" }), h("h2", { id: "lookPopTitle", textContent: a.title }), a.body ? h("p", { textContent: a.body }) : null,
    h("div", { className: "row" }, main, btn("Remind me in 15 min", "", () => { closeLookPop(); lookAnswer(a, "later", 15); }), btn("Got it", "", () => closeLookPop()))));
  box.hidden = false; const first = box.querySelector("button"); if (first) first.focus();
}

/* cards in the pill's panel, under what patterns put there */
const basePaintNowLook = paintNow;
paintNow = function (box) {
  basePaintNowLook(box); if (!box) return;
  box.append(...(look.now.alerts || []).slice(0, 2).map((a) => h("div", { className: "island-now look-" + a.level }, h("small", { textContent: LOOK_LEVEL[a.level][0] }), h("b", { textContent: a.title }), a.body ? h("small", { textContent: a.body }) : null,
    h("div", { className: "island-chips" }, a.act && a.act.label ? h("button", { type: "button", className: "island-chip main", textContent: a.act.label, onclick: () => lookDo(a) }) : null,
      h("button", { type: "button", className: "island-chip", textContent: "Later", onclick: () => lookAnswer(a, "later", 60) }), h("button", { type: "button", className: "island-chip", textContent: "Done", onclick: () => lookAnswer(a, "done") })))));
  if ((look.now.count || 0) > 2) box.append(h("button", { type: "button", className: "island-chip", textContent: `See all ${look.now.count} in Lookout`, onclick: () => { closeAssistantPill(); openLookout("now"); } }));
};
setTimeout(readLookout, 2600); setInterval(readLookout, 30000);

/* the assistant runs the hub: tell the brain which apps exist, and carry out what it decided the screen should do */
function pilotScreen(list) {
  for (const u of (list || []).slice(0, 4)) {
    if (u.timer) startTimer(u.timer);
    else if (u.open) { closeAssistantPill(); openByName(u.open, u); }
    else if (u.app) { const a = APPS.find((x) => x[0] === u.app); if (a) { closeAssistantPill(); a[5](); } }
    else if (u.route) { closeSheet(); closeAssistantPill(); go(...u.route); }
  }
}
const baseAsstStreamLook = asstStream;
asstStream = async function (body, onEvent, signal) {
  const r = await baseAsstStreamLook({ ...body, apps: APPS.map((a) => [a[0], a[1]]) }, onEvent, signal);
  if (r && r.ui && r.ui.length) setTimeout(() => pilotScreen(r.ui), 500);
  if (r && r.did && r.did.length) setTimeout(readLookout, 800);
  return r;
};

/* =====================================================  THE LOOKOUT APP  ===================================================== */
const LOOK_TABS = [["now", "Now"], ["rules", "Rules"], ["pages", "Pages"], ["goals", "Goals"], ["night", "Night shift"], ["log", "Activity"]];
const RULE_IDEAS = [["Plan my evening", "time", "19:00 weekdays", "plan tonight"], ["New work to my phone", "deadline", "", "phone: New: {title} for {class}, {when}"], ["Grade watch", "grade", "", "phone: {title}\ngrades"],
  ["Last call", "due_in", "2", "phone: {title} is due {when}\nbuzz"], ["Turn in early", "due_in", "3", "wake pc\nsend turn-in {title}"], ["Morning check", "time", "07:15 weekdays", "ask: What are the two things that matter most today?"]];

function openLookout(tab) {
  if (tab) look.tab = tab;
  openSheet("lookout", "Lookout", async (body) => {
    const call = async (path, data, ok) => { try { const d = await api(path, data); if (ok) toast(typeof ok === "function" ? ok(d) : ok, "good"); paint(d); readLookout(); return d; } catch (e) { toast(e.message, "bad"); } };
    const sure = (label, fn) => btn(label, "sm", (b) => { if (b.dataset.sure) fn(); else { b.dataset.sure = 1; b.textContent = "Tap again"; } });
    const side = (...kids) => col(scroll(h("div", { className: "col nfcleft" }, ...kids)));
    const field = (props) => h(props.rows ? "textarea" : "input", { className: "field", autocomplete: "off", ...props });

    const tabNow = (d) => {
      const b = d.brain, said = b.said;
      const brainLine = !b.ready ? "No brain is set up, so only the instant checks run. Pick one under Brain in the assistant." : !b.on ? "Switched off. Only the instant checks run."
        : `${b.name} looks at ${b.times.join(", ")}.` + (said ? (said.error ? ` Last time it couldn't: ${said.error}` : ` Last look ${lookWhen(said.at)}: ${said.found ? said.found + " thing" + (said.found === 1 ? "" : "s") + " added" : "nothing to add"}.`) : " It hasn't looked yet.");
      const list = d.alerts.length ? d.alerts.map((a) => h("div", { className: "card flat lookcard look-" + a.level }, h("div", { className: "row nowrap" }, tag(LOOK_LEVEL[a.level][0], LOOK_LEVEL[a.level][1]), h("span", { className: "muted small grow", textContent: `${a.kind_words} · ${lookWhen(a.created)}` })),
          h("b", { textContent: a.title }), a.body ? h("div", { className: "muted", textContent: a.body }) : null,
          h("div", { className: "row" }, a.act && a.act.label ? btn(a.act.label, "main sm", async () => { await lookDo(a); paint(await api("/api/lookout")); }) : null, btn("Later", "sm", () => call("/api/lookout/alert", { id: a.id, answer: "later", mins: 60, full: true })),
            btn("Done", "sm", () => call("/api/lookout/alert", { id: a.id, answer: "done", full: true })), sure("Stop these", () => call("/api/lookout/alert", { id: a.id, answer: "stop", full: true }, "Okay, no more of those.")))))
        : [empty(d.on ? "Nothing needs you" : "The lookout is off", d.on ? "It checks every few minutes. When something comes up it shows on the pill, and anything urgent takes over the screen." : "Nothing is checked, no rule runs and the night shift stays home until you switch it back on.")];
      return cols("430px 1fr", side(
        h("div", { className: "card col" }, lab("What this is"), h("div", { textContent: "The hub keeps watch over your deadlines, grades, to-dos, turn-ins, goals and watched pages, and tells you before you'd have to go looking." }),
          h("div", { className: "row" }, btn(d.on ? "The lookout is on" : "The lookout is off", d.on ? "main" : "", () => call("/api/lookout/settings", { on: !d.on })), btn("Check now", "sm", () => call("/api/lookout/check", {}, (r) => r.found ? `${r.found} new` : "Nothing new")))),
        h("div", { className: "card col" }, lab("The assistant runs the hub"),
          h("div", { className: "muted", textContent: d.pilot.auto ? "Tell it what you want and it does it: deadlines, reminders, rules, goals, timers, opening apps. Nothing waits for a tap." : "It shows a card and waits for your tap before changing anything." }),
          h("div", { className: "row" }, btn(d.pilot.auto ? "Does it itself" : "Asks before changes", d.pilot.auto ? "main" : "", () => call("/api/lookout/settings", { auto: !d.pilot.auto }))),
          h("div", { className: "muted", textContent: !b.ready ? "Autopilot needs a brain." : d.pilot.autopilot ? `Autopilot is on: at ${b.times.join(", ")} it takes its own turn and does up to three helpful things.` : "Autopilot is off: it only acts when you ask." }),
          d.pilot.said ? h("div", { className: "muted small", textContent: `Last turn ${lookWhen(d.pilot.said.at)}: ` + (d.pilot.said.error ? `it couldn't (${d.pilot.said.error})` : d.pilot.said.said || "nothing needed doing") }) : null,
          h("div", { className: "row" }, b.ready ? btn(d.pilot.autopilot ? "Autopilot is on" : "Autopilot is off", d.pilot.autopilot ? "main" : "", () => call("/api/lookout/settings", { autopilot: !d.pilot.autopilot })) : null,
            b.ready ? btn("Give it a turn now", "sm", async (x) => { x.disabled = true; x.textContent = b.local ? "Working, this can take a few minutes…" : "Working…"; await call("/api/lookout/pilot", {}, (r) => r.pilot_ran.did.length ? "It " + r.pilot_ran.did.join("; ").slice(0, 140) : "It looked and left things as they are"); }) : null),
          h("div", { className: "muted small", textContent: "Everything it does is in Activity with Undo. On its own turns it can't delete, mark work done, change settings, or reach outside the hub. It never emails, posts or writes graded work." })),
        h("div", { className: "card col" }, lab("The brain's second look"), h("div", { className: "muted", textContent: brainLine }),
          h("div", { className: "muted small", textContent: "It reads the same picture the checks do and adds what rules can't see. It only writes alerts and never changes anything. Office work never goes to an online brain." }),
          h("div", { className: "row" }, b.ready ? btn(b.on ? "Second look is on" : "Second look is off", b.on ? "main" : "", () => call("/api/lookout/settings", { brain: !b.on })) : null,
            b.ready && b.on ? btn("Ask it now", "sm", async (x) => { x.disabled = true; x.textContent = b.local ? "Thinking, this can take a minute…" : "Thinking…"; await call("/api/lookout/check", { brain: true }, (r) => r.found ? `${r.found} new` : "Nothing to add"); }) : null)),
        h("div", { className: "card col" }, lab("How loud it is"), dailyLine("Urgent", "takes over the screen, buzzes"), dailyLine("Heads up", "on the pill and your phone, one buzz"), dailyLine("For later", "on the pill, quietly"),
          h("div", { className: "muted small", textContent: `Nothing pops up or buzzes between your bedtime (${d.bedtime}) and 7 in the morning${d.quiet ? "; it's quiet right now" : ""}. No sound is ever played. ` + (d.wrist.set ? "A watch address is set, so urgent things buzz your wrist." : "No watch is set up yet (see the README).") })),
        d.muted.length ? h("div", { className: "card col" }, lab("Switched off"), d.muted.map((m) => h("div", { className: "row nowrap" }, h("span", { className: "grow", textContent: m.words }), btn("Turn back on", "sm", () => call("/api/lookout/unmute", { kind: m.kind })))) ) : null),
      side(d.brief ? h("div", { className: "card col lookbrief" }, lab("This morning's brief"), h("div", { textContent: d.brief.text }), h("span", { className: "muted small", textContent: `Written overnight by ${d.brief.by}.` })) : null,
        h("div", { className: "dailyhello" }, h("h1", { textContent: "Flagged" }), h("span", { textContent: d.alerts.length ? `${d.alerts.length}` : "" })), list));
    };

    const tabRules = (d) => {
      const e = look.edit || {};
      const words = field({ placeholder: "Say it: every day at 7pm, plan tonight" });
      const name = field({ placeholder: "Name it, like Plan my evening", value: e.name || "" });
      const when = h("select", { className: "field", ariaLabel: "When it runs" }, Object.entries(d.whens).map(([k, v]) => h("option", { value: k, textContent: v }))); when.value = e.when_kind || "time";
      const argBox = h("div", {});
      const paintArg = () => {
        const k = when.value;
        const el = k === "alert" ? h("select", { className: "field", ariaLabel: "Which kind of alert" }, [["any", "Anything"], ...Object.entries(d.kinds)].map(([v, t]) => h("option", { value: v, textContent: t })))
          : k === "time" ? field({ placeholder: "19:00 weekdays", ariaLabel: "The time, then daily, weekdays or weekends" }) : k === "due_in" ? field({ placeholder: "How many hours before, like 2", inputMode: "numeric", ariaLabel: "Hours before it's due" }) : null;
        if (el) el.value = (when.value === e.when_kind && e.when_arg) || (k === "alert" ? "any" : "");
        fill(argBox, el); argBox.dataset.has = el ? 1 : "";
      };
      when.onchange = paintArg; paintArg();
      const steps = field({ rows: 5, placeholder: "One step per line, for example:\nphone: {title} is due {when}\nplan tonight" }); steps.value = Array.isArray(e.steps) ? e.steps.join("\n") : e.steps || "";
      const askFirst = btn(e.ask_first ? "Asks you first" : "Runs by itself", "sm", (b) => { e.ask_first = !e.ask_first; b.textContent = e.ask_first ? "Asks you first" : "Runs by itself"; b.setAttribute("aria-pressed", String(!!e.ask_first)); }); askFirst.setAttribute("aria-pressed", String(!!e.ask_first));
      const read = () => ({ id: e.id, name: name.value.trim(), when_kind: when.value, when_arg: argBox.firstChild ? argBox.firstChild.value.trim() : "", steps: steps.value, ask_first: !!e.ask_first });
      const draft = btn("Draft it", "", async (b) => { if (!words.value.trim()) return words.focus(); b.disabled = true; b.textContent = "Working…"; try { const r = await api("/api/lookout/rules/draft", { text: words.value.trim() }); look.edit = { ...r.rule, id: e.id }; toast(r.by === "pattern" ? "Drafted. Look it over, then save." : `Drafted by ${r.by}. Look it over, then save.`, "good"); paint(d); } catch (err) { toast(err.message, "bad"); b.disabled = false; b.textContent = "Draft it"; } });
      const form = h("div", { className: "card col" }, lab(e.id ? "Change this rule" : "New rule"), h("div", { className: "row nowrap" }, h("span", { className: "grow" }, words), draft), name, when, argBox, steps,
        h("div", { className: "muted small", textContent: `Up to ${d.max_steps} steps. A step is an instant command, or one of: show: words · phone: words · ask: a question for the brain · buzz · wake pc · send turn-in. {title}, {class} and {when} stand for whatever set the rule off.` }),
        h("div", { className: "muted small", textContent: "send turn-in sends, right then, a turn-in you already typed and scheduled in School. It never writes one." }),
        h("div", { className: "row" }, btn(e.id ? "Save changes" : "Save rule", "main", async () => { const r = await call("/api/lookout/rules", read(), "Saved"); if (r) { look.edit = null; paint(r); } }), askFirst, e.id || e.name ? btn("Cancel", "sm", () => { look.edit = null; paint(d); }) : null));
      const ideas = h("div", { className: "card col" }, lab("Ideas"), h("div", { className: "row" }, RULE_IDEAS.map(([n, k, a, s]) => btn(n, "sm", () => { look.edit = { name: n, when_kind: k, when_arg: a, steps: s }; paint(d); }))));
      const list = d.rules.length ? d.rules.map((r) => h("div", { className: "card flat col" + (r.is_on ? "" : " lookoff") }, h("div", { className: "row nowrap" }, h("span", { className: "grow" }, h("b", { textContent: r.name }), h("div", { className: "muted small", textContent: r.when_words })), r.ask_first ? tag("Asks first", "") : tag("Runs by itself", "good"), r.is_on ? null : tag("Off", "warn")),
          h("div", { className: "lookstep", textContent: r.steps.join("  ›  ") }), h("div", { className: "muted small", textContent: r.runs ? `Run ${r.runs} time${r.runs === 1 ? "" : "s"}, last ${lookWhen(r.last)}` : "Not run yet" }),
          h("div", { className: "row" }, btn("Run now", "sm", () => call(`/api/lookout/rules/${r.id}/run`, {}, (x) => (x.said || []).join(" · ").slice(0, 160) || "Ran")), btn(r.is_on ? "Turn off" : "Turn on", "sm", () => call(`/api/lookout/rules/${r.id}/switch`, { on: !r.is_on })),
            btn("Change", "sm", () => { look.edit = { ...r }; paint(d); }), sure("Remove", () => call(`/api/lookout/rules/${r.id}/delete`, {})))))
        : [empty("No rules yet", "A rule is: when this happens, do that. It runs by itself, and every run is written in Activity. Say one in your own words on the left, or start from an idea.")];
      return cols("460px 1fr", side(form, ideas), side(h("div", { className: "dailyhello" }, h("h1", { textContent: "Your rules" }), h("span", { textContent: d.rules.length ? `${d.rules.length}` : "" })), list));
    };

    const tabPages = (d) => {
      const url = field({ placeholder: "https://… the page to watch", inputMode: "url" }), title = field({ placeholder: "What to call it" });
      const every = h("select", { className: "field", ariaLabel: "How often to check" }, [[60, "Every hour"], [15, "Every 15 minutes"], [360, "Every 6 hours"], [1440, "Once a day"]].map(([v, t]) => h("option", { value: v, textContent: t })));
      const add = btn("Watch this page", "main", async () => { try { await api("/api/page-watches", { url: url.value.trim(), title: title.value.trim(), interval_min: Number(every.value) }); toast("Watching it", "good"); paint(await api("/api/lookout")); } catch (e) { toast(e.message, "bad"); } });
      const list = d.pages.length ? d.pages.map((p) => h("div", { className: "card flat col" }, h("div", { className: "row nowrap" }, h("span", { className: "grow" }, h("b", { textContent: p.title }), h("div", { className: "muted small lookurl", textContent: p.url })), p.error ? tag("Can't reach it", "warn") : p.changed ? tag("Changed " + lookWhen(p.changed), "good") : null),
          p.error ? h("div", { className: "muted", textContent: p.error }) : p.last_excerpt ? h("div", { className: "muted small", textContent: p.last_excerpt.slice(0, 220) }) : null,
          h("div", { className: "muted small", textContent: p.last_checked ? `Checked ${lookWhen(p.last_checked)}` : "Not checked yet" }),
          h("div", { className: "row" }, btn("Check now", "sm", async (b) => { b.disabled = true; try { const r = await api(`/api/page-watches/${p.id}/check`, {}); toast(r.changed ? "It changed" : "No change", "good"); } catch (e) { toast(e.message, "bad"); } paint(await api("/api/lookout")); }),
            sure("Stop watching", async () => { await api(`/api/page-watches/${p.id}/delete`, {}).catch(() => null); paint(await api("/api/lookout")); }))))
        : [empty("No pages watched", "Give it a page (a scholarship, a contest, a class site that doesn't need a sign-in) and it tells you only when the words on it change.")];
      return cols("430px 1fr", side(h("div", { className: "card col" }, lab("Watch a page"), url, title, every, h("div", { className: "row" }, add),
        h("div", { className: "muted small", textContent: "The Pi fetches the page itself, so it only works for pages anyone can open. A change shows as a heads-up, and a rule can act on it (When a watched page changes)." }))),
        side(h("div", { className: "dailyhello" }, h("h1", { textContent: "Watched pages" }), h("span", { textContent: d.pages.length ? `${d.pages.length}` : "" })), list));
    };

    const tabGoals = (d) => {
      const goal = field({ placeholder: "The goal, like Raise Calculus to an A" }), when = field({ placeholder: "Done by when: dec 20, in 6 weeks" });
      const steps = field({ rows: 5, placeholder: d.brain.ready && d.brain.on ? "Steps, one per line. Leave empty and the brain splits it for you." : "Steps, one per line. Leave empty for a weekly check-in." });
      const save = btn("Set this goal", "main", async (b) => { b.disabled = true; b.textContent = "Working…"; const r = await call("/api/lookout/goals", { goal: goal.value.trim(), when: when.value.trim(), steps: steps.value }, "Goal set"); if (!r) { b.disabled = false; b.textContent = "Set this goal"; } });
      const list = d.goals.length ? d.goals.map((g) => h("div", { className: "card flat col" }, h("div", { className: "row nowrap" }, h("span", { className: "grow" }, h("b", { textContent: g.goal }), h("div", { className: "muted small", textContent: `Done by ${g.due_words}` + (g.made_by ? ` · steps by ${g.made_by}` : "") })), tag(g.pace, g.pace === "on pace" || g.pace === "finished" ? "good" : "warn"), h("span", { className: "muted", textContent: `${g.done} of ${g.steps.length}` })),
          g.steps.map((s, i) => { const b = h("button", { type: "button", className: "lookgoal" + (s.done ? " done" : ""), onclick: () => call(`/api/lookout/goals/${g.id}/step`, { i, done: !s.done }) }, h("i", { ariaHidden: "true" }), h("span", { textContent: s.text }), h("small", { textContent: new Date(s.by * 1000).toLocaleDateString([], { day: "numeric", month: "short" }) })); b.setAttribute("aria-pressed", String(!!s.done)); return b; }),
          h("div", { className: "row" }, sure("Remove goal", () => call(`/api/lookout/goals/${g.id}/delete`, {})))))
        : [empty("No goals yet", "A goal is something with a date. The hub spreads its steps out to that date, shows this week's step on the pill, and tells you when you fall behind.")];
      return cols("430px 1fr", side(h("div", { className: "card col" }, lab("New goal"), goal, when, steps, h("div", { className: "row" }, save))), side(h("div", { className: "dailyhello" }, h("h1", { textContent: "Goals" }), h("span", { textContent: d.goals.length ? `${d.goals.length}` : "" })), list));
    };

    const tabNight = (d) => {
      const n = d.night, rep = n.report;
      const at = field({ value: n.at, placeholder: "02:30", ariaLabel: "When the night shift runs" });
      return cols("430px 1fr", side(h("div", { className: "card col" }, lab("The night shift"), h("div", { textContent: "Once a night, while you sleep, the hub gets tomorrow ready." }),
          dailyLine("Reads today's notes", "picks out details worth remembering"), dailyLine("Finds dates you wrote down", "offers them as deadlines"), dailyLine("A test in the next 3 days", "makes flashcards from that class's notes"), dailyLine("Writes a short brief", "waiting for you in the morning"),
          h("div", { className: "muted small", textContent: "Nothing is remembered or added until you tap it; the flashcards can be undone in Activity. It uses the brain you picked, inside its daily limit, and office notes never go to an online brain." }),
          h("div", { className: "row" }, btn(n.on ? "The night shift is on" : "The night shift is off", n.on ? "main" : "", () => call("/api/lookout/settings", { night_on: !n.on }))),
          h("div", { className: "row nowrap" }, h("span", { className: "grow" }, at), btn("Set the time", "sm", () => call("/api/lookout/settings", { night_at: at.value.trim() }, "Set"))))),
        side(h("div", { className: "dailyhello" }, h("h1", { textContent: "Last night" }), h("span", { textContent: rep ? lookWhen(rep.at) : "" })),
          rep ? h("div", { className: "card flat col" }, rep.did.length ? rep.did.map((x) => dailyLine("Did", x)) : h("div", { className: "muted", textContent: "Nothing needed doing." }), rep.missed.map((x) => dailyLine("Skipped", x)))
            : empty("It hasn't run yet", `It runs at ${n.at}. You can also run it now to see what it does.`),
          h("div", { className: "row" }, btn("Run it now", "", async (b) => { b.disabled = true; b.textContent = d.brain.local ? "Working, this can take a few minutes…" : "Working…"; await call("/api/lookout/night", {}, (r) => r.ran.did.length ? "Done: " + r.ran.did.join(", ").slice(0, 120) : "Nothing needed doing"); }))));
    };

    const tabLog = (d) => {
      const WHO = { checks: "Checks", brain: "Brain", rule: "Rule", night: "Night shift", you: "You", assistant: "Assistant", autopilot: "Autopilot" };
      const list = d.activity.length ? d.activity.map((r) => h("div", { className: "lookrow" + (r.undone ? " lookoff" : "") }, h("small", { textContent: lookWhen(r.ts) }), tag(WHO[r.who] || r.who, r.who === "you" ? "" : "good"),
          h("span", { className: "grow" }, h("b", { textContent: r.what }), r.detail ? h("div", { className: "muted small", textContent: r.detail }) : null),
          r.can_undo ? btn("Undo", "sm", () => call("/api/lookout/undo", { id: r.id }, "Undone")) : r.undone ? h("span", { className: "muted small", textContent: "Undone" }) : null))
        : [empty("Nothing yet", "Everything the hub does by itself is written here: what it flagged, what the brain added, every rule that ran and what the night shift did.")];
      return h("div", { className: "lookfull" }, scroll(h("div", { className: "col nfcleft" }, h("div", { className: "dailyhello" }, h("h1", { textContent: "Everything the hub did by itself" }), h("span", { textContent: "newest first" })), list)));
    };

    const TABS = { now: tabNow, rules: tabRules, pages: tabPages, goals: tabGoals, night: tabNight, log: tabLog };
    const paint = (d) => {
      const bar = h("div", { className: "looktabs" }, LOOK_TABS.map(([k, t]) => { const b = h("button", { type: "button", className: "looktab", textContent: t + (k === "now" && d.alerts.length ? ` (${d.alerts.length})` : ""), onclick: () => { look.tab = k; paint(d); } }); b.setAttribute("aria-pressed", String(look.tab === k)); return b; }));
      fill(body, h("div", { className: "lookwrap" }, bar, h("div", { className: "lookbody" }, (TABS[look.tab] || tabNow)(d))));
    };
    paint(await api("/api/lookout"));
  });
}
APPS.push(["lookout", "Lookout", "The hub keeps watch: alerts, rules, goals and the night shift", "#f59e0b", '<path d="M2.5 12S6 5 12 5s9.5 7 9.5 7-3.5 7-9.5 7S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>', () => openLookout()]);
document.addEventListener("DOMContentLoaded", () => { try { const g = APP_GROUPS.find((x) => x.name === "Projects") || APP_GROUPS[0]; if (!g.ids.includes("lookout")) g.ids.push("lookout"); } catch (e) {} });
