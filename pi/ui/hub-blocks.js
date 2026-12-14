/* Pi Hub - answer blocks (pi/blocks.py). The assistant can lay out its own answer as a table, checklist, steps, chart,
   stats, compare, timeline, callout, quiz or buttons. pi/blocks.py checks every field; this file draws them with its
   own elements as plain text (never HTML from the brain). Buttons only run when you tap them.
   Extras: Copy as text, Pin to Boards, Save a checklist as tasks, a two-column table to flashcards, a table to CSV,
   checklist ticks that stay ticked, and follow-up questions you can tap. Apps > Boards shows what you pinned. */
"use strict";

(() => {
  const SVGNS = "http://www.w3.org/2000/svg";
  const sv = (tag, attrs, ...kids) => { const e = document.createElementNS(SVGNS, tag); for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); e.append(...kids.filter(Boolean)); return e; };
  const hash = (s) => { let x = 5381; for (let i = 0; i < s.length; i++) x = ((x << 5) + x + s.charCodeAt(i)) | 0; return (x >>> 0).toString(36); };
  const fmt = (v) => Math.abs(v) >= 1000 ? v.toLocaleString() : String(Math.round(v * 100) / 100);
  const head = (b) => b.title ? h("div", { className: "blk-title", textContent: b.title }) : null;

  function chart(b) {
    const W = 560, H = 220, P = { l: 44, r: 12, t: 12, b: 40 };
    const vals = b.values, max = Math.max(0, ...vals), min = Math.min(0, ...vals), span = max - min || 1;
    const y = (v) => P.t + (H - P.t - P.b) * (1 - (v - min) / span);
    const step = (W - P.l - P.r) / vals.length;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, class: "blk-chart", role: "img", "aria-label": (b.title || "Chart") + ": " + b.labels.map((l, i) => `${l} ${fmt(vals[i])}${b.unit}`).join(", ") });
    svg.append(sv("line", { x1: P.l, x2: W - P.r, y1: y(0), y2: y(0), class: "blk-axis" }));
    [max, min !== 0 ? min : null].filter((v) => v !== null).forEach((v) => svg.append(sv("text", { x: P.l - 6, y: y(v) + 4, "text-anchor": "end", class: "blk-tick" }, document.createTextNode(fmt(v)))));
    if (b.kind === "line") {
      const pts = vals.map((v, i) => `${P.l + step * (i + 0.5)},${y(v)}`).join(" ");
      svg.append(sv("polyline", { points: pts, class: "blk-line" }));
      vals.forEach((v, i) => svg.append(sv("circle", { cx: P.l + step * (i + 0.5), cy: y(v), r: 4, class: "blk-dot" }, sv("title", {}, document.createTextNode(`${b.labels[i]}: ${fmt(v)}${b.unit}`)))));
    } else {
      vals.forEach((v, i) => svg.append(sv("rect", { x: P.l + step * i + step * 0.15, width: step * 0.7, y: Math.min(y(v), y(0)), height: Math.max(1, Math.abs(y(v) - y(0))), rx: 4, class: "blk-bar" },
        sv("title", {}, document.createTextNode(`${b.labels[i]}: ${fmt(v)}${b.unit}`)))));
      vals.forEach((v, i) => svg.append(sv("text", { x: P.l + step * (i + 0.5), y: Math.min(y(v), y(0)) - 4, "text-anchor": "middle", class: "blk-val" }, document.createTextNode(fmt(v)))));
    }
    b.labels.forEach((l, i) => svg.append(sv("text", { x: P.l + step * (i + 0.5), y: H - P.b + 18, "text-anchor": "middle", class: "blk-tick" }, document.createTextNode(l.length > 10 ? l.slice(0, 9) + "…" : l))));
    return h("div", { className: "blk" }, head(b), svg, b.unit ? h("div", { className: "muted small", textContent: "Values in " + b.unit.trim() }) : null);
  }

  function table(b, ctx) {
    const csv = () => [b.columns, ...b.rows].map((r) => r.map((c) => /[",\n]/.test(c) ? `"${c.replace(/"/g, '""')}"` : c).join(",")).join("\n");
    return h("div", { className: "blk" }, head(b),
      h("div", { className: "blk-scroll" }, h("table", { className: "blk-table" },
        h("thead", {}, h("tr", {}, b.columns.map((c) => h("th", { scope: "col", textContent: c })))),
        h("tbody", {}, b.rows.map((r) => h("tr", {}, r.map((c, i) => h(i ? "td" : "th", i ? { textContent: c } : { scope: "row", textContent: c }))))))),
      h("div", { className: "row blk-tools" },
        b.columns.length === 2 ? btn("Make flashcards", "sm", async () => {
          const project = ctx.project || prompt("Which class or project are these cards for?", "General"); if (!project) return;
          const r = await api("/api/blocks/cards", { project, title: b.title || "Cards from an answer", rows: b.rows }); toast(`${r.count} flashcards added to ${r.project}`, "good");
        }) : null,
        btn("CSV", "sm ghost", () => { const a = h("a", { href: URL.createObjectURL(new Blob([csv()], { type: "text/csv" })), download: (b.title || "table").replace(/[^A-Za-z0-9 _-]+/g, "").slice(0, 50) + ".csv" }); document.body.append(a); a.click(); a.remove(); })));
  }

  function checklist(b) {
    const key = "blk-check-" + hash(JSON.stringify(b.items));
    let done = []; try { done = JSON.parse(localStorage.getItem(key) || "[]"); } catch (e) {}
    const count = h("span", { className: "muted small", role: "status" });
    const upd = () => { count.textContent = `${done.length} of ${b.items.length} done`; };
    const rows = b.items.map((it, i) => {
      const box = h("input", { type: "checkbox", checked: done.includes(i) });
      box.onchange = () => { done = box.checked ? [...new Set([...done, i])] : done.filter((x) => x !== i); localStorage.setItem(key, JSON.stringify(done)); upd(); };
      return h("label", { className: "blk-check" }, box, h("span", { textContent: it }));
    });
    upd();
    return h("div", { className: "blk" }, head(b), rows,
      h("div", { className: "row blk-tools" }, count, btn("Save as tasks", "sm", async () => { const r = await api("/api/blocks/tasks", { items: b.items.filter((_, i) => !done.includes(i)) }); toast(`Added ${r.added} task${r.added === 1 ? "" : "s"}`, "good"); })));
  }

  function quiz(b) {
    let right = 0, answered = 0;
    const score = h("div", { className: "muted small", role: "status" });
    return h("div", { className: "blk" }, head(b), b.questions.map((q, qi) => {
      const why = h("div", { className: "muted small", ariaLive: "polite" });
      const opts = q.choices.map((c, i) => {
        const o = btn(c, "sm blk-choice", () => {
          if (o.parentNode.dataset.done) return; o.parentNode.dataset.done = 1; answered++;
          if (i === q.answer) right++;
          [...o.parentNode.children].forEach((x, j) => { x.classList.add(j === q.answer ? "good" : j === i ? "bad" : "dim"); if (j === q.answer) x.textContent = "✓ " + q.choices[j]; else if (j === i) x.textContent = "✗ " + q.choices[j]; x.setAttribute("aria-disabled", "true"); });
          why.textContent = (i === q.answer ? "Right. " : `Not quite: it's ${q.choices[q.answer]}. `) + (q.why || "");
          score.textContent = `${right} of ${answered} right`;
        });
        return o;
      });
      return h("div", { className: "blk-q" }, h("b", { textContent: `${qi + 1}. ${q.q}` }), h("div", { className: "blk-choices" }, opts), why);
    }), score);
  }

  function buttons(b, ctx) {
    return h("div", { className: "row blk-tools" }, b.buttons.map((x) => btn(x.label, "sm", async () => {
      if (x.do === "ask") return ctx.ask ? ctx.ask(x.value) : null;
      if (x.do === "task") { await api("/api/blocks/tasks", { items: [x.value] }); return toast("Task added: " + x.value, "good"); }
      if (x.do === "link") return window.open(x.value, "_blank", "noopener");
      const a = APPS.find((k) => k[1].toLowerCase() === x.value.toLowerCase() || k[0] === x.value.toLowerCase());
      if (!a) return toast(`There's no app called ${x.value}`, "bad");
      closeSheet(); a[5]();
    })));
  }

  function block(b, ctx) {
    switch (b.type) {
      case "heading": return h("div", { className: "blk-h", textContent: b.text });
      case "text": return h("p", { className: "blk-text", textContent: b.text });
      case "callout": return h("div", { className: "blk-callout " + b.tone }, h("b", { textContent: { tip: "Tip", note: "Note", warning: "Careful", good: "Good news" }[b.tone] + " " }), h("span", { textContent: b.text }));
      case "table": return table(b, ctx);
      case "checklist": return checklist(b);
      case "steps": return h("div", { className: "blk" }, head(b), h("ol", { className: "blk-steps" }, b.items.map((s) => h("li", {}, h("b", { textContent: s.title }), s.detail ? h("div", { className: "muted small", textContent: s.detail }) : null))));
      case "chart": return chart(b);
      case "stats": return h("div", { className: "blk-stats" }, b.items.map((s) => h("div", { className: "blk-stat" }, h("div", { className: "muted small", textContent: s.label }), h("div", { className: "blk-big", textContent: s.value }), s.sub ? h("div", { className: "muted small", textContent: s.sub }) : null)));
      case "compare": return h("div", { className: "blk" }, head(b), h("div", { className: "blk-compare" }, b.options.map((o) => h("div", { className: "blk-opt" + (b.pick && b.pick.toLowerCase().includes(o.name.toLowerCase()) ? " picked" : "") },
        h("b", { textContent: o.name }), o.pros.map((p) => h("div", { className: "blk-pro", textContent: "+ " + p })), o.cons.map((p) => h("div", { className: "blk-con", textContent: "− " + p }))))),
        b.pick ? h("div", { className: "blk-pick", textContent: "Pick: " + b.pick }) : null);
      case "timeline": return h("div", { className: "blk" }, head(b), h("div", { className: "blk-timeline" }, b.items.map((x) => h("div", { className: "blk-when" }, h("b", { textContent: x.when }), h("span", { textContent: x.what })))));
      case "quiz": return quiz(b);
      case "buttons": return buttons(b, ctx);
      default: return null;
    }
  }

  function asText(set) {
    return set.blocks.map((b) => [b.title, b.text,
      b.type === "table" ? [b.columns, ...b.rows].map((r) => r.join(" | ")).join("\n") : "",
      b.type === "checklist" ? b.items.map((x) => "- " + x).join("\n") : "",
      b.type === "steps" ? b.items.map((s, i) => `${i + 1}. ${s.title}${s.detail ? ": " + s.detail : ""}`).join("\n") : "",
      b.type === "chart" ? b.labels.map((l, i) => `${l}: ${fmt(b.values[i])}${b.unit}`).join("\n") : "",
      b.type === "stats" ? b.items.map((s) => `${s.label}: ${s.value}`).join("\n") : "",
      b.type === "compare" ? b.options.map((o) => `${o.name}: ${o.pros.map((p) => "+" + p).concat(o.cons.map((p) => "-" + p)).join("; ")}`).join("\n") + (b.pick ? "\nPick: " + b.pick : "") : "",
      b.type === "timeline" ? b.items.map((x) => `${x.when}: ${x.what}`).join("\n") : "",
      b.type === "quiz" ? b.questions.map((q) => `${q.q} (${q.choices[q.answer]})`).join("\n") : ""].filter(Boolean).join("\n")).join("\n\n");
  }

  /* One block set in the chat (or on a board). ctx: {question, ask(text), project, pinned} */
  window.asstBlocks = function (set, ctx = {}) {
    const tools = h("div", { className: "row blk-tools blk-foot" },
      btn("Copy", "sm ghost", async () => { try { await navigator.clipboard.writeText(asText(set)); toast("Copied", "good"); } catch (e) { toast("Couldn't copy here", "bad"); } }),
      ctx.pinned ? null : btn("Pin to Boards", "sm ghost", async (b) => { const r = await api("/api/blocks/pin", { set, question: ctx.question || "", project: ctx.project || "" }); b.textContent = "Pinned"; b.disabled = true; toast(`Pinned: ${r.title}`, "good"); }));
    return h("div", { className: "card col asstblocks" },
      set.blocks.map((b) => block(b, ctx)),
      (set.next || []).length && ctx.ask ? h("div", { className: "row blk-next" }, set.next.map((q) => btn(q, "sm chip", () => ctx.ask(q)))) : null,
      tools);
  };

  async function paintBoards(body) {
    const r = await api("/api/blocks/pins");
    fill(body, r.pins.length ? r.pins.map((p) => h("details", { className: "card blk-board" },
      h("summary", {}, h("b", { textContent: p.title }), h("span", { className: "muted small", textContent: "  " + new Date(p.created * 1000).toLocaleDateString() + (p.question ? " · " + p.question : "") })),
      asstBlocks(p.content, { pinned: true, project: p.project, ask: (q) => openAssistant(q) }),
      h("div", { className: "row" }, btn("Unpin", "sm ghost", async (b) => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Sure?"; return; } await api(`/api/blocks/pins/${p.id}/delete`, {}); toast("Unpinned (it's in the recycle bin)", ""); paintBoards(body); }))))
      : h("div", { className: "card" }, h("div", { className: "muted", textContent: "Nothing pinned yet. When the assistant answers with a table, plan, chart or checklist, tap Pin to Boards to keep it here." })));
  }

  window.openBoards = () => openSheet("boards", "Boards", (body) => paintBoards(body), { full: true });
  APPS.push(["boards", "Boards", "Answers you pinned: tables, plans, charts and checklists from the assistant", "#14b8a6",
    '<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="5" rx="2"/><rect x="13" y="10" width="8" height="11" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/>', () => window.openBoards()]);
})();
