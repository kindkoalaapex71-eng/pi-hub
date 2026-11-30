/* Project research tools: saved links, a notebook, and scheduled public-page watches. */
"use strict";

APPS.push(
  ["resourcevault", "Resource Vault", "Keep research, video, and project links together", "#38bdf8", '<path d="M4 5h16v14H4zM8 9h8M8 13h5M8 17h8"/><path d="M16 13h.01"/>', () => openResourceVault()],
  ["projectnotebook", "Project Notebook", "Searchable project pages with live Markdown preview", "#fbbf24", '<path d="M5 4h14v16H5zM8 8h8M8 12h8M8 16h5"/>', () => openProjectNotebook()],
  ["pagewatch", "Page Watch", "Get a history when public pages change", "#4ade80", '<path d="M3 12s3-6 9-6 9 6 9 6-3 6-9 6-9-6-9-6z"/><circle cx="12" cy="12" r="3"/><path d="M18 4v4M16 6h4"/>', () => openPageWatch()]
);

function openResourceVault() {
  openSheet("resourcevault", "Resource Vault", async (body, tools) => {
    tools.append(allApps());
    const url = h("input", { className: "field", type: "url", inputMode: "url", placeholder: "Paste a GitHub, YouTube, article, or other web link", ariaLabel: "Web link" });
    const title = h("input", { className: "field", placeholder: "Title (optional)", maxLength: 180, ariaLabel: "Link title" });
    const project = h("select", { className: "field", ariaLabel: "Project collection" }, h("option", { value: "General", textContent: "General" }));
    const tags = h("input", { className: "field", placeholder: "Tags, separated by commas", maxLength: 300, ariaLabel: "Tags" });
    const note = h("input", { className: "field", placeholder: "Why are you saving this? (optional)", maxLength: 500, ariaLabel: "Link note" });
    const query = h("input", { className: "field", type: "search", placeholder: "Search saved links", ariaLabel: "Search saved links" });
    const filter = h("select", { className: "field", ariaLabel: "Reading status" }, ...[["", "All links"], ["unread", "Unread"], ["reading", "Reading"], ["read", "Read"]].map(([v, t]) => h("option", { value: v, textContent: t })));
    const list = h("div", { className: "vault-list" });
    const load = async () => {
      try {
        const data = await api(`/api/vault/links?q=${esc(query.value)}&project=${esc(project.value === "General" ? "" : project.value)}&status=${esc(filter.value)}`);
        if (sheetName !== "resourcevault") return;
        fill(list, data.links.length ? data.links.map((item) => h("article", { className: "vault-item" },
          h("div", { className: "vault-item-main" }, h("div", { className: "row" }, h("b", { className: "grow", textContent: item.title }), tag(item.status, item.status === "read" ? "good" : "acc")),
            h("a", { className: "vault-url", href: item.url, target: "_blank", rel: "noopener", textContent: item.url }),
            h("p", { className: "muted", textContent: item.note || item.project }),
            h("div", { className: "vault-tags" }, item.tags.map((t) => tag(t)))),
          h("div", { className: "row vault-actions" }, h("select", { className: "field", value: item.status, ariaLabel: `Reading status for ${item.title}`, onchange: async (e) => { try { await api(`/api/vault/links/${item.id}`, { title: item.title, project: item.project, note: item.note, tags: item.tags, status: e.target.value }); await load(); } catch (err) { fail(err); } } }, ...[["unread", "Unread"], ["reading", "Reading"], ["read", "Read"]].map(([v, t]) => h("option", { value: v, textContent: t }))),
            btn("Open", "sm", async () => window.open(item.url, "_blank", "noopener")), btn("Remove", "sm ghost", async () => { try { await api(`/api/vault/links/${item.id}/delete`, {}); await load(); } catch (e) { fail(e); } })))) : empty("Your vault is empty", "Save a link above to start a project-ready reading list."));
      } catch (e) { fill(list, empty("Vault is unavailable", e.message)); }
    };
    const add = btn("Save link", "main", async () => {
      try { await api("/api/vault/links", { url: url.value, title: title.value, project: project.value, tags: tags.value, note: note.value });
        url.value = title.value = tags.value = note.value = ""; await load(); toast("Saved to Resource Vault", "good");
      } catch (e) { fail(e); }
    });
    // Import a paste: every link in a long summary becomes a vault link; the whole paste becomes a notebook page (pi/vault_import.py).
    const paste = h("textarea", { className: "field", rows: 7, maxLength: 400000, placeholder: "Paste a video summary or any notes with links. Every link is saved with the line it came from.", ariaLabel: "Pasted summary" });
    const source = h("input", { className: "field", placeholder: "Where it's from, e.g. the video or newsletter name", maxLength: 60, ariaLabel: "Source label" });
    const result = h("div", { className: "vault-import-result" });
    const importRun = async (dry) => {
      const out = await api("/api/vault/import", { text: paste.value, source: source.value, project: project.value, dry_run: dry });
      const kinds = {}; for (const l of out.links) kinds[l.kind] = (kinds[l.kind] || 0) + 1;
      const line = Object.entries(kinds).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${k} ${n}`).join(" · ");
      fill(result, h("p", { textContent: dry ? `${out.added} new links to add, ${out.skipped} already saved (${line || "no links found"}).` : `Added ${out.added} links, ${out.skipped} were already saved. ${out.page_new ? "The paste is in Project Notebook too." : "The paste was already in Project Notebook."}` }),
        dry ? h("div", { className: "vault-tags" }, out.links.filter((l) => l.new).slice(0, 40).map((l) => tag(l.title, l.kind === "github" ? "acc" : ""))) : null);
      if (!dry) { paste.value = ""; await load(); toast(`Imported ${out.added} links`, "good"); }
    };
    const importBox = h("div", { className: "vault-add vault-import", hidden: true }, paste, source,
      h("div", { className: "row" }, btn("Preview", "ghost", () => importRun(true)), btn("Import links", "main", () => importRun(false))), result);
    const importToggle = btn("Import a paste", "ghost", async () => { importBox.hidden = !importBox.hidden; if (!importBox.hidden) paste.focus(); });
    // Ideas without a link: pasted summaries are notebook pages, so a search looks there too.
    const fromPastes = h("div", { className: "vault-list" });
    const loadPastes = async () => {
      const q = query.value.trim();
      if (!q) return fill(fromPastes);
      try {
        const d = await api(`/api/notebook/pages?q=${esc(q)}`);
        if (sheetName !== "resourcevault" || q !== query.value.trim()) return;
        const pages = (d.pages || []).filter((p) => p.title.startsWith("Source: ")).slice(0, 6);
        fill(fromPastes, pages.map((p) => { const i = p.content.toLowerCase().indexOf(q.toLowerCase()); const bit = i < 0 ? "" : p.content.slice(Math.max(0, i - 90), i + 160).replace(/\s+/g, " ");
          return h("article", { className: "vault-item" }, h("b", { textContent: p.title }), h("p", { className: "muted", textContent: bit ? `...${bit}...` : "Matches this pasted summary." }), tag("Project Notebook")); }));
      } catch (e) { fill(fromPastes); }
    };
    url.onkeydown = (e) => { if (e.key === "Enter") title.focus(); };
    query.oninput = () => { load(); loadPastes(); };
    filter.onchange = project.onchange = load;
    try { const d = await api("/api/projects"); for (const name of d.projects || []) if (name !== "General") project.append(h("option", { value: name, textContent: name })); } catch (e) {}
    fill(body, h("div", { className: "vault-app" }, h("div", { className: "vault-hero" }, h("span", { className: "lab", textContent: "YOUR PROJECT READING ROOM" }), h("h2", { textContent: "Save the good rabbit holes." }), h("p", { className: "muted", textContent: "Collect videos, repos, and articles by project. Add a note now so future-you remembers why it mattered." })),
      h("div", { className: "vault-add" }, url, title, project, tags, note, add), h("div", { className: "row vault-filters" }, query, filter, importToggle), importBox, list, fromPastes));
    await load();
  }, { full: true });
}

function openProjectNotebook() {
  openSheet("projectnotebook", "Project Notebook", async (body, tools) => {
    tools.append(allApps());
    let current = null, projectNames = ["General"];
    const search = h("input", { className: "field", type: "search", placeholder: "Find a notebook page", ariaLabel: "Search notebook" });
    const filterProject = h("select", { className: "field", ariaLabel: "Filter project" }, h("option", { value: "All projects", textContent: "All projects" }));
    const pages = h("div", { className: "notebook-pages" }), title = h("input", { className: "field", placeholder: "Page title", maxLength: 180, ariaLabel: "Page title" });
    const project = h("select", { className: "field", ariaLabel: "Notebook project" });
    const editor = h("textarea", { className: "field notebook-editor", placeholder: "Write notes in Markdown: headings, lists, links, and code blocks are welcome.", spellcheck: true });
    const preview = h("div", { className: "notebook-preview" }), status = h("span", { className: "muted small" });
    const paintPreview = () => {
      const lines = editor.value.split("\n"), nodes = []; let inCode = false, code = [];
      const flush = () => { if (code.length) { nodes.push(h("pre", { className: "notebook-code" }, h("code", { textContent: code.join("\n") }))); code = []; } };
      for (const line of lines) {
        if (/^```/.test(line)) { if (inCode) { flush(); inCode = false; } else { inCode = true; code = []; } continue; }
        if (inCode) { code.push(line); continue; }
        const head = line.match(/^(#{1,3})\s+(.+)$/);
        if (head) { nodes.push(h(`h${head[1].length}`, { textContent: head[2] })); continue; }
        if (/^\s*[-*]\s+/.test(line)) { nodes.push(h("div", { className: "notebook-bullet", textContent: `•  ${line.replace(/^\s*[-*]\s+/, "")}` })); continue; }
        if (/^\s*\d+\.\s+/.test(line)) { nodes.push(h("div", { className: "notebook-bullet", textContent: line.trim() })); continue; }
        if (line.trim()) nodes.push(h("p", { textContent: line })); else nodes.push(h("div", { className: "notebook-gap" }));
      }
      if (inCode) flush(); fill(preview, nodes.length ? nodes : h("span", { className: "muted", textContent: "Your live preview appears here." }));
    };
    const newPage = () => { current = null; title.value = ""; project.value = filterProject.value || "General"; editor.value = ""; status.textContent = "New page"; paintPreview(); };
    const loadPageList = async () => {
      try {
        const data = await api(`/api/notebook/pages?q=${esc(search.value)}&project=${esc(filterProject.value === "All projects" ? "" : filterProject.value)}`);
        fill(pages, data.pages.length ? data.pages.map((p) => h("button", { type: "button", className: "notebook-page" + (current === p.id ? " active" : ""), onclick: async () => openPage(p.id) }, h("b", { textContent: p.title }), h("small", { textContent: p.project }), h("span", { textContent: p.content.slice(0, 90) }))) : h("p", { className: "muted small", textContent: "No pages yet. Start with a project question, outline, or meeting note." }));
      } catch (e) { fill(pages, empty("Notebook unavailable", e.message)); }
    };
    const openPage = async (id) => { try { const d = await api(`/api/notebook/pages?q=`); const p = (d.pages || []).find((x) => x.id === id); if (!p) return toast("Page not found"); current = p.id; title.value = p.title; project.value = p.project; editor.value = p.content; status.textContent = `Saved ${new Date(p.updated * 1000).toLocaleString()}`; paintPreview(); await loadPageList(); } catch (e) { fail(e); } };
    const save = btn("Save page", "main", async () => { try { const d = await api("/api/notebook/pages", { id: current, title: title.value, project: project.value, content: editor.value }); current = d.id; status.textContent = "Saved just now"; await loadPageList(); toast("Notebook page saved", "good"); } catch (e) { fail(e); } });
    const remove = btn("Delete", "sm ghost", async () => { if (!current) return newPage(); try { await api(`/api/notebook/pages/${current}/delete`, {}); newPage(); await loadPageList(); } catch (e) { fail(e); } });
    search.oninput = filterProject.onchange = loadPageList; editor.oninput = paintPreview;
    try { projectNames = (await api("/api/projects")).projects || projectNames; } catch (e) {}
    for (const n of projectNames) { filterProject.append(h("option", { value: n, textContent: n })); project.append(h("option", { value: n, textContent: n })); }
    const controls = h("div", { className: "notebook-controls" }, h("div", { className: "row" }, title, project), editor, h("div", { className: "row" }, status, h("span", { className: "grow" }), remove, save));
    fill(body, h("div", { className: "notebook-app" }, h("div", { className: "notebook-sidebar" }, h("div", { className: "row" }, search, filterProject), btn("New page", "sm", async () => newPage()), pages), controls, h("div", { className: "notebook-preview-wrap" }, h("div", { className: "lab", textContent: "LIVE PREVIEW" }), preview)));
    newPage(); await loadPageList();
  }, { full: true });
}

function openPageWatch() {
  openSheet("pagewatch", "Page Watch", async (body, tools) => {
    tools.append(allApps());
    const url = h("input", { type: "url", className: "field", inputMode: "url", placeholder: "https://example.com/releases", ariaLabel: "Public page URL" });
    const title = h("input", { className: "field", placeholder: "Name this watch (optional)", maxLength: 180, ariaLabel: "Watch name" });
    const interval = h("select", { className: "field", ariaLabel: "Check interval" }, ...[[15, "Every 15 minutes"], [60, "Hourly"], [360, "Every 6 hours"], [1440, "Daily"]].map(([v, t]) => h("option", { value: v, textContent: t })));
    const list = h("div", { className: "pagewatch-list" });
    const load = async () => {
      try {
        const data = await api("/api/page-watches");
        fill(list, data.watches.length ? data.watches.map((w) => h("article", { className: "pagewatch-card" + (w.changed ? " changed" : "") },
          h("div", { className: "row" }, h("b", { className: "grow", textContent: w.title }), tag(w.changed ? "Changed" : w.error ? "Needs attention" : w.last_checked ? "Watching" : "Waiting for first check", w.changed ? "good" : "acc")),
          h("a", { className: "vault-url", href: w.url, target: "_blank", rel: "noopener", textContent: w.url }),
          h("p", { className: "muted", textContent: w.error || (w.last_checked ? `Last checked ${new Date(w.last_checked * 1000).toLocaleString()} · every ${w.interval_min} minutes` : `Checks every ${w.interval_min} minutes while the Pi Hub server is running.`) }),
          w.last_excerpt ? h("blockquote", { className: "watch-excerpt", textContent: w.last_excerpt }) : null,
          w.events?.length ? h("details", {}, h("summary", { textContent: `History · ${w.events.length} recent checks` }), w.events.map((ev) => h("div", { className: "watch-event", textContent: `${new Date(ev.checked * 1000).toLocaleString()} · ${ev.changed ? "Page changed" : "No change"} · ${ev.excerpt}` }))) : null,
          h("div", { className: "row" }, btn("Check now", "sm", async () => { try { const result = await api(`/api/page-watches/${w.id}/check`, {}); toast(result.first_check ? "First snapshot saved" : result.changed ? "Page changed" : "No change detected", result.changed ? "good" : ""); await load(); } catch (e) { fail(e); await load(); } }), btn("Remove", "sm ghost", async () => { try { await api(`/api/page-watches/${w.id}/delete`, {}); await load(); } catch (e) { fail(e); } })))) : empty("Nothing being watched", "Add a public releases page, announcement page, or other text page."));
      } catch (e) { fill(list, empty("Page Watch unavailable", e.message)); }
    };
    const add = btn("Watch page", "main", async () => { try { await api("/api/page-watches", { url: url.value, title: title.value, interval_min: Number(interval.value) }); url.value = title.value = ""; await load(); toast("Page added to Watch", "good"); } catch (e) { fail(e); } });
    fill(body, h("div", { className: "pagewatch-app" }, h("div", { className: "pagewatch-hero" }, h("span", { className: "lab", textContent: "PUBLIC PAGE RADAR" }), h("h2", { textContent: "Notice when the page moves." }), h("p", { className: "muted", textContent: "Pi Hub checks public HTML, text, and JSON pages on your schedule and keeps a short change history. Private and local network addresses are blocked." })),
      h("div", { className: "pagewatch-add" }, url, title, interval, add), list));
    await load();
  }, { full: true });
}
