/* Pi Hub - answer cards. The assistant names a card ("due", "grades", "notes"...) and the hub fills it in itself
   (pi/cards.py), so the brain never writes the list and never sees what is on it. asstCard(card) draws one in the chat.
   Everything is put on screen as plain text. Uses hub.js helpers. */
"use strict";

function asstCard(card) {
  const rows = (card.rows || []).map((r) => h("div", { className: "row nowrap", style: "justify-content:space-between;gap:12px;min-height:44px;border-top:1px solid var(--line, rgba(255,255,255,.08));padding:6px 0" },
    h("span", { textContent: r.text, style: "min-width:0;overflow-wrap:anywhere" }),
    r.sub ? (r.tone ? tag(r.sub, r.tone === "late" ? "warn" : "good") : h("span", { className: "muted small", textContent: r.sub, style: "flex:none;text-align:right;max-width:45%" })) : null));
  const open = (card.route || []).length ? btn("Open", "sm", () => { closeSheet(); go(...card.route); }) : null;
  return h("div", { className: "card col asstcard", style: "gap:4px" },
    h("div", { className: "row", style: "justify-content:space-between" }, h("b", { textContent: card.title }), open),
    rows.length ? rows : h("span", { className: "muted", textContent: card.empty || "Nothing to show." }),
    card.more ? h("span", { className: "muted small", textContent: `and ${card.more} more` }) : null);
}
