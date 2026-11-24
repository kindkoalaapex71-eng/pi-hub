/* Pi Hub - the assistant's chat. The Ask button now opens one conversation that knows what is saved on this Pi,
   knows which class or project is on screen, and can do things on the hub. Anything that changes the hub is shown
   as a card first and only happens when you tap it. It opens with a short rundown (plain rules, no brain).
   The brain is your choice and is picked right here: Inkling 2 Mini online, a brain on a computer you own, or the
   small model on the Pi. Find and Teach me are still the sheet from hub.js. Server side: pi/assistant.py.
   Loaded after hub-next.js. */
const asst = { log: [], home: null };
const baseAssistant = openAssistant;

function asstWhere() {
  const r = route || [], realm = REALMS[r[0]] ? r[0] : "";
  const project = (realm === "school" || realm === "research") && r[1] ? r[1] : "";
  return { project, screen: realm ? [REALMS[realm], ...r.slice(1, 3)].join(" > ") : "Home" };
}

function asstHistory() {
  const out = [];
  for (const m of asst.log.slice(0, 3).reverse()) if (m.them && !m.failed && !m.waiting) out.push({ role: "user", content: m.me }, { role: "assistant", content: m.them });
  return out;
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
    const input = h("input", { className: "field grow", placeholder: where.project ? `Ask about ${where.project}, or tell me what to do` : "Ask anything, or tell me what to do", autocomplete: "off", enterKeyHint: "go", "aria-label": "Ask the assistant" });
    const log = h("div", { className: "col" }), top = h("div", { className: "col" });
    const brainBtn = btn("Brain", "sm", () => openBrain()), memBtn = btn("Memory", "sm", () => openMemory());
    fill(tools, brainBtn, memBtn);

    const proposal = (m, p) => {
      const row = h("div", { className: "row" });
      const card = h("div", { className: "card asstdo" }, h("span", { className: "k", textContent: "Waiting for your tap" }), h("b", { textContent: p.label }), row);
      const settle = (words) => { p.state = words; card.firstChild.textContent = words === "Done" ? "Done" : "Not done"; card.classList.toggle("settled", true); fill(row, words === "Done" ? null : h("span", { className: "muted", textContent: words })); };
      if (p.state) settle(p.state);
      else fill(row, btn("Do it", "main sm", async () => { try { const r = await api("/api/assistant/do", { id: p.id }); settle("Done"); toast(r.said, "good", 5000); } catch (e) { settle(e.message); } }),
        btn("No", "sm", async () => { await api("/api/assistant/drop", { id: p.id }).catch(() => null); settle("Left alone"); }));
      return card;
    };
    const source = (s) => h("button", { type: "button", className: "hit", onclick: async () => { try { const n = await api("/api/notes/" + s.id); openReader([{ title: s.project, text: String(n.text || "") }], 0); } catch (e) { toast(e.message, "bad"); } } },
      tag(s.project), h("span", { className: "t" }, h("span", { textContent: s.snippet })));
    const paintLog = () => fill(log, asst.log.slice(0, 10).map((m) => [
      h("div", { className: "msg me", textContent: m.me }),
      h("div", { className: "msg them" + (m.failed ? " bad" : ""), textContent: m.them }),
      (m.proposals || []).map((p) => proposal(m, p)),
      (m.go || []).length ? h("div", { className: "row" }, m.go.map((g) => btn(g.label, "sm", () => { closeSheet(); go(...g.route); }))) : null,
      (m.remembered || []).map((t) => h("div", { className: "muted asstnote", textContent: "Remembered: " + t })),
      (m.sources || []).length ? h("div", { className: "col", style: "gap:6px" }, h("span", { className: "muted asstnote", textContent: "From your notes" }), m.sources.slice(0, 4).map(source)) : null,
      m.left_out ? h("div", { className: "muted asstnote", textContent: m.left_out }) : null,
    ]));

    const ask = async (t) => {
      t = String(t || "").trim(); if (!t) return input.focus();
      const nav = localIntent(t); if (nav) { closeSheet(); return nav(); }
      const m = { me: t, them: "Thinking…", waiting: true }, history = asstHistory();
      asst.log.unshift(m); fill(top); paintLog();
      try {
        const r = await api("/api/assistant", { text: t, project: where.project, screen: where.screen, history });
        Object.assign(m, r, { them: r.reply, waiting: false });
        if (r.prepared) { wantReview = true; await refresh(); }
      } catch (e) { Object.assign(m, { them: e.message, failed: true, waiting: false }); if (/brain|key|answering|credit/i.test(e.message)) m.go = []; }
      if (sheetName === "assistant") { paintLog(); if (m.failed) fill(top, h("div", { className: "row" }, btn("Pick a brain", "main sm", () => openBrain()))); }
    };
    const goBtn = btn("Ask", "main", async () => { const t = input.value; input.value = ""; await ask(t); });
    input.onkeydown = (e) => { if (e.key === "Enter") goBtn.click(); };

    fill(body, h("div", { className: "row nowrap" }, input, goBtn),
      h("div", { className: "row" }, where.project ? tag("About " + where.project) : null, btn("Find", "sm", () => openAssistant("", "find")), btn("Teach me", "sm", () => openAssistant("", "teach"))),
      top, log);
    paintLog(); input.focus();
    if (text) ask(text);

    try { asst.home = await api("/api/assistant/home"); } catch (e) { return; }
    if (sheetName !== "assistant") return;
    brainBtn.textContent = "Brain: " + asst.home.brain.name; memBtn.textContent = `Memory (${asst.home.memory.length})`;
    if (!asst.log.length) fill(top, rundownCard(asst.home.rundown, ask));
  });
};

function rundownCard(r, ask) {
  const lines = [];
  for (const d of r.due) lines.push(h("div", { className: "asstline" + (d.late ? " late" : "") }, h("b", { textContent: d.title }), h("span", { textContent: `${d.project ? d.project + " · " : ""}${d.late ? "late, was due " : "due "}${d.when}` })));
  if (!r.due.length) lines.push(h("div", { className: "asstline" }, h("span", { textContent: "Nothing is due today or tomorrow." })));
  if (r.later) lines.push(h("div", { className: "asstline" }, h("span", { textContent: `${r.later} more due later this week.` })));
  for (const c of r.changed) lines.push(h("div", { className: "asstline" }, h("b", { textContent: "Grade changed" }), h("span", { textContent: c.text })));
  if (r.cards) lines.push(h("div", { className: "asstline" }, h("span", { textContent: `${r.cards} flashcard${r.cards === 1 ? "" : "s"} to review.` })));
  if (r.inbox) lines.push(h("div", { className: "asstline" }, h("span", { textContent: `${r.inbox} thing${r.inbox === 1 ? "" : "s"} in your inbox to file.` })));
  const starters = h("div", { className: "row" }, ["What should I work on first?", "What's due this week?"].map((q) => btn(q, "sm", () => ask(q))));
  return [h("div", { className: "card asstrun" }, h("span", { className: "k", textContent: r.title }), lines, starters),
    r.ask && typeof askCard === "function" ? askCard(r.ask, () => { if (sheetName === "assistant") openAssistant(); }) : null];
}

function openMemory() {
  openSheet("assistant", "What the assistant remembers", async (body, tools) => {
    fill(tools, btn("Back", "sm", () => openAssistant()));
    const paint = (list) => fill(body, list.length ? list.map((m) => h("div", { className: "card row nowrap" }, h("div", { className: "col grow", style: "gap:2px" }, h("b", { textContent: m.text }), h("span", { className: "muted", textContent: (m.project ? m.project + " · " : "") + new Date(m.created * 1000).toLocaleDateString([], { month: "short", day: "numeric" }) })),
      btn("Forget", "sm", async () => paint((await api("/api/assistant/forget", { id: m.id })).memory))))
      : empty("Nothing yet", "Tell the assistant something like \"remember that my chem teacher takes late work until Sunday\" and it shows up here. It uses these every time you ask it something."));
    paint((await api("/api/assistant/home")).memory);
  });
}

function openBrain() {
  openSheet("assistant", "The assistant's brain", async (body, tools) => {
    fill(tools, btn("Back", "sm", () => openAssistant()));
    const home = await api("/api/assistant/home"), b = home.brain, t = home.today;
    const status = h("div", { className: "muted" });
    const use = async (payload, said) => { const r = await api("/api/assistant/brain", payload); toast(said || `Using ${r.brain.name}`, "good"); openBrain(); };
    const check = btn("Check it works", "sm", async () => { status.textContent = "Asking it to say one word…"; try { status.textContent = (await api("/api/assistant/test", {})).message; } catch (e) { status.textContent = e.message; } });
    const key = h("input", { className: "field grow", type: "password", placeholder: b.has_key && !b.local ? "Key saved. Paste a new one to change it" : "Paste your OpenRouter key", autocomplete: "off" });
    const url = h("input", { className: "field grow", placeholder: "Address, like http://192.168.1.20:11434", autocomplete: "off", value: b.local && !b.own ? b.url : "" });
    const model = h("input", { className: "field", placeholder: "Model name, like inkling-2-mini", autocomplete: "off", value: b.local && !b.own ? b.model : "" });
    const on = (yes) => (yes ? tag("In use", "good") : null);
    fill(body,
      h("div", { className: "card col" }, h("div", { className: "row" }, h("b", { textContent: "Now: " + b.name }), check), status,
        h("span", { className: "muted", textContent: `Today: ${t.questions} question${t.questions === 1 ? "" : "s"}, ${Math.round((t.tokens_in + t.tokens_out) / 1000)}k tokens. The brain only runs when you ask it something.` })),
      h("div", { className: "card col" }, h("div", { className: "row" }, h("b", { textContent: "Inkling 2 Mini, online" }), on(!b.local && /inkling/i.test(b.model))),
        h("span", { className: "muted", textContent: "Smart and quick, and works with the PC off. Pay as you go through OpenRouter, well under a cent a question. Your questions and the notes it looks up go to that company. Kind Koalas office notes are never sent." }),
        h("div", { className: "row nowrap" }, key, btn("Use it", "main sm", () => use({ pick: "inkling", key: key.value.trim() })))),
      h("div", { className: "card col" }, h("div", { className: "row" }, h("b", { textContent: "A brain on a computer you own" }), on(b.local && !b.own)),
        h("span", { className: "muted", textContent: "Free and private. Any computer on your network running Ollama or llama-server, for example Inkling 2 Mini on a computer with enough memory for it." }),
        h("div", { className: "row nowrap" }, url, model, btn("Use it", "main sm", () => use({ pick: "custom", url: url.value.trim(), model: model.value.trim() })))),
      h("div", { className: "card col" }, h("div", { className: "row" }, h("b", { textContent: "The small brain on the Pi" }), on(b.own)),
        h("span", { className: "muted", textContent: "Free, private and always there, but slow and it gets confused by harder questions." }),
        h("div", { className: "row" }, btn("Use it", "sm", () => use({ pick: "own" })))));
  });
}
