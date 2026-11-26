/* Pi Hub - things every app can do. Added to the bar at the top of each app (drawn by hub-app-library.js), so all
   of them get these at once:
     Ask          ask the assistant about what's on this app's screen
     To notes     save what's on screen as a note in a class or project
     Remind me    a reminder to come back to this app
     More         the guide, saved moments and setups, how much you've used this app (with a five-week heat map and
                  a streak), and Today's three: three apps to spend two minutes in
   Also, quietly: a break nudge after 45 minutes in one app, a "20 minutes of play" nudge in games that says what's
   due, and app opens feed Patterns so the pill can offer the app you usually open about now.
   Ideas borrowed from open-source apps: the heat map and streak (Pomotroid, neumanos), the break reminder and the
   anti-procrastination nudge (Super Productivity), daily quests (neumanos), notes linked from anywhere (Logseq).
   Nothing here needs a brain except Ask. Use counts stay in this browser. Loaded after hub-app-library.js. */
const appx = { brain: null, session: null };
const appxLoad = (k, d) => { try { return JSON.parse(localStorage.getItem("pihub.hub." + k)) || d; } catch (e) { return d; } };
const appxSave = (k, v) => { try { localStorage.setItem("pihub.hub." + k, JSON.stringify(v)); } catch (e) {} };
const appxDay = (t) => { const d = new Date(t || Date.now()); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const APPX_PRIVATE = new Set(["logins"]);                       // never read, saved or sent anywhere

function appxUse(id) { const all = appxLoad("appUse", {}); return all[id] || { n: 0, ms: 0, days: [] }; }
function appxBump(id, change) { const all = appxLoad("appUse", {}); const u = all[id] || { n: 0, ms: 0, days: [] }; change(u); u.days = [...new Set(u.days)].sort().slice(-70); all[id] = u; appxSave("appUse", all); return u; }
function appxStreak(days) { const have = new Set(days); let n = 0, t = Date.now(); if (!have.has(appxDay(t))) t -= 864e5; while (have.has(appxDay(t))) { n++; t -= 864e5; } return n; }

/* Today's three: the same three for the whole day, one useful, one calm, one for fun */
function appxQuests() {
  const day = appxDay(), seed = [...day].reduce((a, ch) => (a * 31 + ch.charCodeAt(0)) >>> 0, 7);
  const cat = (id) => (typeof APP_CATEGORY !== "undefined" && APP_CATEGORY.get(id)) || "";
  const pool = (names) => APPS.filter((a) => names.includes(cat(a[0])) && !APPX_PRIVATE.has(a[0]));
  const pick = (list, salt) => (list.length ? list[(seed + salt * 7919) % list.length] : null);
  const three = [pick(pool(["Learning", "Projects"]), 1), pick(pool(["Focus & Wellness", "Everyday Tools"]), 2), pick(pool(["Creativity", "Games"]), 3)].filter(Boolean);
  let q = appxLoad("appQuests", {}); if (q.day !== day) { q = { day, done: [], streak: q.full === appxDay(Date.now() - 864e5) ? q.streak || 0 : 0, full: q.full }; appxSave("appQuests", q); }
  return { three, q };
}
function appxQuestDone(id) {
  const { three, q } = appxQuests();
  if (!three.some((a) => a[0] === id) || q.done.includes(id)) return;
  q.done.push(id);
  if (q.done.length === three.length) { q.streak = (q.streak || 0) + 1; q.full = q.day; toast(`Today's three done. ${q.streak} day${q.streak === 1 ? "" : "s"} in a row.`, "good"); }
  else toast(`Today's three: ${q.done.length} of ${three.length} done.`, "good");
  appxSave("appQuests", q);
}

function appxSnapshot(body, max) {
  return [...body.children].filter((n) => !n.classList.contains("app-companion")).map((n) => n.innerText || n.textContent || "").join("\n").split("\n").map((l) => l.trim()).filter(Boolean).join("\n").slice(0, max);
}
async function appxBrain() { if (!appx.brain) { try { appx.brain = (await api("/api/lookout")).brain; } catch (e) { appx.brain = { ready: false, local: false }; } setTimeout(() => (appx.brain = null), 120000); } return appx.brain; }

function appxEnhance(panel) {
  panel.dataset.x = "1";
  const body = panel.parentElement, id = panel.dataset.app || panel["data-app"], app = APPS.find((a) => a[0] === id);
  if (!app) return;
  const title = app[1], category = (typeof APP_CATEGORY !== "undefined" && APP_CATEGORY.get(id)) || "", secret = APPX_PRIVATE.has(id);
  const actions = panel.querySelector(".app-companion-actions"), old = [...actions.children], focusBtn = old[old.length - 1];
  const box = h("div", { className: "appx-panel", hidden: true });
  let open = "";
  const show = (name, paint) => { if (open === name) { open = ""; box.hidden = true; return; } open = name; box.hidden = false; fill(box, paint()); const f = box.querySelector("input, select, button"); if (f) f.focus(); };
  const shut = () => { open = ""; box.hidden = true; };
  const chip = (text, fn, cls) => h("button", { type: "button", className: "btn sm" + (cls ? " " + cls : ""), textContent: text, onclick: fn });

  /* ---- use: counted in this browser only ---- */
  const use = appxBump(id, (u) => { u.n++; u.last = Date.now(); u.days.push(appxDay()); });
  const started = Date.now(); let nudged = {}, counted = 0;
  clearInterval(appx.session);
  appx.session = setInterval(() => {
    if (!panel.isConnected || !$("sheet").classList.contains("on")) return clearInterval(appx.session);
    if (document.hidden) return;
    const mins = (Date.now() - started) / 60000;
    appxBump(id, (u) => { u.ms += 15000; });
    if (mins >= 0.3 && !counted) { counted = 1; api("/api/patterns/seen", { kind: "open", key: "app/" + title }).catch(() => null); }
    if (mins >= 2 && !nudged.quest) { nudged.quest = 1; appxQuestDone(id); }
    if (category === "Games" && mins >= 20 && !nudged.play) { nudged.play = 1; api("/api/assistant/morning").then((m) => toast(`20 minutes of ${title}. ${m.first && m.first.text ? m.first.text : ""}`.trim(), "", 9000)).catch(() => toast(`20 minutes of ${title}.`, "", 6000)); }
    if (category !== "Games" && mins >= 45 && !nudged.rest) { nudged.rest = 1; toast(`45 minutes in ${title}. Stand up and look out a window for a minute.`, "", 9000); }
  }, 15000);

  /* ---- Ask ---- */
  const askPanel = () => {
    const input = h("input", { className: "field", type: "text", placeholder: `Ask about ${title}`, autocomplete: "off", ariaLabel: `Ask the assistant about ${title}` });
    const note = h("div", { className: "muted small" });
    const send = async (q) => {
      q = String(q || "").trim(); if (!q) return input.focus();
      const b = await appxBrain();
      if (!b.ready) return toast("Ask needs a brain. Pick one under Brain in the assistant.", "bad");
      const mayShow = b.local || category !== "Projects";            // project apps can show office work, which never goes to an online brain
      const snap = mayShow ? appxSnapshot(body, 1500) : "";
      shut();
      assistantPillAsk(`I'm in the ${title} app on the hub.${snap ? `\nOn its screen right now:\n${snap}\n` : ""}\n${q}`);
    };
    appxBrain().then((b) => { note.textContent = !b.ready ? "No brain is set up yet." : b.local || category !== "Projects" ? "What's on this app's screen is sent along with your question." : "Only your question is sent: this app can show office work, and your brain is online."; });
    return [h("div", { className: "row nowrap" }, h("span", { className: "grow" }, input), chip("Ask", () => send(input.value), "main")),
      h("div", { className: "row" }, ["Explain what I'm looking at", "What should I do next here?", "Quiz me on this", "Show me something this app can do"].map((t) => chip(t, () => send(t)))), note, (input.onkeydown = (e) => { if (e.key === "Enter") send(input.value); }, null)];
  };

  /* ---- To notes ---- */
  const notesPanel = () => {
    const where = h("select", { className: "field", ariaLabel: "Which class or project" }, h("option", { value: "General", textContent: "General" }));
    api("/api/projects").then((d) => fill(where, ["General", ...(d.projects || []).filter((n) => n !== "General")].map((n) => h("option", { value: n, textContent: n })))).catch(() => null);
    const label = h("input", { className: "field", type: "text", placeholder: "A line about it (optional)", maxLength: 100, ariaLabel: "A line about this note" });
    const save = chip("Save as a note", async (b) => {
      const snap = appxSnapshot(body, 6000); if (!snap) return toast("There's nothing on this screen to save yet", "");
      b.disabled = true;
      try { await api("/api/notes", { project: where.value, text: `${label.value.trim() || title}\nFrom the ${title} app, ${new Date().toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}\n\n${snap}` }); toast(`Saved to your ${where.value} notes`, "good"); shut(); }
      catch (e) { toast(e.message, "bad"); b.disabled = false; }
    }, "main");
    return [h("div", { className: "row nowrap" }, h("span", { className: "grow" }, where), h("span", { className: "grow" }, label), save), h("div", { className: "muted small", textContent: "Saves the words on this app's screen into that class or project, where search and the assistant can find them." })];
  };

  /* ---- Remind me ---- */
  const remindPanel = () => {
    const set = async (when, words) => { try { await api("/api/assistant/reminder", { act: "add", text: `Come back to ${title}`, when }); toast(`I'll remind you ${words}`, "good"); if (typeof readReminders === "function") readReminders(); shut(); } catch (e) { toast(e.message, "bad"); } };
    const late = new Date().getHours() >= 19;
    const own = h("input", { className: "field", type: "text", placeholder: "Or say when: friday at 4pm", autocomplete: "off", ariaLabel: "When to remind you" });
    own.onkeydown = (e) => { if (e.key === "Enter" && own.value.trim()) set(own.value.trim(), own.value.trim()); };
    return [h("div", { className: "row" }, chip("In 1 hour", () => set("in 1 hour", "in an hour")), chip(late ? "Tomorrow at 7pm" : "Tonight at 7", () => set(late ? "tomorrow at 7pm" : "today at 7pm", late ? "tomorrow at 7" : "tonight at 7")), chip("Tomorrow at 4", () => set("tomorrow at 4pm", "tomorrow at 4")), h("span", { className: "grow" }, own))];
  };

  /* ---- More: the older buttons, your use of this app, and Today's three ---- */
  const morePanel = () => {
    const u = appxUse(id), have = new Set(u.days), streak = appxStreak(u.days), mins = Math.round(u.ms / 60000);
    const dots = h("div", { className: "appx-heat", role: "img", ariaLabel: `Days you used ${title} in the last five weeks: ${[...have].filter((d) => d >= appxDay(Date.now() - 34 * 864e5)).length} of 35` },
      Array.from({ length: 35 }, (_, i) => { const d = appxDay(Date.now() - (34 - i) * 864e5); return h("i", { className: have.has(d) ? "on" : "", title: d }); }));
    const { three, q } = appxQuests();
    const quests = h("div", { className: "row" }, three.map((a) => { const done = q.done.includes(a[0]); const b = chip((done ? "Done: " : "") + a[1], () => { if (a[0] !== id) a[5](); }, done ? "appx-done" : ""); if (a[0] === id && !done) b.title = "Stay two minutes to finish this one"; return b; }));
    const moved = h("div", { className: "row" }, old.slice(0, -1));
    return [moved, h("div", { className: "appx-two" },
      h("div", { className: "col" }, h("b", { textContent: `Your ${title}` }), h("div", { className: "muted", textContent: `Opened ${u.n} time${u.n === 1 ? "" : "s"}` + (mins ? `, about ${mins < 90 ? mins + " minutes" : Math.round(mins / 6) / 10 + " hours"} in all` : "") + (streak > 1 ? `. ${streak} days in a row.` : ".") }), dots, h("span", { className: "muted small", textContent: "The last five weeks. Counted in this browser only." })),
      h("div", { className: "col" }, h("b", { textContent: "Today's three" }), h("div", { className: "muted", textContent: `Two minutes in each. ${q.done.length} of ${three.length} done` + (q.streak ? `, ${q.streak} full day${q.streak === 1 ? "" : "s"} in a row.` : ".") }), quests))];
  };

  old.slice(0, -1).forEach((b) => b.remove());                    // they live under More now
  const mk = (text, name, paint, cls) => { const b = chip(text, () => show(name, paint), cls); return b; };
  actions.prepend(...[secret ? null : mk("Ask", "ask", askPanel, "main"), secret ? null : mk("To notes", "notes", notesPanel), mk("Remind me", "remind", remindPanel), mk("More", "more", morePanel)].filter(Boolean));
  if (focusBtn) actions.append(focusBtn);
  actions.after(box);
}
{
  const sheetBody = $("sheetBody");
  const scan = () => { const p = sheetBody.querySelector(".app-companion:not([data-x])"); if (p && (p.dataset.app || p["data-app"])) { try { appxEnhance(p); } catch (e) { console.error("app extras", e); } } };
  new MutationObserver(scan).observe(sheetBody, { childList: true });
}
