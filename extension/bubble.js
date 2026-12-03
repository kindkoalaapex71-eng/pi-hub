// Research Hub Relay 0.5.0 - Coco's bubble, shown on the page you're on.
// It asks before anything happens: connect this page to your Pi Hub, and what it's for. It also offers to remember a
// sign-in. The page itself can't see or press anything in the bubble (it lives in a closed shadow root), and the
// bubble never reads the page.

(() => {
  if (window.__cocoBubble) return;
  window.__cocoBubble = true;

  const KIND_NAMES = { school: "Class", research: "Research", general: "Project" };
  let host = null, root = null;

  const send = (msg) => new Promise((res) => {
    try { chrome.runtime.sendMessage(msg, (r) => res(r || { ok: false, error: "The extension didn't answer" })); }
    catch (e) { res({ ok: false, error: "The extension was reloaded. Refresh this page." }); }
  });

  function el(tag, props, ...kids) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : document.createTextNode(String(k)));
    return e;
  }

  const CSS = `
    :host { all: initial; }
    .card { position: fixed; right: 20px; bottom: 20px; z-index: 2147483647; width: 330px; box-sizing: border-box;
      background: #1a1d21; color: #e6e9ee; border: 1px solid #2c313a; border-radius: 16px; padding: 14px;
      font: 14px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif; box-shadow: 0 12px 32px rgba(0,0,0,.35);
      animation: pop .18s ease-out; }
    @keyframes pop { from { transform: translateY(10px); opacity: 0; } to { transform: none; opacity: 1; } }
    @media (prefers-reduced-motion: reduce) { .card { animation: none; } }
    .top { display: flex; gap: 10px; align-items: flex-start; }
    .top img { width: 44px; height: 44px; border-radius: 50%; background: #23272e; flex-shrink: 0; }
    .say { flex: 1; }
    .say b { display: block; font-size: 15px; margin-bottom: 2px; }
    .muted { color: #a2a9b6; font-size: 13px; }
    .x { background: none; border: 0; color: #8a909a; font-size: 18px; cursor: pointer; padding: 0 2px; line-height: 1; }
    .row { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
    button.b { font: inherit; border-radius: 10px; padding: 8px 12px; cursor: pointer; border: 1px solid #2c313a; background: #23272e; color: #e6e9ee; }
    button.b:hover { background: #2a2f37; }
    button.main { background: #63d39b; border-color: #63d39b; color: #0d0e10; font-weight: 600; }
    button.main:hover { background: #7adcab; }
    button.main:disabled { opacity: .5; cursor: default; }
    button.link { background: none; border: 0; color: #a2a9b6; padding: 8px 4px; text-decoration: underline; font: inherit; font-size: 13px; cursor: pointer; }
    h4 { margin: 12px 0 6px; font-size: 12px; text-transform: uppercase; letter-spacing: .05em; color: #8a909a; font-weight: 600; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; max-height: 150px; overflow: auto; }
    .chip { font: inherit; font-size: 13px; border-radius: 999px; padding: 5px 11px; border: 1px solid #2c313a; background: #23272e; color: #e6e9ee; cursor: pointer; }
    .chip.on { background: #63d39b; border-color: #63d39b; color: #0d0e10; font-weight: 600; }
    input[type=text], input[type=password], select { font: inherit; width: 100%; box-sizing: border-box; padding: 8px 10px; border-radius: 10px;
      border: 1px solid #2c313a; background: #0d0e10; color: #e6e9ee; margin-top: 6px; }
    input:focus, select:focus, button:focus-visible { outline: 2px solid #3380ff; outline-offset: 1px; }
    .new { display: flex; gap: 6px; } .new input { flex: 1; } .new select { width: 110px; flex-shrink: 0; }
    label.keep { display: flex; gap: 8px; align-items: flex-start; margin-top: 12px; cursor: pointer; }
    label.keep input { margin-top: 3px; accent-color: #63d39b; }
    .err { color: #ff9c9c; font-size: 13px; margin-top: 8px; }
    .good { color: #63d39b; }
  `;

  function close() { if (host) host.remove(); host = root = null; }

  function frame(title, sub, ...body) {
    if (!host) {
      host = el("div");
      host.setAttribute("data-coco", "");
      root = host.attachShadow({ mode: "closed" });
      document.documentElement.append(host);
    }
    root.replaceChildren(el("style", { textContent: CSS }),
      el("div", { className: "card", role: "dialog", ariaLabel: "Coco" },
        el("div", { className: "top" },
          el("img", { src: chrome.runtime.getURL("coco.png"), alt: "" }),
          el("div", { className: "say" }, el("b", { textContent: title }), sub ? el("div", { className: "muted", textContent: sub }) : null),
          el("button", { className: "x", textContent: "×", title: "Close", ariaLabel: "Close", onclick: close })),
        ...body));
  }

  const btn = (text, cls, onclick) => el("button", { className: "b " + (cls || ""), textContent: text, onclick });

  // ---------- 1. "Want me to connect this page?" ----------
  function offer(d) {
    frame("Want me to connect this page to your Pi Hub?", d.often ? "You come here a lot." : "",
      el("div", { className: "row" },
        btn("Connect", "main", () => pick(d)),
        btn("Not now", "", () => { send({ type: "bubble_later", key: d.key }); close(); }),
        el("button", { className: "link", textContent: "Never for this page", onclick: () => { send({ type: "bubble_never", key: d.key }); close(); } })));
  }

  // ---------- 2. "What's it for?" ----------
  async function pick(d) {
    frame("What's this page for?", "Loading your classes and projects…");
    const st = await send({ type: "bubble_places" });
    const places = (st.ok && st.places) || [];
    let chosen = null;            // {place, kind} or {all: true}
    const go = btn("Send to Pi Hub", "main", null);
    go.disabled = true;
    const err = el("div", { className: "err" });
    const chips = [];
    const choose = (chip, val) => { chips.forEach((c) => c.classList.remove("on")); chip.classList.add("on"); chosen = val; newName.value = ""; go.disabled = false; err.textContent = ""; };
    const chip = (text, val) => { const c = el("button", { className: "chip", textContent: text, type: "button" }); c.onclick = () => choose(c, val); chips.push(c); return c; };

    const groups = [];
    if (d.canvasRoot) groups.push(el("h4", { textContent: "Canvas" }), el("div", { className: "chips" }, chip("All my classes", { all: true, kind: "school" })));
    for (const kind of ["school", "research", "general"]) {
      const mine = places.filter((p) => p.kind === kind);
      if (mine.length) groups.push(el("h4", { textContent: kind === "school" ? "Classes" : kind === "research" ? "Research" : "Projects" }),
        el("div", { className: "chips" }, mine.map((p) => chip(p.name, { place: p.name, kind }))));
    }
    const newName = el("input", { type: "text", placeholder: places.length ? "Or a new one: type its name" : "Type a class, research topic or project", maxLength: 60 });
    const newKind = el("select", {}, ...["school", "research", "general"].map((k) => el("option", { value: k, textContent: KIND_NAMES[k], selected: k === d.guess })));
    newName.oninput = () => { chips.forEach((c) => c.classList.remove("on")); chosen = newName.value.trim() ? { place: newName.value.trim(), kind: newKind.value, fresh: true } : null; go.disabled = !chosen; };
    newKind.onchange = () => { if (chosen && chosen.fresh) chosen.kind = newKind.value; };
    const keep = el("input", { type: "checkbox", checked: true });

    go.onclick = async () => {
      if (!chosen) return;
      go.disabled = true; go.textContent = "Sending…";
      const r = await send({ type: "bubble_connect", url: location.href, title: document.title, place: chosen.place || "", kind: chosen.kind, all_classes: !!chosen.all, keep: keep.checked });
      if (!r.ok) { go.disabled = false; go.textContent = "Send to Pi Hub"; err.textContent = r.error; return; }
      done(r, keep.checked, chosen.all ? "all your classes" : chosen.place);
    };

    frame("What's this page for?", places.length ? "" : "Your Pi Hub hasn't sent its list yet, so type a name.",
      ...groups,
      el("h4", { textContent: places.length ? "New" : "Name" }), el("div", { className: "new" }, newName, newKind),
      el("label", { className: "keep" }, keep, el("span", {}, "Keep me signed in here", el("div", { className: "muted", textContent: "If this site signs you out, I'll sign you back in by myself." }))),
      err,
      el("div", { className: "row" }, go, btn("Cancel", "", close)));
    (chips[0] || newName).focus();
  }

  // ---------- 3. Sent ----------
  function done(r, keep, what) {
    frame("Sent!", r.pi_recent ? `Your Pi Hub adds it to ${what} within a minute.` : `Your Pi Hub isn't checking in right now, so it'll add it to ${what} the next time it's on.`,
      keep ? el("div", { className: "muted", style: "margin-top:10px", textContent: r.has_signin ? "I already know your sign-in for this site." : "Next time this site asks you to sign in, I'll offer to remember it." }) : null,
      el("div", { className: "row" }, btn("OK", "main", close)));
    setTimeout(() => { if (root && root.querySelector(".card")) close(); }, 9000);
  }

  // ---------- 4. "Want me to remember this sign-in?" ----------
  function saveSignin(d) {
    const user = el("input", { type: "text", placeholder: "Username or email", autocomplete: "off" });
    const pass = el("input", { type: "password", placeholder: "Password", autocomplete: "new-password" });
    const err = el("div", { className: "err" });
    const go = btn("Remember it", "main", async () => {
      if (!user.value.trim() || !pass.value) { err.textContent = "Type both."; return; }
      go.disabled = true;
      const r = await send({ type: "signin_save", host: d.host, user: user.value, pass: pass.value });
      pass.value = "";
      if (!r.ok) { go.disabled = false; err.textContent = r.error; return; }
      frame("Got it.", `I'll sign you in to ${d.host} by myself from now on. Want me to do it now?`,
        el("div", { className: "row" }, btn("Sign me in now", "main", () => { send({ type: "signin_fill_now" }); close(); }), btn("Not now", "", close)));
    });
    frame("Want me to remember this sign-in?", `Then I can sign you in to ${d.host} by myself next time.`,
      user, pass,
      el("div", { className: "muted", style: "margin-top:8px", textContent: "It's saved on this PC only, locked to your Windows account. Your Pi Hub never gets it." }),
      err,
      el("div", { className: "row" }, go, btn("No thanks", "", () => { send({ type: "signin_no", host: d.host }); close(); })));
    user.focus();
  }

  // ---------- 5. Short notes ----------
  function note(d) {
    frame(d.title, d.sub || "", el("div", { className: "row" }, btn("OK", "main", close)));
    if (d.auto) setTimeout(() => { if (root) close(); }, d.auto);
  }

  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (!msg || msg.action !== "bubble") return false;
    ({ offer, pick, save_signin: saveSignin, note })[msg.mode]?.(msg.data || {});
    reply({ ok: true });
    return false;
  });
})();
