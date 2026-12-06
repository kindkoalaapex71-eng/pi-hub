/* Pi Hub - the assistant's chat. The Ask button opens one conversation that knows what is saved on this Pi,
   knows which class or project is on screen, and can do things on the hub. Anything that changes the hub is shown
   as a card first and only happens when you tap it. It opens with a short rundown (plain rules, no brain).
   Plain commands ("due", "todo: ...", "remind me ...", see Commands) are answered at once by rules with no brain.
   Also here: voice in, read aloud, copy, save as note, ask again, reminders that pop up on the island, a focus
   timer, flashcard quizzes in the chat, and the brain picker with a daily limit. Find and Teach me are still the
   sheet from hub.js. Server side: pi/assistant.py and pi/quick.py. Loaded after hub-next.js. */
const asstLoad = (k, d) => { try { const v = JSON.parse(store.get(k, "null")); return v === null ? d : v; } catch (e) { return d; } };
const asstSave = (k, v) => store.set(k, JSON.stringify(v));
const asst = { log: asstLoad("asstLog", []), home: null, style: store.get("asstStyle", "normal"), rec: null, timer: asstLoad("asstTimer", null), tick: 0, told: new Set() };
const baseAssistant = openAssistant;
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

function asstWhere() {
  const r = route || [], realm = REALMS[r[0]] ? r[0] : "";
  const project = (realm === "school" || realm === "research") && r[1] ? r[1] : "";
  return { project, screen: realm ? [REALMS[realm], ...r.slice(1, 3)].join(" > ") : "Home" };
}
function asstKeep() { asstSave("asstLog", (typeof threadCap === "function" ? threadCap : (l) => l)(asst.log.filter((m) => !m.waiting)).slice(0, 12).map((m) => ({ ...m, quizAt: 0, shown: false }))); }
function asstHistory(cur) {
  const out = [];
  for (const m of (typeof threadLog === "function" ? threadLog(asst.log, cur) : asst.log).slice(0, 3).reverse()) if (m.them && !m.failed && !m.waiting && !m.instant) out.push({ role: "user", content: m.me }, { role: "assistant", content: m.them + (m.blocks_text ? "\n\n[What I showed on screen]\n" + m.blocks_text : "") });
  return out;
}

/* an answer's words without any card script (hub-uilang.js): what is shown in the bubble, read aloud, copied or saved */
function asstWords(text) { return typeof uiPlain === "function" ? uiPlain(text) : String(text || ""); }
function asstLiveWords(raw) { return typeof uiLive === "function" ? uiLive(raw) : raw; }

/* read an answer out loud: the browser's own voice if it has one, otherwise the Pi's Bluetooth speaker. Never a card's script. */
function asstSpeak(text) {
  text = asstWords(text);
  if (!text) return toast("That answer is a card on the screen, with nothing to read out.", "", 4000);
  try {
    if (window.speechSynthesis && speechSynthesis.getVoices().length) { speechSynthesis.cancel(); speechSynthesis.speak(new SpeechSynthesisUtterance(text)); return; }
  } catch (e) {}
  if (status.bluetooth) return api("/api/speak", { text }).catch((e) => toast(e.message, "bad"));
  toast("No voice on this screen. Pair a Bluetooth speaker with the Pi to hear answers.", "bad", 6000);
}

openAssistant = function (text, mode) {
  if (mode === "find" || mode === "teach") {                       // the search and lesson sheet from hub.js, with its "Do it" pointed here
    baseAssistant(text, mode);
    let tries = 0; const t = setInterval(() => {
      const b = [...document.querySelectorAll("#sheetBody button")].find((x) => x.textContent === "Do it");
      if (b) { b.textContent = "Chat"; b.addEventListener("click", (e) => { e.stopImmediatePropagation(); openAssistant(); }, true); }
      if (b || ++tries > 20 || sheetName !== "assistant") clearInterval(t);
    }, 100);
    return;
  }
  assistant.mode = "do";
  openSheet("assistant", "Assistant", async (body, tools) => {
    const where = asstWhere();
    const input = h("input", { className: "field grow", placeholder: where.project ? `Ask about ${where.project}, or type / for commands` : "Ask anything, or type / for commands", autocomplete: "off", enterKeyHint: "go", ariaLabel: "Ask the assistant" });
    const log = h("div", { className: "col" }), top = h("div", { className: "col" }), menu = h("div", { className: "asstmenu", hidden: true });
    const brainBtn = btn("Brain", "sm", () => openBrain()), memBtn = btn("Memory", "sm", () => openMemory()), remBtn = btn("Reminders", "sm", () => openReminders());
    fill(tools, brainBtn, memBtn, remBtn);

    const proposal = (m, p) => {
      const row = h("div", { className: "row" });
      const card = h("div", { className: "card asstdo" }, h("span", { className: "k", textContent: "Waiting for your tap" }), h("b", { textContent: p.label }), row);
      const settle = (words) => { p.state = words; card.firstChild.textContent = words === "Done" ? "Done" : "Not done"; card.classList.add("settled"); fill(row, words === "Done" ? null : h("span", { className: "muted", textContent: words })); asstKeep(); };
      if (p.state) settle(p.state);
      else fill(row, btn("Do it", "main sm", async () => { try { const r = await api("/api/assistant/do", { id: p.id }); settle("Done"); toast(r.said, "good", 5000); readReminders(); } catch (e) { settle(e.message); } }),
        btn("No", "sm", async () => { await api("/api/assistant/drop", { id: p.id }).catch(() => null); settle("Left alone"); }));
      return card;
    };
    const source = (s) => h("button", { type: "button", className: "hit", onclick: async () => { try { const n = await api("/api/notes/" + s.id); openReader([{ title: s.project, text: String(n.text || "") }], 0); } catch (e) { toast(e.message, "bad"); } } },
      tag(s.project), h("span", { className: "t" }, h("span", { textContent: s.snippet })));
    const quiz = (m) => {                                            // your own flashcards, one at a time
      const at = m.quizAt || 0, card = m.quiz[at];
      if (!card) return h("div", { className: "card asstrun" }, h("span", { className: "k", textContent: "Quiz done" }), h("b", { textContent: `That was all ${m.quiz.length}.` }), h("div", { className: "row" }, btn("Again", "sm", () => { m.quizAt = 0; m.shown = false; paintLog(); })));
      return h("div", { className: "card asstrun" }, h("span", { className: "k", textContent: `Card ${at + 1} of ${m.quiz.length}` }), h("b", { textContent: card.q }),
        m.shown ? h("div", { className: "asstanswer", textContent: card.a || "(no answer saved)" }) : null,
        h("div", { className: "row" }, m.shown ? btn(at + 1 < m.quiz.length ? "Next card" : "Finish", "main sm", () => { m.quizAt = at + 1; m.shown = false; paintLog(); }) : btn("Show answer", "main sm", () => { m.shown = true; paintLog(); })));
    };
    const actions = (m) => m.waiting ? h("div", { className: "row" }, btn("Stop waiting", "sm", () => { m.cancelled = true; m.controller && m.controller.abort(); Object.assign(m, { waiting: false, failed: true, them: "Stopped. The answer was thrown away." }); clearInterval(m.clock); assistantPillSet("idle"); paintLog(); }))
      : h("div", { className: "row asstacts" },
        m.instant ? tag("instant") : null,
        m.failed || m.commands ? null : btn("Read aloud", "sm", () => asstSpeak(m.them)),
        m.failed ? null : btn("Copy", "sm", async () => { try { await navigator.clipboard.writeText(asstWords(m.them)); toast("Copied", "good"); } catch (e) { toast("This screen won't let me copy", "bad"); } }),
        m.failed || m.instant ? null : btn("Save as note", "sm", async () => { await api("/api/notes", { project: where.project || "General", text: `${m.me}\n\n${asstWords(m.them)}` }); toast(`Saved in ${where.project || "General"}`, "good"); }),
        m.failed || m.instant ? null : btn("Simpler", "sm", () => ask("Say that again in simpler words.", { style: "short" })),
        m.failed || m.instant ? null : btn("More detail", "sm", () => ask("Go into more detail on that.", { style: "detailed" })),
        m.instant && !m.commands ? btn("Ask the brain instead", "sm", () => ask(m.me, { brain_only: true })) : null,
        m.failed ? btn("Try again", "sm", () => ask(m.me)) : null);
    const paintLog = () => fill(log, (typeof threadShown === "function" ? threadShown(asst.log) : asst.log).slice(0, 10).map((m) => [
      h("div", { className: "msg me", textContent: m.me }),
      m.waiting || m.failed || asstWords(m.them) ? h("div", { className: "msg them" + (m.failed ? " bad" : ""), textContent: m.waiting || m.failed ? m.them : asstWords(m.them) }) : null,
      typeof asstUi === "function" ? asstUi(m, { ask: (q, o) => ask(q, o) }) : null,     // a card in the answer (hub-uilang.js)
      m.quiz ? quiz(m) : null,
      (m.proposals || []).map((p) => proposal(m, p)),
      (m.workspaces || []).map((w) => typeof wsCard === "function" ? wsCard(w) : null),
      (m.cards || []).map((k) => typeof asstCard === "function" ? asstCard(k) : null),
      (m.blocks || []).map((set) => typeof asstBlocks === "function" ? asstBlocks(set, { question: m.me, ask: (q) => ask(q) }) : null),
      (m.go || []).length ? h("div", { className: "row" }, m.go.map((g) => btn(g.label, "sm", () => { closeSheet(); go(...g.route); }))) : null,
      (m.remembered || []).map((t) => h("div", { className: "muted asstnote", textContent: "Remembered: " + t })),
      (m.sources || []).length ? h("div", { className: "col", style: "gap:6px" }, m.instant ? null : h("span", { className: "muted asstnote", textContent: "From your notes" }), m.sources.slice(0, m.instant ? 8 : 4).map(source)) : null,
      m.left_out ? h("div", { className: "muted asstnote", textContent: m.left_out }) : null,
      actions(m),
    ]));

    const ask = async (t, opts = {}) => {
      t = String(t || "").trim(); if (!t) return input.focus();
      menu.hidden = true;
      const nav = opts.brain_only ? null : localIntent(t); if (nav) { closeSheet(); return nav(); }
      const controller = new AbortController(), m = { me: t, them: "Thinking…", waiting: true, controller, thread: typeof threadPick === "function" ? threadPick(t, where) : undefined }, history = asstHistory(m), t0 = Date.now();
      asst.log.unshift(m); fill(top); paintLog();
      assistantPillSet("working", { text: t, stop: () => { m.cancelled = true; controller.abort(); Object.assign(m, { waiting: false, failed: true, them: "Stopped. The answer was thrown away." }); clearInterval(m.clock); asstKeep(); assistantPillSet("idle"); paintLog(); } });
      const live = () => { const el = log.querySelector(".msg.them"); if (!el || !m.waiting) return; el.textContent = (m.live && asstLiveWords(m.live)) || `${m.step || "Thinking"}…${Date.now() - t0 > 2500 ? " " + mmss((Date.now() - t0) / 1000) : ""}`; el.classList.toggle("writing", !!m.live); };
      m.clock = setInterval(() => { if (!m.waiting) return clearInterval(m.clock); live(); }, 1000);
      try {
        const r = await asstStream({ text: t, project: where.project, screen: where.screen, history, style: opts.style || (asst.style === "normal" ? "" : asst.style), brain_only: !!opts.brain_only },
          (ev) => { if (ev.type === "step") { m.step = ev.text; m.live = ""; } else if (ev.type === "text") m.live = ev.text; live(); if (sheetName !== "assistant") assistantPillLive(m.step, m.live); }, controller.signal);
        delete m.live; delete m.step;
        if (m.cancelled) return;
        if (r.open) { asst.log.shift(); clearInterval(m.clock); assistantPillSet("idle"); openByName(r.open, r); return; }
        Object.assign(m, r, { them: r.reply, waiting: false });
        if (r.prepared) { wantReview = true; await refresh(); }
        if (r.ask) setTimeout(() => ask(r.ask, { brain_only: true }), 60);
        if (r.timer) startTimer(r.timer);
        if (r.reminders || /remind/i.test(t)) readReminders();
        if (!r.instant && Date.now() - t0 > 20000) chime();          // a slow answer: say when it's here
      } catch (e) { if (m.cancelled) return; Object.assign(m, { them: e.message, failed: true, waiting: false }); }
      clearInterval(m.clock); asstKeep();
      if (sheetName === "assistant") assistantPillSet("idle"); else assistantPillSet("done", { text: t, result: m, failed: !!m.failed, detail: asstWords(m.them), onOpen: () => openAssistant() });
      if (sheetName === "assistant" && log.isConnected) { paintLog(); if (m.failed && /brain|key|answering|credit|limit/i.test(m.them)) fill(top, h("div", { className: "row" }, btn("Open the brain settings", "main sm", () => openBrain()), btn("See the instant commands", "sm", () => ask("help")))); }
    };
    const goBtn = btn("Ask", "main", async () => { const t = input.value; input.value = ""; await ask(t); });

    /* the command menu: type "/" (or tap Commands) and pick one; it fills the box so you can change the words */
    const showMenu = (filter) => {
      const list = ((asst.home && asst.home.commands) || []).filter(([c, why]) => !filter || (c + " " + why).toLowerCase().includes(filter));
      menu.hidden = !list.length;
      fill(menu, list.slice(0, 40).map(([c, why]) => h("button", { type: "button", className: "asstcmd", onclick: () => { menu.hidden = true; input.value = ""; if (/[:\d]|remind me |find |forget |remember |convert |days until /.test(c + " ")) { input.value = c; input.focus(); input.select(); } else ask(c); } }, h("b", { textContent: c }), h("span", { textContent: why }))));
    };
    input.oninput = () => { if (input.value.startsWith("/")) showMenu(input.value.slice(1).trim().toLowerCase()); else menu.hidden = true; };
    input.onkeydown = (e) => {
      if (e.key === "Enter") goBtn.click();
      if (e.key === "ArrowUp" && !input.value && asst.log.length) { input.value = asst.log[0].me; e.preventDefault(); }       // up arrow: your last question again
      if (e.key === "Escape" && !menu.hidden) { menu.hidden = true; e.stopPropagation(); }
    };

    /* voice: hold nothing, just tap, talk, tap again */
    const canHear = navigator.mediaDevices && window.MediaRecorder && status.voice;
    const mic = canHear ? btn("Talk", "", async () => {
      if (asst.rec && asst.rec.state === "recording") return asst.rec.stop();
      let stream; try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { return toast("No microphone on this screen", "bad"); }
      const chunks = [], rec = asst.rec = new MediaRecorder(stream);
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      rec.onstop = async () => {
        stream.getTracks().forEach((x) => x.stop()); mic.textContent = "Talk"; mic.classList.remove("on");
        try { const said = ((await api("/api/transcribe", new Blob(chunks, { type: rec.mimeType || "audio/webm" }), true)).text || "").trim(); if (said) ask(said); else toast("I didn't hear any words. Try again.", "bad"); } catch (e) { toast(e.message, "bad"); }
      };
      rec.start(); mic.textContent = "Stop"; mic.classList.add("on"); setTimeout(() => { if (rec.state === "recording") rec.stop(); }, 60000);
    }) : null;
    asst.mic = mic;                                      // the talk button presses this (hub-talk.js)

    const chips = (where.project ? [["quiz me", "Quiz me"], [`recent in ${where.project}`, "Newest notes"], ["next", "What first?"], ["due", "What's due"]] : [["next", "What first?"], ["due", "What's due"], ["today", "Today"], ["tasks", "To-dos"]])
      .map(([cmd, label]) => btn(label, "sm", () => ask(cmd)));
    fill(body, h("div", { className: "row nowrap" }, input, mic, goBtn), menu,
      h("div", { className: "row" }, where.project ? tag("About " + where.project) : null, chips, btn("Commands", "sm", () => (menu.hidden ? showMenu("") : (menu.hidden = true))), btn("Find", "sm", () => openAssistant("", "find")), btn("Teach me", "sm", () => openAssistant("", "teach")),
        asst.log.length ? btn("Clear chat", "sm", () => { asst.log = []; asstKeep(); openAssistant(); }) : null),
      typeof threadBar === "function" ? threadBar(paintLog) : null, top, log);
    paintLog(); input.focus();
    if (text) ask(text);

    try { asst.home = await api("/api/assistant/home"); } catch (e) { return; }
    if (sheetName !== "assistant" || !log.isConnected) return;
    brainBtn.textContent = "Brain: " + asst.home.brain.name; memBtn.textContent = `Memory (${asst.home.memory.length})`; remBtn.textContent = `Reminders (${asst.home.reminders.length})`;
    if (!asst.log.length) fill(top, rundownCard(asst.home.rundown, ask));
  });
};

/* The top pill uses one smart input. Clear search/lesson requests take their existing routes;
   everything else goes through the same assistant brain and chat history. */
async function assistantPillAsk(text) {
  text = String(text || "").trim(); if (!text) return;
  const controller = new AbortController(), t0 = Date.now();
  let activeMessage = null;
  const find = text.match(/^(?:find|search(?: for)?|look up|look for|locate|where(?: is| did i save)|show me (?:my )?(?:saved|notes?))\s+(.+)$/i);
  const teach = text.match(/^(?:teach me|make me (?:a )?lesson (?:about|on)?|write me (?:a )?lesson (?:about|on)?|create (?:a )?lesson (?:about|on)?)\s*(.*)$/i);
  const statusText = find ? "Searching your Hub" : teach ? "Making a lesson" : "Thinking";
  const stop = () => { controller.abort(); $("islandInput").value = text; assistantPillSet("idle"); };
  assistantPillSet("working", { text: find || teach ? statusText : text, detail: text, stop });
  try {
    if (find) {
      const query = find[1].trim(), [saved, answer] = await Promise.all([
        api(`/api/search?q=${encodeURIComponent(query)}`, undefined, undefined, controller.signal).catch((e) => { if (e.name === "AbortError") throw e; return { results: [] }; }),
        api("/api/ask", { text: query, project: "" }, undefined, controller.signal).catch((e) => { if (e.name === "AbortError") throw e; return { answer: "" }; }),
      ]);
      const q = query.toLowerCase(), apps = APPS.filter(([id, name, why]) => `${id} ${name} ${why}`.toLowerCase().includes(q));
      let moments = []; try { moments = appMoments().filter((m) => `${m.title} ${m.text} ${m.app}`.toLowerCase().includes(q)); } catch (e) {}
      const count = apps.length + moments.length + (saved.results || []).length;
      assistantPillSet("done", { text: query, detail: count ? `${count} match${count === 1 ? "" : "es"} found. Tap the pill to browse them.` : (answer.answer || "No saved items matched. Tap to ask the assistant about it."), onOpen: () => baseAssistant(query, "find") });
      return;
    }
    if (teach) {
      const topic = teach[1].trim() || text;
      const projects = await api("/api/projects", undefined, undefined, controller.signal).catch((e) => { if (e.name === "AbortError") throw e; return { projects: [] }; });
      const current = asstWhere().project, project = current || store.get("teachIn", "") || projects.projects[0] || "General";
      const data = await api(`/api/study?project=${encodeURIComponent(project)}`, undefined, undefined, controller.signal);
      const engine = store.get("studyEngine", "") || (data.engines.find((e) => e.id !== "local") || data.engines[0]).id;
      const made = await api("/api/study/make", { project, kind: "guide", engine, topic }, undefined, controller.signal);
      if (made.status === "confirm") { wantReview = true; await refresh(); }
      assistantPillSet("done", { text: topic, detail: made.status === "confirm" ? "Your lesson is ready for review." : `Lesson started for ${project}.`, onOpen: () => made.status === "confirm" ? openReview() : go("school", project, "study") });
      return;
    }
    const nav = localIntent(text);
    if (nav) { nav(); assistantPillSet("done", { text, detail: "Opened that place for you.", onOpen: () => openAssistant() }); return; }
    const where = asstWhere(), m = activeMessage = { me: text, them: "Thinking…", waiting: true, controller, thread: typeof threadPick === "function" ? threadPick(text, where) : undefined }, history = asstHistory(m);
    asst.log.unshift(m);
    assistantPillSet("working", { text, detail: text, stop: () => { m.cancelled = true; Object.assign(m, { waiting: false, failed: true, them: "Stopped. The answer was thrown away." }); stop(); asstKeep(); } });
    const reply = await asstStream({ text, project: where.project, screen: where.screen, history, style: asst.style === "normal" ? "" : asst.style }, (ev) => assistantPillLive(ev.type === "step" ? ev.text : undefined, ev.type === "text" ? ev.text : ev.type === "step" ? "" : undefined), controller.signal);
    if (m.cancelled) return;
    if (reply.open) { asst.log.shift(); assistantPillSet("idle"); closeAssistantPill(); openByName(reply.open, reply); return; }
    Object.assign(m, reply, { them: reply.reply, waiting: false });
    if (reply.prepared) { wantReview = true; await refresh(); }
    if (reply.timer) startTimer(reply.timer);
    if (reply.ask) { asstKeep(); assistantPillSet("idle"); closeAssistantPill(); openAssistant(); return setTimeout(() => assistantPillAsk(reply.ask), 80); }
    if (reply.reminders || /remind/i.test(text)) readReminders();
    asstKeep();
    assistantPillSet("done", { text, result: m, detail: asstWords(reply.reply), onOpen: () => openAssistant() });
    if (!reply.instant && Date.now() - t0 > 20000) chime();
  } catch (e) {
    if (e.name === "AbortError") return;
    const message = e.message || "Something went wrong. Try again.";
    if (activeMessage) { Object.assign(activeMessage, { them: message, waiting: false, failed: true }); asstKeep(); }
    assistantPillSet("done", { text, detail: message, failed: true, onOpen: () => openAssistant() });
  }
}

function rundownCard(r, ask) {
  const lines = [];
  for (const d of r.due) lines.push(h("div", { className: "asstline" + (d.late ? " late" : "") }, h("b", { textContent: d.title }), h("span", { textContent: `${d.project ? d.project + " · " : ""}${d.late ? "late, was due " : "due "}${d.when}` })));
  if (!r.due.length) lines.push(h("div", { className: "asstline" }, h("span", { textContent: "Nothing is due today or tomorrow." })));
  if (r.later) lines.push(h("div", { className: "asstline" }, h("span", { textContent: `${r.later} more due later this week.` })));
  for (const c of r.changed) lines.push(h("div", { className: "asstline" }, h("b", { textContent: "Grade changed" }), h("span", { textContent: c.text })));
  if (r.cards) lines.push(h("div", { className: "asstline" }, h("span", { textContent: `${r.cards} flashcard${r.cards === 1 ? "" : "s"} to review.` })));
  if (r.inbox) lines.push(h("div", { className: "asstline" }, h("span", { textContent: `${r.inbox} thing${r.inbox === 1 ? "" : "s"} in your inbox to file.` })));
  return [h("div", { className: "card asstrun" }, h("span", { className: "k", textContent: r.title }), lines),
    r.ask && typeof askCard === "function" ? askCard(r.ask, () => { if (sheetName === "assistant") openAssistant(); }) : null];
}

function openMemory() {
  openSheet("assistant", "What the assistant remembers", async (body, tools) => {
    fill(tools, btn("Back", "sm", () => openAssistant()));
    const paint = (list) => fill(body, list.length ? list.map((m) => h("div", { className: "card row nowrap" }, h("div", { className: "col grow", style: "gap:2px" }, h("b", { textContent: m.text }), h("span", { className: "muted", textContent: (m.project ? m.project + " · " : "") + new Date(m.created * 1000).toLocaleDateString([], { month: "short", day: "numeric" }) })),
      btn("Forget", "sm", async () => paint((await api("/api/assistant/forget", { id: m.id })).memory))))
      : empty("Nothing yet", "Type something like \"remember my chem teacher takes late work until Sunday\" and it shows up here. It uses these every time you ask it something."));
    paint((await api("/api/assistant/home")).memory);
  });
}

/* ---------- reminders: set by "remind me ...", shown on the island when their time comes ---------- */
function openReminders() {
  openSheet("assistant", "Reminders", async (body, tools) => {
    fill(tools, btn("Back", "sm", () => openAssistant()));
    const what = h("input", { className: "field grow", placeholder: "Remind me to…", autocomplete: "off" }), when = h("input", { className: "field", placeholder: "When: tomorrow at 4pm", autocomplete: "off", style: "width:260px" });
    const list = h("div", { className: "col" });
    const act = async (payload) => { try { paint((await api("/api/assistant/reminder", payload)).reminders); readReminders(); } catch (e) { toast(e.message, "bad"); } };
    const paint = (rows) => fill(list, rows.length ? rows.map((r) => h("div", { className: "card row nowrap" + (r.now ? " asstdue" : "") }, h("div", { className: "col grow", style: "gap:2px" }, h("b", { textContent: r.text }), h("span", { className: "muted", textContent: r.now ? "Now (was for " + r.when + ")" : r.when })),
      r.now ? btn("Done", "main sm", () => act({ id: r.id, act: "done" })) : null, r.now ? btn("In 10 min", "sm", () => act({ id: r.id, act: "snooze", minutes: 10 })) : null, r.now ? btn("In 1 hour", "sm", () => act({ id: r.id, act: "snooze", minutes: 60 })) : null,
      r.now ? null : btn("Remove", "sm", () => act({ id: r.id, act: "delete" }))))
      : empty("No reminders", "Add one here, or type \"remind me to email Ms Lee tomorrow at 4pm\" in the chat."));
    const add = btn("Add", "main", async () => { if (!what.value.trim() || !when.value.trim()) return toast("Say what and when", "bad"); await act({ act: "add", text: what.value.trim(), when: when.value.trim() }); what.value = when.value = ""; });
    when.onkeydown = what.onkeydown = (e) => { if (e.key === "Enter") add.click(); };
    fill(body, h("div", { className: "row nowrap" }, what, when, add), list);
    paint((await api("/api/assistant/home")).reminders);
  });
}
async function readReminders() {
  let rows; try { rows = (await api("/api/assistant/home")).reminders; } catch (e) { return; }
  const due = rows.filter((r) => r.now);
  islandShow("remind", due.length ? { first: 2, kind: "ask", text: isleShort("Reminder: " + due[0].text, 44), sub: due.length > 1 ? `and ${due.length - 1} more` : "Tap to mark it done or snooze it", run: () => openReminders() } : null);
  const fresh = due.filter((r) => !asst.told.has(r.id));
  if (fresh.length) { fresh.forEach((r) => asst.told.add(r.id)); chime(); toast("Reminder: " + fresh[0].text, "good", 9000); }
}
setInterval(readReminders, 60000); setTimeout(readReminders, 4000);

/* ---------- focus timer: "timer 25" in the chat; it counts down on the island ---------- */
function startTimer(mins, kind) { asst.timer = { end: Date.now() + mins * 60000, mins, kind: kind || "" }; asstSave("asstTimer", asst.timer); tickTimer(); }
function stopTimer(quiet) { asst.timer = null; asstSave("asstTimer", null); clearInterval(asst.tick); asst.tick = 0; islandShow("timer", null); if (!quiet) toast("Timer stopped", "good"); }
function tickTimer() {
  clearInterval(asst.tick);
  const paint = () => {
    if (!asst.timer) return;
    const left = (asst.timer.end - Date.now()) / 1000;
    if (left <= 0) { const m = Math.round(asst.timer.mins), rest = asst.timer.kind === "break"; stopTimer(true); chime(); toast(rest ? "Break's over." : `${m} minute${m === 1 ? "" : "s"} are up. Take a break.`, "good", 12000); (rest ? Promise.resolve() : api("/api/focus", { mins: m, title: typeof focus !== "undefined" && focus.on ? focus.on.title : "" })).then(() => { if (typeof readProgress === "function") readProgress(); }).catch(() => null); return; }
    islandShow("timer", { first: 1, text: `Focus ${mmss(left)}`, sub: typeof focus !== "undefined" && focus.on ? "Tap to go back to Focus mode" : "Tap to stop the timer", run: () => (typeof focus !== "undefined" && focus.on ? showFocus() : stopTimer()) });
  };
  paint(); asst.tick = setInterval(paint, 1000);
}
if (asst.timer && asst.timer.end > Date.now()) tickTimer(); else if (asst.timer) stopTimer(true);

function openBrain() {
  openSheet("assistant", "The assistant's brain", async (body, tools) => {
    fill(tools, btn("Back", "sm", () => openAssistant()));
    const home = await api("/api/assistant/home"), b = home.brain, t = home.today;
    const status_ = h("div", { className: "muted" });
    const use = async (payload) => { const r = await api("/api/assistant/brain", payload); toast(`Using ${r.brain.name}`, "good"); openBrain(); };
    const check = btn("Check it works", "sm", async () => { status_.textContent = "Asking it to say one word…"; try { status_.textContent = (await api("/api/assistant/test", {})).message; } catch (e) { status_.textContent = e.message; } });
    const key = h("input", { className: "field grow", type: "password", placeholder: b.has_key && !b.local ? "Key saved. Paste a new one to change it" : "Paste your OpenRouter key", autocomplete: "off" });
    const url = h("input", { className: "field grow", placeholder: "Address, like http://192.168.1.20:11434", autocomplete: "off", value: b.local && !b.own ? b.url : "" });
    const model = h("input", { className: "field", placeholder: "Model name, like inkling-2-mini", autocomplete: "off", value: b.local && !b.own ? b.model : "" });
    const cap = h("input", { className: "field", type: "number", min: "0", step: "50", value: String(Math.round(home.limit / 1000)), style: "width:120px", ariaLabel: "Daily limit in thousands of tokens" });
    const on = (yes) => (yes ? tag("In use", "good") : null);
    const poolUrl = h("input", { className: "field grow", placeholder: "Address, like http://your-pc:31415/v1", autocomplete: "off", value: b.relay ? b.url : "" });
    const poolKey = h("input", { className: "field", type: "password", placeholder: b.relay && b.has_key ? "Key saved" : "The pool's key", autocomplete: "off" });
    fill(body,
      h("div", { className: "card col" }, h("div", { className: "row" }, h("b", { textContent: "Now: " + b.name }), check), status_,
        b.fell_back ? h("span", { className: "muted", textContent: "In the last hour this brain didn't answer, so the small brain on the Pi answered instead. Reason: " + b.fell_back }) : null,
        h("span", { className: "muted", textContent: `Today: ${t.questions} question${t.questions === 1 ? "" : "s"}, ${Math.round((t.tokens_in + t.tokens_out) / 1000)}k tokens. The brain only runs when you ask it something, and instant commands never use it.` }),
        h("div", { className: "row" }, h("span", { textContent: "Answers:" }), seg([["short", "Short"], ["normal", "Normal"], ["detailed", "Detailed"]], asst.style, (v) => { asst.style = v; store.set("asstStyle", v); })),
        h("div", { className: "row" }, h("span", { textContent: "Daily limit for an online brain (thousand tokens, 0 for none):" }), cap, btn("Save", "sm", async () => { await api("/api/assistant/limit", { tokens: Math.max(0, Number(cap.value) || 0) * 1000 }); toast("Limit saved", "good"); }))),
      h("div", { className: "card col" }, h("div", { className: "row" }, h("b", { textContent: "Inkling 2 Mini, online" }), on(!b.local && /inkling/i.test(b.model))),
        h("span", { className: "muted", textContent: "Smart and quick, and works with the PC off. Pay as you go through OpenRouter, well under a cent a question. Your questions and the notes it looks up go to that company. Kind Koalas office notes are never sent." }),
        h("div", { className: "row nowrap" }, key, btn("Use it", "main sm", () => use({ pick: "inkling", key: key.value.trim() })))),
      h("div", { className: "card col" }, h("div", { className: "row" }, h("b", { textContent: "Free pool, online" }), on(b.relay)),
        h("span", { className: "muted", textContent: "Free. FreeLLMAPI is a program you run on your PC that shares out the free allowances of many AI companies and switches when one runs out. Your questions and the notes it looks up go to those companies. Kind Koalas office notes are never sent." }),
        h("div", { className: "row nowrap" }, poolUrl, poolKey, btn("Use it", "main sm", () => use({ pick: "pool", url: poolUrl.value.trim(), key: poolKey.value.trim() })))),
      h("div", { className: "card col" }, h("div", { className: "row" }, h("b", { textContent: "A brain on a computer you own" }), on(b.local && !b.own)),
        h("span", { className: "muted", textContent: "Free and private. Any computer on your network running Ollama or llama-server, for example Inkling 2 Mini on a computer with enough memory for it." }),
        h("div", { className: "row nowrap" }, url, model, btn("Use it", "main sm", () => use({ pick: "custom", url: url.value.trim(), model: model.value.trim() })))),
      h("div", { className: "card col" }, h("div", { className: "row" }, h("b", { textContent: "The small brain on the Pi" }), on(b.own)),
        h("span", { className: "muted", textContent: "Free, private and always there, but slow and it gets confused by harder questions." }),
        h("div", { className: "row" }, btn("Use it", "sm", () => use({ pick: "own" })))));
  });
}

/* a live answer: the hub sends one line per event (what it's doing, the answer so far), then the finished result */
async function asstStream(body, onEvent, signal) {
  let r; try { r = await fetch(BASE + "/api/assistant/stream", { method: "POST", headers: { ...authHeaders(), "Content-Type": "application/json" }, body: JSON.stringify(body), signal }); }
  catch (e) { if (e.name === "AbortError") throw e; throw new Error("Pi Hub isn't answering. Check the Pi app is running."); }
  if (!r.ok || !r.body) { const d = await r.json().catch(() => ({})); throw new Error(d.error || "The hub couldn't answer that."); }
  const reader = r.body.getReader(), dec = new TextDecoder(); let buf = "", result = null;
  for (;;) {
    const { done, value } = await reader.read(); if (done) break;
    buf += dec.decode(value, { stream: true });
    for (let i; (i = buf.indexOf("\n")) >= 0;) {
      const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (!line) continue;
      let ev; try { ev = JSON.parse(line); } catch (e) { continue; }
      if (ev.type === "done") result = ev.result; else if (ev.type === "error") throw new Error(ev.error); else onEvent(ev);
    }
  }
  if (!result) throw new Error("The answer was cut off. Try again.");
  return result;
}
