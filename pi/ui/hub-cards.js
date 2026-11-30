/* Pi Hub - answer cards. The assistant names a card ("due", "grades", "notes"...) and the hub fills it in itself
   (pi/cards.py), so the brain never writes the list and never sees what is on it. asstCard(card) draws one in the chat.
   A row that is your own task or deadline has a Done button, with Undo for a few seconds.
   Everything is put on screen as plain text. Uses hub.js helpers. */
"use strict";

function asstCard(card) {
  const rowEl = (r) => {
    const text = h("span", { textContent: r.text, style: "min-width:0;overflow-wrap:anywhere;flex:1" });
    const sub = r.sub ? (r.tone ? tag(r.sub, r.tone === "late" ? "warn" : "good") : h("span", { className: "muted small", textContent: r.sub, style: "flex:none;text-align:right;max-width:40%" })) : null;
    const el = h("div", { className: "row nowrap", style: "justify-content:space-between;gap:12px;min-height:44px;border-top:1px solid var(--line, rgba(255,255,255,.08));padding:6px 0" }, text, sub);
    if (!r.act) return el;
    const done = btn("Done", "sm", async () => {
      done.disabled = true;
      try {
        const out = await api("/api/card/act", r.act);
        text.style.textDecoration = "line-through"; text.style.opacity = ".55";
        const undo = btn("Undo", "sm", async () => {
          try { await api("/api/card/act", { ...r.act, undo: out.undo }); text.style.textDecoration = ""; text.style.opacity = ""; undo.replaceWith(done); done.disabled = false; }
          catch (e) { toast(e.message, "bad"); }
        });
        undo.style.flex = "none";
        done.replaceWith(undo);
        setTimeout(() => { if (undo.isConnected) undo.remove(); }, 8000);
      } catch (e) { toast(e.message, "bad"); done.disabled = false; }
    });
    done.style.flex = "none";
    el.append(done);
    return el;
  };
  const rows = (card.rows || []).map(rowEl);
  const open = (card.route || []).length ? btn("Open", "sm", () => { closeSheet(); go(...card.route); }) : null;
  return h("div", { className: "card col asstcard", style: "gap:4px" },
    h("div", { className: "row", style: "justify-content:space-between" }, h("b", { textContent: card.title }), open),
    rows.length ? rows : h("span", { className: "muted", textContent: card.empty || "Nothing to show." }),
    card.more ? h("span", { className: "muted small", textContent: `and ${card.more} more` }) : null);
}
