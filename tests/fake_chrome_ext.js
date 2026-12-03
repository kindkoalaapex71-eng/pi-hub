// Fake-Chrome check for the Relay extension 0.4.1 (background.js): request ids, cancel, deadline, and the tab tools.
// No browser: background.js runs in a Node vm with a stand-in chrome.* API and WebSocket.
// Run from pi-hub/:  node tests/fake_chrome_ext.js      (prints "ok N checks" or throws)

"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

function makeChrome() {
  const storage = {};
  let nextGroup = 100;
  const st = {
    tabs: [
      { id: 1, url: "https://github.com/hari/tars", title: "TARS", groupId: -1, windowId: 1, pinned: false, active: false },
      { id: 2, url: "https://docs.google.com/document/d/1", title: "Essay", groupId: -1, windowId: 1, pinned: false, active: true },
      { id: 3, url: "chrome://settings", title: "Settings", groupId: -1, windowId: 1, pinned: false, active: false },
      { id: 4, url: "https://mail.google.com/", title: "Mail", groupId: -1, windowId: 1, pinned: true, active: false },
      { id: 5, url: "https://news.example.com/", title: "Mine", groupId: 7, windowId: 1, pinned: false, active: false },
    ],
    groups: [{ id: 7, title: "My own group", color: "red", windowId: 1 }],
    discarded: [], removed: [], sentToTab: [],
  };
  const ev = () => ({ addListener() {} });
  const chrome = {
    storage: { local: { async get(k) { return { [k]: storage[k] }; }, async set(o) { Object.assign(storage, o); } }, onChanged: ev() },
    runtime: { getManifest: () => ({ version: "0.4.1" }), onStartup: ev(), onInstalled: ev(), onMessage: ev() },
    alarms: { create() {}, onAlarm: ev() },
    windows: { async update() {}, async getLastFocused() { return { id: 1 }; }, async getAll() { return [{ id: 1 }]; }, async create() { return { id: 2, tabs: [] }; } },
    scripting: { async executeScript() {} },
    tabs: {
      onCreated: ev(), onRemoved: ev(), onUpdated: ev(), onReplaced: ev(), onActivated: ev(),
      async query(q) { return st.tabs.filter((t) => (q.groupId == null || t.groupId === q.groupId)); },
      async get(id) { const t = st.tabs.find((x) => x.id === id); if (!t) throw new Error("No tab"); return t; },
      async update(id, p) { const t = await this.get(id); if (p.active) { st.tabs.forEach((x) => (x.active = false)); t.active = true; } return t; },
      async group(o) { const gid = o.groupId || nextGroup++; if (!o.groupId) st.groups.push({ id: gid, title: "", color: "grey", windowId: (o.createProperties || {}).windowId }); o.tabIds.forEach((id) => (st.tabs.find((t) => t.id === id).groupId = gid)); return gid; },
      async discard(id) { const t = await this.get(id); t.discarded = true; st.discarded.push(id); return t; },
      async remove(ids) { [].concat(ids).forEach((id) => st.removed.push(id)); st.tabs = st.tabs.filter((t) => ![].concat(ids).includes(t.id)); },
      async sendMessage(id, msg) { st.sentToTab.push([id, msg]); return { ok: true, submitted: "button", confirmed: st.confirm !== false }; },
      async create(p) { const t = { id: 50 + st.tabs.length, url: p.url, title: "", groupId: -1, windowId: p.windowId || 1 }; st.tabs.push(t); return t; },
      async move(id) { return this.get(id); },
    },
    tabGroups: {
      async query() { return st.groups; },
      async update(id, p) { Object.assign(st.groups.find((g) => g.id === id), p); },
    },
    cookies: { async get() { return null; } },
  };
  return { chrome, st, storage };
}

class FakeWS {
  constructor(url) { this.url = url; this.readyState = FakeWS.OPEN; this.sent = []; FakeWS.last = this; setTimeout(() => this.onopen && this.onopen(), 0); }
  send(s) { this.sent.push(JSON.parse(s)); }
  close() { this.readyState = 3; }
}
FakeWS.OPEN = 1; FakeWS.CONNECTING = 0;

async function main() {
  const { chrome, st, storage } = makeChrome();
  storage.token = "t"; storage.profile = "main";
  storage.regs = [{ name: "claude", tabId: 2, url: "https://docs.google.com/document/d/1" }];
  const ctx = vm.createContext({ chrome, WebSocket: FakeWS, console, setTimeout, clearTimeout, setInterval: () => 0, clearInterval() {}, URL, Date, fetch: async () => { throw new Error("no net"); } });
  ctx.self = ctx;
  ctx.importScripts = (f) => vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "extension", f), "utf8"), ctx, { filename: f });   // 0.5.0 loads decide.js
  vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "extension", "background.js"), "utf8"), ctx, { filename: "background.js" });
  await new Promise((r) => setTimeout(r, 20));
  const ws = FakeWS.last;
  assert(ws, "connected");
  const cmd = async (m) => { const before = ws.sent.length; await ws.onmessage({ data: JSON.stringify({ type: "cmd", id: "c" + Math.random(), ...m }) }); return ws.sent.slice(before).find((x) => x.type === "result"); };
  let n = 0; const check = (c, msg) => { assert(c, msg); n++; };

  // request ids: echoed back, cancelled ones refused, expired ones refused, confirmation passed through
  let r = await cmd({ action: "send", tab: "claude", text: "hello", submit: true, req: "r1", deadline: Date.now() + 30000 });
  check(r.ok && r.req === "r1" && r.confirmed === true, "send echoes req and confirmation");
  st.confirm = false;
  r = await cmd({ action: "send", tab: "claude", text: "hello", submit: true, req: "r1b", deadline: Date.now() + 30000 });
  check(r.ok && r.confirmed === false, "an unconfirmed submit is reported as such");
  st.confirm = true;
  await ws.onmessage({ data: JSON.stringify({ type: "cancel", req: "r2" }) });
  const typedBefore = st.sentToTab.length;
  r = await cmd({ action: "send", tab: "claude", text: "x", submit: true, req: "r2" });
  check(!r.ok && /cancelled/.test(r.error) && st.sentToTab.length === typedBefore, "a cancelled request is never typed");
  r = await cmd({ action: "send", tab: "claude", text: "x", submit: true, req: "r3", deadline: Date.now() - 1 });
  check(!r.ok && /too late/.test(r.error) && st.sentToTab.length === typedBefore, "an expired request is never typed");
  r = await cmd({ action: "grab", tab: "claude", req: "r4" });
  check(r.req === "r4", "grab echoes req");

  // tab tools
  r = await cmd({ action: "list_tabs" });
  check(r.ok && r.tabs.map((t) => t.id).join() === "1,2,4,5", "only web tabs listed");
  check(Object.keys(r.tabs[0]).sort().join() === "active,asleep,group,host,id,ours,pinned,title,url", "title and address only");
  r = await cmd({ action: "focus_tab", tabId: 3 });
  check(!r.ok, "chrome:// can't be focused");
  r = await cmd({ action: "group_tabs", groups: [{ title: "PiHub · Code", color: "orange", tabIds: [1, 3, 4, 5] }] });
  check(r.ok && r.grouped === 1 && r.skipped === 3, "pinned, non-web and your own group's tabs are left alone");
  const g = st.groups.find((x) => x.title === "PiHub · Code");
  check(g && g.color === "orange" && st.tabs.find((t) => t.id === 1).groupId === g.id, "grouped under the PiHub title");
  st.tabs.find((t) => t.id === 2).groupId = g.id;              // the active tab joins it too
  r = await cmd({ action: "sleep_group", title: "Code" });
  check(r.slept === 1 && r.awake === 1 && st.discarded.join() === "1", "sleep discards, the active tab stays awake");
  r = await cmd({ action: "lock_group", title: "Code", locked: true });
  check(r.locked === true, "locked");
  r = await cmd({ action: "list_groups" });
  check(r.groups[0].locked === true && r.groups[0].asleep === 1, "list shows locked and asleep");
  r = await cmd({ action: "close_group", title: "Code" });
  check(r.ok && r.tabs === 0 && r.locked === 1 && st.removed.length === 0, "a locked group is never closed");
  r = await cmd({ action: "group_pages", title: "Code" });
  check(r.pages.length === 2 && r.pages.every((p) => /^https:/.test(p.url)), "group pages for a session");
  await cmd({ action: "lock_group", title: "Code", locked: false });
  r = await cmd({ action: "close_group", title: "Code" });
  check(r.tabs === 2 && st.removed.length === 2, "unlocked: it closes");
  check(st.sentToTab.every(([, m]) => m.action !== "send" || m.text !== "x"), "nothing typed by the tab tools");
  console.log(`ok ${n} checks`);
}
main().catch((e) => { console.error(e); process.exit(1); });
