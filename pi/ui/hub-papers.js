/* Pi Hub - Papers (pi/papers.py) and the Recycle bin (pi/trash.py).
   Papers: paste a DOI, PubMed id, arXiv id or a title; get the details, an APA citation and BibTeX, file it as a project
   source, and get warned if it's ever retracted. Recycle bin: everything deleted anywhere in the hub, with Restore. */
"use strict";

(() => {
  const S = { project: localStorage.getItem("papersProject") || "", found: null };
  const when = (t) => { const d = (Date.now() / 1000 - t); return d < 3600 ? Math.max(1, Math.round(d / 60)) + " min ago" : d < 86400 ? Math.round(d / 3600) + " h ago" : new Date(t * 1000).toLocaleDateString(); };
  const copy = async (text, what) => { try { await navigator.clipboard.writeText(text); toast(what + " copied", "good"); } catch (e) { toast("Couldn't copy here", "bad"); } };

  function paperCard(p, body) {
    const who = p.authors.length > 3 ? p.authors.slice(0, 3).join(", ") + " et al." : p.authors.join(", ");
    return h("div", { className: "card pap" + (p.retracted ? " pap-bad" : "") },
      h("div", { className: "row nowrap" }, p.retracted ? tag("Retracted", "bad") : null, h("b", { className: "grow", textContent: p.title || "(no title)" })),
      h("div", { className: "muted small", textContent: [who, p.year, p.venue].filter(Boolean).join(" · ") }),
      h("div", { className: "muted small", textContent: `Cited ${p.cited_by} times` + (p.oa_url ? " · free full text" : "") + (p.sourced ? " · in sources" : "") }),
      p.abstract ? h("details", {}, h("summary", { textContent: "Abstract" }), h("p", { className: "small", textContent: p.abstract })) : null,
      h("div", { className: "row" },
        btn(p.sourced ? "Add to sources again" : "Use as a source", p.sourced ? "sm" : "main sm", async () => { await api(`/api/papers/${p.id}/source`, {}); toast("Filed as a source in " + p.project, "good"); paint(body); }),
        btn("APA", "sm", () => copy(p.apa, "Citation")), btn("BibTeX", "sm", () => copy(p.bibtex, "BibTeX")),
        p.oa_url ? btn("Read", "sm", () => window.open(p.oa_url, "_blank", "noopener")) : null,
        btn("Remove", "sm ghost", async (b) => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Sure?"; return; } await api(`/api/papers/${p.id}/delete`, {}); toast("Moved to the recycle bin", ""); paint(body); })));
  }

  async function paint(body) {
    const [list, projects] = await Promise.all([api("/api/papers" + (S.project ? "?project=" + encodeURIComponent(S.project) : "")), api("/api/projects").catch(() => ({ projects: [] }))]);
    const names = (projects.projects || []).map((x) => x.name || x).filter(Boolean);
    const pick = h("select", { ariaLabel: "Project" }, h("option", { value: "", textContent: "All projects" }), names.map((n) => h("option", { value: n, textContent: n, selected: n === S.project })));
    pick.onchange = () => { S.project = pick.value; localStorage.setItem("papersProject", S.project); S.found = null; paint(body); };
    const q = h("input", { type: "text", className: "grow", placeholder: "DOI, PMID:12345, arXiv id, or a title", maxLength: 300 });
    const look = btn("Find", "main", async () => {
      if (!q.value.trim()) return;
      const r = await api("/api/papers/find", { query: q.value });
      S.found = r.found || []; if (!S.found.length) toast("Nothing matched. Try the DOI", "bad"); paint(body);
    });
    q.onkeydown = (e) => { if (e.key === "Enter") look.click(); };
    const add = async (paper) => {
      const project = S.project || prompt("Which project is it for?", names[0] || "Research");
      if (!project) return;
      const r = await api("/api/papers/add", { paper, project });
      toast(r.new ? "Saved to " + project : "Already in " + project, "good"); S.found = null; paint(body);
    };
    const bad = list.papers.filter((p) => p.retracted).length;
    fill(body,
      h("div", { className: "row nowrap" }, pick, q, look),
      S.found ? h("div", { className: "card accent" }, lab(S.found.length === 1 ? "Found" : "Pick one"),
        S.found.map((p) => h("div", { className: "pap-pick" }, h("div", { className: "grow" }, h("b", { textContent: p.title }), h("div", { className: "muted small", textContent: [p.authors.slice(0, 2).join(", "), p.year, p.venue].filter(Boolean).join(" · ") + (p.retracted ? " · RETRACTED" : "") })),
          btn("Save", "main sm", () => add(p))))) : null,
      h("div", { className: "row nowrap" }, h("div", { className: "muted small grow", textContent: `${list.papers.length} paper${list.papers.length === 1 ? "" : "s"}` + (bad ? ` · ${bad} retracted` : "") + " · checked for retractions every week" }),
        btn("Check now", "sm", async () => { const r = await api("/api/papers/check", {}); toast(r.retracted.length ? `${r.retracted.length} newly retracted!` : `Checked ${r.checked}: no new retractions`, r.retracted.length ? "bad" : "good"); paint(body); })),
      list.papers.length ? list.papers.map((p) => paperCard(p, body))
        : h("div", { className: "card" }, h("div", { className: "muted", textContent: "No papers yet. Paste a DOI (like 10.1038/nature14539), a PubMed id, an arXiv link, or just the title. Details come from OpenAlex; only the id or title you type is sent." })));
  }

  async function paintBin(body) {
    const r = await api("/api/trash");
    fill(body,
      h("div", { className: "row nowrap" }, h("div", { className: "muted small grow", textContent: r.count ? `${r.count} thing${r.count === 1 ? "" : "s"} in the bin. Restore puts it back exactly.` : "" }),
        r.count ? btn("Empty the bin", "sm danger", async (b) => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Tap again: gone for good"; return; } const x = await api("/api/trash/empty", { sure: true }); toast(`Removed ${x.removed}`, ""); paintBin(body); }) : null),
      r.items.length ? r.items.map((it) => h("div", { className: "card bin-row" },
        h("div", { className: "row nowrap" }, tag(it.kind), h("span", { className: "grow bin-label", textContent: it.label }),
          btn("Restore", "main sm", async () => { const x = await api(`/api/trash/${it.id}/restore`, {}); toast(`${x.kind} restored`, "good"); paintBin(body); })),
        h("div", { className: "muted small", textContent: [it.project, "deleted " + when(it.at)].filter(Boolean).join(" · ") })))
        : h("div", { className: "card" }, h("div", { className: "muted", textContent: "Nothing deleted yet. When you delete a project, note, task, deadline, flashcard set, lesson, idea, paper and more, a copy waits here until you restore it." })));
  }

  window.openPapers = () => openSheet("papers", "Papers", (body) => paint(body), { full: true });
  window.openRecycleBin = () => openSheet("trash", "Recycle bin", (body) => paintBin(body));
  APPS.push(["papers", "Papers", "Look up papers by DOI or title, cite them, and get warned about retractions", "#6366f1",
    '<path d="M6 3h9l3 3v15H6z"/><path d="M9 9h6M9 13h6M9 17h4"/>', () => window.openPapers()]);
  APPS.push(["trash", "Recycle bin", "Everything deleted in the hub, ready to restore", "#64748b",
    '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/><path d="M10 11v6M14 11v6"/>', () => window.openRecycleBin()]);
})();
