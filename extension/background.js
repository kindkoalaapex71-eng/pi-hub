// Research Hub Relay - background service worker.
// Keeps a WebSocket open to the hub on this PC and carries out its commands
// (grab the latest reply from a registered tab, or type text into one).

const DEFAULT_HUB = "ws://127.0.0.1:8794";
let ws = null;
let pingTimer = null;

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

async function handleCommand(cmd) {
  // Reading for School: no chat tab involved.
  if (cmd.action === "read") return cmd.tab_mode ? readTab(cmd.url) : readUrl(cmd.url);
  if (cmd.action === "canvas_submit") return canvasSubmit(cmd);
  if (cmd.action === "school_tabs") return { tabs: await schoolTabs() };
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
    return { text: res.text, busy: res.busy };
  }
  if (cmd.action === "send") {
    // Bring the tab forward first: chat pages accept typed text most reliably when focused.
    await chrome.tabs.update(tab.id, { active: true });
    try { await chrome.windows.update(tab.windowId, { focused: true }); } catch (e) { /* not fatal */ }
    const res = await callTab(tab, { action: "send", text: cmd.text, submit: cmd.submit });
    return { submitted: res.submitted };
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
    if (msg.type !== "cmd") return;
    let out;
    try { out = { ok: true, ...(await handleCommand(msg)) }; }
    catch (e) { out = { ok: false, error: String(e && e.message || e) }; }
    try { sock.send(JSON.stringify({ type: "result", id: msg.id, ...out })); } catch (e) {}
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
  fn(msg).then((r) => sendResponse({ ok: true, ...r }), (e) => sendResponse({ ok: false, error: String(e && e.message || e) }));
  return true;
});
