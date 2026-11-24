/* Photo Studio: a private, local canvas editor. The selected image never leaves this page. */
function openPhotoStudio() {
  openSheet("photos", "Photo Studio", (body, tools) => {
    const EDIT_KEYS = ["brightness", "contrast", "saturation", "warmth", "vignette", "ratio", "rotation", "flip", "exposure", "brilliance", "highlights", "shadows", "blackPoint", "vibrance", "tint", "filter", "filterStrength", "straighten"];
    const state = { image: null, url: "", name: "photo", brightness: 100, contrast: 100, saturation: 100, warmth: 0, vignette: 0, ratio: "original", rotation: 0, straighten: 0, flip: false, before: false, exposure: 0, brilliance: 0, highlights: 0, shadows: 0, blackPoint: 0, vibrance: 0, tint: 0, filter: "original", filterStrength: 70, tab: "Adjust" };
    let history = [], future = [], gesture = false, resizeObserver = null;
    const action = (label, fn, cls = "sm") => { const b = h("button", { type: "button", className: `btn ${cls}`, textContent: label, onclick: fn }); return b; };
    const snapshot = () => Object.fromEntries(EDIT_KEYS.map((key) => [key, state[key]]));
    const savePoint = () => { history.push(snapshot()); if (history.length > 35) history.shift(); future = []; };
    const restore = (v) => Object.assign(state, v);
    const canvas = h("canvas", { className: "photo-canvas", width: 900, height: 560, hidden: true, "aria-label": "Edited photo preview" });
    const ctx = canvas.getContext("2d", { alpha: false });
    const placeholder = h("div", { className: "photo-empty", innerHTML: '<div class="photo-empty-art"><svg viewBox="0 0 120 96" aria-hidden="true"><rect x="10" y="13" width="100" height="70" rx="14" fill="#fff"/><circle cx="39" cy="36" r="9" fill="#ffc857"/><path d="m18 73 27-25 17 16 14-13 26 22" fill="none" stroke="#6bb9a9" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/><path d="M82 19v20m-10-10h20" stroke="#f18270" stroke-width="5" stroke-linecap="round"/></svg></div><b>Your next favorite photo starts here</b><span>Choose an image to crop it, tune its color, and make it yours.</span>' });
    const frame = h("div", { className: "photo-frame" }, placeholder, canvas);
    const status = h("span", { className: "photo-status", textContent: "Nothing selected" });
    const importInput = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp,image/gif", hidden: true, "aria-label": "Choose a photo" });
    const importButton = action("Choose photo", () => importInput.click(), "photo-primary");
    const undoButton = action("↶ Undo", () => { if (!history.length) return; future.push(snapshot()); restore(history.pop()); render(); }, "ghost sm");
    const redoButton = action("↷ Redo", () => { if (!future.length) return; history.push(snapshot()); restore(future.pop()); render(); }, "ghost sm");
    const ratio = h("select", { className: "field photo-ratio", "aria-label": "Crop shape", onchange: () => { savePoint(); state.ratio = ratio.value; render(); } }, ["original", "square", "portrait", "landscape", "wide", "story"].map((v) => h("option", { value: v, textContent: ({ original: "Original crop", square: "Square · 1:1", portrait: "Portrait · 4:5", landscape: "Landscape · 3:2", wide: "Wide · 16:9", story: "Story · 9:16" })[v] })));
    const straighten = h("input", { type: "range", min: "-10", max: "10", value: "0", "aria-label": "Straighten" });
    const straightenRow = h("label", { className: "photo-slider photo-straighten" }, h("span", {}, h("b", { textContent: "Straighten" }), h("output", { textContent: "0°" })), straighten);
    straighten.addEventListener("pointerdown", () => { if (state.image && !gesture) { savePoint(); gesture = true; } });
    straighten.addEventListener("pointerup", () => { gesture = false; });
    straighten.addEventListener("input", () => { state.straighten = Number(straighten.value); straightenRow.querySelector("output").textContent = `${state.straighten}°`; render(); });
    const compare = action("Hold to compare", () => {}, "ghost sm");
    compare.addEventListener("pointerdown", () => { state.before = true; render(); });
    ["pointerup", "pointerleave", "pointercancel"].forEach((event) => compare.addEventListener(event, () => { if (state.before) { state.before = false; render(); } }));
    compare.addEventListener("keydown", (event) => { if ((event.key === " " || event.key === "Enter") && !state.before) { state.before = true; render(); } });
    compare.addEventListener("keyup", () => { if (state.before) { state.before = false; render(); } });
    const autoEnhance = () => { if (!state.image) return toast("Choose a photo first", "bad"); savePoint(); const sample = document.createElement("canvas"); sample.width = sample.height = 32; const sctx = sample.getContext("2d", { willReadFrequently: true }); sctx.drawImage(state.image, 0, 0, 32, 32); const pixels = sctx.getImageData(0, 0, 32, 32).data; let light = 0; for (let i = 0; i < pixels.length; i += 4) light += .2126 * pixels[i] + .7152 * pixels[i + 1] + .0722 * pixels[i + 2]; light /= 1024; state.exposure = Math.max(-35, Math.min(35, Math.round((128 - light) * .38))); state.brilliance = 18; state.contrast = 104; state.saturation = 106; state.filter = "original"; render(); };
    const toolbar = h("div", { className: "photo-toolbar" }, importButton, action("Auto", autoEnhance, "ghost sm"), undoButton, redoButton, compare, action("Reset", () => { if (!state.image) return; savePoint(); Object.assign(state, { brightness: 100, contrast: 100, saturation: 100, warmth: 0, vignette: 0, ratio: "original", rotation: 0, straighten: 0, flip: false, before: false, exposure: 0, brilliance: 0, highlights: 0, shadows: 0, blackPoint: 0, vibrance: 0, tint: 0, filter: "original", filterStrength: 70 }); ratio.value = "original"; render(); }, "ghost sm"), action("Download", () => exportImage(), "photo-primary"));
    const ranges = h("div", { className: "photo-adjustments" });
    const tabs = h("div", { className: "photo-mode-tabs", role: "tablist", "aria-label": "Editing tools" });
    const adjustPanel = h("div", { className: "photo-mode-panel" });
    const filterPanel = h("div", { className: "photo-mode-panel", hidden: true });
    const cropPanel = h("div", { className: "photo-mode-panel", hidden: true }, h("div", { className: "photo-crop-tools" }, ratio,
      action("Rotate", () => { if (!state.image) return; savePoint(); state.rotation = (state.rotation + 90) % 360; render(); }, "ghost sm"),
      action("Flip", () => { if (!state.image) return; savePoint(); state.flip = !state.flip; render(); }, "ghost sm"), straightenRow));
    const changeTab = (tab) => { state.tab = tab; [adjustPanel, filterPanel, cropPanel].forEach((panel, i) => { panel.hidden = i !== ["Adjust", "Filters", "Crop"].indexOf(tab); }); [...tabs.children].forEach((button) => { button.setAttribute("aria-selected", String(button.textContent === tab)); }); };
    ["Adjust", "Filters", "Crop"].forEach((tab) => tabs.append(h("button", { type: "button", role: "tab", className: "photo-mode-tab", textContent: tab, "aria-selected": String(tab === "Adjust"), onclick: () => changeTab(tab) })));
    const controls = [
      ["exposure", "Exposure", -100, 100, 0, ""], ["brilliance", "Brilliance", -100, 100, 0, ""], ["highlights", "Highlights", -100, 100, 0, ""], ["shadows", "Shadows", -100, 100, 0, ""], ["brightness", "Brightness", 55, 145, 100, "%"], ["contrast", "Contrast", 55, 150, 100, "%"], ["blackPoint", "Black point", 0, 70, 0, ""], ["saturation", "Saturation", 0, 180, 100, "%"], ["vibrance", "Vibrance", -100, 100, 0, ""], ["warmth", "Warmth", -60, 60, 0, ""], ["tint", "Tint", -60, 60, 0, ""], ["vignette", "Vignette", 0, 80, 0, "%"]
    ].map(([key, label, min, max, initial, suffix]) => {
      const input = h("input", { type: "range", min: String(min), max: String(max), value: String(initial), "aria-label": label });
      const output = h("output", { textContent: `${initial}${suffix}` });
      input.addEventListener("pointerdown", () => { if (state.image && !gesture) { savePoint(); gesture = true; } });
      input.addEventListener("keydown", () => { if (state.image && !gesture) { savePoint(); gesture = true; } });
      const end = () => { gesture = false; };
      input.addEventListener("pointerup", end); input.addEventListener("change", end);
      input.addEventListener("input", () => { state[key] = Number(input.value); output.textContent = `${input.value}${suffix}`; render(); });
      return h("label", { className: "photo-slider" }, h("span", {}, h("b", { textContent: label }), output), input);
    });
    const syncInputs = () => { controls.forEach((row) => { const input = row.querySelector("input"), prop = input.dataset.prop; input.value = state[prop]; row.querySelector("output").textContent = `${state[prop]}${input.dataset.suffix}`; }); straighten.value = state.straighten; straightenRow.querySelector("output").textContent = `${state.straighten}°`; filterStrength.value = state.filterStrength; filterStrengthRow.querySelector("output").textContent = `${state.filterStrength}%`; filterChoices.querySelectorAll("[data-filter]").forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.filter === state.filter))); };
    const render = () => {
      if (!state.image) { canvas.hidden = true; placeholder.hidden = false; status.textContent = "Nothing selected"; return; }
      canvas.hidden = false; placeholder.hidden = true; ratio.value = state.ratio;
      const im = state.image, max = 2200, scale = Math.min(1, max / Math.max(im.naturalWidth, im.naturalHeight));
      let iw = Math.max(1, Math.round(im.naturalWidth * scale)), ih = Math.max(1, Math.round(im.naturalHeight * scale));
      let cw = iw, ch = ih;
      const desired = ({ square: 1, portrait: 4 / 5, landscape: 3 / 2, wide: 16 / 9, story: 9 / 16 })[state.ratio];
      if (desired) { if (cw / ch > desired) cw = Math.round(ch * desired); else ch = Math.round(cw / desired); }
      const sx = Math.floor((iw - cw) / 2), sy = Math.floor((ih - ch) / 2), rotated = state.rotation % 180 !== 0;
      canvas.width = Math.max(1, rotated ? ch : cw); canvas.height = Math.max(1, rotated ? cw : ch);
      ctx.save(); ctx.clearRect(0, 0, canvas.width, canvas.height); ctx.translate(canvas.width / 2, canvas.height / 2); ctx.rotate((state.rotation + state.straighten) * Math.PI / 180); ctx.scale(state.flip ? -1 : 1, 1);
      const filterScale = state.filterStrength / 100;
      const filterEffect = ({ original: "", vivid: `saturate(${1 + .55 * filterScale}) contrast(${1 + .06 * filterScale})`, warm: `sepia(${.48 * filterScale}) saturate(${1 + .25 * filterScale})`, dramatic: `contrast(${1 + .35 * filterScale}) saturate(${1 + .2 * filterScale})`, mono: `grayscale(${filterScale}) contrast(${1 + .12 * filterScale})`, noir: `grayscale(${filterScale}) contrast(${1 + .42 * filterScale}) brightness(${1 - .08 * filterScale})` })[state.filter];
      const brilliance = state.brilliance / 100;
      const exposure = Math.pow(2, state.exposure / 100);
      const saturation = Math.max(0, state.saturation / 100 + state.vibrance / 180);
      ctx.filter = state.before ? "none" : `${filterEffect} brightness(${state.brightness * exposure * (1 + brilliance * .12)}%) contrast(${state.contrast * (1 + brilliance * .28) / 100} ) saturate(${saturation})`;
      ctx.drawImage(im, sx / scale, sy / scale, cw / scale, ch / scale, -cw / 2, -ch / 2, cw, ch); ctx.filter = "none";
      if (!state.before && state.warmth) { ctx.globalCompositeOperation = "soft-light"; ctx.fillStyle = state.warmth > 0 ? `rgba(255,150,65,${Math.abs(state.warmth) / 280})` : `rgba(65,145,255,${Math.abs(state.warmth) / 350})`; ctx.fillRect(-cw / 2, -ch / 2, cw, ch); ctx.globalCompositeOperation = "source-over"; }
      if (!state.before && state.tint) { ctx.globalCompositeOperation = "soft-light"; ctx.fillStyle = state.tint > 0 ? `rgba(255,70,145,${Math.abs(state.tint) / 360})` : `rgba(70,210,150,${Math.abs(state.tint) / 360})`; ctx.fillRect(-cw / 2, -ch / 2, cw, ch); ctx.globalCompositeOperation = "source-over"; }
      if (!state.before && state.tint) { ctx.globalCompositeOperation = "soft-light"; ctx.fillStyle = state.tint > 0 ? `rgba(255,70,145,${Math.abs(state.tint) / 360})` : `rgba(70,210,150,${Math.abs(state.tint) / 360})`; ctx.fillRect(-cw / 2, -ch / 2, cw, ch); ctx.globalCompositeOperation = "source-over"; }
      if (!state.before && state.highlights) { const alpha = Math.abs(state.highlights) / 360; ctx.globalCompositeOperation = state.highlights > 0 ? "multiply" : "screen"; const g = ctx.createLinearGradient(0, -ch / 2, 0, ch / 2); g.addColorStop(0, `rgba(255,255,255,${alpha})`); g.addColorStop(.58, "#ffffff00"); ctx.fillStyle = g; ctx.fillRect(-cw / 2, -ch / 2, cw, ch); ctx.globalCompositeOperation = "source-over"; }
      if (!state.before && state.shadows) { const alpha = Math.abs(state.shadows) / 320; ctx.globalCompositeOperation = state.shadows > 0 ? "screen" : "multiply"; const g = ctx.createLinearGradient(0, -ch / 2, 0, ch / 2); g.addColorStop(.38, "#ffffff00"); g.addColorStop(1, `rgba(255,255,255,${alpha})`); ctx.fillStyle = g; ctx.fillRect(-cw / 2, -ch / 2, cw, ch); ctx.globalCompositeOperation = "source-over"; }
      if (!state.before && state.blackPoint) { ctx.globalCompositeOperation = "multiply"; ctx.fillStyle = `rgba(20,15,25,${state.blackPoint / 280})`; ctx.fillRect(-cw / 2, -ch / 2, cw, ch); ctx.globalCompositeOperation = "source-over"; }
      if (!state.before && state.vignette) { const radius = Math.max(cw, ch) * .72, g = ctx.createRadialGradient(0, 0, radius * .28, 0, 0, radius); g.addColorStop(0, "#0000"); g.addColorStop(1, `rgba(15,10,24,${state.vignette / 120})`); ctx.fillStyle = g; ctx.fillRect(-cw / 2, -ch / 2, cw, ch); }
      ctx.restore(); status.textContent = `${im.naturalWidth} × ${im.naturalHeight} · ${state.before ? "Original" : state.ratio === "original" ? "Original crop" : `${state.ratio} crop`}`; syncInputs();
    };
    const exportImage = () => { if (!state.image) return; try { const out = document.createElement("canvas"); out.width = canvas.width; out.height = canvas.height; out.getContext("2d").drawImage(canvas, 0, 0); out.toBlob((blob) => { if (!blob) return toast("Could not export this image", "bad"); const a = document.createElement("a"), url = URL.createObjectURL(blob); a.href = url; a.download = `${state.name.replace(/\.[^.]+$/, "")}-pi-hub.png`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1500); toast("Edited photo downloaded", "good"); }, "image/png"); } catch (e) { toast("Could not export this image", "bad"); } };
    importInput.addEventListener("change", () => {
      const file = importInput.files && importInput.files[0]; importInput.value = ""; if (!file) return;
      if (!file.type.startsWith("image/")) return toast("Choose an image file", "bad"); if (file.size > 20 * 1024 * 1024) return toast("Choose a photo under 20 MB", "bad");
      const url = URL.createObjectURL(file), image = new Image(); image.onload = () => { if (state.url) URL.revokeObjectURL(state.url); state.url = url; state.image = image; state.name = file.name || "photo"; Object.assign(state, { brightness: 100, contrast: 100, saturation: 100, warmth: 0, vignette: 0, ratio: "original", rotation: 0, straighten: 0, flip: false, before: false, exposure: 0, brilliance: 0, highlights: 0, shadows: 0, blackPoint: 0, vibrance: 0, tint: 0, filter: "original", filterStrength: 70 }); history = []; future = []; ratio.value = "original"; render(); }; image.onerror = () => { URL.revokeObjectURL(url); toast("That image could not be opened", "bad"); }; image.src = url;
    });
    controls.forEach((row, i) => { row.querySelector("input").dataset.prop = ["exposure", "brilliance", "highlights", "shadows", "brightness", "contrast", "blackPoint", "saturation", "vibrance", "warmth", "tint", "vignette"][i]; row.querySelector("input").dataset.suffix = ["", "", "", "", "%", "%", "", "%", "", "", "", "%"][i]; });
    ranges.append(...controls); adjustPanel.append(h("div", { className: "photo-panel-title", innerHTML: "<b>Light &amp; color</b><small>Fine-tune the details</small>" }), ranges);
    const filterStrength = h("input", { type: "range", min: "0", max: "100", value: "70", "aria-label": "Filter strength" });
    const filterStrengthRow = h("label", { className: "photo-slider photo-filter-strength" }, h("span", {}, h("b", { textContent: "Strength" }), h("output", { textContent: "70%" })), filterStrength);
    filterStrength.addEventListener("pointerdown", () => { if (state.image && !gesture) { savePoint(); gesture = true; } });
    filterStrength.addEventListener("pointerup", () => { gesture = false; });
    filterStrength.addEventListener("input", () => { state.filterStrength = Number(filterStrength.value); filterStrengthRow.querySelector("output").textContent = `${state.filterStrength}%`; render(); });
    const filterChoices = h("div", { className: "photo-presets photo-filters" });
    [["Original", "original"], ["Vivid", "vivid"], ["Warm", "warm"], ["Dramatic", "dramatic"], ["Mono", "mono"], ["Noir", "noir"]].forEach(([name, id]) => { const button = action(name, () => { if (!state.image) return toast("Choose a photo first", "bad"); savePoint(); state.filter = id; render(); }, "ghost sm"); button.dataset.filter = id; filterChoices.append(button); });
    filterPanel.append(h("div", { className: "photo-panel-title", innerHTML: "<b>Looks</b><small>Choose a look, then set its strength</small>" }), filterChoices, filterStrengthRow);
    const section = h("div", { className: "photo-studio" }, h("div", { className: "photo-intro" }, h("div", {}, h("span", { className: "photo-eyebrow", textContent: "YOUR PRIVATE DARKROOM" }), h("h3", { textContent: "A little light. A whole new feeling." }), h("p", { textContent: "Crop, tune, and export a fresh copy. Your original stays untouched." })), h("span", { className: "photo-local-badge", textContent: "⌂ On this device" })), h("div", { className: "photo-workspace" }, h("section", { className: "photo-preview-panel" }, h("div", { className: "photo-preview-head" }, h("b", { textContent: "Canvas" }), status), frame, toolbar), h("aside", { className: "photo-edit-panel" }, tabs, adjustPanel, filterPanel, cropPanel)), h("p", { className: "photo-footnote", textContent: "Images are processed in this browser. Pi Hub never uploads or saves your photo." }), importInput);
    fill(body, section);
    render();
  }, { full: true });
}
