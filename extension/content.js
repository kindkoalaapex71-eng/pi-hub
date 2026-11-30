// Research Hub Relay - runs inside a registered chat page.
// Finds the latest reply and the message box. Uses what you taught it first,
// then built-in guesses for known chat sites.

(() => {
  if (window.__researchHubRelay) return;
  window.__researchHubRelay = true;

  const HOST = location.host;
  const REPLY_GUESSES = [];
  const COMPOSER_GUESSES = [];
  if (HOST.includes("gemini.google")) {
    REPLY_GUESSES.push("message-content", ".model-response-text", "model-response");
    COMPOSER_GUESSES.push("rich-textarea .ql-editor", ".ql-editor[contenteditable='true']");
  } else if (HOST.includes("perplexity")) {
    REPLY_GUESSES.push("[id^='markdown-content']", ".prose");
    COMPOSER_GUESSES.push("#ask-input", "textarea");
  } else if (HOST.includes("claude")) {
    REPLY_GUESSES.push(".font-claude-response", "[data-is-streaming]", ".font-claude-message");
    COMPOSER_GUESSES.push("div.ProseMirror[contenteditable='true']");
  } else if (HOST.includes("chatgpt") || HOST.includes("openai")) {
    REPLY_GUESSES.push("[data-message-author-role='assistant']");
    COMPOSER_GUESSES.push("#prompt-textarea");
  }
  COMPOSER_GUESSES.push("div.ProseMirror[contenteditable='true']", "[contenteditable='true'][role='textbox']", "textarea", "[contenteditable='true']");

  const STOP_BUTTON = "button[aria-label*='Stop' i], button[data-testid*='stop' i]";
  const SEND_BUTTON = "button[aria-label*='Send' i], button[aria-label*='Submit' i], button[data-testid*='send' i], button[type='submit']";

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const safeAll = (sel) => { try { return [...document.querySelectorAll(sel)]; } catch (e) { return []; } };
  const isVisible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const textOf = (el) => (el.innerText || el.textContent || "").trim();
  // Editors change line breaks and spacing, so compare text with whitespace flattened.
  const flat = (s) => (s || "").replace(/\s+/g, " ").trim();
  const probeOf = (text) => flat(text).slice(0, 40);

  function findReply(taught) {
    for (const sel of [taught, ...REPLY_GUESSES].filter(Boolean)) {
      const hits = safeAll(sel).filter((el) => textOf(el));
      if (hits.length) { findReply.count = hits.length; return hits[hits.length - 1]; }
    }
    return null;
  }

  function findComposer(taught) {
    for (const sel of [taught, ...COMPOSER_GUESSES].filter(Boolean)) {
      const hits = safeAll(sel);
      const shown = hits.filter(isVisible);
      const pick = (shown.length ? shown : hits).pop();
      if (pick) return pick;
    }
    return null;
  }

  function typeInto(el, text) {
    el.focus();
    if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
      const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
      setter.call(el, text);
      el.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    const probe = probeOf(text);
    const has = () => flat(textOf(el)).includes(probe);
    const sel = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(el);
    sel.removeAllRanges();
    sel.addRange(range);
    try { document.execCommand("insertText", false, text); } catch (e) {}
    if (!has()) {
      const data = new DataTransfer();
      data.setData("text/plain", text);
      el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
    }
    if (!has()) {
      el.textContent = text;
      el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: text }));
    }
  }

  async function pressSend(composer) {
    for (let i = 0; i < 20; i++) {
      let scope = composer;
      for (let up = 0; up < 8 && scope; up++, scope = scope.parentElement) {
        const btn = [...scope.querySelectorAll(SEND_BUTTON)].find((b) => !b.disabled && b.getAttribute("aria-disabled") !== "true" && isVisible(b));
        if (btn) { btn.click(); return "button"; }
      }
      await sleep(100);
    }
    const key = { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true };
    composer.dispatchEvent(new KeyboardEvent("keydown", key));
    composer.dispatchEvent(new KeyboardEvent("keyup", key));
    return "enter";
  }

  // ---------- click-to-teach ----------

  function selectorFor(el) {
    const tag = el.tagName.toLowerCase();
    if (tag.includes("-")) return tag;                       // custom elements are stable names
    for (const attr of ["data-testid", "data-message-author-role"]) {
      if (el.hasAttribute(attr)) return `${tag}[${attr}="${CSS.escape(el.getAttribute(attr))}"]`;
    }
    if (el.id && !/\d/.test(el.id)) return `#${CSS.escape(el.id)}`;
    const classes = [...el.classList].filter((c) => /^[a-zA-Z][a-zA-Z_-]*$/.test(c)).slice(0, 3);
    if (classes.length) return tag + classes.map((c) => "." + CSS.escape(c)).join("");
    if (tag === "textarea") return "textarea";
    if (el.getAttribute("contenteditable") === "true") return `${tag}[contenteditable='true']`;
    return "";
  }

  function replySelectorFrom(clicked) {
    // A reply is a repeating block: prefer the widest wrapper around the click
    // that appears more than once on the page and is the last of its kind.
    // If nothing repeats yet (a chat with one reply), fall back to the
    // closest wrapper so we never grab the whole conversation.
    let repeating = "";
    let closest = "";
    let el = clicked;
    for (let up = 0; up < 10 && el && el !== document.body; up++, el = el.parentElement) {
      if (el.querySelector("textarea, [contenteditable='true']")) break;
      const sel = selectorFor(el);
      if (!sel) continue;
      const hits = safeAll(sel);
      if (!hits.length || hits[hits.length - 1] !== el) continue;
      if (!closest) closest = sel;
      if (hits.length > 1) repeating = sel;
    }
    return repeating || closest;
  }

  function toast(text) {
    const t = document.createElement("div");
    t.textContent = text;
    t.style.cssText = "position:fixed;z-index:2147483647;left:50%;top:16px;transform:translateX(-50%);background:#1c211d;color:#fff;padding:10px 16px;border-radius:8px;font:14px system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.3)";
    document.documentElement.append(t);
    setTimeout(() => t.remove(), 3500);
    return t;
  }

  function teach(which) {
    return new Promise((resolve, reject) => {
      const hint = toast(which === "reply"
        ? "Click anywhere inside the newest reply. Press Esc to cancel."
        : "Click inside the box where you type messages. Press Esc to cancel.");
      let last = null;
      const paint = (el, on) => { if (el) el.style.outline = on ? "3px solid #2f6b4f" : ""; };
      const done = () => {
        paint(last, false); hint.remove();
        document.removeEventListener("mouseover", onOver, true);
        document.removeEventListener("click", onClick, true);
        document.removeEventListener("keydown", onKey, true);
      };
      const onOver = (e) => { paint(last, false); last = e.target; paint(last, true); };
      const onKey = (e) => { if (e.key === "Escape") { done(); reject(new Error("Cancelled")); } };
      const onClick = (e) => {
        e.preventDefault(); e.stopPropagation();
        done();
        let selector = "";
        if (which === "reply") selector = replySelectorFrom(e.target);
        else selector = selectorFor(e.target.closest("textarea, [contenteditable='true'], input") || e.target);
        if (!selector) { toast("Couldn't pin that down. Try clicking a different spot."); reject(new Error("Could not build a stable location from that click")); return; }
        toast("Saved.");
        resolve(selector);
      };
      document.addEventListener("mouseover", onOver, true);
      document.addEventListener("click", onClick, true);
      document.addEventListener("keydown", onKey, true);
    });
  }

  // ---------- commands from the background worker ----------

  async function handle(msg) {
    const taught = msg.selectors || {};
    if (msg.action === "grab") {
      const el = findReply(taught.reply);
      if (!el) throw new Error(`Couldn't find a reply on ${HOST}. Open the extension on that tab and use "Teach: reply".`);
      // count: how many replies the chat shows, so the hub can tell a new turn from an old one even when the text is identical
      return { text: textOf(el), busy: !!document.querySelector(STOP_BUTTON), count: findReply.count || 0 };
    }
    if (msg.action === "send") {
      const el = findComposer(taught.composer);
      if (!el) throw new Error(`Couldn't find the message box on ${HOST}. Open the extension on that tab and use "Teach: message box".`);
      typeInto(el, msg.text);
      await sleep(300);
      const current = (el.value !== undefined ? el.value : textOf(el)) || "";
      if (!flat(current).includes(probeOf(msg.text))) throw new Error(`The text didn't go into the message box on ${HOST}.`);
      if (!msg.submit) return { submitted: "no", confirmed: true };
      const submitted = await pressSend(el);
      // 0.4.1: confirm it really left the box (the box emptied, or the chat started answering). If neither shows up,
      // say so: the hub marks it "uncertain" and never sends it again by itself.
      let confirmed = false;
      for (let i = 0; i < 30 && !confirmed; i++) {
        await sleep(100);
        const box = el.isConnected ? el : findComposer(taught.composer);
        const left = box ? ((box.value !== undefined ? box.value : textOf(box)) || "") : "";
        confirmed = !flat(left).includes(probeOf(msg.text)) || !!document.querySelector(STOP_BUTTON);
      }
      return { submitted, confirmed };
    }
    if (msg.action === "teach") return { selector: await teach(msg.which) };
    throw new Error("Unknown action");
  }

  chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    handle(msg).then((r) => sendResponse({ ok: true, ...r }), (e) => sendResponse({ ok: false, error: String(e && e.message || e) }));
    return true;
  });
})();
