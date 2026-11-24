/* Pi Hub - the middle of each Home realm card, as in the first design: sticky notes for School, a console for Research,
   two little windows for Office and a code editor for Coding (no character art on these cards).
   The names shown are real: they are read from the card's own shortcut buttons and status chip. Loaded last. */
{
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const names = (card) => [...card.querySelectorAll(".jump button:not(.go)")].map((b) => b.textContent.trim()).filter(Boolean);
  const status = (card) => (card.querySelector(".stat") || {}).textContent || "";
  const paint = {
    school(scene, card) { const n = names(card).filter((x) => !/^(School pages|Add a class|Classes)$/.test(x));
      scene.append(el("div", "note y", "photo of the board"), el("div", "note b", "ask: “what’s due?”"), el("div", "note g", n.length ? `notes in ${n[0]}` : "notes into understanding")); },
    research(scene, card) { const n = names(card).filter((x) => !/^(Start a project|Projects)$/.test(x)), box = el("div", "console");
      (n.length ? n.slice(0, 2) : ["a question worth following"]).forEach((x, i) => box.append(el("div", i ? "dim" : "", "> " + x.toLowerCase())));
      box.append(el("div", "dim", "  gather sources"), el("div", "dim", "  compare answers"), el("div", "cur", "> ")); scene.append(box); },
    office(scene, card) { const w = (title, sub) => { const x = el("div", "win"); x.append(el("i"), el("b", "", title), el("span", "", sub)); return x; };
      scene.append(w("Your office, in one place.", "Coco · team · grants"), w("What matters next?", status(card).trim() || "Open HQ to see")); },
    coding(scene, card) { const n = names(card).filter((x) => !/^(Repos and My PC)$/.test(x)), ed = el("div", "editor"), tabs = el("div", "tabs"), code = el("div", "code");
      tabs.append(el("span", "on", "hub.py"), el("span", "", "notes.md"));
      const line = (i, html) => { const l = el("div"); l.append(el("em", "", String(i))); const c = el("span"); c.innerHTML = html; l.append(c); return l; };
      const safe = (s) => s.replace(/[&<>"]/g, "");
      code.append(line(1, '<u>def</u> build():'), line(2, `&nbsp;&nbsp;repo = <q>${safe(n[0] || "your-repo")}</q>`), line(3, "&nbsp;&nbsp;explore(repo)"), line(4, "&nbsp;&nbsp;<s># keep creating</s>"), line(5, "&nbsp;&nbsp;next_step()"));
      ed.append(tabs, code); scene.append(ed); },
  };
  const dress = (card) => {
    const k = card.dataset.realm; if (!paint[k]) return;
    const key = names(card).join("|") + "|" + status(card);
    let scene = card.querySelector(".scene");
    if (scene && scene.dataset.key === key) return;
    if (!scene) { scene = el("div", "scene " + k); scene.setAttribute("aria-hidden", "true"); (card.querySelector(".clip") || card).append(scene); }
    scene.dataset.key = key; scene.replaceChildren(); paint[k](scene, card);
  };
  const all = () => document.querySelectorAll("#view .realm2").forEach(dress);
  new MutationObserver(all).observe(document.getElementById("view"), { childList: true, subtree: true, characterData: true });
  all();
}

/* ---------- the dock from the first design: Camera, Recorder and Quick note, between Back and the Assistant ---------- */
{
  const ico = (d) => `<svg viewBox="0 0 24 24">${d}</svg>`;
  const dk = (id, label, d, fn) => { const b = h("button", { type: "button", className: "dk", id, onclick: fn }); b.innerHTML = ico(d); b.append(label); return b; };
  const stopAll = (s) => s && s.getTracks().forEach((t) => t.stop());

  function openCamera() {
    let stream = null;
    openSheet("camera", "Camera", async (body) => {
      const video = h("video", { className: "camview", autoplay: true, playsInline: true, muted: true }), shot = h("canvas", { hidden: true });
      const pick = filePicker("Choose a photo instead", "", "image/*", async (f) => { await api("/api/inbox/photo", f, true); toast("Photo sent to your inbox", "good"); closeSheet(); }, true);
      try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 } }, audio: false }); }
      catch (e) { return fill(body, empty("No camera on this screen", "Plug a camera into the Pi, or pick a photo you already have.", pick)); }
      if (sheetName !== "camera") return stopAll(stream);
      video.srcObject = stream;
      const snap = btn("Take photo", "main", async () => {
        shot.width = video.videoWidth; shot.height = video.videoHeight; shot.getContext("2d").drawImage(video, 0, 0);
        const blob = await new Promise((ok) => shot.toBlob(ok, "image/jpeg", .9));
        await api("/api/inbox/photo", blob, true); chime(); toast("Photo sent to your inbox. File it into a class from there.", "good", 5000); stopAll(stream); closeSheet(); });
      fill(body, video, shot, h("div", { className: "row", style: "justify-content:center" }, snap, pick));
    });
    const watch = setInterval(() => { if (sheetName !== "camera") { stopAll(stream); clearInterval(watch); } }, 500);
  }

  function openRecorder() {
    let stream = null, rec = null, chunks = [], t0 = 0, tick = 0;
    openSheet("recorder", "Recorder", async (body) => {
      const clock = h("div", { className: "recclock", textContent: "0:00" }), out = h("div", { className: "col", style: "gap:10px" }), dot = h("span", { className: "recdot" });
      const go = btn("Start recording", "main", async () => {
        if (rec && rec.state === "recording") return rec.stop();
        try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { return toast("No microphone on this screen", "bad"); }
        chunks = []; rec = new MediaRecorder(stream); rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
        rec.onstop = async () => { clearInterval(tick); stopAll(stream); dot.classList.remove("on"); go.textContent = "Record again";
          const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
          fill(out, h("div", { className: "skel", style: "height:70px" }));
          try { const text = (await api("/api/transcribe", blob, true)).text; if (sheetName !== "recorder") return;
            const box = h("textarea", { className: "field", rows: 4, value: text }); box.value = text;
            fill(out, lab("What you said"), box, h("div", { className: "row" }, btn("Save to inbox", "main", async () => { if (!box.value.trim()) return toast("Nothing to save", "bad"); await api("/api/inbox/text", { text: box.value.trim(), kind: "voice" }); toast("Saved to your inbox", "good"); closeSheet(); })));
          } catch (e) { fill(out, h("div", { className: "warnline", textContent: e.message })); } };
        rec.start(); t0 = Date.now(); dot.classList.add("on"); go.textContent = "Stop";
        tick = setInterval(() => { const s = Math.floor((Date.now() - t0) / 1000); clock.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; if (s >= 180) rec.stop(); }, 300);
      });
      fill(body, h("div", { className: "card recbox" }, h("div", { className: "row", style: "justify-content:center" }, dot, clock), h("div", { className: "row", style: "justify-content:center" }, go),
        h("div", { className: "muted small", style: "text-align:center", textContent: "Up to 3 minutes. The recording is turned into words by Groq over the internet, then you choose whether to save it." })), out);
    });
    const watch = setInterval(() => { if (sheetName !== "recorder") { try { if (rec && rec.state === "recording") { rec.onstop = null; rec.stop(); } } catch (e) {} stopAll(stream); clearInterval(tick); clearInterval(watch); } }, 500);
  }

  const ask = $("dkAsk") || $("dkApps");      // the Assistant button now lives in the top pill, so these sit before Apps
  if (ask && !$("dkCam")) ask.before(
    dk("dkCam", "Camera", '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>', () => sheetName === "camera" ? closeSheet() : openCamera()),
    dk("dkRec", "Recorder", '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M9 21h6"/>', () => sheetName === "recorder" ? closeSheet() : openRecorder()),
    dk("dkNote", "Note", '<path d="M6 3h9l4 4v14H6zM14 3v5h5M9 13h6M9 17h4"/>', () => sheetName === "note" ? closeSheet() : openNote()));
}

/* ---------- counts next to headings, and a shimmer while a page loads (Research, Coding and everywhere else) ---------- */
{
  const view = $("view");
  const decorate = () => {
    // "Loading…" becomes a shimmer
    const only = view.children.length === 1 && view.firstElementChild;
    if (only && only.classList.contains("row") && !only.dataset.skel && /^Loading/.test(only.textContent.trim())) {
      only.dataset.skel = "1"; only.style.cssText = "display:grid;grid-template-columns:1fr 1fr;gap:14px;flex:1;align-content:start";
      only.replaceChildren(...[150, 150, 110, 110].map((hgt) => h("div", { className: "skel", style: `height:${hgt}px` })));
    }
    // a heading that sits over a list of cards says how many there are
    view.querySelectorAll("h1:not(.sm)").forEach((h1) => {
      if (h1.closest(".hero, .hello2, .needhead")) return;
      const col = h1.closest(".col") || h1.nextElementSibling; if (!col) return;
      const cards = col.querySelectorAll(".card.pick:not(.new):not(.spcard), .card.flat").length;
      let chip = h1.querySelector(".countchip");
      if (!cards) { if (chip) chip.remove(); return; }
      if (!chip) { chip = h("span", { className: "countchip calm inline" }); h1.append(chip); }
      if (chip.textContent !== String(cards)) chip.textContent = String(cards);
    });
  };
  let queued = false;
  new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; decorate(); }); } }).observe(view, { childList: true, subtree: true });
  decorate();
}
