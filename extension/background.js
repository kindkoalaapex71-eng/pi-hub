// Research Hub Relay - background service worker (0.5.0).
// Keeps a WebSocket open to the hub on this PC and carries out its commands
// (grab the latest reply from a registered tab, or type text into one).
// 0.5.0: Coco's bubble (bubble.js) offers to connect pages you visit a lot to the Pi Hub, and keeps you signed in.
importScripts("decide.js");

const DEFAULT_HUB = "ws://127.0.0.1:8794";
let ws = null;
let pingTimer = null;
// 0.4.1: request ids the hub has cancelled or replaced. A send carrying one of these is refused, never typed.
const cancelledReqs = new Map();
function noteCancelled(req) {
  if (!req) return;
  cancelledReqs.set(String(req), Date.now());
  while (cancelledReqs.size > 500) cancelledReqs.delete(cancelledReqs.keys().next().value);
}

const store = {
  async get(key, fallback) { return (await chrome.storage.local.get(key))[key] ?? fallback; },
  set(obj) { return chrome.storage.local.set(obj); },
};

const originOf = (url) => { try { return new URL(url).origin; } catch (e) { return ""; } };
const hostOf = (url) => { try { return new URL(url).host; } catch (e) { return ""; } };

// ---------- registered tabs ----------

async function getRegs() { return store.get("regs", []); }

async function findOpenTab(reg) {
  if (reg.tabId != null) {
    try {
      const t = await chrome.tabs.get(reg.tabId);
      if (t && originOf(t.url) === originOf(reg.url)) return t;
    } catch (e) { /* tab is gone */ }
  }
  const tabs = await chrome.tabs.query({});
  return tabs.find((t) => t.url === reg.url) || null;
}

async function resolveTab(name) {
  const regs = await getRegs();
  const reg = regs.find((r) => r.name === name);
  if (!reg) throw new Error(`No tab is registered as "${name}" in this Chrome profile`);
  const tab = await findOpenTab(reg);
  if (!tab) throw new Error(`The tab "${name}" is not open in this Chrome profile`);
  if (reg.tabId !== tab.id || reg.url !== tab.url) {
    reg.tabId = tab.id; reg.url = tab.url;
    await store.set({ regs });
  }
  return tab;
}

async function pushTabs() {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;
  const regs = await getRegs();
  const tabs = [];
  for (const reg of regs) {
    const open = await findOpenTab(reg);
    tabs.push({ name: reg.name, host: hostOf(reg.url), open: !!open });
  }
  // Also tell the hub which other web tabs are open here, so they can be connected from the
  // Connect page with one tap (only the title and site are sent, never the page contents).
  const taken = new Set(regs.map((r) => r.tabId));
  const open = (await chrome.tabs.query({}))
    .filter((t) => /^https?:/.test(t.url || "") && !taken.has(t.id) && !regs.some((r) => r.url === t.url))
    .slice(0, 60).map((t) => ({ id: t.id, title: (t.title || "").slice(0, 80), host: hostOf(t.url) }));
  ws.send(JSON.stringify({ type: "tabs", tabs, open, version: chrome.runtime.getManifest().version }));
}

async function registerTab(tabId, name) {
  name = (name || "").trim();
  if (!name) throw new Error("Give the chat a name first");
  if (name.includes("/")) throw new Error("The name can't contain a /");
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (!tab || !/^https?:/.test(tab.url || "")) throw new Error("That tab isn't open any more");
  let regs = await getRegs();
  regs = regs.filter((r) => r.name !== name && r.tabId !== tab.id);
  regs.push({ name, url: tab.url, tabId: tab.id });
  await store.set({ regs });
}

chrome.tabs.onCreated.addListener(() => pushTabs());
chrome.tabs.onUpdated.addListener(async (tabId, change) => {
  if (!change.url) { if (change.title || change.status === "complete") pushTabs(); return; }
  const regs = await getRegs();
  const reg = regs.find((r) => r.tabId === tabId);
  // Follow a registered tab when its chat URL changes on the same site.
  if (reg && originOf(change.url) === originOf(reg.url)) { reg.url = change.url; await store.set({ regs }); }
  pushTabs();
});
chrome.tabs.onRemoved.addListener(() => pushTabs());

// ---------- talking to a page ----------

async function callTab(tab, msg) {
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["content.js"] });
  const all = await store.get("selectors", {});
  const selectors = all[originOf(tab.url)] || {};
  const res = await chrome.tabs.sendMessage(tab.id, { ...msg, selectors });
  if (!res) throw new Error("The page did not respond");
  if (!res.ok) throw new Error(res.error || "The page reported an error");
  return res;
}

// ---------- reading a school page (reading never clicks, types or submits anything) ----------
// The hub asks for one address at a time, and only when you tap Check on the Pi. The page is fetched with the
// sign-in this Chrome profile already has, so no school password or key is ever stored anywhere.

const READ_CAP = 900000;
function readable(url) {
  let u;
  try { u = new URL(url); } catch (e) { throw new Error("That isn't a web address"); }
  const local = u.hostname === "127.0.0.1" || u.hostname === "localhost";
  if (u.protocol !== "https:" && !(local && u.protocol === "http:")) throw new Error("Only https pages can be read");
  return u.href;
}

async function readUrl(url) {
  const res = await fetch(readable(url), { method: "GET", credentials: "include", redirect: "follow", headers: { Accept: "application/json, text/html;q=0.9, text/plain;q=0.8, */*;q=0.5" } });
  const body = await res.text();
  return { status: res.status, url: res.url, ctype: res.headers.get("content-type") || "", link: res.headers.get("link") || "",
    name: res.headers.get("content-disposition") || "", body: body.slice(0, READ_CAP), cut: body.length > READ_CAP };
}

// ---------- turning in one Canvas assignment ----------
// Only runs when the hub sends "canvas_submit", which only happens after you pressed Submit twice on the touchscreen
// or a time you scheduled arrived. It can reach exactly one kind of address (a Canvas assignment's own submit
// route) and send exactly two kinds of work (typed text or a link). It uses the sign-in Chrome already has.
const CANVAS_SUBMIT = /^\/api\/v1\/courses\/\d+\/assignments\/\d+\/submissions$/;
async function canvasSubmit(cmd) {
  const u = new URL(readable(cmd.url));
  const local = u.hostname === "127.0.0.1" || u.hostname === "localhost";
  if (!CANVAS_SUBMIT.test(u.pathname) || u.search || u.hash || !(local || u.hostname.endsWith(".instructure.com"))) throw new Error("That isn't a Canvas assignment");
  if (cmd.kind !== "online_text_entry" && cmd.kind !== "online_url") throw new Error("Only typed text or a link can be turned in from the hub");
  const work = String(cmd.body || "");
  if (!work.trim()) throw new Error("There is nothing to turn in");
  const form = new URLSearchParams();
  form.set("submission[submission_type]", cmd.kind);
  form.set(cmd.kind === "online_url" ? "submission[url]" : "submission[body]", work);
  const headers = { Accept: "application/json", "Content-Type": "application/x-www-form-urlencoded" };
  try { const ck = await chrome.cookies.get({ url: u.origin, name: "_csrf_token" }); if (ck && ck.value) headers["X-CSRF-Token"] = decodeURIComponent(ck.value); } catch (e) {}   // Canvas wants its own page token back
  const res = await fetch(u.href, { method: "POST", credentials: "include", redirect: "follow", headers, body: form });
  return { status: res.status, url: res.url, ctype: res.headers.get("content-type") || "", body: (await res.text()).slice(0, 20000) };
}

// For pages that draw themselves with script: open it in a background tab, wait, copy the words and links, close it.
async function readTab(url) {
  const tab = await chrome.tabs.create({ url: readable(url), active: false });
  try {
    for (let i = 0; i < 40; i++) {
      await new Promise((r) => setTimeout(r, 500));
      if ((await chrome.tabs.get(tab.id)).status === "complete") break;
    }
    await new Promise((r) => setTimeout(r, 2500));
    const [shot] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: () => ({
      title: document.title, url: location.href, text: (document.body ? document.body.innerText : "").slice(0, 300000),
      links: [...document.links].slice(0, 500).map((a) => [(a.innerText || a.title || "").trim().slice(0, 120), a.href]) }) });
    return { status: 200, ctype: "tab", ...shot.result };
  } finally { try { await chrome.tabs.remove(tab.id); } catch (e) {} }
}

const SCHOOLISH = /(\.instructure\.com$)|(^docs\.google\.com$)|(^sites\.google\.com$)|(^classroom\.google\.com$)|(^drive\.google\.com$)/;
async function schoolTabs() {
  const tabs = await chrome.tabs.query({});
  return tabs.filter((t) => /^https:/.test(t.url || "") && SCHOOLISH.test(hostOf(t.url))).slice(0, 30).map((t) => ({ title: (t.title || "").slice(0, 100), url: t.url }));
}

// ---------- task tab groups (0.4.0): open and arrange tabs for a task, nothing else ----------
// "open_group" opens the pages a task needs in one named, coloured tab group in this profile's window. A page that is
// already open (same site and path) is reused instead of opened twice, and a group with the same title is reused too.
// Nothing is ever typed, clicked or sent in these tabs. Only http(s) pages, at most GROUP_MAX of them.
// An item may carry a chat name ({url, name}): that tab is then registered under the name, exactly like the
// popup's Register button, so it becomes a relay target (profile/name) the moment it has loaded.
const GROUP_PREFIX = "PiHub · ";
const GROUP_MAX = 12;
const GROUP_COLORS = ["grey", "blue", "red", "yellow", "green", "pink", "purple", "cyan", "orange"];

function groupUrl(raw) {
  let u;
  try { u = new URL(String(raw || "").trim()); } catch (e) { throw new Error("That isn't a web address"); }
  if (u.protocol !== "https:" && u.protocol !== "http:") throw new Error(`Only http and https pages can be opened (not ${u.protocol})`);
  if (u.username || u.password) throw new Error("Addresses with a sign-in inside them aren't opened");
  return u.href;
}
function samePage(a, b) {
  try {
    const x = new URL(a), y = new URL(b);
    return x.origin === y.origin && x.pathname.replace(/\/+$/, "") === y.pathname.replace(/\/+$/, "");
  } catch (e) { return false; }
}
function groupTitle(t) {
  t = String(t || "").replace(/\s+/g, " ").trim();
  if (t.startsWith(GROUP_PREFIX)) t = t.slice(GROUP_PREFIX.length).trim();
  return GROUP_PREFIX + (t.slice(0, 60) || "Task");
}
async function ourGroups(title) {
  if (!chrome.tabGroups) throw new Error("Reload the Research Hub Relay extension (chrome://extensions, the round arrow) so it can make tab groups");
  return (await chrome.tabGroups.query({})).filter((g) => (g.title || "").startsWith(GROUP_PREFIX) && (title == null || g.title === title));
}
async function groupWindow(group) {
  if (group) return group.windowId;
  try { const w = await chrome.windows.getLastFocused({ windowTypes: ["normal"] }); if (w && w.id != null) return w.id; } catch (e) { /* none focused */ }
  const all = await chrome.windows.getAll({ windowTypes: ["normal"] });
  return all.length ? all[0].id : null;
}
// Registers a tab under a chat name (the same record the popup's Register button writes).
async function claimTab(tab, name, url) {
  const regs = (await getRegs()).filter((r) => r.name !== name);
  regs.push({ name, tabId: tab.id, url: tab.url || url });
  await store.set({ regs });
}

async function openGroup(cmd) {
  const title = groupTitle(cmd.title);
  const color = GROUP_COLORS.includes(cmd.color) ? cmd.color : "blue";
  const refused = [], wanted = [];
  for (const it of Array.isArray(cmd.urls) ? cmd.urls : []) {
    const raw = typeof it === "string" ? it : it && it.url;
    const name = it && typeof it === "object" && it.name ? String(it.name).trim().slice(0, 60) : "";
    try {
      if (name.includes("/")) throw new Error("A chat name can't contain a /");
      const url = groupUrl(raw);
      if (!wanted.some((w) => w.name === name && (name || samePage(w.url, url)))) wanted.push({ url, name });
    } catch (e) { refused.push({ url: String(raw || "").slice(0, 200), why: e.message }); }
  }
  const skipped = wanted.splice(GROUP_MAX).map((w) => w.url);
  if (!wanted.length) throw new Error(refused.length ? "None of those pages can be opened: " + refused[0].why : "There are no pages to open");
  const ours = await ourGroups();
  const group = ours.find((g) => g.title === title) || null;
  const mine = new Set(ours.map((g) => g.id));
  let windowId = await groupWindow(group), blank = null;
  if (windowId == null) {                                   // no Chrome window open in this profile: make one
    const w = await chrome.windows.create({ focused: !!cmd.focus });
    windowId = w.id; blank = (w.tabs && w.tabs[0]) ? w.tabs[0].id : null;
  }
  const all = await chrome.tabs.query({}), regs = await getRegs();
  const takeable = (t) => !t.pinned && (t.groupId == null || t.groupId === -1 || mine.has(t.groupId));   // never pull a tab out of your own groups
  const used = new Set(), tabIds = [], chats = [];
  let opened = 0, reused = 0, left = 0;
  for (const w of wanted) {
    let tab = null, url = w.url;
    if (w.name) {
      const reg = regs.find((r) => r.name === w.name);
      if (reg) {
        tab = await findOpenTab(reg);
        if (tab && used.has(tab.id)) tab = null;
        if (!tab && originOf(reg.url) === originOf(w.url)) url = reg.url;     // reopen the chat it was on
      }
    }
    if (!tab) tab = all.find((t) => !used.has(t.id) && takeable(t) && samePage(t.url || t.pendingUrl || "", url)) || null;
    if (tab) reused++;
    else { tab = await chrome.tabs.create({ url, windowId, active: false }); opened++; }
    used.add(tab.id);
    if (w.name) { await claimTab(tab, w.name, url); chats.push(w.name); }
    if (!takeable(tab)) { left++; continue; }                 // a chat tab already in one of your own groups stays there
    if (tab.windowId !== windowId) { try { const moved = await chrome.tabs.move(tab.id, { windowId, index: -1 }); tab = Array.isArray(moved) ? moved[0] : moved; } catch (e) { /* stays where it is */ } }
    tabIds.push(tab.id);
  }
  if (!tabIds.length) { pushTabs(); return { title, groupId: null, opened, reused, left, refused, skipped, chats }; }
  const groupId = await chrome.tabs.group(group ? { groupId: group.id, tabIds } : { tabIds, createProperties: { windowId } });
  await chrome.tabGroups.update(groupId, { title, color, collapsed: false });
  if (blank != null) { try { await chrome.tabs.remove(blank); } catch (e) { /* already gone */ } }
  if (cmd.focus) {
    try { await chrome.tabs.update(tabIds[0], { active: true }); await chrome.windows.update(windowId, { focused: true }); } catch (e) { /* not fatal */ }
  }
  pushTabs();
  return { title, groupId, opened, reused, left, refused, skipped, chats };
}

async function closeGroup(cmd) {
  const groups = await ourGroups(groupTitle(cmd.title));
  const locked = new Set(await store.get("lockedGroups", []));
  let tabs = 0, kept = 0;
  for (const g of groups) {
    if (cmd.mode === "collapse") { await chrome.tabGroups.update(g.id, { collapsed: true }); continue; }
    if (locked.has(g.title)) { kept++; continue; }           // 0.4.1: a locked group is never closed by Pi Hub
    const ids = (await chrome.tabs.query({ groupId: g.id })).map((t) => t.id);
    if (ids.length) { await chrome.tabs.remove(ids); tabs += ids.length; }
  }
  pushTabs();
  return { groups: groups.length, tabs, locked: kept, mode: cmd.mode === "collapse" ? "collapse" : "close" };
}

async function listGroups() {
  const out = [], locked = new Set(await store.get("lockedGroups", []));
  for (const g of await ourGroups()) {
    const tabs = await chrome.tabs.query({ groupId: g.id });
    out.push({ title: g.title, color: g.color, collapsed: !!g.collapsed, tabs: tabs.length, hosts: [...new Set(tabs.map((t) => hostOf(t.url || t.pendingUrl || "")).filter(Boolean))].slice(0, GROUP_MAX),
      locked: locked.has(g.title), asleep: tabs.filter((t) => t.discarded).length });
  }
  return { groups: out };
}

// ---------- tab tools (0.4.1): rules, sessions, sleep, lock, spotlight ----------
// Only http(s) tabs are ever listed, grouped, slept or focused. Only a tab's title and address leave Chrome.
// Nothing is typed, clicked or sent into any tab here.
const webTab = (t) => /^https?:\/\//.test(t.url || t.pendingUrl || "");

async function listTabs() {
  const groups = new Map();
  if (chrome.tabGroups) for (const g of await chrome.tabGroups.query({})) groups.set(g.id, g.title || "");
  const tabs = (await chrome.tabs.query({})).filter(webTab).slice(0, 300);
  return { tabs: tabs.map((t) => {
    const url = t.url || t.pendingUrl || "", group = t.groupId != null && t.groupId !== -1 ? (groups.get(t.groupId) || "(unnamed group)") : "";
    return { id: t.id, title: (t.title || "").slice(0, 120), url: url.slice(0, 500), host: hostOf(url), group, ours: group.startsWith(GROUP_PREFIX),
      pinned: !!t.pinned, asleep: !!t.discarded, active: !!t.active };
  }) };
}

async function focusTab(cmd) {
  const tab = await chrome.tabs.get(Number(cmd.tabId));
  if (!webTab(tab)) throw new Error("Only web pages can be brought forward");
  await chrome.tabs.update(tab.id, { active: true });
  try { await chrome.windows.update(tab.windowId, { focused: true }); } catch (e) { /* not fatal */ }
  return { tabId: tab.id };
}

// Put given tabs into PiHub groups (rules decided on the Pi). Pinned tabs and tabs in your own groups are left alone.
async function groupTabs(cmd) {
  const ours = await ourGroups();
  const mine = new Set(ours.map((g) => g.id));
  let grouped = 0, skipped = 0;
  const made = [];
  for (const want of (Array.isArray(cmd.groups) ? cmd.groups : []).slice(0, 20)) {
    const title = groupTitle(want.title), color = GROUP_COLORS.includes(want.color) ? want.color : "blue";
    const ids = [];
    let windowId = null;
    for (const id of (Array.isArray(want.tabIds) ? want.tabIds : []).slice(0, 100)) {
      let t; try { t = await chrome.tabs.get(Number(id)); } catch (e) { skipped++; continue; }
      if (!webTab(t) || t.pinned || !(t.groupId == null || t.groupId === -1 || mine.has(t.groupId))) { skipped++; continue; }
      ids.push(t.id); if (windowId == null) windowId = t.windowId;
    }
    if (!ids.length) continue;
    const existing = ours.find((g) => g.title === title);
    const groupId = await chrome.tabs.group(existing ? { groupId: existing.id, tabIds: ids } : { tabIds: ids, createProperties: { windowId } });
    await chrome.tabGroups.update(groupId, { title, color });
    if (!existing) { ours.push({ id: groupId, title }); mine.add(groupId); }
    grouped += ids.length; made.push(title);
  }
  pushTabs();
  return { grouped, skipped, groups: made };
}

async function groupTabsOf(title) {
  const tabs = [];
  for (const g of await ourGroups(groupTitle(title))) tabs.push(...(await chrome.tabs.query({ groupId: g.id })));
  return tabs;
}

// "Sleep": free the memory of a group's tabs without closing them (chrome.tabs.discard). The tab you're on stays awake.
async function sleepGroup(cmd) {
  let slept = 0, awake = 0, already = 0;
  for (const t of await groupTabsOf(cmd.title)) {
    if (t.discarded) { already++; continue; }
    if (t.active || !webTab(t)) { awake++; continue; }
    try { const d = await chrome.tabs.discard(t.id); if (d) slept++; else awake++; } catch (e) { awake++; }
  }
  return { title: groupTitle(cmd.title), slept, awake, already };
}

async function lockGroup(cmd) {
  const title = groupTitle(cmd.title);
  const locked = new Set(await store.get("lockedGroups", []));
  if (cmd.locked === false) locked.delete(title); else locked.add(title);
  await store.set({ lockedGroups: [...locked].slice(-100) });
  return { title, locked: locked.has(title) };
}

async function groupPages(cmd) {
  return { title: groupTitle(cmd.title), pages: (await groupTabsOf(cmd.title)).filter(webTab).slice(0, GROUP_MAX)
    .map((t) => ({ url: (t.url || t.pendingUrl || "").slice(0, 2000), title: (t.title || "").slice(0, 120) })) };
}

async function handleCommand(cmd) {
  if (cmd.action === "open_group") return openGroup(cmd);
  if (cmd.action === "close_group") return closeGroup(cmd);
  if (cmd.action === "list_groups") return listGroups();
  if (cmd.action === "list_tabs") return listTabs();
  if (cmd.action === "focus_tab") return focusTab(cmd);
  if (cmd.action === "group_tabs") return groupTabs(cmd);
  if (cmd.action === "sleep_group") return sleepGroup(cmd);
  if (cmd.action === "lock_group") return lockGroup(cmd);
  if (cmd.action === "group_pages") return groupPages(cmd);
  // Reading for School: no chat tab involved.
  if (cmd.action === "read") return cmd.tab_mode ? readTab(cmd.url) : readUrl(cmd.url);
  if (cmd.action === "canvas_submit") return canvasSubmit(cmd);
  if (cmd.action === "school_tabs") return { tabs: await schoolTabs() };
  if (cmd.action === "signin_refresh") return signinRefresh(cmd.url);       // 0.5.0: sign back in by itself, with a sign-in you saved
  if (cmd.action === "open") {                             // Logins: show a sign-in page. Nothing is typed into it.
    const tab = await chrome.tabs.create({ url: readable(cmd.url), active: true });
    try { await chrome.windows.update(tab.windowId, { focused: true }); } catch (e) { /* not fatal */ }
    return {};
  }
  // Connecting and disconnecting tabs from the hub's Connect page (no popup needed).
  if (cmd.action === "register") { await registerTab(cmd.tabId, cmd.name); await pushTabs(); return {}; }
  if (cmd.action === "unregister") { await store.set({ regs: (await getRegs()).filter((r) => r.name !== cmd.tab) }); await pushTabs(); return {}; }
  const tab = await resolveTab(cmd.tab);
  if (cmd.action === "grab") {
    const res = await callTab(tab, { action: "grab" });
    return { text: res.text, busy: res.busy, ...(typeof res.count === "number" ? { count: res.count } : {}) };
  }
  if (cmd.action === "send") {
    // 0.4.1: a request the hub has given up on (cancelled, retried, or past its deadline) is never typed.
    if (cmd.req && cancelledReqs.has(cmd.req)) throw new Error("That request was cancelled, so nothing was typed");
    if (cmd.deadline && Date.now() > cmd.deadline) throw new Error("That request arrived too late, so nothing was typed");
    // Bring the tab forward first: chat pages accept typed text most reliably when focused.
    await chrome.tabs.update(tab.id, { active: true });
    try { await chrome.windows.update(tab.windowId, { focused: true }); } catch (e) { /* not fatal */ }
    const res = await callTab(tab, { action: "send", text: cmd.text, submit: cmd.submit });
    return { submitted: res.submitted, confirmed: res.confirmed !== false };
  }
  throw new Error(`Unknown action "${cmd.action}"`);
}

// ---------- hub connection ----------

async function connect() {
  if (ws && (ws.readyState === WebSocket.CONNECTING || ws.readyState === WebSocket.OPEN)) return;
  const hubUrl = await store.get("hubUrl", DEFAULT_HUB);
  const token = await store.get("token", "");
  const profile = await store.get("profile", "");
  if (!token || !profile) return;
  const url = `${hubUrl.replace(/\/$/, "")}/ws?profile=${encodeURIComponent(profile)}&token=${encodeURIComponent(token)}`;
  let sock;
  try { sock = new WebSocket(url); } catch (e) { return; }
  ws = sock;
  sock.onopen = () => {
    pushTabs();
    clearInterval(pingTimer);
    // Regular traffic keeps this service worker alive while connected.
    pingTimer = setInterval(() => { try { sock.send('{"type":"ping"}'); } catch (e) {} }, 20000);
  };
  sock.onmessage = async (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch (e) { return; }
    if (msg.type === "cancel") { noteCancelled(msg.req); return; }
    if (msg.type !== "cmd") return;
    let out;
    try { out = { ok: true, ...(await handleCommand(msg)) }; }
    catch (e) { out = { ok: false, error: String(e && e.message || e) }; }
    // The request id goes back with the result, so the hub can drop an answer that belongs to an older request.
    try { sock.send(JSON.stringify({ type: "result", id: msg.id, ...(msg.req ? { req: msg.req } : {}), ...out })); } catch (e) {}
  };
  sock.onclose = () => { clearInterval(pingTimer); if (ws === sock) ws = null; };
  sock.onerror = () => {};
}

function reconnect() { if (ws) { try { ws.close(); } catch (e) {} ws = null; } connect(); }

chrome.alarms.create("hub-keepalive", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(() => connect());
chrome.runtime.onStartup.addListener(() => connect());
chrome.runtime.onInstalled.addListener(() => connect());
chrome.storage.onChanged.addListener((changes) => {
  if (changes.hubUrl || changes.token || changes.profile) reconnect();
  else if (changes.regs) pushTabs();
});
connect();

// ---------- Coco's bubble (0.5.0): connect pages you visit a lot, and keep you signed in ----------
// Visits are counted here, in this profile only (site and path, never what's on the page). After a few visits on
// different days, Coco's bubble asks whether to connect the page. Nothing is sent until you press Send.
// Saved sign-ins live on the PC hub, locked to your Windows account, on a port only this PC can reach. They are only
// ever typed into the sign-in page of the exact site they were saved for, at most twice in 3 minutes.

const SIGNIN_BASE = "http://127.0.0.1:8795";
const BUBBLE_ACTIONS = new Set(["bubble_later", "bubble_never", "bubble_places", "bubble_connect", "signin_save", "signin_no", "signin_fill_now"]);

async function hubHttp(path, body) {
  const hubUrl = await store.get("hubUrl", DEFAULT_HUB), token = await store.get("token", "");
  if (!token) throw new Error("Connect the extension to the hub first (click its icon, Connection settings)");
  const base = hubUrl.replace(/^ws/, "http").replace(/\/$/, "");
  let r;
  try {
    r = await fetch(base + path, { method: body ? "POST" : "GET", headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(8000) });
  } catch (e) { throw new Error("Can't reach the hub on this PC. Is it running?"); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `The hub said error ${r.status}`);
  return data;
}

async function signinHttp(path, body) {
  const token = await store.get("token", "");
  let r;
  try {
    r = await fetch(SIGNIN_BASE + path, { method: "POST", headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
      body: JSON.stringify(body || {}), signal: AbortSignal.timeout(8000) });
  } catch (e) { throw new Error("Can't reach the hub's sign-in keeper. Restart the hub on this PC."); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `Error ${r.status}`);
  return data;
}

async function showBubble(tabId, mode, data) {
  try {
    await chrome.scripting.executeScript({ target: { tabId }, files: ["bubble.js"] });
    await chrome.tabs.sendMessage(tabId, { action: "bubble", mode, data });
    return true;
  } catch (e) { return false; }            // a page Chrome won't let extensions touch (the Web Store, chrome:// pages)
}

const bubblePrefs = async () => store.get("bubble", { connected: {}, never: {}, later: {}, keep: {}, noSignin: {} });

// What a tab was showing just before, so a jump to a sign-in page knows where it came from.
async function tabTrail() { return (await chrome.storage.session.get("trail")).trail || {}; }
async function setTrail(t) { await chrome.storage.session.set({ trail: t }); }

// ---------- typing a saved sign-in into the page ----------
// Runs inside the sign-in page. Fills the username and the password the way a person would and presses the button.
// Handles two-step pages (username first, then the password appears). Stops if it can't find the boxes.
function fillSigninPage(user, pass) {
  const shown = (el) => { const r = el.getBoundingClientRect(); const st = getComputedStyle(el); return r.width > 0 && r.height > 0 && st.visibility !== "hidden" && !el.disabled; };
  const set = (el, v) => {
    el.focus();
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    setter.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  };
  const userBox = () => [...document.querySelectorAll("input")].filter(shown).find((i) =>
    ["email", "text", "tel"].includes(i.type) && /user|email|login|name|id|identifier/i.test(i.name + " " + i.id + " " + i.autocomplete + " " + (i.getAttribute("aria-label") || "") + " " + i.placeholder));
  const passBox = () => [...document.querySelectorAll("input[type=password]")].find(shown);
  const press = (near) => {
    const form = near && near.form;
    const scope = form || document;
    const b = [...scope.querySelectorAll("button, input[type=submit], [role=button]")].filter(shown).find((x) =>
      x.type === "submit" || /sign ?in|log ?in|next|continue|submit|go/i.test(x.innerText || x.value || x.getAttribute("aria-label") || ""));
    if (b) { b.click(); return true; }
    if (form) { form.requestSubmit ? form.requestSubmit() : form.submit(); return true; }
    near.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, bubbles: true }));
    return true;
  };
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  return (async () => {
    for (let i = 0; i < 10 && !userBox() && !passBox(); i++) await wait(500);       // pages that draw their form late
    let p = passBox(), u = userBox();
    if (!p && !u) return { filled: false, why: "no sign-in boxes on this page" };
    if (u && !u.value) set(u, user);
    if (!p) {                                                                         // two-step: username, Next, then the password
      press(u);
      for (let i = 0; i < 16 && !(p = passBox()); i++) await wait(500);
      if (!p) return { filled: true, step: "user only" };
    }
    set(p, pass);
    await wait(250);
    press(p);
    return { filled: true, step: "both" };
  })();
}

async function fillTab(tab, why) {
  const host = Decide.hostOf(tab.url), now = Date.now();
  let tries = await store.get("fillTries", {});
  if (!Decide.fillAllowed(tries, host, now)) {
    await showBubble(tab.id, "note", { title: "Sign in yourself this time", sub: `I already tried signing you in to ${host} twice. If your password changed, open my menu and save the new one.` });
    return { filled: false, why: "tried twice already" };
  }
  let got;
  try { got = await signinHttp("/signins/get", { host }); } catch (e) { return { filled: false, why: e.message }; }
  if (!got || got.none) return { filled: false, why: "no saved sign-in" };
  await store.set({ fillTries: Decide.noteFill(tries, host, now) });
  try {
    const [res] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: fillSigninPage, args: [got.user, got.pass] });
    return res.result || { filled: false };
  } catch (e) { return { filled: false, why: "Chrome wouldn't let me type there" }; }
}

async function onPageLoaded(tabId, tab) {
  const url = tab.url || "", now = Date.now();
  if (!/^https:/.test(url)) return;
  const host = Decide.hostOf(url);
  const trail = await tabTrail();
  const before = trail[tabId];
  trail[tabId] = { url, host, at: now };
  await setTrail(trail);
  const prefs = await bubblePrefs();

  if (Decide.isSignInUrl(url) || (before && before.host !== host && prefs.keep[before.host])) {
    let saved = [];
    try { saved = (await signinHttp("/signins/list")).hosts || []; } catch (e) { return; }
    if (saved.includes(host)) { await fillTab(tab, "page"); return; }
    const cameFrom = before && before.host !== host ? { host: before.host, at: before.at } : null;
    if (Decide.offerSignin(cameFrom, prefs.keep, now) && !prefs.noSignin[host]) await showBubble(tabId, "save_signin", { host });
    return;
  }

  const key = Decide.pageKey(url);
  if (!key) return;
  const visits = Decide.noteVisit(await store.get("visits", {}), key, now);
  await store.set({ visits });
  if (Decide.shouldOffer(visits, key, prefs, now)) {
    prefs.later[key] = now;                    // asked once; "Not now" or closing it waits 3 days
    await store.set({ bubble: prefs });
    await showBubble(tabId, "offer", { key, often: true, guess: Decide.guessKind(url), canvasRoot: Decide.canvasRoot(url) });
  }
}

chrome.tabs.onUpdated.addListener((tabId, change, tab) => { if (change.status === "complete" && tab) onPageLoaded(tabId, tab).catch(() => {}); });
chrome.tabs.onRemoved.addListener(async (tabId) => { const t = await tabTrail(); if (t[tabId]) { delete t[tabId]; await setTrail(t); } });

// The hub found a page signed out: open it in the background, let the saved sign-in run, and say whether it worked.
async function signinRefresh(url) {
  const target = Decide.hostOf(readable(url));
  const tab = await chrome.tabs.create({ url: readable(url), active: false });
  try {
    for (let i = 0; i < 48; i++) {                 // up to 24 seconds: out to the sign-in page, filled, and back
      await new Promise((r) => setTimeout(r, 500));
      const t = await chrome.tabs.get(tab.id).catch(() => null);
      if (!t) break;
      if (i > 3 && t.status === "complete" && Decide.hostOf(t.url) === target && !Decide.isSignInUrl(t.url)) return { signed_in: true };
    }
    return { signed_in: false };
  } finally { try { await chrome.tabs.remove(tab.id); } catch (e) {} }
}

const bubbleActions = {
  async bubble_later({ key }) { const p = await bubblePrefs(); p.later[key] = Date.now(); await store.set({ bubble: p }); return {}; },
  async bubble_never({ key }) { const p = await bubblePrefs(); p.never[key] = true; await store.set({ bubble: p }); return {}; },
  async bubble_places() { return hubHttp("/api/connects"); },
  async bubble_connect(msg, sender) {
    const url = sender && sender.tab ? sender.tab.url : msg.url;
    const r = await hubHttp("/api/connects", { url, title: msg.title, place: msg.place, kind: msg.kind, all_classes: msg.all_classes, keep: msg.keep });
    const p = await bubblePrefs(), host = Decide.hostOf(url);
    p.connected[Decide.pageKey(url) || url] = Date.now();
    if (msg.keep) p.keep[host] = true;
    await store.set({ bubble: p });
    let hasSignin = false;
    try { hasSignin = ((await signinHttp("/signins/list")).hosts || []).length > 0; } catch (e) {}
    return { ...r, has_signin: hasSignin };
  },
  async signin_save(msg, sender) {
    const host = sender && sender.tab ? Decide.hostOf(sender.tab.url) : msg.host;      // only ever the page it was typed on
    return signinHttp("/signins", { host, user: msg.user, pass: msg.pass });
  },
  async signin_no(msg, sender) {
    const p = await bubblePrefs(); p.noSignin[sender && sender.tab ? Decide.hostOf(sender.tab.url) : msg.host] = true; await store.set({ bubble: p }); return {};
  },
  async signin_fill_now(msg, sender) {
    const tab = sender && sender.tab ? sender.tab : await activeTab();
    await store.set({ fillTries: {} });
    return fillTab(tab, "asked");
  },
  // From the popup:
  async show_connect(msg) {
    const tab = await tabFrom(msg);
    if (!(await showBubble(tab.id, "pick", { key: Decide.pageKey(tab.url), guess: Decide.guessKind(tab.url), canvasRoot: Decide.canvasRoot(tab.url) }))) throw new Error("Chrome doesn't let extensions show things on this page");
    return {};
  },
  async show_signin(msg) {
    const tab = await tabFrom(msg);
    if (!(await showBubble(tab.id, "save_signin", { host: Decide.hostOf(tab.url) }))) throw new Error("Chrome doesn't let extensions show things on this page");
    return {};
  },
  async signin_list() { return signinHttp("/signins/list"); },
  async signin_forget({ host }) { return signinHttp("/signins/forget", { host }); },
};

// ---------- popup requests ----------

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab || !/^https?:/.test(tab.url || "")) throw new Error("Open a chat page in this tab first");
  return tab;
}

// The popup tells us which tab it is sitting on; fall back to the last focused window's tab.
async function tabFrom(msg) {
  if (msg && msg.tabId != null) {
    const t = await chrome.tabs.get(msg.tabId).catch(() => null);
    if (t && /^https?:/.test(t.url || "")) return t;
    if (t) throw new Error("This tab isn't a web page. Open your chat site (Gemini, Claude…) in this tab first.");
  }
  return activeTab();
}

// Explains why the live link to the hub isn't up, in words.
async function diagnose() {
  const hubUrl = await store.get("hubUrl", DEFAULT_HUB);
  const token = await store.get("token", "");
  const profile = await store.get("profile", "");
  if (!profile || !token) return "Fill in the profile name and token under Connection settings, then Save.";
  const http = hubUrl.replace(/^ws/, "http").replace(/\/$/, "");
  try {
    const r = await fetch(http + "/api/state", { headers: { Authorization: "Bearer " + token }, signal: AbortSignal.timeout(3000) });
    if (r.status === 401) return "The hub refused this token. Copy it again from hub_token.txt and Save.";
    if (!r.ok) return `The hub answered with error ${r.status}.`;
    return "The hub is up and the token is right; the live link is still opening. Close and reopen this popup in a few seconds.";
  } catch (e) {
    return `Can't reach the hub at ${http}. Is it running on this PC?`;
  }
}

const popupActions = {
  ...bubbleActions,
  async status(msg) {
    const tab = await tabFrom(msg).catch(() => null);
    const connected = !!ws && ws.readyState === WebSocket.OPEN;
    if (!connected) connect();
    const regs = await getRegs();
    const reg = tab ? regs.find((r) => r.tabId === tab.id || r.url === tab.url) : null;
    const all = await store.get("selectors", {});
    return {
      connected,
      problem: connected ? "" : await diagnose(),
      registeredAs: reg ? reg.name : "",
      taught: tab ? (all[originOf(tab.url)] || {}) : {},
      regs: regs.map((r) => r.name),
    };
  },
  async register(msg) {
    const name = (msg.name || "").trim();
    if (!name) throw new Error("Type a name for this tab first (e.g. gemini)");
    if (name.includes("/")) throw new Error("The tab name can't contain a /");
    const tab = await tabFrom(msg);
    let regs = await getRegs();
    regs = regs.filter((r) => r.name !== name && r.tabId !== tab.id);
    regs.push({ name, url: tab.url, tabId: tab.id });
    await store.set({ regs });
    return {};
  },
  async unregister({ name }) {
    await store.set({ regs: (await getRegs()).filter((r) => r.name !== name) });
    return {};
  },
  async teach(msg) {
    const which = msg.which;
    const tab = await tabFrom(msg);
    const res = await callTab(tab, { action: "teach", which });
    const all = await store.get("selectors", {});
    const origin = originOf(tab.url);
    all[origin] = { ...(all[origin] || {}), [which]: res.selector };
    await store.set({ selectors: all });
    return { selector: res.selector };
  },
  async forget(msg) {
    const tab = await tabFrom(msg);
    const all = await store.get("selectors", {});
    delete all[originOf(tab.url)];
    await store.set({ selectors: all });
    return {};
  },
  async test(msg) {
    const res = await callTab(await tabFrom(msg), { action: "grab" });
    return { text: res.text, busy: res.busy };
  },
};

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  const fn = popupActions[msg && msg.type];
  if (!fn) return false;
  if (sender && sender.tab && !BUBBLE_ACTIONS.has(msg.type)) return false;     // a page's bubble may only use the bubble's own actions
  fn(msg, sender).then((r) => sendResponse({ ok: true, ...r }), (e) => sendResponse({ ok: false, error: String(e && e.message || e) }));
  return true;
});
