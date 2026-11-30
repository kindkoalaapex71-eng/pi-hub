/* Pi Hub - Factory in the Coding realm (a repo's Factory tab). You do the two ends: write a ticket, press Merge.
   In between, on the PC: a builder (Claude Code) works in its own git worktree, the hub reruns the check itself,
   and a different brain reviews the diff against "Done looks like". One ticket moves at a time per repo.
   Merge and Throw away need two taps. Server side: pi/factory.py and hub/factory_pc.py. Loaded after hub-t3.js.
   Loops, "after #N", catching up, line comments and spec-first tickets: pi/factory_flow.py. */
const FAC_TAG = { queued: "", building: "acc", checking: "acc", reviewing: "acc", needs_you: "bad", ready: "ok", merged: "ok", failed: "bad", thrown: "",
  speccing: "acc", spec_check: "warn", planning: "acc", plan_check: "warn", split: "" };
const FAC_FIELDS = { story: "User story", done: "Done looks like", edge_cases: "Edge cases", repro: "Repro", root_cause: "Root cause", fix: "Fix",
  regression_test: "Regression test", verdict: "Verdict", why: "Why", questions: "Questions" };
const FAC_VERDICT = { build: "Build it", dont: "Don't build it", need_info: "Need more info" };
const FAC_STEPS = ["queued", "building", "checking", "reviewing", "ready", "merged"];
const FAC_TEMPLATES = [
  ["", "Start from a template…", "", ""],
  ["bug", "Fix a bug", "Fix: ", "- What goes wrong today: …\n- After the fix: …\n- A test shows the old bug can't come back."],
  ["feature", "Small feature", "Add ", "- You can …\n- It shows …\n- Existing tests still pass."],
  ["tests", "Add tests", "Tests for ", "- New tests cover: …\n- They fail if … is broken.\n- No changes to the code being tested."],
  ["tidy", "Tidy up", "Tidy ", "- Same behaviour as before (tests prove it).\n- … is easier to read.\n- No new features."],
];
const fac = (path, body) => api("/api/factory" + path, body);

/* the repo pages get a Factory tab next to Agent, Changes and Run */
const setTabsBeforeFactory = setTabs;
setTabs = (title, pages, current, base) => setTabsBeforeFactory(title,
  base && base[0] === "coding" && base.length === 2 && base[1] !== T3 && pages && pages.some((p) => p[0] === "agent") && !pages.some((p) => p[0] === "factory") ? [...pages, ["factory", "Factory"]] : pages,
  current, base);

/* Merge and Throw away: tap once to get a confirm token from the Pi, tap again (within a few seconds) to do it */
let facArmed = 0;                                   // while a button waits for its second tap, the list isn't redrawn under it
function twoTap(label, cls, path, after) {
  let token = null, timer = null;
  const disarm = () => { if (token !== null) facArmed = Math.max(0, facArmed - 1); token = null; b.textContent = label; b.classList.remove("sure"); };
  const b = btn(label, cls, async () => {
    if (!token) {
      const out = await fac(path, {}); token = out.confirm; facArmed++;
      b.textContent = out.message || "Tap again to confirm"; b.classList.add("sure");
      timer = setTimeout(disarm, 8000);
      return;
    }
    clearTimeout(timer); const t = token; disarm();
    await after(await fac(path, { confirm: t }));
  });
  return b;
}
document.head.append(h("style", { textContent: ".factory-detail{display:grid;gap:8px;margin-top:10px}.factory-ticket{display:grid;gap:8px}.factory-form{display:grid;gap:8px}.btn.sure{outline:3px solid var(--acc);outline-offset:2px}" }));

function factoryDiff(t) {
  openSheet("diff", `#${t.id} ${t.title}`, async (body, tools) => {
    let side = store.get("diffSide", "line-by-line");
    fill(body, h("div", { className: "row", style: "justify-content:center;flex:1" }, h("span", { className: "dot live", style: "color:var(--acc)" }), h("span", { className: "muted", textContent: "Loading…" })));
    const [d] = await Promise.all([fac(`/tickets/${t.id}/diff`), loadLib("vendor/diff2html/diff2html.min.css"), loadLib("vendor/diff2html/diff2html.min.js")]);
    if (sheetName !== "diff") return;
    if (!d.diff.includes("diff --git")) return fill(body, empty("No changes yet", "The builder hasn't changed any code on this branch."));
    const box = h("div", { className: "diffbox" });
    const paint = () => { box.innerHTML = Diff2Html.html(d.diff, { drawFileList: true, matching: "lines", outputFormat: side, colorScheme: "dark" }); };
    fill(tools, seg([["line-by-line", "One column"], ["side-by-side", "Side by side"]], side, (v) => { side = v; store.set("diffSide", v); paint(); }));
    const notes = h("div");
    const paintNotes = async () => { try { fill(notes, commentList(t, (await fac(`/tickets/${t.id}/comments`)).comments, paintNotes, true)); } catch (e) { fill(notes, null); } };
    box.addEventListener("click", async (ev) => {                       // tap a line (or a hunk header) to comment on it
      const row = ev.target.closest("tr"); if (!row) return;
      const wrap = row.closest(".d2h-file-wrapper"), name = wrap && wrap.querySelector(".d2h-file-name");
      const num = row.querySelector(".line-num2") || row.querySelector(".d2h-code-side-linenumber") || row.querySelector(".line-num1");
      const code = (row.querySelector(".d2h-code-line") || row).textContent.trim().slice(0, 400);
      const file = name ? name.textContent.trim() : "", line = parseInt(num ? num.textContent.trim() : "", 10) || 0;
      const text = prompt(`Comment on ${file || "the change"}${line ? " line " + line : ""}:`); if (!text || !text.trim()) return;
      await fac(`/tickets/${t.id}/comments`, { file, line, body: text, hunk: code }); toast("Saved. Write more, then send them together.", "good"); paintNotes();
    });
    fill(body, h("div", { className: "muted", textContent: [d.stat, d.cut ? "Very large, so only the first part is shown." : "", "Tap a line to comment on it."].filter(Boolean).join(" · ") }), notes, box); paint(); paintNotes();
  }, { full: true });
}

/* line comments: yours (drafts until sent) and the reviewer's (they wait for your approve or reject) */
function commentList(t, list, reload, inSheet) {
  if (!list.length) return inSheet ? null : h("div", { className: "muted small", textContent: "No comments. Open the diff and tap a line to write one." });
  const act = (c, action) => async () => { await fac(`/comments/${c.id}`, { action }); reload(); };
  const ready = list.filter((c) => (c.author === "you" && c.status === "draft") || (c.author === "reviewer" && c.status === "approved"));
  const canSend = ["ready", "needs_you", "failed"].includes(t.state) && t.branch;
  return h("div", { className: "card flat" }, list.map((c) => h("div", { className: "row tight" },
    tag(c.author === "you" ? "you" : "reviewer", c.author === "you" ? "acc" : ""), tag({ draft: "draft", pending: "waits for you", approved: "approved", rejected: "rejected", sent: "sent" }[c.status] || c.status,
      c.status === "pending" ? "warn" : c.status === "rejected" ? "bad" : c.status === "sent" ? "ok" : ""),
    h("span", { className: "muted small", textContent: c.file ? `${c.file}${c.line ? ":" + c.line : ""}` : "general" }), h("span", { className: "grow", textContent: c.body }),
    c.status === "pending" ? [btn("Approve", "sm", act(c, "approve")), btn("Reject", "sm ghost", act(c, "reject"))] : null,
    c.author === "you" && c.status === "draft" ? btn("Delete", "sm ghost", act(c, "delete")) : null)),
    canSend && ready.length ? btn(`Send ${ready.length} to the builder`, "main sm", async () => { const out = await fac(`/tickets/${t.id}/send`, {}); toast(`Sent ${out.sent}. It's building again.`, "good"); reload(); }) : null,
    list.some((c) => c.status === "pending") ? h("div", { className: "muted small", textContent: "Rejected reviewer comments are remembered for this repo, so it won't raise them again." }) : null);
}

function commentsBox(t, reload) {
  const box = h("div");
  const paint = async () => { try { fill(box, commentList(t, (await fac(`/tickets/${t.id}/comments`)).comments, paint, false)); } catch (e) { fill(box, null); } };
  paint();
  return box;
}

/* spec first: the spec (or the bug-fix plan, or the idea's verdict) and the task list, editable while they wait for you */
function specPanel(t, reload) {
  const spec = t.spec || {}, keys = Object.keys(spec), edit = t.state === "spec_check";
  if (!keys.length) return null;
  const inputs = {};
  const rows = keys.map((k) => {
    const v = spec[k];
    if (!edit) return v && v.length ? h("div", {}, h("b", { textContent: (FAC_FIELDS[k] || k) + ": " }), Array.isArray(v) ? h("ul", {}, v.map((x) => h("li", { textContent: x }))) : h("span", { textContent: k === "verdict" ? FAC_VERDICT[v] || v : v })) : null;
    if (k === "verdict") { const el = h("select", { className: "field", ariaLabel: "Verdict" }, Object.entries(FAC_VERDICT).map(([a, b]) => new Option(b, a))); el.value = v; inputs[k] = el; return h("label", {}, lab(FAC_FIELDS[k]), el); }
    const el = h("textarea", { className: "field", value: Array.isArray(v) ? v.join("\n") : v, style: "min-height:" + (Array.isArray(v) ? 80 : 50) + "px" }); inputs[k] = el;
    return h("label", {}, lab((FAC_FIELDS[k] || k) + (Array.isArray(v) ? " (one per line)" : "")), el);
  });
  const read = () => Object.fromEntries(keys.map((k) => [k, Array.isArray(spec[k]) ? inputs[k].value.split("\n").map((x) => x.trim()).filter(Boolean) : inputs[k].value]));
  const send = (extra, msg) => async () => { await fac(`/tickets/${t.id}/spec`, { spec: read(), ...extra }); toast(msg, "good"); reload(); };
  const idea = t.spec_kind === "idea";
  return [lab(idea ? "Idea check" : t.spec_kind === "bug" ? "Bug-fix plan" : "Spec"), h("div", { className: "card flat factory-form" }, rows,
    edit ? h("div", { className: "row" }, btn(idea ? "Agree: build it" : "Approve", "main sm", send({ approve: true }, idea ? "Next: a short spec" : "Approved. Next: a task list")),
      btn("Save edits", "sm", send({}, "Saved")),
      btn(idea ? "Ask again with answers…" : "Write it again…", "sm ghost", async () => { const note = prompt(idea ? "Your answers to its questions, or what to weigh:" : "What should change?"); if (note === null) return; await send({ again: true, note }, "Asking again")(); })) : null)];
}

function planPanel(t, reload) {
  if (!t.tasks || !t.tasks.length) return null;
  const edit = t.state === "plan_check";
  if (!edit) return [lab("Task list"), h("ol", {}, t.tasks.map((x) => h("li", { textContent: x.title + (x.done ? ` (${x.done})` : "") + (x.files && x.files.length ? ` · ${x.files.join(", ")}` : "") })))];
  const area = h("textarea", { className: "field", style: "min-height:120px", value: t.tasks.map((x) => [x.title, x.done || "", (x.files || []).join(", ")].join(" | ")).join("\n") });
  const read = () => area.value.split("\n").map((l) => l.split("|").map((x) => x.trim())).filter((p) => p[0]).map(([title, done, fl]) => ({ title, done: done || "", files: (fl || "").split(",").map((x) => x.trim()).filter(Boolean) }));
  const send = (extra, msg) => async () => { const out = await fac(`/tickets/${t.id}/plan`, { tasks: read(), ...extra }); toast(msg + (out.tickets && out.tickets.length ? `: ${out.tickets.map((x) => "#" + x).join(", ")}` : ""), "good"); reload(); };
  return [lab("Task list: one per line, title | how to tell it's done | files"), area,
    h("div", { className: "row" }, btn("Build as one ticket", "main sm", send({ approve: true, split: "one" }, "In the line")),
      t.tasks.length > 1 ? btn("Split into linked tickets", "sm", send({ approve: true, split: "tickets" }, "Split")) : null,
      btn("Save edits", "sm ghost", send({}, "Saved")),
      btn("Plan again…", "sm ghost", async () => { const note = prompt("What should change in the plan?"); if (note === null) return; await send({ again: true, note }, "Planning again")(); })),
    h("div", { className: "muted small", textContent: "Linked tickets each wait for the one before to be merged. As one ticket, a crew gets the tasks as its parts when each lists its files." })];
}

function captainCard(captain, repo, reload) {
  const lines = captain.length ? captain.map((c) => h("div", { className: "card flat" + (c.repo === repo ? " accent" : "") },
    h("div", { className: "row nowrap" }, h("b", { className: "grow", textContent: c.repo }), c.close.length ? btn(`Close ${c.close.length} finished`, "sm", async () => { await fac("/close", { repo: c.repo }); toast("Closed", "good"); reload(); }) : null),
    h("div", { textContent: "Moving: " + c.moving }),
    c.blocked.length ? h("div", { style: "color:var(--bad)", textContent: "Blocked: " + c.blocked.map((b) => `#${b.id} (${b.why})`).join(" · ") }) : null,
    h("div", { className: "muted", textContent: "Next: " + c.next })))
    : [h("div", { className: "muted", textContent: "No tickets yet in any repo. Write one below." })];
  return h("div", { className: "card" }, lab("Captain"), ...lines);
}

const facWho = (w) => { w = String(w || ""); const [k, rest] = [w.split(":")[0], w.slice(w.indexOf(":") + 1)];
  return k === "agent" ? `${rest === "codex" ? "Codex" : "Claude Code"} (on the PC)` : k === "cli" ? `${rest[0].toUpperCase() + rest.slice(1)} (subscription)` : k === "tab" ? `${rest.split("/")[1]} chat tab (${rest.split("/")[0]})` : w; };

/* who builds: one AI, a pair, or a crew. Any of them can be a subscription brain or a free chat tab in Chrome */
async function crewCard(repo, box) {
  const d = await fac(`/crew?repo=${esc(repo)}`), s = { ...d.settings };
  const opt = (c) => new Option(c.label + (c.why_not ? ` (${c.why_not})` : ""), c.who);
  const pick = (key, list, blank) => { const el = h("select", { className: "field", ariaLabel: key }, blank ? new Option(blank, "") : null, list.map(opt)); el.value = s[key] || ""; el.onchange = () => { s[key] = el.value; }; return el; };
  const texters = d.choices.filter((c) => c.kind !== "agent");
  const paint = () => {
    const members = h("div", { className: "row tight" }, texters.map((c) => { const box = h("input", { type: "checkbox", checked: s.members.includes(c.who) });
      box.onchange = () => { s.members = box.checked ? [...s.members, c.who] : s.members.filter((m) => m !== c.who); }; return h("label", { className: "chip", title: c.why_not || "" }, box, " " + c.label + (c.why_not ? " ·" : "")); }));
    const reviewer = h("select", { className: "field", ariaLabel: "Reviewer" }, new Option("Reviewer: picked automatically (never the same AI as the builders)", "auto"), texters.map(opt));
    reviewer.value = s.reviewer || "auto"; reviewer.onchange = () => { s.reviewer = reviewer.value; };
    fill(box, h("div", { className: "card" }, lab("Who builds"),
      seg([["solo", "One AI"], ["pair", "Pair"], ["crew", "Crew"]], s.mode, (v) => { s.mode = v; paint(); }),
      s.mode === "solo" ? [pick("builder", d.choices), h("div", { className: "muted small", textContent: "Claude Code and Codex on the PC edit files themselves. Brains and chat tabs answer with whole files that the hub applies, only to the files allowed." })]
        : [h("div", { className: "muted small", textContent: s.mode === "pair" ? "Tick two: the first writes, the second reviews it and suggests fixes (2 rounds at most)." : "Tick 2 or more. A planner splits the ticket into parts with their own files, they write in parallel, then an integrator fits the parts together." }),
          members, s.mode === "crew" ? [pick("planner", texters, "Planner: the first member"), pick("integrator", texters, "Integrator: the first member")] : null],
      reviewer,
      h("div", { className: "row" }, btn("Save", "main sm", async () => { const out = await fac("/crew", { repo, settings: s }); Object.assign(s, out.settings); toast("Saved. New tickets use this crew.", "good"); }),
        h("span", { className: "muted small", textContent: "If someone is out of usage or their tab isn't open, the next one stands in and the trail says so." }))));
  };
  paint();
}

function ticketForm(repo, checks, reload) {
  const tpl = h("select", { className: "field", ariaLabel: "Template" }, FAC_TEMPLATES.map(([v, name]) => new Option(name, v)));
  const title = h("input", { className: "field", placeholder: "Title, e.g. Fix the login button on phones", maxLength: 140 });
  const done = h("textarea", { className: "field", placeholder: "Done looks like (required). Write it as a short checklist. The checks and the reviewer judge the work against this.", style: "min-height:140px" });
  const check = h("select", { className: "field", ariaLabel: "Check" }, new Option("No extra check", ""), checks.map((c) => new Option(c.label + (c.default ? " (always runs)" : ""), c.id)));
  const files = h("textarea", { className: "field", placeholder: "Files it may change (optional, one per line, e.g. src/app.py). Chat models only see and change these. Leave empty and a planner picks them.", style: "min-height:60px" });
  const loop = h("select", { className: "field", ariaLabel: "Rounds" }, new Option("Normal: at most 2 build rounds", "0"), [2, 3, 4, 5].map((n) => new Option(`Keep going until checks pass: up to ${n} rounds`, String(n))));
  const after = h("input", { className: "field", placeholder: "Starts after ticket # (optional): it waits until that one is merged", inputMode: "numeric" });
  const spec = h("select", { className: "field", ariaLabel: "Spec first" }, new Option("Build straight away", ""), new Option("Spec first: an AI writes a short spec, you approve it", "feature"),
    new Option("Bug fix: repro, root cause, fix and regression test first", "bug"), new Option("Idea check: build it, don't, or need info (nothing is built)", "idea"));
  tpl.onchange = () => { const t = FAC_TEMPLATES.find((x) => x[0] === tpl.value); if (!t || !t[0]) return; if (!title.value.trim()) title.value = t[2]; if (!done.value.trim()) done.value = t[3]; title.focus(); };
  const dflt = checks.find((c) => c.default);
  return h("div", { className: "card factory-form" }, lab("New ticket"), tpl, title, done,
    check, files, spec, loop, after,
    dflt ? h("div", { className: "muted small", textContent: `${dflt.label} always runs too: it's this repo's default test.` }) : null,
    btn("Add to the line", "main", async () => {
      if (!title.value.trim()) return toast("Give it a title", "bad");
      if (!done.value.trim()) return toast('Write what "done" looks like first', "bad");
      await fac("/tickets", { repo, title: title.value, done_looks: done.value, check: check.value, files: files.value, loop: Number(loop.value), after: after.value, spec: spec.value });
      title.value = ""; files.value = ""; done.value = ""; tpl.value = ""; after.value = ""; spec.value = ""; loop.value = "0"; toast("In the line. The builder picks it up when it's its turn.", "good"); reload();
    }),
    h("div", { className: "muted small", textContent: "It's built on its own branch in a separate folder, never in your main checkout. Nothing is merged or pushed until you tap Merge twice." }));
}

function ticketCard(t, open, toggle, reload) {
  const moving = ["building", "checking", "reviewing", "speccing", "planning"].includes(t.state);
  const steps = h("div", { className: "row tight" }, FAC_STEPS.map((s) => tag({ queued: "Queued", building: "Build", checking: "Check", reviewing: "Review", ready: "Ready", merged: "Merged" }[s],
    s === t.state ? FAC_TAG[t.state] || "acc" : FAC_STEPS.indexOf(s) < FAC_STEPS.indexOf(t.state) ? "ok" : "")));
  const act = [];
  if (t.state === "ready") act.push(twoTap(`Merge into ${t.base_branch || "the repo"}`, "main", `/tickets/${t.id}/merge`, (out) => { toast(`Merged into ${out.into} (${out.sha}). Not pushed.`, "good"); chime(true); reload(); }));
  if (t.base_sha && !["merged", "thrown"].includes(t.state)) act.push(btn("See the diff", "sm", async () => factoryDiff(t)));
  if (["ready", "needs_you"].includes(t.state) && t.branch) act.push(btn("Run checks again", "sm", async () => { await fac(`/tickets/${t.id}/recheck`, {}); toast("Checking again", "good"); reload(); }));
  if (["failed", "needs_you"].includes(t.state)) act.push(btn("Try again", "sm", async () => { await fac(`/tickets/${t.id}/retry`, {}); toast("Back in line", "good"); reload(); }));
  if (["building", "checking", "reviewing"].includes(t.state)) act.push(btn("Stop", "sm danger", async () => { await fac(`/tickets/${t.id}/stop`, {}); reload(); }));
  if (!moving && !["merged", "thrown"].includes(t.state)) act.push(twoTap("Throw away", "sm ghost", `/tickets/${t.id}/discard`, () => { toast("Thrown away", "good"); reload(); }));
  if (["merged", "thrown", "failed"].includes(t.state)) act.push(btn("Close", "sm ghost", async () => { await fac(`/tickets/${t.id}/close`, {}); reload(); }));
  const detail = open ? h("div", { className: "factory-detail" },
    lab("Done looks like"), h("div", { className: "pre", textContent: t.done_looks }), specPanel(t, reload), planPanel(t, reload),
    t.gaps && t.gaps.length ? [lab("Gaps against the spec"), h("ul", {}, t.gaps.map((g) => h("li", { textContent: g })))] : null,
    t.base_sha ? [lab("Line comments"), commentsBox(t, reload)] : null, typeof wsBar === "function" ? wsBar("ticket", t.id, { done: ["merged", "thrown"].includes(t.state), after: reload }) : null,
    t.checks.length ? [lab("Checks the hub ran itself"), ...t.checks.map((c) => h("div", {}, h("div", { className: "row tight" }, tag(c.status === "running" ? "running" : c.ok ? "passed" : "failed", c.status === "running" ? "acc" : c.ok ? "ok" : "bad"), h("b", { textContent: c.label })),
      c.tail ? h("div", { className: "out", textContent: c.tail.slice(-900) }) : null))] : null,
    t.crew && t.crew.mode ? [lab(`Who did what (${t.mode} mode)`), t.parts.length ? h("div", { className: "card flat" }, t.parts.map((p) => h("div", {},
      h("div", { className: "row tight" }, tag(p.status === "failed" ? "failed" : p.status === "done" ? "done" : "working", p.status === "failed" ? "bad" : p.status === "done" ? "ok" : "acc"),
        h("b", { textContent: p.title }), h("span", { textContent: `by ${facWho(p.by || p.who)}` }), p.files && p.files.length ? h("span", { className: "muted", textContent: p.files.join(", ") }) : null),
      p.note ? h("div", { className: "muted small", textContent: p.note }) : null, p.why ? h("div", { className: "small", style: "color:var(--bad)", textContent: p.why }) : null,
      p.summary ? h("div", { className: "muted small", textContent: p.summary }) : null))) : h("div", { className: "muted", textContent: "Not started yet." })] : null,
    t.crew && t.crew.mode ? h("div", { className: "row tight" }, h("span", { className: "muted small grow", textContent: "May change: " + (t.files.length ? t.files.join(", ") : "a planner picks the files") }),
      ["queued", "needs_you", "failed"].includes(t.state) ? btn("Edit files", "sm ghost", async () => { const v = prompt("Files it may change, one per line or comma separated:", t.files.join(", ")); if (v === null) return; await fac(`/tickets/${t.id}/files`, { files: v }); reload(); }) : null) : null,
    t.reviewer ? [lab(`Review by ${t.reviewer}: ${t.verdict === "pass" ? "pass" : "wants changes"}`), t.notes.length ? h("ul", {}, t.notes.map((n) => h("li", { textContent: n }))) : null] : null,
    t.builder_said ? [lab("What the builder said (not trusted on its own)"), h("div", { className: "out", textContent: t.builder_said.slice(-900) })] : null,
    lab("Activity"), h("div", { className: "card flat" }, t.events.slice().reverse().map((e) => h("div", { className: "row nowrap tight" }, h("span", { className: "muted", style: "min-width:120px", textContent: when(e.at) }), h("span", { textContent: e.text })))),
    t.branch ? h("div", { className: "muted small", textContent: `Branch ${t.branch} · from ${t.base_branch} at ${t.base_sha.slice(0, 7)}` }) : null) : null;
  return h("div", { className: "card factory-ticket" + (t.state === "ready" ? " accent" : "") },
    h("div", { className: "row nowrap", style: "cursor:pointer", onclick: toggle },
      h("div", { className: "grow" }, h("h3", { textContent: `#${t.id} ${t.title}` }),
        h("div", { className: "row tight" }, tag(t.state_words, FAC_TAG[t.state]), t.crew && t.crew.mode && t.mode !== "solo" ? tag(t.mode, "acc") : null, t.round > 1 ? tag(`round ${t.round} of ${t.max_rounds || 2}`, "warn") : null,
          t.loop_rounds ? tag(`until checks pass (≤${t.loop_rounds})`, "") : null, t.after_id ? tag(`after #${t.after_id}`, "") : null, t.kind_words ? tag(t.kind_words, "acc") : null,
          t.outcome ? tag(FAC_VERDICT[t.outcome] || t.outcome, t.outcome === "verified" || t.outcome === "build" ? "ok" : "warn") : null,
          t.spec && Object.keys(t.spec).length && t.state === "ready" && !(t.gaps || []).length ? tag("converged", "ok") : null, t.check_label ? tag(t.check_label, "") : null,
          moving ? h("span", { className: "dot live", style: "color:var(--acc)" }) : null, h("span", { className: "muted", textContent: ago(t.updated) }))),
      h("span", { className: "muted", textContent: open ? "▾" : "▸" })),
    t.why ? h("div", { style: `color:var(--${t.state === "needs_you" || t.state === "failed" ? "bad" : "muted"})`, textContent: t.why }) : null,
    t.diff_stat && !open ? h("div", { className: "muted small", textContent: t.diff_stat }) : null,
    open ? steps : null, act.length ? h("div", { className: "row" }, act) : null, detail);
}

async function factoryPage(repo, show, live) {
  let checks = [];
  try { checks = (await fac(`/checks?repo=${esc(repo)}`)).checks; } catch (e) { if (live()) show(pcOff(e)); return; }
  if (!live()) return;
  const opened = new Set((store.get("factoryOpen", "") || "").split(",").filter(Boolean).map(Number));
  const captainBox = h("div"), list = scroll(), closedBox = h("div");
  const load = async () => {
    if (facArmed) return;
    let d; try { d = await fac(`?repo=${esc(repo)}`); } catch (e) { return; }
    if (!live() || facArmed) return;
    fill(captainBox, captainCard(d.captain, repo, load));
    const toggle = (id) => () => { opened.has(id) ? opened.delete(id) : opened.add(id); store.set("factoryOpen", [...opened].join(",")); load(); };
    fill(list, d.tickets.length ? d.tickets.map((t) => ticketCard(t, opened.has(t.id), toggle(t.id), load))
      : empty("No tickets in this repo", "Write one on the left. It waits in line, gets built, checked and reviewed, then waits for your Merge."));
    fill(closedBox, d.closed.length ? h("details", {}, h("summary", { className: "muted", textContent: `${d.closed.length} closed` }), d.closed.map((t) => h("div", { className: "muted small", textContent: `#${t.id} ${t.title} · ${t.state_words} · ${ago(t.updated)}` }))) : null);
  };
  const crewBox = h("div");
  crewCard(repo, crewBox).catch((e) => fill(crewBox, h("div", { className: "muted", textContent: e.message })));
  show(cols("440px 1fr", col(scroll(captainBox, crewBox, ticketForm(repo, checks, load))), col(lab("Tickets"), list, closedBox)));
  await load(); every(3000, load);
}

const codingBeforeFactory = VIEWS.coding;
VIEWS.coding = async (r, show) => {
  const live = here();
  if (r[1] && r[1] !== T3 && r[2] === "factory") {
    setTabs(r[1], [["agent", "Agent"], ["changes", "Changes"], ["run", "Run"], ["factory", "Factory"]], "factory", ["coding", r[1]]);
    return factoryPage(r[1], show, live);
  }
  const out = codingBeforeFactory(r, show);
  if (r.length === 1) {                                     // the Coding front page: one line from the Captain
    fac("").then((d) => {
      const busy = d.captain.filter((c) => c.blocked.length || c.ready.length);
      if (!busy.length || !live()) return;
      const strip = h("button", { type: "button", className: "card pick t3strip", onclick: () => go("coding", busy[0].repo, "factory") },
        h("b", { textContent: "Factory" }), h("span", { className: "muted", textContent: busy.map((c) => `${c.repo}: ${c.next}`).join(" · ") }), h("span", { className: "t3go", textContent: "Open ›" }));
      const place = () => { if (!live() || strip.isConnected) return; const view = $("view"), hero = view.querySelector(".hero"); if (hero) hero.after(strip); else view.prepend(strip); };
      [0, 300, 1200, 3000].forEach((ms) => setTimeout(place, ms));
    }).catch(() => {});
  }
  return out;
};
if (route[0] === "coding") render();          // the app drew its first screen before this file loaded
