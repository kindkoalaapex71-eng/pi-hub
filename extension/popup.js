const $ = (id) => document.getElementById(id);
const out = (text) => { $("out").textContent = text; };
async function thisTab() {
  const [t] = await chrome.tabs.query({ active: true, currentWindow: true });
  return t;
}
// Every request says which tab the popup is on, so it can't pick the wrong window.
async function ask(msg) {
  const t = await thisTab();
  let r;
  const timeout = new Promise((res) => setTimeout(() => res({ ok: false, error: "The extension's background part didn't answer within 5 seconds. On chrome://extensions, click Errors (or 'service worker') on Research Hub Relay and tell Coco what it says." }), 5000));
  try { r = await Promise.race([chrome.runtime.sendMessage({ ...msg, tabId: t ? t.id : null }), timeout]); }
  catch (e) { r = { ok: false, error: "The extension's background part isn't running (" + (e && e.message || e) + "). Open chrome://extensions and click the reload arrow on Research Hub Relay." }; }
  return r || { ok: false, error: "The extension's background part didn't answer. Open chrome://extensions, click the reload arrow on Research Hub Relay, then try again." };
}

async function refresh() {
  const saved = await chrome.storage.local.get(["profile", "token", "hubUrl"]);
  $("profile").value = saved.profile || "";
  $("token").value = saved.token || "";
  $("hubUrl").value = saved.hubUrl || "ws://127.0.0.1:8794";
  if (!saved.profile || !saved.token) $("settings").open = true;
  const s = await ask({ type: "status" });
  if (!s.ok) { $("status").textContent = "Extension problem"; $("status").className = "off"; return out(s.error); }
  $("status").textContent = s.connected ? "Connected to hub" : "Not connected to hub";
  if (!s.connected && s.problem) out(s.problem);
  $("status").className = s.connected ? "on" : "off";
  if (s.registeredAs) $("name").value = s.registeredAs;
  const taught = Object.keys(s.taught || {});
  if (taught.length) out("Taught on this site: " + taught.map((k) => (k === "composer" ? "message box" : k)).join(", "));
}

$("save").onclick = async () => {
  const profile = $("profile").value.trim();
  if (!profile || profile.includes("/")) return out("Give this profile a name without a slash.");
  await chrome.storage.local.set({ profile, token: $("token").value.trim(), hubUrl: $("hubUrl").value.trim() || "ws://127.0.0.1:8794" });
  out("Saved. Connecting…");
  setTimeout(refresh, 1200);
};

$("register").onclick = async () => {
  const r = await ask({ type: "register", name: $("name").value });
  out(r.ok ? "Registered. It now shows up on the hub page." : r.error);
};
$("unregister").onclick = async () => {
  const r = await ask({ type: "unregister", name: $("name").value.trim() });
  out(r.ok ? "Removed." : r.error);
};
$("test").onclick = async () => {
  const r = await ask({ type: "test" });
  out(r.ok ? (r.busy ? "(still writing) " : "") + r.text.slice(0, 300) + (r.text.length > 300 ? "…" : "") : r.error);
};
$("forget").onclick = async () => {
  const r = await ask({ type: "forget" });
  out(r.ok ? "Forgot what was taught for this site." : r.error);
};
// Teaching needs a click on the page, which closes this popup. The background
// worker waits for the click and saves the result.
async function teach(which) {
  const t = await thisTab();
  chrome.runtime.sendMessage({ type: "teach", which, tabId: t ? t.id : null });
  out("Now click the " + (which === "reply" ? "latest reply" : "message box") + " on the page.");
  setTimeout(() => window.close(), 400);
}
$("teachReply").onclick = () => teach("reply");
$("teachComposer").onclick = () => teach("composer");

// 0.5.0: Coco's bubble, on demand.
$("connectPage").onclick = async () => { const r = await ask({ type: "show_connect" }); if (!r.ok) return out(r.error); window.close(); };
$("saveSignin").onclick = async () => { const r = await ask({ type: "show_signin" }); if (!r.ok) return out(r.error); window.close(); };
async function showSignins() {
  const r = await ask({ type: "signin_list" });
  const box = $("signins");
  box.replaceChildren();
  if (!r.ok || !(r.hosts || []).length) return;
  box.append("Signs you in to: ");
  r.hosts.forEach((h, i) => {
    const x = document.createElement("button");
    x.textContent = h + " ×"; x.title = "Forget this sign-in"; x.style.margin = "2px";
    x.onclick = async () => { if (!x.dataset.sure) { x.dataset.sure = 1; x.textContent = "Forget " + h + "?"; return; } await ask({ type: "signin_forget", host: h }); showSignins(); };
    box.append(x);
  });
}
showSignins();
$("ver").textContent = "v" + chrome.runtime.getManifest().version;
refresh();
