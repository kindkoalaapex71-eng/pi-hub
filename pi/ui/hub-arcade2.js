/* More Pi Hub games and creative apps. Everything here runs locally in the browser. */
"use strict";

APPS.push(
  ["livinggarden", "Living Garden", "Grow a tiny ecosystem that keeps changing", "#4ade80", '<path d="M12 21V9M12 12C5 12 4 7 4 4c5 0 8 2 8 8ZM12 15c0-5 3-8 8-8 0 4-1 9-8 9"/>', () => openLivingGarden()],
  ["shadowmaze", "Shadow Maze", "A fresh maze every time. Find the exit.", "#818cf8", '<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6zM10 7h4M7 10v4M17 10v4M10 17h4"/>', () => openShadowMaze()],
  ["codebreaker", "Codebreaker", "Crack the secret color sequence", "#f472b6", '<circle cx="7" cy="7" r="3"/><circle cx="17" cy="7" r="3"/><circle cx="7" cy="17" r="3"/><circle cx="17" cy="17" r="3"/>', () => openCodebreaker()],
  ["starbreaker", "Starbreaker", "An arcade paddle game with glowing bricks", "#38bdf8", '<path d="M4 19h16M5 6h4v3H5zM10 6h4v3h-4zM15 6h4v3h-4zM12 11v4"/><circle cx="12" cy="16" r="1"/>', () => openStarbreaker()],
  ["pixelstudio", "Pixel Studio", "Draw a tiny sprite and export it as PNG", "#fb923c", '<path d="M4 4h5v5H4zM10 4h5v5h-5zM16 4h4v5h-4zM4 10h5v5H4zM16 10h4v5h-4zM4 16h5v4H4zM10 16h5v4h-5zM16 16h4v4h-4z"/>', () => openPixelStudio()],
  ["ideaboard", "Idea Board", "Arrange sticky notes into a little plan", "#facc15", '<path d="M5 4h14v13H9l-4 3zM8 8h8M8 12h5"/>', () => openIdeaBoard()],
  ["promptradar", "Prompt Radar", "Spin up a creative challenge in one tap", "#e879f9", '<circle cx="12" cy="12" r="9"/><path d="M12 3v9l6 6M3 12h9"/>', () => openPromptRadar()],
  ["contrastlab", "Contrast Lab", "Check color contrast before you ship", "#22d3ee", '<path d="M12 3a9 9 0 1 0 0 18z"/><path d="M12 3v18M15 7h3M15 12h4M15 17h3"/>', () => openContrastLab()],
  ["morseterminal", "Morse Terminal", "Translate secret messages into dots and dashes", "#34d399", '<path d="M4 12h2M10 12h2M16 12h4M4 6h4M12 6h8M4 18h8M16 18h4"/>', () => openMorseTerminal()],
  ["badgeforge", "Badge Forge", "Design and download a tiny SVG emblem", "#f97316", '<path d="m12 3 3 2 4-.2.2 4 2 3-2 3-4 .2-3 2-3-2-4 .2-.2-4-2-3 2-3 .2-4 4 .2z"/><circle cx="12" cy="12" r="3"/>', () => openBadgeForge()]
);

function openLivingGarden() {
  openSheet("livinggarden", "Living Garden", (body) => {
    const key = "livingGarden", species = [["fern", "Fern", "\u{1F33F}"], ["bloom", "Glow bloom", "\u{1F33C}"], ["mushroom", "Mooncap", "\u{1F344}"]];
    let state; try { state = JSON.parse(store.get(key, "{}")); } catch (e) { state = {}; }
    if (!Array.isArray(state.garden) || state.garden.length !== 12) state = { garden: Array(12).fill(null), seeds: 5, water: 8, harvest: 0, tick: 0, weather: "sun" };
    state.seeds ??= 5; state.water ??= 8; state.harvest ??= 0; state.tick ??= 0; state.weather ??= "sun";
    let selected = "fern";
    const grid = h("div", { className: "living-garden-grid" }), status = h("div", { className: "garden-status" }), sky = h("div", { className: `garden-sky ${state.weather}` }),
      weather = btn("Change weather", "sm", async () => { state.weather = ({ sun: "rain", rain: "mist", mist: "sun" })[state.weather]; save(); paint(); });
    const save = () => store.set(key, JSON.stringify(state));
    const paint = () => {
      sky.className = `garden-sky ${state.weather}`;
      fill(status, h("span", { textContent: `Seeds ${state.seeds}  ·  Water ${state.water}  ·  Harvest ${state.harvest}` }), h("span", { textContent: `Day ${Math.floor(state.tick / 12) + 1}` }), weather);
      fill(grid, state.garden.map((plant, i) => {
        const glyph = !plant ? "·" : plant.stage === 0 ? "•" : plant.stage === 1 ? "\u{1F331}" : plant.stage === 2 ? species.find((s) => s[0] === plant.kind)?.[2] || "*" : plant.kind === "mushroom" ? "\u{1F344}" : "\u{1F33C}";
        return h("button", { type: "button", className: `garden-tile${plant ? ` ${plant.kind} stage-${plant.stage}` : " soil"}`,
        title: plant ? `${species.find((s) => s[0] === plant.kind)?.[1] || "Plant"} · ${plant.stage >= 3 ? "Ready to harvest" : "Tap to water"}` : "Plant a seed",
        textContent: glyph, onclick: () => {
          if (!plant) { if (!state.seeds) return toast("No seeds left. Harvest a plant to earn more."); state.garden[i] = { kind: selected, stage: 0, moisture: 2, growth: 0 }; state.seeds--; }
          else if (plant.stage >= 3) { state.garden[i] = null; state.seeds += 2; state.harvest++; toast("Harvest collected! Two seeds returned.", "good"); }
          else if (state.water > 0) { plant.moisture = Math.min(8, plant.moisture + 3); state.water--; }
          else toast("Your water tank is empty. Wait for rain.");
          save(); paint();
        } });
      }));
    };
    const select = h("div", { className: "garden-species" }, species.map(([id, name, icon]) => { const b = h("button", { type: "button", className: "btn sm", textContent: `${icon} ${name}`, onclick: () => { selected = id; for (const x of select.children) x.setAttribute("aria-pressed", String(x.dataset.species === id)); } }); b.dataset.species = id; return b; }));
    const step = () => {
      if (sheetName !== "livinggarden") return;
      state.tick++;
      if (state.tick % 12 === 0) state.weather = ["sun", "rain", "mist"][Math.floor(Math.random() * 3)];
      for (const plant of state.garden) if (plant) {
        if (state.weather === "rain") plant.moisture = Math.min(8, plant.moisture + 1);
        if (state.tick % (state.weather === "sun" ? 3 : 2) === 0 && state.weather !== "mist") plant.moisture = Math.max(0, plant.moisture - 1);
        if (plant.stage < 3 && plant.moisture > 0) { plant.growth += state.weather === "rain" ? 2 : 1; if (plant.growth >= 5) { plant.growth = 0; plant.stage++; } }
      }
      save(); paint();
    };
    const interval = setInterval(() => { if (sheetName !== "livinggarden") return clearInterval(interval); step(); }, 2200);
    fill(body, h("div", { className: "living-garden" }, sky, h("div", { className: "row garden-toolbar" }, h("span", { className: "grow", textContent: "Plant a seed, water it, and watch the weather reshape your garden." }), status), select, grid,
      h("small", { className: "muted", textContent: "The garden changes every few seconds while you visit. Rain fills the soil; sun dries it; harvesting gives you seeds back." })));
    paint();
  }, { full: true });
}

function openShadowMaze() {
  openSheet("shadowmaze", "Shadow Maze", (body) => {
    let size = 8, cells, player, visited, moves, done, cleanup;
    const grid = h("div", { className: "shadow-maze-grid" }), info = h("div", { className: "row" }), message = h("p", { className: "muted" });
    const generate = () => {
      cells = Array.from({ length: size * size }, () => ({ n: true, e: true, s: true, w: true }));
      const seen = new Set([0]), stack = [0];
      while (stack.length) {
        const i = stack[stack.length - 1], x = i % size, y = Math.floor(i / size);
        const options = [[x, y - 1, "n", "s"], [x + 1, y, "e", "w"], [x, y + 1, "s", "n"], [x - 1, y, "w", "e"]].filter(([nx, ny]) => nx >= 0 && nx < size && ny >= 0 && ny < size && !seen.has(ny * size + nx));
        if (!options.length) { stack.pop(); continue; }
        const [nx, ny, wall, other] = options[Math.floor(Math.random() * options.length)], j = ny * size + nx;
        cells[i][wall] = cells[j][other] = false; seen.add(j); stack.push(j);
      }
      player = 0; visited = new Set([0]); moves = 0; done = false; message.textContent = "Find the glowing exit. Arrow keys work too."; paint();
    };
    const paint = () => {
      grid.style.setProperty("--maze-size", size);
      fill(info, h("b", { className: "grow", textContent: `Steps ${moves}` }), h("label", { className: "row", textContent: "Maze size " }, h("select", { className: "field", value: String(size), onchange: (e) => { size = Number(e.target.value); generate(); } }, ...[6, 8, 10].map((n) => h("option", { value: n, textContent: `${n} × ${n}` })))));
      const sizeSelect = info.querySelector("select"); if (sizeSelect) sizeSelect.value = String(size);
      fill(grid, cells.map((cell, i) => {
        const x = i % size, y = Math.floor(i / size), shown = visited.has(i) || i === size * size - 1;
        return h("button", { type: "button", className: `maze-cell${shown ? " explored" : ""}${i === player ? " current" : ""}${i === size * size - 1 ? " exit" : ""}`,
          style: `border-top:${cell.n ? 2 : 1}px solid ${cell.n ? "#9b8bff" : "#473c70"};border-right:${cell.e ? 2 : 1}px solid ${cell.e ? "#9b8bff" : "#473c70"};border-bottom:${cell.s ? 2 : 1}px solid ${cell.s ? "#9b8bff" : "#473c70"};border-left:${cell.w ? 2 : 1}px solid ${cell.w ? "#9b8bff" : "#473c70"}`,
          textContent: i === player ? "P" : i === size * size - 1 ? "✦" : shown ? "·" : "", ariaLabel: i === player ? "You are here" : i === size * size - 1 ? "Exit" : "Maze cell", onclick: () => { const dx = x - player % size, dy = y - Math.floor(player / size); if (Math.abs(dx) + Math.abs(dy) === 1) move(dx, dy); } });
      }));
    };
    const move = (dx, dy) => {
      if (done) return;
      const x = player % size, y = Math.floor(player / size), wall = dx > 0 ? "e" : dx < 0 ? "w" : dy > 0 ? "s" : "n";
      if (cells[player][wall]) return;
      player = (y + dy) * size + x + dx; visited.add(player); moves++;
      if (player === size * size - 1) { done = true; message.textContent = `You escaped in ${moves} steps. The maze is already changing again.`; party(true); }
      paint();
    };
    const keyboard = (e) => { if (sheetName !== "shadowmaze") return; const d = { ArrowUp: [0, -1], w: [0, -1], ArrowDown: [0, 1], s: [0, 1], ArrowLeft: [-1, 0], a: [-1, 0], ArrowRight: [1, 0], d: [1, 0] }[e.key]; if (d) { e.preventDefault(); move(...d); } };
    const newMaze = btn("New maze", "main", async () => generate());
    fill(body, h("div", { className: "shadow-maze" }, info, grid, message, newMaze, h("small", { className: "muted", textContent: "Move with the arrow buttons or keyboard. Each new maze is procedurally carved." })));
    window.addEventListener("keydown", keyboard); cleanup = setInterval(() => { if (sheetName !== "shadowmaze") { window.removeEventListener("keydown", keyboard); clearInterval(cleanup); } }, 700);
    generate();
  }, { full: true });
}

function openCodebreaker() {
  openSheet("codebreaker", "Codebreaker", (body) => {
    const colors = ["#fb7185", "#fb923c", "#facc15", "#4ade80", "#38bdf8", "#a78bfa"], names = ["Coral", "Orange", "Gold", "Mint", "Blue", "Violet"];
    let code = [], guess = [0, 1, 2, 3], rows = [], locked = false, activeSlot = 0;
    const history = h("div", { className: "code-history" }), slots = h("div", { className: "code-slots" }), palette = h("div", { className: "code-palette" }), message = h("p", { className: "muted" });
    const newGame = () => { code = Array.from({ length: 4 }, () => Math.floor(Math.random() * colors.length)); guess = [0, 1, 2, 3]; rows = []; locked = false; activeSlot = 0; message.textContent = "Crack the 4-color code in 8 guesses. Duplicates are allowed."; paint(); };
    const paint = () => {
      fill(history, rows.length ? rows.map((r, i) => h("div", { className: "code-row" }, h("small", { textContent: `${String(i + 1).padStart(2, "0")}` }), ...r.guess.map((n) => h("i", { className: "code-peg", style: `--peg:${colors[n]}` })), h("span", { className: "code-feedback", textContent: `${r.exact} exact · ${r.close} close` }))) : empty("No guesses yet", "Build a guess from the color row below."));
      fill(slots, guess.map((n, i) => h("button", { type: "button", className: `code-peg guess-peg${activeSlot === i ? " active" : ""}`, style: `--peg:${colors[n]}`, ariaLabel: `Slot ${i + 1}: ${names[n]}. Tap to select.`, title: `${names[n]} · select slot`, onclick: () => { activeSlot = i; paint(); } })));
      fill(palette, colors.map((c, i) => h("button", { type: "button", className: "code-color", style: `--peg:${c}`, title: names[i], ariaLabel: names[i], onclick: () => { guess[activeSlot] = i; paint(); } })));
    };
    const submit = btn("Check code", "main", async () => {
      if (locked) return;
      const remainingCode = [], remainingGuess = []; let exact = 0;
      for (let i = 0; i < 4; i++) if (guess[i] === code[i]) exact++; else { remainingCode.push(code[i]); remainingGuess.push(guess[i]); }
      let close = 0; for (const color of colors.map((_, i) => i)) close += Math.min(remainingCode.filter((x) => x === color).length, remainingGuess.filter((x) => x === color).length);
      rows.push({ guess: [...guess], exact, close });
      if (exact === 4) { locked = true; message.textContent = `Code cracked in ${rows.length} guess${rows.length === 1 ? "" : "es"}!`; party(true); }
      else if (rows.length === 8) { locked = true; message.textContent = `Out of guesses. Code: ${code.map((n) => names[n]).join(" · ")}`; }
      else message.textContent = "Feedback counts colors only. Position is part of the mystery.";
      paint();
    });
    fill(body, h("div", { className: "codebreaker" }, history, h("div", { className: "code-input" }, h("div", {}, h("b", { textContent: "Your guess" }), slots, palette), submit), message, btn("New code", "sm ghost", async () => newGame())));
    newGame();
  }, { full: true });
}

function openStarbreaker() {
  openSheet("starbreaker", "Starbreaker", (body) => {
    const canvas = h("canvas", { className: "starbreaker-canvas", width: 640, height: 420, tabIndex: 0, ariaLabel: "Starbreaker game canvas" }), ctx = canvas.getContext("2d"), score = h("div", { className: "row muted" }), message = h("span", { className: "muted" }), launch = btn("Launch ball", "main", async () => { if (ended) reset(); if (!launched) launched = true; });
    let paddle = 280, ball = { x: 320, y: 352, vx: 3.2, vy: -3.8 }, bricks = [], points = 0, lives = 3, launched = false, ended = false, raf = 0;
    const reset = () => { cancelAnimationFrame(raf); points = 0; lives = 3; launched = false; ended = false; paddle = 280; ball = { x: 320, y: 352, vx: 3.2, vy: -3.8 }; bricks = Array.from({ length: 40 }, (_, i) => ({ x: 30 + i % 8 * 73, y: 44 + Math.floor(i / 8) * 27, on: true, hue: 185 + Math.floor(i / 8) * 16 })); launch.textContent = "Launch ball"; message.textContent = ""; draw(); };
    const draw = () => {
      if (sheetName !== "starbreaker") return;
      ctx.clearRect(0, 0, 640, 420); ctx.fillStyle = "#080b1a"; ctx.fillRect(0, 0, 640, 420);
      for (const b of bricks) if (b.on) { ctx.fillStyle = `hsl(${b.hue} 88% 62%)`; ctx.shadowColor = ctx.fillStyle; ctx.shadowBlur = 12; ctx.fillRect(b.x, b.y, 62, 15); }
      ctx.shadowBlur = 0; ctx.fillStyle = "#d8ccff"; ctx.fillRect(paddle, 390, 82, 10); ctx.beginPath(); ctx.arc(ball.x, ball.y, 7, 0, Math.PI * 2); ctx.fillStyle = "#fff"; ctx.shadowColor = "#b5a5ff"; ctx.shadowBlur = 15; ctx.fill(); ctx.shadowBlur = 0;
      score.textContent = `Score ${points}   ·   Lives ${lives}   ·   ${ended ? "Round over" : launched ? "In play" : "Ready"}`;
      if (!ended && launched) {
        ball.x += ball.vx; ball.y += ball.vy;
        if (ball.x < 7 || ball.x > 633) ball.vx *= -1; if (ball.y < 7) ball.vy *= -1;
        if (ball.y > 380 && ball.x > paddle - 6 && ball.x < paddle + 88) { ball.vy = -Math.abs(ball.vy); ball.vx += (ball.x - (paddle + 41)) * .055; }
        for (const b of bricks) if (b.on && ball.x > b.x && ball.x < b.x + 62 && ball.y > b.y && ball.y < b.y + 15) { b.on = false; ball.vy *= -1; points += 10; break; }
        if (ball.y > 424) { lives--; launched = false; ball = { x: paddle + 41, y: 378, vx: 3.2, vy: -3.8 }; launch.textContent = lives ? "Launch again" : "Play again"; if (!lives) ended = true; }
        if (bricks.every((b) => !b.on)) { ended = true; message.textContent = "All stars cleared!"; }
      }
      if (!ended) raf = requestAnimationFrame(draw);
    };
    const move = (e) => { const r = canvas.getBoundingClientRect(); paddle = Math.max(0, Math.min(558, (e.clientX - r.left) / r.width * 640 - 41)); if (!launched) ball.x = paddle + 41; };
    canvas.addEventListener("pointermove", move); canvas.addEventListener("pointerdown", (e) => { canvas.setPointerCapture(e.pointerId); if (!launched) { launched = true; launch.textContent = "Ball in play"; } });
    const key = (e) => { if (sheetName !== "starbreaker") return; if (e.key === "ArrowLeft") { paddle = Math.max(0, paddle - 28); e.preventDefault(); } if (e.key === "ArrowRight") { paddle = Math.min(558, paddle + 28); e.preventDefault(); } if (e.key === " " && !launched) { launched = true; e.preventDefault(); } };
    window.addEventListener("keydown", key); const cleanup = setInterval(() => { if (sheetName !== "starbreaker") { cancelAnimationFrame(raf); window.removeEventListener("keydown", key); clearInterval(cleanup); } }, 500);
    fill(body, h("div", { className: "starbreaker" }, score, canvas, h("div", { className: "row" }, launch, btn("Restart", "sm ghost", async () => reset())), h("small", { className: "muted", textContent: "Move your pointer or use the arrow keys. Tap the game to launch." }), message));
    reset();
  }, { full: true });
}

function openPixelStudio() {
  openSheet("pixelstudio", "Pixel Studio", (body) => {
    const n = 16, key = "pixelStudioArt", colors = ["#f8fafc", "#0f172a", "#ef4444", "#f97316", "#eab308", "#22c55e", "#06b6d4", "#3b82f6", "#8b5cf6", "#ec4899", "#92400e", "#64748b"];
    let pixels; try { pixels = JSON.parse(store.get(key, "[]")); } catch (e) { pixels = []; } if (!Array.isArray(pixels) || pixels.length !== n * n) pixels = Array(n * n).fill("");
    let color = colors[2], drawing = false, history = [];
    const canvas = h("canvas", { className: "pixel-studio-canvas", width: 512, height: 512, ariaLabel: "16 by 16 pixel drawing canvas" }), ctx = canvas.getContext("2d"), swatches = h("div", { className: "pixel-swatches" });
    const paint = () => { ctx.clearRect(0, 0, 512, 512); ctx.fillStyle = "#0d1020"; ctx.fillRect(0, 0, 512, 512); for (let i = 0; i < pixels.length; i++) { const x = i % n, y = Math.floor(i / n); if (pixels[i]) { ctx.fillStyle = pixels[i]; ctx.fillRect(x * 32, y * 32, 32, 32); } ctx.strokeStyle = "#ffffff18"; ctx.strokeRect(x * 32, y * 32, 32, 32); } };
    const cell = (e) => { const r = canvas.getBoundingClientRect(), x = Math.floor((e.clientX - r.left) / r.width * n), y = Math.floor((e.clientY - r.top) / r.height * n); if (x < 0 || y < 0 || x >= n || y >= n) return; pixels[y * n + x] = color; store.set(key, JSON.stringify(pixels)); paint(); };
    canvas.addEventListener("pointerdown", (e) => { drawing = true; history.push([...pixels]); if (history.length > 30) history.shift(); canvas.setPointerCapture(e.pointerId); cell(e); }); canvas.addEventListener("pointermove", (e) => { if (drawing) cell(e); }); canvas.addEventListener("pointerup", () => { drawing = false; }); canvas.addEventListener("pointercancel", () => { drawing = false; });
    fill(swatches, colors.map((c) => h("button", { type: "button", className: "pixel-swatch", style: `--pixel:${c}`, title: c, ariaLabel: `Select ${c}`, onclick: () => { color = c; for (const x of swatches.children) x.classList.toggle("selected", x.style.getPropertyValue("--pixel") === c); } })));
    const undo = btn("Undo", "sm", async () => { if (history.length) { pixels = history.pop(); store.set(key, JSON.stringify(pixels)); paint(); } });
    const clear = btn("Clear", "sm ghost", async () => { history.push([...pixels]); pixels = Array(n * n).fill(""); store.set(key, JSON.stringify(pixels)); paint(); });
    const exportPng = btn("Download PNG", "main", async () => { const out = h("canvas", { width: n, height: n }), c = out.getContext("2d"); pixels.forEach((v, i) => { if (v) { c.fillStyle = v; c.fillRect(i % n, Math.floor(i / n), 1, 1); } }); const a = h("a", { href: out.toDataURL("image/png"), download: "pi-hub-pixel-art.png" }); a.click(); });
    fill(body, h("div", { className: "pixel-studio" }, canvas, swatches, h("div", { className: "row" }, undo, clear, exportPng), h("small", { className: "muted", textContent: "Draw with a finger or mouse. Your 16×16 sprite saves in this browser." })));
    paint();
  }, { full: true });
}

function openIdeaBoard() {
  openSheet("ideaboard", "Idea Board", (body) => {
    const key = "ideaBoard", colors = ["#fef3c7", "#dbeafe", "#dcfce7", "#fce7f3", "#ede9fe"];
    let notes; try { notes = JSON.parse(store.get(key, "[]")); } catch (e) { notes = []; } if (!Array.isArray(notes)) notes = [];
    const board = h("div", { className: "idea-board" }), input = h("input", { className: "field", placeholder: "Add a thought to the board", maxLength: 100 });
    const save = () => store.set(key, JSON.stringify(notes));
    const paint = () => {
      fill(board, notes.map((note, i) => {
        const item = h("article", { className: "idea-sticky", style: `left:${note.x}%;top:${note.y}%;--sticky:${colors[note.c % colors.length]}` }, h("span", { textContent: note.text }), h("button", { type: "button", ariaLabel: "Remove note", textContent: "×", onclick: (e) => { e.stopPropagation(); notes.splice(i, 1); save(); paint(); } }));
        let start = null;
        item.addEventListener("pointerdown", (e) => { if (e.target.tagName === "BUTTON") return; start = { x: e.clientX, y: e.clientY, left: note.x, top: note.y }; item.setPointerCapture(e.pointerId); });
        item.addEventListener("pointermove", (e) => { if (!start) return; const r = board.getBoundingClientRect(); note.x = Math.max(1, Math.min(78, start.left + (e.clientX - start.x) / r.width * 100)); note.y = Math.max(2, Math.min(75, start.top + (e.clientY - start.y) / r.height * 100)); item.style.left = `${note.x}%`; item.style.top = `${note.y}%`; });
        item.addEventListener("pointerup", () => { if (start) save(); start = null; }); item.addEventListener("pointercancel", () => { start = null; }); return item;
      }));
    };
    const add = btn("Pin thought", "main", async () => { const text = input.value.trim(); if (!text) return input.focus(); notes.push({ text, x: 6 + Math.random() * 60, y: 6 + Math.random() * 60, c: Math.floor(Math.random() * colors.length) }); input.value = ""; save(); paint(); });
    input.onkeydown = (e) => { if (e.key === "Enter") add.click(); };
    fill(body, h("div", { className: "row nowrap" }, input, add), board, h("small", { className: "muted", textContent: "Drag notes around to find the shape of your idea. The board saves locally." })); paint();
  }, { full: true });
}

function openPromptRadar() {
  openSheet("promptradar", "Prompt Radar", (body) => {
    const sets = {
      Make: ["Invent a tiny machine that solves an absurdly specific problem.", "Design a room for a creature that has never existed.", "Create a logo for a moon-run bakery.", "Build a tool that makes waiting feel like play."],
      Write: ["Write a postcard from a city that only appears at dusk.", "Tell a story using a key, a thunderstorm, and one missing shoe.", "Describe the best day of a very confused robot.", "Write a dialogue where nobody answers the question asked."],
      Notice: ["Find five circles around you and give each a secret job.", "Take a 30-second sound map of the room.", "Notice a color you usually ignore. Find three shades of it.", "Look out a window and invent the weather's backstory."],
      Play: ["Draw a creature using only 12 lines.", "Make up a handshake for two astronauts.", "Name a new holiday and its ridiculous tradition.", "Build the world's tiniest museum from nearby objects."]
    };
    let category = "Make", used = new Set();
    const card = h("div", { className: "prompt-card" }), select = seg(Object.keys(sets).map((x) => [x, x]), category, (v) => { category = v; used = new Set(); next(); });
    const next = () => { const available = sets[category].map((_, i) => i).filter((i) => !used.has(i)); if (!available.length) used = new Set(); const i = (used.size ? available : sets[category].map((_, n) => n))[Math.floor(Math.random() * (used.size ? available.length : sets[category].length))]; used.add(i); card.textContent = sets[category][i]; };
    fill(body, select, card, h("div", { className: "row" }, btn("New prompt", "main", async () => next()), btn("Copy prompt", "sm", async () => { try { await navigator.clipboard.writeText(card.textContent); toast("Prompt copied", "good"); } catch (e) { toast(card.textContent); } })));
    next();
  }, { full: true });
}

function openContrastLab() {
  openSheet("contrastlab", "Contrast Lab", (body) => {
    const fg = h("input", { type: "color", value: "#18243a", ariaLabel: "Text color" }), bg = h("input", { type: "color", value: "#f8fafc", ariaLabel: "Background color" }), sample = h("div", { className: "contrast-sample", textContent: "The quick brown fox jumps over the lazy dog." }), result = h("div", { className: "contrast-result" });
    const luminance = (hex) => { const rgb = hex.slice(1).match(/.{2}/g).map((v) => parseInt(v, 16) / 255).map((v) => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2]; };
    const paint = () => { sample.style.color = fg.value; sample.style.background = bg.value; const a = luminance(fg.value), b = luminance(bg.value), ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05); fill(result, h("b", { textContent: `${ratio.toFixed(2)} : 1` }), h("span", { className: ratio >= 4.5 ? "pass" : "fail", textContent: ratio >= 7 ? "AAA normal text" : ratio >= 4.5 ? "AA normal text" : ratio >= 3 ? "Large text only" : "Needs more contrast" })); };
    fg.oninput = bg.oninput = paint;
    fill(body, h("div", { className: "contrast-lab" }, h("div", { className: "row" }, h("label", {}, "Text ", fg), h("label", {}, "Background ", bg), btn("Swap", "sm", async () => { const x = fg.value; fg.value = bg.value; bg.value = x; paint(); })), sample, result, h("small", { className: "muted", textContent: "WCAG contrast ratio preview for the selected text and background colors." })));
    paint();
  }, { full: true });
}

function openMorseTerminal() {
  openSheet("morseterminal", "Morse Terminal", (body) => {
    const map = { A: ".-", B: "-...", C: "-.-.", D: "-..", E: ".", F: "..-.", G: "--.", H: "....", I: "..", J: ".---", K: "-.-", L: ".-..", M: "--", N: "-.", O: "---", P: ".--.", Q: "--.-", R: ".-.", S: "...", T: "-", U: "..-", V: "...-", W: ".--", X: "-..-", Y: "-.--", Z: "--..", 0: "-----", 1: ".----", 2: "..---", 3: "...--", 4: "....-", 5: ".....", 6: "-....", 7: "--...", 8: "---..", 9: "----." };
    const reverse = Object.fromEntries(Object.entries(map).map(([k, v]) => [v, k]));
    const input = h("textarea", { className: "field", placeholder: "Type words or Morse code", style: "min-height:140px" }), output = h("textarea", { className: "field", placeholder: "Translation appears here", style: "min-height:140px", readOnly: true }), mode = h("select", { className: "field" }, h("option", { value: "encode", textContent: "Text to Morse" }), h("option", { value: "decode", textContent: "Morse to text" }));
    const translate = () => { if (mode.value === "encode") output.value = input.value.toUpperCase().split(/\s+/).map((word) => [...word].map((c) => map[c] || "").filter(Boolean).join(" ")).join("   "); else output.value = input.value.trim().split(/\s{2,}|\/|\n/).map((word) => word.trim().split(/\s+/).map((code) => reverse[code] || "").join("")).join(" "); };
    input.oninput = mode.onchange = translate;
    fill(body, h("div", { className: "morse-terminal" }, h("div", { className: "row" }, mode, btn("Swap", "sm", async () => { mode.value = mode.value === "encode" ? "decode" : "encode"; const t = input.value; input.value = output.value; output.value = t; translate(); })), input, output, btn("Copy result", "main", async () => { try { await navigator.clipboard.writeText(output.value); toast("Copied", "good"); } catch (e) { toast(output.value); } }), h("small", { className: "muted", textContent: "Separate letters with spaces and words with / or a new line to decode." })));
  }, { full: true });
}

function openBadgeForge() {
  openSheet("badgeforge", "Badge Forge", (body) => {
    const title = h("input", { className: "field", value: "PI HUB EXPLORER", maxLength: 24, ariaLabel: "Badge title" }), subtitle = h("input", { className: "field", value: "CURIOUS BY DESIGN", maxLength: 28, ariaLabel: "Badge subtitle" }), color = h("input", { type: "color", value: "#a78bfa", ariaLabel: "Badge color" }), mark = h("select", { className: "field" }, ...[["✦", "Star"], ["✿", "Flower"], ["◈", "Gem"], ["☾", "Moon"], ["⚡", "Bolt"]].map(([v, name]) => h("option", { value: v, textContent: name })));
    const preview = h("div", { className: "badge-preview" }), paint = () => fill(preview, h("div", { className: "badge-mark", style: `--badge:${color.value}`, textContent: mark.value }), h("div", { className: "badge-title", textContent: title.value || "YOUR TITLE" }), h("div", { className: "badge-subtitle", textContent: subtitle.value || "YOUR MOTTO" }));
    title.oninput = subtitle.oninput = color.oninput = mark.onchange = paint;
    const download = btn("Download SVG", "main", async () => { const safe = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&apos;" })[c]); const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="720" height="480" viewBox="0 0 720 480"><rect x="10" y="10" width="700" height="460" rx="56" fill="#111629" stroke="${color.value}" stroke-width="8"/><circle cx="360" cy="145" r="70" fill="${color.value}"/><text x="360" y="171" text-anchor="middle" font-size="76" fill="#111629">${safe(mark.value)}</text><text x="360" y="300" text-anchor="middle" font-family="sans-serif" font-size="36" font-weight="700" fill="#fff">${safe(title.value)}</text><text x="360" y="360" text-anchor="middle" font-family="sans-serif" font-size="20" letter-spacing="4" fill="${color.value}">${safe(subtitle.value)}</text></svg>`; const a = h("a", { href: URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" })), download: "pi-hub-badge.svg" }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); });
    fill(body, h("div", { className: "badge-forge" }, preview, h("div", { className: "badge-controls" }, title, subtitle, h("div", { className: "row" }, color, mark), download)));
    paint();
  }, { full: true });
}
