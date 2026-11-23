/* Pi Hub - T3 Code in the Coding realm: see the threads in T3 Code on your PC, read what they said, send a message,
   start a new thread, or stop one. Goes through the PC hub (hub/t3code.py). Nothing is sent until you tap Send twice.
   Loaded after hub-x.js. */
const T3 = "T3 Code";
const T3_STATE = { running: ["Working", "acc"], completed: ["Done", "ok"], error: ["Hit an error", "bad"], interrupted: ["Stopped", ""], idle: ["Idle", ""] };
const t3 = (path, body) => api("/api/code/t3" + path, body);

function t3Connect(st, done) {
  const link = h("input", { className: "field grow", placeholder: "Paste the pairing link: http://127.0.0.1:3773/pair#token=…", autocomplete: "off", inputMode: "url" });
  const go = btn("Connect", "main", async () => { if (!link.value.trim()) return toast("Paste the link first", "bad"); await t3("/pair", { link: link.value.trim() }); toast("Connected to T3 Code", "good"); done(); });
  link.onkeydown = (e) => { if (e.key === "Enter") go.click(); };
  return h("div", { className: "card accent setup" }, h("h2", { textContent: st.expired ? "The connection to T3 Code ran out" : "Connect T3 Code" }),
    h("div", { className: "muted", textContent: "T3 Code hands out a one-time link for this. You make it once, on the PC:" }),
    h("ol", { className: "steps" }, h("li", { textContent: "In T3 Code, open Settings and find Authorized clients." }), h("li", { textContent: "Press Create link, then copy the link it shows." }), h("li", { textContent: "Paste it here and press Connect." })),
    h("div", { className: "row nowrap" }, link, go),
    h("div", { className: "muted small", textContent: "The hub can then read your threads and send them messages. It can't open a terminal or change T3 Code's settings, and you can cut it off any time under Authorized clients." }));
}

const codingBeforeT3 = VIEWS.coding;
VIEWS.coding = async (r, show) => {
  const live = here();
  if (r[1] !== T3) {
    if (r.length !== 1) return codingBeforeT3(r, show);
    // the Coding front page gets a T3 Code strip under the banner
    const strip = h("button", { type: "button", className: "card pick t3strip", onclick: () => go("coding", T3) }, h("b", { textContent: "T3 Code" }), h("span", { className: "muted", textContent: "…" }), h("span", { className: "tag acc", textContent: "Open" }));
    t3("").then((d) => { strip.children[1].textContent = !d.paired ? (d.expired ? "The connection ran out. Tap to pair again." : "Not connected yet. Tap to connect it.") :
      `${d.threads.filter((t) => t.state === "running").length} working · ${d.threads.length} threads in ${d.projects.length} project${d.projects.length === 1 ? "" : "s"}`; }).catch((e) => { strip.children[1].textContent = e.message; });
    const place = () => { if (!live() || strip.isConnected) return; const view = $("view"), hero = view.querySelector(".hero"); if (hero) hero.after(strip); else view.prepend(strip); };
    const out = codingBeforeT3(r, show);
    [0, 300, 1200, 3000].forEach((ms) => setTimeout(place, ms));            // the page under it repaints as its data arrives
    return out;
  }

  setTabs(T3, [["threads", "Threads"], ["new", "New thread"], ["connect", "Connection"]], r[2] === "new" || r[2] === "connect" ? r[2] : "threads", ["coding", T3]);
  let d;
  try { d = await t3(""); } catch (e) { if (live()) show(pcOff(e)); return; }
  if (!live()) return;
  const page = !d.paired ? "connect" : r[2] === "new" || r[2] === "connect" ? r[2] : "threads";

  if (page === "connect") {
    if (!d.paired) return show(t3Connect(d, () => go("coding", T3)));
    return show(h("div", { className: "card" }, h("h2", { textContent: "Connected to T3 Code" }), h("div", { className: "muted", textContent: `On ${d.base}. It can read threads and send messages${d.days_left != null ? `, for about ${Math.max(1, Math.round(d.days_left))} more day${Math.round(d.days_left) === 1 ? "" : "s"}` : ""}.` }),
      h("div", { className: "row" }, btn("Disconnect", "sm ghost", async (b) => { if (!b.dataset.sure) { b.dataset.sure = "1"; b.textContent = "Tap again to disconnect"; return; } await t3("/pair", { unpair: true }); toast("Disconnected", "good"); go("coding", T3); }))),
      h("div", { className: "muted small", textContent: "To cut it off from the other side, open T3 Code > Settings > Authorized clients and revoke Pi Hub." }));
  }

  const sendBox = (label, onSend) => { const text = h("textarea", { className: "field", rows: 3, placeholder: "What should it do? e.g. run the tests and fix what fails", maxLength: 20000 });
    const b = btn(label, "main", async (x) => { const t = text.value.trim(); if (!t) return toast("Type what you want it to do first", "bad");
      if (!x.dataset.sure) { x.dataset.sure = "1"; x.textContent = "Tap again to send it to T3 Code"; setTimeout(() => { delete x.dataset.sure; x.textContent = label; }, 6000); return; }
      delete x.dataset.sure; x.textContent = label; await onSend(t); text.value = ""; });
    return h("div", { className: "col", style: "gap:8px;flex:none" }, text, h("div", { className: "row" }, b, h("span", { className: "muted small", textContent: "It runs on your PC with that thread's own model and permissions." }))); };

  if (page === "new") {
    if (!d.projects.length) return show(empty("No projects in T3 Code", "Add a project in T3 Code on the PC first."));
    const pick = h("select", { className: "field" }, d.projects.map((p) => new Option(p.title, p.id)));
    return show(h("div", { className: "card" }, lab("Project"), pick, lab("First message"), sendBox("Start the thread", async (t) => { const out = await t3("/send", { project: pick.value, text: t }); toast("Started in T3 Code", "good"); go("coding", T3, out.thread); })));
  }

  const list = scroll(), detail = h("div", { className: "col t3detail" }), sel = { id: r[2] && r[2] !== "threads" ? r[2] : (d.threads[0] || {}).id };
  show(cols("400px 1fr", col(list), col(detail)));
  const paintList = (threads) => fill(list, threads.length ? threads.map((t) => h("button", { type: "button", className: "line t3line" + (t.id === sel.id ? " on" : ""), onclick: () => { sel.id = t.id; paintList(threads); openThread(); } },
    h("div", { className: "t" }, h("b", { textContent: t.title }), h("span", { textContent: [t.project_title, t.branch, ago(t.updated)].filter(Boolean).join(" · ") })), tag(T3_STATE[t.state][0], T3_STATE[t.state][1])))
    : empty("No threads yet", "Start one from the New thread tab."));
  async function openThread() {
    if (!sel.id) return fill(detail, empty("Pick a thread", "Its last messages show here."));
    let t; try { t = await t3("/threads/" + encodeURIComponent(sel.id)); } catch (e) { return fill(detail, pcOff(e)); }
    if (!live() || t.id !== sel.id) return;
    const log = h("div", { className: "scroll t3log" }, t.messages.length ? t.messages.map((m) => h("div", { className: "msg " + (m.role === "user" ? "me" : "them"), textContent: m.text + (m.streaming ? " …" : "") })) : empty("Nothing said yet", ""));
    const busy = t.state === "running";
    fill(detail, h("div", { className: "row nowrap needhead" }, h("h1", { className: "sm grow", textContent: t.title || "Thread" }), tag(T3_STATE[t.state][0], T3_STATE[t.state][1]),
        busy ? btn("Stop", "sm", async () => { await t3("/send", { thread: t.id, stop: true }); toast("Asked it to stop", "good"); refresh(); }) : null),
      log, busy ? h("div", { className: "muted", textContent: "It's working. You can send the next message when it finishes." }) : sendBox("Send", async (text) => { await t3("/send", { thread: t.id, text }); toast("Sent to T3 Code", "good"); refresh(); }));
    log.scrollTop = log.scrollHeight;
  }
  const refresh = async () => { try { d = await t3(""); } catch (e) { return; } if (!live()) return; paintList(d.threads); const typing = document.activeElement && document.activeElement.closest && document.activeElement.closest(".t3detail"); if (!typing || d.threads.some((x) => x.id === sel.id && x.state === "running")) openThread(); };
  paintList(d.threads); await openThread();
  every(5000, refresh);
};
if (typeof APPS !== "undefined") APPS.push(["t3", "T3 Code", "See and steer your coding threads", "#8fa8f7", '<path d="M4 6h16v12H4zM8 10l3 2-3 2M13 14h3"/>', () => go("coding", T3)]);

if (route[0] === "coding") render();          // the app drew its first screen before this file loaded
