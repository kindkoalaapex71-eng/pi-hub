/* Pi Hub - Study extras: the Mistake notebook and Recite mode. Server side: the end of pi/study.py.
   Mistakes: a card rated Again or a wrong quiz pick is filed with what went wrong and the right answer from the card
   itself. It has its own review (Got it / Still wrong) that brings each one back after 1, 3, 7, 16 and 35 days.
   Recite: the card's question is shown, you say or type the answer from memory, and the Pi's model (or plain matching
   when it's off) compares it with the stored answer and suggests a rating. Nothing is saved until you tap a rating.
   Uses hub.js helpers. Loaded after hub-workspace.js. */
"use strict";

const RATE_BTNS = [["again", "Again", "r-again"], ["hard", "Hard", "r-hard"], ["good", "Good", "r-good"], ["easy", "Easy", "r-easy"]];
const backIn = (ts) => { const d = Math.round((ts - Date.now() / 1000) / 86400); return d <= 0 ? "due now" : `back in ${d} day${d === 1 ? "" : "s"}`; };

/* the strip on the Study page */
function studyPlusRow(project) {
  const box = h("div", { className: "card flat sp-row" }, h("span", { className: "muted", textContent: "Mistakes notebook…" }));
  api(`/api/study/mistakes?project=${esc(project)}&all=1`).then((nb) => {
    const due = nb.mistakes.filter((m) => m.due <= Date.now() / 1000).length;
    fill(box, h("div", { className: "row nowrap" }, h("div", { className: "grow" }, h("h3", { textContent: "Mistakes notebook" }),
      h("div", { className: "muted", textContent: nb.open ? `${nb.open} to beat${due ? `, ${due} due now` : ""}${nb.beaten ? ` · ${nb.beaten} beaten` : ""}` : nb.beaten ? `All beaten (${nb.beaten}). New ones appear when you miss a card or a quiz question.` : "Empty. Cards you rate Again and quiz questions you miss land here." })),
      nb.open ? btn(due ? "Review" : "Review early", due ? "main" : "", () => openMistakes(project, due ? "due" : "all")) : null,
      nb.open || nb.beaten ? btn("Open", "", () => openMistakes(project, "list")) : null));
  }).catch(() => fill(box));
  return box;
}

function openMistakes(project, mode) {
  const st = { list: null, i: 0, shown: false, right: 0 };
  openSheet("mistakes", `Mistakes · ${project}`, async (body) => {
    const nb = await api(`/api/study/mistakes?project=${esc(project)}&all=1`);
    st.list = mode === "due" ? nb.mistakes.filter((m) => m.due <= Date.now() / 1000) : nb.mistakes;
    const paint = () => {
      if (sheetName !== "mistakes") return;
      if (mode === "list") {
        return fill(body, st.list.length ? st.list.map((m) => h("div", { className: "card flat" },
          h("div", { className: "row" }, tag(m.kind === "quiz" ? "Quiz" : m.kind === "recite" ? "Recited" : "Card", "acc"), h("span", { className: "muted small grow", textContent: `missed ${m.count}× · ${backIn(m.due)}` }),
            btn("Forget", "sm ghost", async () => { await api(`/api/study/mistakes/${m.id}/delete`, {}).catch(fail); st.list = st.list.filter((x) => x.id !== m.id); paint(); })),
          h("b", { textContent: m.question }), h("div", { className: "muted", textContent: m.what_went_wrong }), h("div", { textContent: "Right answer: " + m.right_answer })))
          : empty("Nothing to beat", "Cards you rate Again and quiz questions you miss land here."), st.list.length ? btn("Review them", "main", () => openMistakes(project, "all")) : null);
      }
      if (st.i >= st.list.length) return fill(body, h("div", { className: "card flash pop" }, h("h2", { textContent: st.list.length ? `${st.right} of ${st.list.length} right` : "Nothing due" }),
        h("div", { className: "muted", textContent: "The ones you got come back later and later until they're beaten; the rest come back tomorrow." }), btn("Done", "main", closeSheet)));
      const m = st.list[st.i];
      const mark = (right) => btn(right ? "Got it" : "Still wrong", right ? "main grow" : "grow", async () => {
        try { const r = await api(`/api/study/mistakes/${m.id}/review`, { result: right ? "right" : "wrong" }); if (right) st.right++; if (r.beaten) toast("Beaten. It won't come back.", "good"); } catch (e) { return fail(e); }
        st.i++; st.shown = false; paint();
      });
      fill(body, h("div", { className: "row" }, h("span", { className: "muted", textContent: `${st.i + 1} of ${st.list.length}` })),
        h("div", { className: "card flash" }, lab("You missed this"), h("h2", { textContent: m.question }),
          st.shown ? [h("div", { className: "muted", textContent: m.what_went_wrong }), h("div", { className: "answer", textContent: "Right answer: " + m.right_answer })] : null),
        st.shown ? h("div", { className: "row nowrap" }, mark(false), mark(true)) : btn("Show the answer", "main grow", () => { st.shown = true; paint(); }));
    };
    paint();
  });
}

/* Recite: question -> your answer (typed or said) -> a suggested rating you confirm */
function openRecite(project, item) {
  const cards = (item.content || []).map((c, i) => ({ ...c, i })), st = { i: 0, grade: null, rec: null };
  openSheet("recite", `Recite · ${item.title}`, (body) => {
    const paint = () => {
      if (sheetName !== "recite") return;
      if (st.i >= cards.length) return fill(body, h("div", { className: "card flash pop" }, h("h2", { textContent: `Done. ${cards.length} cards` }), btn("Back to Study", "main", closeSheet)));
      const c = cards[st.i], g = st.grade;
      const said = h("textarea", { className: "field", rows: 3, placeholder: "Your answer, from memory", ariaLabel: "Your answer" });
      const check = btn("Check my answer", "main grow", async (b) => {
        if (!said.value.trim()) return toast("Say or type your answer first", "bad");
        b.disabled = true; b.textContent = "Checking…";
        try { st.grade = await api("/api/study/recite", { item: item.id, i: c.i, said: said.value }); } catch (e) { fail(e); }
        paint();
      });
      const canHear = navigator.mediaDevices && window.MediaRecorder && status.voice;
      const mic = canHear ? btn("Talk", "", async () => {
        if (st.rec && st.rec.state === "recording") return st.rec.stop();
        let stream; try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { return toast("No microphone on this screen", "bad"); }
        const chunks = [], rec = st.rec = new MediaRecorder(stream);
        rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
        rec.onstop = async () => {
          stream.getTracks().forEach((x) => x.stop()); mic.textContent = "Talk"; mic.classList.remove("on");
          try { const t = ((await api("/api/transcribe", new Blob(chunks, { type: rec.mimeType || "audio/webm" }), true)).text || "").trim(); if (t) said.value = (said.value ? said.value + " " : "") + t; else toast("I didn't hear any words. Try again.", "bad"); } catch (e) { toast(e.message, "bad"); }
        };
        rec.start(); mic.textContent = "Stop"; mic.classList.add("on"); setTimeout(() => { if (rec.state === "recording") rec.stop(); }, 60000);
      }) : null;
      const rate = ([rating, text, cls]) => btn(text, cls + " grow" + (g && g.suggested === rating ? " suggested" : ""), async () => {
        try { await api(`/api/study/item/${item.id}/rate`, { i: c.i, rating }); } catch (e) { return fail(e); }
        if (rating === "again") toast("Filed in your Mistakes notebook", "good");
        st.i++; st.grade = null; paint();
      });
      fill(body, h("div", { className: "row" }, h("span", { className: "muted", textContent: `${st.i + 1} of ${cards.length}` })),
        h("div", { className: "card flash" }, lab("Question · answer from memory"), h("h2", { textContent: c.q })),
        g ? [h("div", { className: "card" + (g.verdict === "right" ? "" : " accent") },
              h("b", { textContent: { right: "That matches.", close: "Partly there.", wrong: "Not quite." }[g.verdict] }),
              h("div", { className: "muted", textContent: `You said: ${g.said}` }), g.missing ? h("div", { className: "muted", textContent: `Missing or off: ${g.missing}` }) : null,
              h("div", { className: "answer", textContent: "Stored answer: " + g.right_answer }),
              h("div", { className: "muted small", textContent: `${g.graded_by === "brain" ? "Checked by the Pi's model" : "Checked by word matching (the Pi's model is off)"}. Suggested: ${g.suggested}. You decide.` })),
            h("div", { className: "row nowrap rates" }, RATE_BTNS.map(rate))]
          : [said, h("div", { className: "row nowrap" }, check, mic, btn("Skip", "ghost", () => { st.i++; paint(); }))]);
      if (!g) said.focus();
    };
    paint();
  });
}

document.head.append(h("style", { textContent: ".rates .suggested{outline:3px solid var(--acc,#6cf);outline-offset:2px}.sp-row h3{margin:0}" }));
