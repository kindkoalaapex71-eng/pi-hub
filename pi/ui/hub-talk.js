/* Pi Hub - the talk button. A real push button wired to the Pi (pi/talkbutton.py) starts and stops the mic in Chat.
   Hold it to talk and let go to send, or tap once to start and tap again to send.
   Only one screen should answer the button, so it is on by default on the Pi's own screen and off everywhere else.
   Apps > Talk button picks the pin, shows if the button is connected, and has pretend presses for testing with no button.
   Uses hub.js helpers and asst.mic from hub-assistant.js. */
"use strict";

(() => {
  const onPi = ["localhost", "127.0.0.1", "::1", "[::1]"].includes(location.hostname);
  const here = () => { const v = localStorage.getItem("talkHere"); return v === null ? onPi : v === "1"; };
  const recording = () => typeof asst !== "undefined" && asst.rec && asst.rec.state === "recording";
  let seq = -1, running = false, repaint = null, watch = 0, mode = "idle";

  async function micReady() {
    if (typeof sheetName === "undefined" || sheetName !== "assistant" || !(asst.mic && asst.mic.isConnected)) openAssistant();
    for (let i = 0; i < 20; i++) {                       // the chat paints after asking the Pi what is on
      if (asst.mic && asst.mic.isConnected) return true;
      await new Promise((r) => setTimeout(r, 100));
    }
    return false;
  }

  async function act(ev) {
    if (ev.action === "start") {
      if (recording()) return;
      if (!(await micReady())) {
        toast("The talk button was pressed, but voice is off on this screen", "bad");
        return api("/api/talkbutton/reset", {}).catch(() => {});
      }
      asst.mic.click();
      clearInterval(watch);                                // the screen can stop by itself (its 60 s limit, a tap on Stop): tell the button
      const began = Date.now();
      watch = setInterval(() => {
        if (recording() || Date.now() - began < 3000) return;
        clearInterval(watch);
        if (mode === "holding" || mode === "latched") api("/api/talkbutton/reset", {}).catch(() => {});
      }, 500);
    } else if (ev.action === "latch") {
      toast("Still listening. Press again to send.");
    } else if (ev.action === "stop") {
      if (recording()) asst.rec.stop();
    }
  }

  async function loop() {
    if (running) return;
    running = true;
    while (here()) {
      try {
        const first = seq < 0;
        const out = await api(first ? "/api/talkbutton/wait?after=0&timeout=0" : "/api/talkbutton/wait?after=" + seq);
        seq = out.state.seq; mode = out.state.mode;
        if (!first) for (const ev of out.events || []) if (ev.source !== "screen") await act(ev);   // old presses from before this page opened are skipped
        if (repaint) repaint(out.state);
      } catch (e) { await new Promise((r) => setTimeout(r, 5000)); }
    }
    running = false;
  }

  function openTalkButton() {
    openSheet("talkbutton", "Talk button", async (body) => {
      const paint = (st) => {
        if (sheetName !== "talkbutton") { repaint = null; return; }
        const pin = h("select", { className: "field", ariaLabel: "Pin", style: "max-width:220px" },
          h("option", { value: "", textContent: "Off" }),
          Array.from({ length: 26 }, (_, i) => h("option", { value: String(i + 2), textContent: "GPIO " + (i + 2) })));
        pin.value = st.pin == null ? "" : String(st.pin);
        pin.onchange = async () => { try { paint(await api("/api/talkbutton/pin", { pin: pin.value })); } catch (e) { toast(e.message, "bad"); } };
        const mine = h("input", { type: "checkbox", checked: here(), ariaLabel: "This screen answers the button" });
        mine.onchange = () => { localStorage.setItem("talkHere", mine.checked ? "1" : "0"); if (mine.checked) loop(); };
        const press = (down) => async () => { try { paint(await api("/api/talkbutton/pretend", { down })); } catch (e) { toast(e.message, "bad"); } };
        fill(body, h("div", { className: "col", style: "gap:14px;max-width:720px" },
          h("div", { className: "card col", style: "gap:8px" },
            h("div", { className: "row", style: "justify-content:space-between" }, h("b", { textContent: "The button" }),
              st.connected ? tag("Connected on GPIO " + st.pin, "good") : tag("Not connected", "warn")),
            st.connected ? null : h("span", { className: "muted", textContent: st.reason || "" }),
            h("span", { className: "muted small", textContent: st.wiring || "" }),
            h("label", { className: "row", style: "gap:10px" }, h("span", { textContent: "Pin" }), pin)),
          h("div", { className: "card col", style: "gap:8px" },
            h("b", { textContent: "How it works" }),
            h("span", { className: "muted", textContent: "Hold it to talk and let go to send. Or tap it once to start and tap again to send." }),
            h("label", { className: "row", style: "gap:10px;min-height:44px" }, mine, h("span", { textContent: "This screen answers the button" })),
            h("span", { className: "muted small", textContent: "Leave this on for one screen only, or two screens will both start listening." })),
          h("div", { className: "card col", style: "gap:8px" },
            h("b", { textContent: "Try it with no button" }),
            h("span", { className: "muted small", textContent: "These act like the real button, so you can test before wiring anything." }),
            h("div", { className: "row tight" }, btn("Press", "sm", press(true)), btn("Let go", "sm", press(false))),
            h("span", { className: "muted small", textContent: `Right now: ${st.held ? "held down" : "not pressed"}, ${st.mode}. Pressed ${st.presses} times since the hub started.` }))));
      };
      repaint = paint;
      paint(await api("/api/talkbutton"));
    });
  }

  window.openTalkButton = openTalkButton;
  APPS.push(["talkbutton", "Talk button", "A real button wired to the Pi that starts and stops the mic", "#f59e0b",
    '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5"/>', () => openTalkButton()]);
  if (here()) setTimeout(loop, 1500);
})();
