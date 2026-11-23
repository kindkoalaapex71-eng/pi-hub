/* Pi Hub - the middle of each Home realm card, as in the first design: sticky notes for School, a console for Research,
   two little windows for Office and a code editor for Coding (no character art on these cards).
   The names shown are real: they are read from the card's own shortcut buttons and status chip. Loaded last. */
{
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const names = (card) => [...card.querySelectorAll(".jump button:not(.go)")].map((b) => b.textContent.trim()).filter(Boolean);
  const status = (card) => (card.querySelector(".stat") || {}).textContent || "";
  const paint = {
    school(scene, card) { const n = names(card).filter((x) => !/^(School pages|Add a class|Classes)$/.test(x));
      scene.append(el("div", "note y", "photo of the board"), el("div", "note b", "ask: “what’s due?”"), el("div", "note g", n.length ? `notes in ${n[0]}` : "notes into understanding")); },
    research(scene, card) { const n = names(card).filter((x) => !/^(Start a project|Projects)$/.test(x)), box = el("div", "console");
      (n.length ? n.slice(0, 2) : ["a question worth following"]).forEach((x, i) => box.append(el("div", i ? "dim" : "", "> " + x.toLowerCase())));
      box.append(el("div", "dim", "  gather sources"), el("div", "dim", "  compare answers"), el("div", "cur", "> ")); scene.append(box); },
    office(scene, card) { const w = (title, sub) => { const x = el("div", "win"); x.append(el("i"), el("b", "", title), el("span", "", sub)); return x; };
      scene.append(w("Your office, in one place.", "Coco · team · grants"), w("What matters next?", status(card).trim() || "Open HQ to see")); },
    coding(scene, card) { const n = names(card).filter((x) => !/^(Repos and My PC)$/.test(x)), ed = el("div", "editor"), tabs = el("div", "tabs"), code = el("div", "code");
      tabs.append(el("span", "on", "hub.py"), el("span", "", "notes.md"));
      const line = (i, html) => { const l = el("div"); l.append(el("em", "", String(i))); const c = el("span"); c.innerHTML = html; l.append(c); return l; };
      const safe = (s) => s.replace(/[&<>"]/g, "");
      code.append(line(1, '<u>def</u> build():'), line(2, `&nbsp;&nbsp;repo = <q>${safe(n[0] || "your-repo")}</q>`), line(3, "&nbsp;&nbsp;explore(repo)"), line(4, "&nbsp;&nbsp;<s># keep creating</s>"), line(5, "&nbsp;&nbsp;next_step()"));
      ed.append(tabs, code); scene.append(ed); },
  };
  const dress = (card) => {
    const k = card.dataset.realm; if (!paint[k]) return;
    const key = names(card).join("|") + "|" + status(card);
    let scene = card.querySelector(".scene");
    if (scene && scene.dataset.key === key) return;
    if (!scene) { scene = el("div", "scene " + k); scene.setAttribute("aria-hidden", "true"); (card.querySelector(".clip") || card).append(scene); }
    scene.dataset.key = key; scene.replaceChildren(); paint[k](scene, card);
  };
  const all = () => document.querySelectorAll("#view .realm2").forEach(dress);
  new MutationObserver(all).observe(document.getElementById("view"), { childList: true, subtree: true, characterData: true });
  all();
}
