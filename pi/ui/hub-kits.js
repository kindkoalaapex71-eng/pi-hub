/* Pi Hub - Tool kits (pi/kits.py): ten small tools for each realm. Apps > School tools, Research tools, Office tools,
   Project tools. Each tool is either a list (a form that adds rows, plus a summary worked out on the Pi) or a
   calculator (a form and a worked answer). The forms are drawn from the field list the Pi sends, and every summary and
   answer is drawn by asstBlocks (hub-blocks.js), so Copy, CSV, flashcards and Pin to Boards all work here too.
   Nothing is sent anywhere and no AI is asked. */
"use strict";

(() => {
  const REALM = { school: ["School tools", "#ff8a5c"], research: ["Research tools", "#2ee6a0"], office: ["Office tools", "#f5b13a"], coding: ["Project tools", "#a78bfa"] };
  let all = null;
  const kits = async () => all || (all = (await api("/api/kits")).kits);

  function input(f) {
    if (f.type === "long") return h("textarea", { className: "field", rows: 3 });
    if (f.type === "choice") return h("select", { className: "field" }, f.options.map((o) => new Option(o, o)));
    if (f.type === "check") return h("input", { type: "checkbox", className: "kit-tick" });
    return h("input", { className: "field", autocomplete: "off", type: { num: "text", date: "date", time: "time", month: "month" }[f.type] || "text", inputMode: f.type === "num" ? "decimal" : "text", placeholder: f.hint || "" });
  }

  /* -> { el, read(), write(data), clear() } */
  function form(kit) {
    const ins = {};
    const el = h("div", { className: "kit-form" }, kit.fields.map((f) => {
      ins[f.k] = input(f);
      const name = h("span", { className: "muted small", textContent: f.label + (f.req ? "" : " (optional)") });
      return h("label", { className: "kit-field" + (f.type === "long" ? " wide" : "") + (f.type === "check" ? " tick" : "") }, f.type === "check" ? [ins[f.k], name] : [name, ins[f.k]]);
    }));
    const write = (d) => kit.fields.forEach((f) => { const v = d[f.k]; if (f.type === "check") ins[f.k].checked = !!v; else ins[f.k].value = v == null ? (f.type === "choice" ? f.options[0] : "") : v; });
    return { el, write, clear: () => write({}), read: () => Object.fromEntries(kit.fields.map((f) => [f.k, f.type === "check" ? ins[f.k].checked : ins[f.k].value])) };
  }

  const line = (kit, d) => kit.fields.slice(1).map((f) => f.type === "check" ? (d[f.k] ? f.label : "") : d[f.k] == null || d[f.k] === "" || d[f.k] === "-" ? "" : (f.type === "long" ? String(d[f.k]).slice(0, 80) : `${f.type === "num" || f.type === "date" ? f.label + " " : ""}${d[f.k]}`)).filter(Boolean).join(" · ");

  function openCalc(kit) {
    openSheet("kit-" + kit.id, kit.name, (body, tools) => {
      fill(tools, btn("All tools", "sm ghost", () => openShelf(kit.realm)));
      const fm = form(kit), out = h("div", { className: "col" });
      fill(body, h("div", { className: "card col kit-card" }, h("div", { className: "muted", textContent: kit.desc }), fm.el,
        h("div", { className: "row" }, btn("Work it out", "main", async () => { const r = await api(`/api/kits/${kit.id}/calc`, { data: fm.read() }); fill(out, r.set ? asstBlocks(r.set, { question: kit.name }) : null); out.scrollIntoView({ behavior: "smooth", block: "nearest" }); }),
          btn("Clear", "ghost", () => { fm.clear(); fill(out); }))), out);
    }, { full: true });
  }

  function openList(kit) {
    let scope = kit.scoped ? store.get("kit-scope-" + kit.realm, "General") : "", editing = null;
    openSheet("kit-" + kit.id, kit.name, async (body, tools) => {
      fill(tools, btn("All tools", "sm ghost", () => openShelf(kit.realm)));
      const fm = form(kit), sum = h("div", { className: "col" }), list = h("div", { className: "col" });
      const save = btn("Add " + kit.noun, "main", async () => { await api(`/api/kits/${kit.id}/row`, { id: editing, scope, data: fm.read() }); toast(editing ? "Saved" : "Added", "good"); stopEdit(); await paint(); });
      const cancel = btn("Cancel", "ghost", () => stopEdit()); cancel.style.display = "none";
      const stopEdit = () => { editing = null; fm.clear(); save.textContent = "Add " + kit.noun; cancel.style.display = "none"; };
      const where = h("select", { className: "field", title: "Which class or project" });
      where.onchange = async () => { if (where.value === "\u0000new") { const n = (prompt("Name of the class or project") || "").trim().slice(0, 80); where.value = scope; if (!n) return; scope = n; } else scope = where.value; store.set("kit-scope-" + kit.realm, scope); stopEdit(); await paint(); };
      let names = ["General"];
      if (kit.scoped) { try { names = [...new Set(["General", ...((await api("/api/projects")).projects || [])])]; } catch (e) {} }
      async function paint() {
        const r = await api(`/api/kits/${kit.id}` + (kit.scoped ? "?scope=" + encodeURIComponent(scope) : ""));
        if (kit.scoped) { fill(where, [...new Set([...names, ...r.scopes, scope])].map((n) => new Option(n, n)), new Option("New…", "\u0000new")); where.value = scope; }
        fill(sum, r.summary ? asstBlocks(r.summary, { question: kit.name + (scope ? " · " + scope : ""), project: scope }) : null);
        fill(list, r.rows.length ? r.rows.map((row) => h("div", { className: "card kit-row" },
          h("div", { className: "grow" }, h("b", { textContent: String(row.data[kit.fields[0].k]) }), h("div", { className: "muted small", textContent: line(kit, row.data) })),
          btn("Edit", "sm ghost", () => { editing = row.id; fm.write(row.data); save.textContent = "Save changes"; cancel.style.display = ""; fm.el.scrollIntoView({ behavior: "smooth", block: "nearest" }); }),
          btn("Delete", "sm ghost", async (b) => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Sure?"; setTimeout(() => { delete b.dataset.sure; b.textContent = "Delete"; }, 3000); return; } await api(`/api/kits/${kit.id}/row/${row.id}/delete`, {}); toast("Deleted (it's in the recycle bin)", ""); if (editing === row.id) stopEdit(); await paint(); })))
          : empty(`No ${kit.noun} yet`, "Fill in the boxes above and press Add."));
      }
      fill(body, h("div", { className: "card col kit-card" }, h("div", { className: "muted", textContent: kit.desc }), kit.scoped ? where : null, fm.el, h("div", { className: "row" }, save, cancel)), sum, list);
      await paint();
    }, { full: true });
  }

  const openKit = (kit) => (kit.kind === "calc" ? openCalc : openList)(kit);

  async function openShelf(realm) {
    openSheet("kits-" + realm, REALM[realm][0], async (body) => {
      const mine = (await kits()).filter((k) => k.realm === realm);
      fill(body, h("div", { className: "kit-grid", style: `--rc: ${REALM[realm][1]}` }, mine.map((k) => h("button", { type: "button", className: "card kit-tile", onclick: () => openKit(k) },
        h("b", { textContent: k.name }), h("span", { className: "muted small", textContent: k.desc }), h("span", { className: "kit-kind", textContent: k.kind === "calc" ? "Calculator" : "List" })))));
    }, { full: true });
  }

  window.openKits = openShelf;
  window.openKit = async (id) => { const k = (await kits()).find((x) => x.id === id); if (k) openKit(k); else toast("There's no tool called that", "bad"); };
  const ICON = '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M17.5 14v7M14 17.5h7"/>';
  APPS.push(["kits-school", "School tools", "GPA, exam countdown, formula sheets, glossary, essay outliner, timetable, reading log, group board, lab report, sig figs", REALM.school[1], ICON, () => openShelf("school")]);
  APPS.push(["kits-research", "Research tools", "Experiment runs, hypotheses, stats and t-test, literature matrix, word limits, judge questions, charts, variables, trials needed, milestones", REALM.research[1], ICON, () => openShelf("research")]);
  APPS.push(["kits-office", "Office tools", "Supply stock, kit goal, events, meeting notes, thank-yous, money ledger, grant documents, wish list, roles, monthly report", REALM.office[1], ICON, () => openShelf("office")]);
  APPS.push(["kits-coding", "Project tools", "Parts list, pin map, bugs, changelog, build log, LED and divider calculator, battery life, demo checklist, one-page spec, commands", REALM.coding[1], ICON, () => openShelf("coding")]);
})();
