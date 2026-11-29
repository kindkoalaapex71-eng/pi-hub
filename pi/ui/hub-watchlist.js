/* Watchlist: YouTube videos you watched, your notes on them, and the repos and links they point to (pi/watchlist.py).
   Uses the helpers from hub.js and hub-realms.js (h, fill, btn, tag, lab, empty, api, toast, ago, col, cols, scroll,
   openSheet). Everything sits inside one function so nothing here clashes with other files; openWatchlist() is global. */
(function () {
  const W = { tab: "videos", video: null, q: "", fq: "", fstatus: null, doc: "", preview: null, skip: new Set(), confirm: false, helpError: "", noteFor: null };
  const TABS = [["videos", "Videos"], ["finds", "Finds"], ["new", "New from your channels"], ["import", "Import a document"], ["channels", "Channels"]];
  const STATUS = [["try", "To try"], ["tried", "Tried"], ["skip", "Skip"]];
  const A = "/api/watchlist";

  const field = (props) => h(props.rows ? "textarea" : "input", { className: "field", autocomplete: "off", ...props });
  const press = (text, on, fn) => { const b = h("button", { type: "button", className: "looktab", textContent: text, onclick: fn }); b.setAttribute("aria-pressed", String(!!on)); return b; };
  const sure = (label, fn) => btn(label, "sm", async (b) => { if (b.dataset.sure) return fn(); b.dataset.sure = 1; b.textContent = "Tap again"; });
  const out = (href, text) => h("a", { className: "btn sm", href, target: "_blank", rel: "noopener noreferrer", textContent: text, style: "display:inline-flex;align-items:center;text-decoration:none" });
  const name = (v) => v.title || (v.vid ? "Video " + v.vid + " (title not filled in yet)" : "Notes");
  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

  function openWatchlist(tab) {
    if (tab) W.tab = tab;
    openSheet("watchlist", "Watchlist", async (body) => {
      let d = await api(A);

      const reload = async () => { d = await api(A); paint(); };
      const act = async (path, data, after) => {
        try { const r = await api(path, data); if (r && r.said) toast(r.said, "good"); if (after) await after(r); else await reload(); return r; }
        catch (e) { toast(e.message, "bad"); }
      };

      /* ---------- one find, used on the Finds tab and on a video ---------- */
      const findRow = (f, showVideo) => {
        const status = h("div", { className: "row tight" });
        const noteBox = h("div", { className: "row" });
        const paintNote = () => {
          if (W.noteFor !== f.id) return fill(noteBox, btn("To notes", "sm", async () => { W.noteFor = f.id; paintNote(); }));
          if (!d.projects.length) return fill(noteBox, h("span", { className: "muted", textContent: "Make a project first, then its notes can take finds." }));
          const pick = h("select", { className: "field", style: "min-height:44px" }, d.projects.map((p) => h("option", { value: p, textContent: p })));
          fill(noteBox, pick, btn("Add to notes", "sm main", async () => {
            await act(`${A}/finds/${f.id}/to-notes`, { project: pick.value }, async () => { f.noted = pick.value; W.noteFor = null; repaintFind(); });
          }), btn("Cancel", "sm", async () => { W.noteFor = null; paintNote(); }));
        };
        const box = h("div", { className: "card flat col" });
        const repaintFind = () => {
          fill(box,
            h("div", { className: "row nowrap", style: "justify-content:space-between" },
              h("b", { textContent: f.label, style: "overflow-wrap:anywhere" }), tag(f.kind === "repo" ? "Repo" : "Link", f.kind === "repo" ? "good" : "")),
            h("a", { href: f.url, target: "_blank", rel: "noopener noreferrer", className: "muted", textContent: f.url, style: "overflow-wrap:anywhere" }),
            showVideo && f.video_title !== undefined ? h("div", { className: "muted", textContent: "From: " + (f.video_title || (f.vid ? "Video " + f.vid : "Notes")) }) : null,
            f.noted ? h("div", { className: "row" }, tag("In notes: " + f.noted, "good")) : null,
            status, noteBox);
          fill(status, STATUS.map(([k, t]) => press(t, f.status === k, async () => {
            try { const r = await api(`${A}/finds/${f.id}/status`, { status: f.status === k ? "" : k }); f.status = r.find.status; repaintFind(); }
            catch (e) { toast(e.message, "bad"); }
          })));
          paintNote();
        };
        repaintFind();
        return box;
      };

      /* ---------- Videos ---------- */
      const videoItem = (v) => {
        const b = h("button", { type: "button", className: "card flat col", style: "text-align:left;color:inherit;font:inherit;cursor:pointer;min-height:64px" + (W.video === v.id ? ";border-color:var(--acc)" : ""),
          onclick: () => { W.video = v.id; W.confirm = false; W.helpError = ""; paint(); } },
          h("b", { textContent: name(v), style: "overflow-wrap:anywhere" }),
          h("span", { className: "muted", textContent: [v.channel, ago(v.updated)].filter(Boolean).join(" · ") }),
          h("div", { className: "row tight" }, v.kind === "notes" ? tag("Notes only") : null, v.has_notes ? null : tag("No notes yet", "warn"),
            v.finds_count ? tag(`${v.finds_count} find${v.finds_count === 1 ? "" : "s"}`, "good") : null));
        return b;
      };

      const tabVideos = () => {
        const list = h("div", { className: "col" });
        const showList = async () => {
          if (!W.q.trim()) {
            if (!d.videos.length) return fill(list, empty("Your Watchlist is empty", "Paste a YouTube link above to save your first video."));
            return fill(list, d.videos.map(videoItem));
          }
          try {
            const s = await api(`${A}/search?q=${esc(W.q.trim())}`);
            if (!s.videos.length && !s.finds.length) return fill(list, empty("Nothing matches", "Try a different word."));
            fill(list, s.videos.map(videoItem), s.finds.length ? [lab(`Finds (${s.finds.length})`), s.finds.map((f) => findRow(f, true))] : null);
          } catch (e) { fill(list, empty("Search didn't work", e.message)); }
        };
        const link = field({ placeholder: "Paste a YouTube link", inputMode: "url" });
        const save = btn("Save", "main", async () => {
          const r = await act(`${A}/videos`, { url: link.value.trim() }, async (r) => { link.value = ""; W.video = r.video.id; await reload(); });
          return r;
        });
        link.onkeydown = (e) => { if (e.key === "Enter") save.click(); };
        const search = field({ type: "search", placeholder: "Search titles, channels, notes and finds", value: W.q });
        search.oninput = debounce(() => { W.q = search.value; showList(); }, 300);
        showList();
        const left = col(
          h("div", { className: "card col" }, lab("Save a video"), h("div", { className: "row nowrap" }, link, save),
            h("span", { className: "muted", textContent: "The hub gets the title and channel. It can't watch the video, so you paste a summary or notes." })),
          search, scroll(list));
        const right = h("div", { className: "col", style: "min-height:0" });
        paintVideo(right);
        return cols("420px 1fr", left, right);
      };

      const paintVideo = async (right) => {
        if (!W.video) return fill(right, d.videos.length ? empty("Pick a video", "Tap one on the left to see its notes and finds.") : null);
        let r;
        try { r = await api(`${A}/videos/${W.video}`); } catch (e) { W.video = null; return fill(right, empty("That video isn't here any more", e.message)); }
        const v = r.video, br = r.brain;
        const notes = field({ rows: 12, value: v.notes, placeholder: "Paste a summary or type notes. Links and GitHub repos in here become finds." });
        notes.style.minHeight = "220px";
        const helpCard = h("div", { className: "card col" });
        const paintHelp = () => {
          const ask = async (okOnline) => {
            W.helpError = "";
            try { const x = await api(`${A}/videos/${v.id}/help`, { ok_online: okOnline }); W.confirm = false; v.help = x.video.help; v.help_brain = x.video.help_brain; v.help_at = x.video.help_at; }
            catch (e) { W.helpError = e.message; }
            paintHelp();
          };
          const buttons = !v.has_notes && !(v.notes || "").trim()
            ? h("span", { className: "muted", textContent: "Add notes first. The brain only sees what you paste." })
            : W.confirm
              ? h("div", { className: "col" }, h("span", { textContent: `This sends the title and your notes for this video to ${br.name}.` }),
                  h("div", { className: "row" }, btn(`Send to ${br.name}`, "main", async (b) => { b.textContent = "Working…"; await ask(true); }), btn("Cancel", "", async () => { W.confirm = false; paintHelp(); })))
              : btn(v.help ? "Ask again" : "What could help me?", "main", async (b) => {
                  if (!br.local) { W.confirm = true; return paintHelp(); }
                  b.textContent = "Thinking… this can take a minute"; await ask(false);
                });
          fill(helpCard, lab("What could help me?"), h("span", { className: "muted", textContent: br.line }),
            h("span", { className: "muted", textContent: "Only when you tap. It reads this video's title and notes, plus your project names." }),
            buttons,
            W.helpError ? h("div", { className: "row" }, tag("No answer", "warn"), h("span", { textContent: W.helpError })) : null,
            v.help ? h("div", { className: "col" },
              h("p", { textContent: v.help.gist, style: "margin:0;line-height:1.5" }),
              v.help.matches.length ? v.help.matches.map((m) => h("div", { className: "row nowrap" }, m.project ? tag(m.project, "good") : tag("Any"), h("span", { textContent: m.idea })))
                : h("span", { className: "muted", textContent: "No matches with your projects this time." }),
              h("span", { className: "muted", textContent: `From ${v.help_brain || "the brain"}, ${ago(v.help_at)}. Check it against your notes.` })) : null);
        };
        paintHelp();
        const finds = h("div", { className: "col" });
        const paintFinds = (list) => fill(finds, list.length ? list.map((f) => findRow(f, false)) : h("span", { className: "muted", textContent: "No links or repos in the notes yet." }));
        paintFinds(v.finds);
        fill(right, scroll(
          h("div", { className: "row nowrap", style: "gap:16px;align-items:flex-start" },
            v.vid ? h("img", { src: `https://i.ytimg.com/vi/${v.vid}/mqdefault.jpg`, alt: "", loading: "lazy", width: 192, height: 108, style: "border-radius:10px;flex:none;object-fit:cover", onerror: function () { this.remove(); } }) : null,
            h("div", { className: "col", style: "gap:6px;min-width:0" },
              h("h2", { textContent: name(v), style: "margin:0;overflow-wrap:anywhere" }),
              h("span", { className: "muted", textContent: v.kind === "notes" ? "Notes only, no video" : v.channel || "Channel not filled in yet" }),
              h("div", { className: "row" },
                v.url ? out(v.url, "Open on YouTube") : null,
                v.vid && !v.fetched ? btn("Fill in the title", "sm", async () => act(`${A}/videos/${v.id}/refetch`, {}, async () => reload())) : null,
                sure("Remove", async () => act(`${A}/videos/${v.id}/delete`, {}, async () => { W.video = null; await reload(); }))))),
          h("div", { className: "card col" }, lab("Your summary or notes"), notes,
            h("div", { className: "row" }, btn("Save notes", "main", async () => {
              await act(`${A}/videos/${v.id}/notes`, { notes: notes.value }, async (x) => { v.notes = x.video.notes; v.has_notes = x.video.has_notes; paintFinds(x.video.finds); paintHelp(); d = await api(A); });
            }), h("span", { className: "muted", textContent: "Saving pulls out every link and GitHub repo." }))),
          lab(`Finds on this video`), finds, helpCard));
      };

      /* ---------- Finds ---------- */
      const tabFinds = () => {
        const list = h("div", { className: "col" });
        const showList = async () => {
          try {
            const q = `?q=${esc(W.fq.trim())}` + (W.fstatus !== null ? `&status=${esc(W.fstatus)}` : "");
            const r = await api(`${A}/finds${q}`);
            d.projects = r.projects;
            if (!r.finds.length) return fill(list, d.finds_total ? empty("Nothing matches", "Try a different word or filter.") : empty("No finds yet", "Links and GitHub repos in your video notes show up here."));
            fill(list, r.finds.map((f) => findRow(f, true)));
          } catch (e) { fill(list, empty("That didn't load", e.message)); }
        };
        const search = field({ type: "search", placeholder: "Search finds", value: W.fq });
        search.oninput = debounce(() => { W.fq = search.value; showList(); }, 300);
        const c = d.find_counts || {};
        const filters = h("div", { className: "row tight" },
          [[null, `All (${d.finds_total})`], ["", `Not sorted (${c[""] || 0})`], ...STATUS.map(([k, t]) => [k, `${t} (${c[k] || 0})`])].map(([k, t]) =>
            press(t, W.fstatus === k, () => { W.fstatus = k; paint(); })));
        showList();
        return col(h("div", { className: "row nowrap" }, search), filters, scroll(list));
      };

      /* ---------- New from your channels ---------- */
      const tabNew = () => {
        const check = btn("Check now", "main", async (b) => { b.textContent = "Checking…"; await act(`${A}/check`, {}); });
        const top = h("div", { className: "row" }, check, h("span", { className: "muted", textContent: "The hub also checks your channels every 3 hours. Nothing is saved until you tap Save." }));
        if (!d.channels.length) return col(top, empty("You don't follow any channels yet", "Add one on the Channels tab.", btn("Go to Channels", "", async () => { W.tab = "channels"; paint(); })));
        if (!d.uploads.length) return col(top, empty("Nothing new", "New uploads from your channels show up here."));
        return col(top, scroll(d.uploads.map((u) => h("div", { className: "card flat col" },
          h("b", { textContent: u.title || "Video " + u.vid, style: "overflow-wrap:anywhere" }),
          h("span", { className: "muted", textContent: [u.channel, u.published ? new Date(u.published).toLocaleDateString([], { month: "short", day: "numeric" }) : ""].filter(Boolean).join(" · ") }),
          h("div", { className: "row" },
            btn("Save", "sm main", async () => act(`${A}/uploads/${esc(u.vid)}/save`, {})),
            btn("Dismiss", "sm", async () => act(`${A}/uploads/${esc(u.vid)}/dismiss`, {})),
            out("https://www.youtube.com/watch?v=" + u.vid, "Open on YouTube"))))));
      };

      /* ---------- Channels ---------- */
      const tabChannels = () => {
        const link = field({ placeholder: "Paste a channel link, like youtube.com/@name", inputMode: "url" });
        const follow = btn("Follow", "main", async (b) => { b.textContent = "Looking it up…"; await act(`${A}/channels`, { url: link.value.trim() }); });
        link.onkeydown = (e) => { if (e.key === "Enter") follow.click(); };
        return cols("420px 1fr",
          col(h("div", { className: "card col" }, lab("Follow a channel"), link, h("div", { className: "row" }, follow),
            h("span", { className: "muted", textContent: "The hub reads the channel's free public feed. New uploads wait for you under New from your channels." }))),
          col(scroll(d.channels.length ? d.channels.map((ch) => h("div", { className: "card flat col" },
            h("b", { textContent: ch.title }),
            h("span", { className: "muted", textContent: ch.last_checked ? "Checked " + ago(ch.last_checked) : "Not checked yet" }),
            ch.last_error ? h("div", { className: "row" }, tag("Last check failed", "warn"), h("span", { className: "muted", textContent: ch.last_error })) : null,
            h("div", { className: "row" }, out(ch.url, "Open on YouTube"), sure("Unfollow", async () => act(`${A}/channels/${ch.id}/unfollow`, {})))))
            : empty("No channels yet", "Paste a channel link on the left to follow it."))));
      };

      /* ---------- Import a document ---------- */
      const tabImport = () => {
        const text = field({ rows: 14, value: W.doc, placeholder: "Paste the whole document here. Headings split it into sections, and every YouTube link becomes its own entry." });
        text.style.minHeight = "300px";
        text.oninput = () => { W.doc = text.value; };
        const right = h("div", { className: "col", style: "min-height:0" });
        const showPreview = () => {
          const p = W.preview;
          if (!p) return fill(right, empty("Nothing to preview yet", "Paste a document on the left and tap Preview."));
          if (!p.length) return fill(right, empty("Nothing found", "No YouTube links or notes in that text."));
          const n = p.filter((e) => !W.skip.has(e.index)).length;
          fill(right,
            h("div", { className: "row" }, btn(`Import ${n}`, "main", async (b) => {
              if (!n) return toast("Everything is set to skip.", "bad");
              b.textContent = "Importing…";
              await act(`${A}/import`, { text: W.doc, skip: [...W.skip] }, async () => { W.doc = ""; W.preview = null; W.skip = new Set(); W.tab = "videos"; await reload(); });
            }), h("span", { className: "muted", textContent: `${p.length} entr${p.length === 1 ? "y" : "ies"} found. Tap Skip on any you don't want.` })),
            scroll(p.map((e) => h("div", { className: "card flat col", style: W.skip.has(e.index) ? "opacity:.5" : "" },
              h("div", { className: "row nowrap", style: "justify-content:space-between" },
                h("b", { textContent: e.title || (e.vid ? "Video " + e.vid : "Notes"), style: "overflow-wrap:anywhere" }),
                tag(e.kind === "video" ? "Video" : "Notes only", e.kind === "video" ? "good" : "")),
              e.excerpt ? h("span", { className: "muted", textContent: e.excerpt }) : e.kind === "video" ? h("span", { className: "muted", textContent: "No notes next to this link." }) : null,
              h("div", { className: "row tight" },
                e.finds.length ? tag(`${e.finds.length} find${e.finds.length === 1 ? "" : "s"}`, "good") : null,
                e.exists ? tag(e.vid ? "Already saved, new text gets added" : "Already saved", "warn") : null,
                e.kind === "video" && !e.exists ? h("span", { className: "muted", textContent: "Title comes from YouTube on import." }) : null),
              h("div", { className: "row" }, press(W.skip.has(e.index) ? "Skipped" : "Skip", W.skip.has(e.index), () => {
                if (W.skip.has(e.index)) W.skip.delete(e.index); else W.skip.add(e.index); showPreview();
              }))))));
        };
        showPreview();
        return cols("1fr 1fr",
          col(h("div", { className: "card col", style: "flex:1;min-height:0" }, lab("Paste a document"), text,
            h("div", { className: "row" }, btn("Preview", "main", async () => {
              try { W.preview = (await api(`${A}/import/preview`, { text: text.value })).entries; W.doc = text.value; W.skip = new Set(); showPreview(); }
              catch (e) { toast(e.message, "bad"); }
            }), h("span", { className: "muted", textContent: "Nothing is saved until you tap Import." })))),
          right);
      };

      const BUILD = { videos: tabVideos, finds: tabFinds, new: tabNew, import: tabImport, channels: tabChannels };
      const paint = () => {
        const count = (k) => k === "finds" ? d.finds_total : k === "new" ? d.uploads.length : k === "videos" ? d.videos.length : 0;
        const bar = h("div", { className: "looktabs" }, TABS.map(([k, t]) => press(t + (count(k) ? ` (${count(k)})` : ""), W.tab === k, () => { W.tab = k; paint(); })));
        fill(body, h("div", { className: "lookwrap" }, bar, h("div", { className: "lookbody" }, (BUILD[W.tab] || tabVideos)())));
      };
      paint();
    }, { full: true });
  }

  window.openWatchlist = openWatchlist;
  APPS.push(["watchlist", "Watchlist", "YouTube videos you watched, your notes, and the tools they mention", "#ef4444",
    '<rect x="2.5" y="5" width="19" height="14" rx="3"/><path d="M10 9.5v5l4.5-2.5z"/>', () => openWatchlist()]);
})();
