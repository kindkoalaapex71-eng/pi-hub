/* Pi Hub extra mini apps. Small, local-first experiments that keep state in the browser. */
"use strict";

APPS.push(
  ["moodroom", "Mood Room", "Remix your own animated atmosphere", "#38bdf8", '<path d="M3 17c3-8 6 8 9 0s6 8 9 0"/><circle cx="7" cy="7" r="2"/><circle cx="17" cy="6" r="1"/>', () => openMoodRoom()],
  ["pixelpet", "Pixel Pet", "A tiny creature with big feelings", "#fb7185", '<circle cx="12" cy="12" r="8"/><path d="M9 10h.01M15 10h.01M9 15c2 2 4 2 6 0M8 4 5 2M16 4l3-2"/>', () => openPixelPet()],
  ["memorymatch", "Memory Match", "Flip cards. Find the pairs. Beat your best.", "#f472b6", '<rect x="4" y="4" width="7" height="7" rx="2"/><rect x="13" y="4" width="7" height="7" rx="2"/><rect x="4" y="13" width="7" height="7" rx="2"/><rect x="13" y="13" width="7" height="7" rx="2"/>', () => openMemoryMatch()],
  ["reactionlab", "Reaction Lab", "Measure your reflexes under pressure", "#fbbf24", '<path d="M13 2 4 14h7l-1 8 10-12h-7z"/>', () => openReactionLab()],
  ["colorlab", "Color Lab", "Generate, lock, save and copy palettes", "#a78bfa", '<circle cx="12" cy="12" r="9"/><path d="M8 9h.01M15 8h.01M17 14h.01M10 16h.01"/>', () => openColorLab()],
  ["storyportal", "Story Portal", "Choose the next door in a tiny adventure", "#fb923c", '<path d="M4 4h16v16H4zM8 8h3v3H8zM14 8h2M14 10h2M8 14h8M8 17h5"/>', () => openStoryPortal()],
  ["wordsprint", "Word Sprint", "Unscramble words before the clock runs out", "#22d3ee", '<path d="M4 6h16M4 12h10M4 18h16M18 10l2 2-2 2"/>', () => openWordSprint()],
  ["dungeondive", "Dungeon Dive", "Explore a tiny foggy maze for treasure", "#34d399", '<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6zM10 7h4M7 10v4M17 10v4M10 17h4"/>', () => openDungeonDive()],
  ["worldclock", "World Clock", "Keep your favorite time zones together", "#60a5fa", '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2M3 12h2M19 12h2M12 3v2M12 19v2"/>', () => openWorldClock()],
  ["beatmachine", "Beat Machine", "Tap a pattern and make a little loop", "#e879f9", '<path d="M4 19V5m5 14V9m5 10V3m5 16v-8"/>', () => openBeatMachine()]
);

function openMoodRoom() {
  openSheet("moodroom", "Mood Room", (body, tools) => {
    tools.append(btn("Surprise me", "sm", async () => choose(Math.floor(Math.random() * scenes.length))));
    const scenes = [["aurora", "Aurora Drift", "A slow green sky above a midnight sea."], ["deepsea", "Deep Sea", "Soft bioluminescence in a quiet blue world."], ["sunset", "Last Light", "Warm clouds, one long exhale."], ["matrix", "Signal Garden", "A strange little digital forest."], ["desert", "Moon Desert", "A silver moon over rolling dunes."]];
    let selected = store.get("moodRoom", "aurora");
    const scene = h("div", { className: `mood-scene ${selected}` }), title = h("h2"), detail = h("p", { className: "muted" }), choices = h("div", { className: "mood-choices" });
    const choose = (i) => { selected = scenes[i][0]; store.set("moodRoom", selected); scene.className = `mood-scene ${selected}`; title.textContent = scenes[i][1]; detail.textContent = scenes[i][2]; for (const b of choices.children) b.setAttribute("aria-pressed", String(b.dataset.scene === selected)); };
    fill(choices, scenes.map(([id, name]) => { const b = h("button", { type: "button", className: "btn sm", textContent: name, onclick: () => choose(scenes.findIndex((s) => s[0] === id)) }); b.dataset.scene = id; return b; }));
    fill(body, h("div", { className: "mood-room" }, scene, h("div", { className: "mood-copy" }, title, detail, choices)));
    choose(Math.max(0, scenes.findIndex((s) => s[0] === selected)));
  }, { full: true });
}

function openPixelPet() {
  openSheet("pixelpet", "Pixel Pet", (body, tools) => {
    const key = "pixelPet", pets = [
      ["Fox", { a: "#f97316", b: "#fff7ed", e: "#1f2937", n: "#111827" }, ["a........a", "aa......aa", "aaa....aaa", "aaaaaaaaaa", "aaeaaaaeaa", "aaaaaaaaaa", "abbaaaabba", ".bbbnnbbb.", "..bbbbbb..", "...bbbb..."]],
      ["Octopus", { a: "#a78bfa", b: "#ddd6fe", e: "#1f2937" }, ["...aaaa...", "..aaaaaa..", ".aaaaaaaa.", ".aeaaaaea.", ".aaaaaaaa.", ".aabbbbaa.", "aaaaaaaaaa", "a.a.aa.a.a", "a.a.aa.a.a", ".a.a..a.a."]],
      ["Frog", { a: "#4ade80", b: "#dcfce7", e: "#14532d", n: "#166534" }, [".bb....bb.", "beeb..beeb", "abbaaaabba", "aaaaaaaaaa", "aaaaaaaaaa", "annnnnnnna", "aaaaaaaaaa", ".aabbbbaa.", ".aa.bb.aa.", "aaa....aaa"]],
      ["Cat", { a: "#fbbf24", b: "#fef3c7", e: "#1f2937", n: "#f472b6" }, ["a........a", "aa......aa", "aaaaaaaaaa", "aaaaaaaaaa", "aeeaaaaeea", "aaaaaaaaaa", "aaabnnbaaa", "aabbbbbbaa", ".aabbbbaa.", "..aaaaaa.."]],
      ["Dragon", { a: "#f43f5e", b: "#fecdd3", e: "#fde047", n: "#881337" }, ["n..n..n..n", "nn.nnnn.nn", ".aaaaaaaa.", "aaaaaaaaaa", "aeeaaaaeea", "aaaaaaaaaa", "aaanaanaaa", ".abbbbbba.", "..bbbbbb..", "...b..b..."]],
      ["Panda", { a: "#f8fafc", b: "#1f2937", e: "#f8fafc", n: "#1f2937" }, ["bb......bb", "bbb....bbb", ".aaaaaaaa.", "aaaaaaaaaa", "abbaaaabba", "abebaabeba", "aabaaaabaa", "aaaannaaaa", ".aaaaaaaa.", "..aaaaaa.."]],
    ];
    const petSprite = (i) => {
      const [label, colours, rows] = pets[i % pets.length], NS = "http://www.w3.org/2000/svg";
      const svg = document.createElementNS(NS, "svg"); svg.setAttribute("viewBox", "0 0 10 10"); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", label);
      rows.forEach((row, y) => [...row].forEach((ch, x) => { if (!colours[ch]) return; const r = document.createElementNS(NS, "rect"); r.setAttribute("x", x); r.setAttribute("y", y); r.setAttribute("width", 1.02); r.setAttribute("height", 1.02); r.setAttribute("fill", colours[ch]); svg.append(r); }));
      return svg;
    };
    let state; try { state = JSON.parse(store.get(key, "{}")); } catch (e) { state = {}; }
    state = { name: "Pip", pet: 0, happy: 65, energy: 72, snacks: 3, ...(state || {}) };
    const pet = h("div", { className: "pixel-pet" }, petSprite(state.pet)), name = h("input", { className: "field pet-name", maxLength: 16, value: state.name, ariaLabel: "Pet name" }), mood = h("h2"), meters = h("div", { className: "pet-meters" }), snacks = h("span");
    const save = () => store.set(key, JSON.stringify(state));
    const paint = () => {
      name.value = state.name; mood.textContent = state.happy > 78 ? `${state.name} is glowing today` : state.energy < 25 ? `${state.name} needs a nap` : `${state.name} is happy you're here`;
      snacks.textContent = `Treats: ${state.snacks}`;
      fill(meters, ...[["Joy", state.happy, "#fb7185"], ["Energy", state.energy, "#60a5fa"]].map(([label, value, color]) => h("div", { className: "pet-meter" }, h("div", { className: "row" }, h("span", { textContent: label }), h("b", { textContent: `${value}%` })), h("div", { className: "pet-track" }, h("i", { style: `width:${value}%;background:${color}` })))));
      pet.classList.remove("bounce"); void pet.offsetWidth; pet.classList.add("bounce");
    };
    name.oninput = () => { state.name = name.value.trim() || "Pip"; save(); paint(); };
    const act = (action) => { action(); state.happy = Math.max(0, Math.min(100, state.happy)); state.energy = Math.max(0, Math.min(100, state.energy)); save(); paint(); };
    const buttons = h("div", { className: "row pet-actions" }, btn("Give a treat", "main", async () => act(() => { if (!state.snacks) return toast("No treats left. Play to earn one!"); state.snacks--; state.happy += 12; })), btn("Play", "", async () => act(() => { state.happy += 20; state.energy -= 18; if (Math.random() > .55) state.snacks++; })), btn("Nap", "", async () => act(() => { state.energy += 32; state.happy += 3; })));
    const swap = btn("Meet another creature", "sm ghost", async () => { state.pet = (state.pet + 1) % pets.length; save(); fill(pet, petSprite(state.pet)); paint(); });
    fill(body, h("div", { className: "pet-home" }, pet, h("div", { className: "pet-name-row" }, name, snacks), mood, meters, buttons, swap, h("small", { className: "muted", textContent: "Your pet and its little world are saved on this device." })));
    paint();
  });
}

function openMemoryMatch() {
  openSheet("memorymatch", "Memory Match", (body, tools) => {
    let moves = 0, matched = 0, open = [], locked = false, deck = [];
    const bestKey = "memoryBest", best = () => Number(store.get(bestKey, "0")) || 0;
    const board = h("div", { className: "memory-board" }), score = h("div", { className: "row" }), start = btn("New game", "main", async () => reset());
    const symbols = ["☾", "◆", "▲", "●", "■", "✚", "★", "♪"];
    const paint = () => {
      fill(score, h("b", { className: "grow", textContent: `${matched / 2} of 8 pairs · ${moves} moves` }), h("span", { className: "muted", textContent: best() ? `Best: ${best()} moves` : "Best: not yet" }));
      fill(board, deck.map((value, i) => h("button", { type: "button", className: "memory-card" + (open.includes(i) || deck[i] === "#" ? " up" : ""), ariaLabel: deck[i] === "#" ? `Matched pair ${value}` : open.includes(i) ? `Card ${value}` : "Face-down card", textContent: open.includes(i) || deck[i] === "#" ? value : "✦", onclick: () => flip(i) })));
      if (matched === 16) { const prior = best(); if (!prior || moves < prior) store.set(bestKey, String(moves)); fill(score, h("b", { className: "grow", textContent: `You cleared the sky in ${moves} moves!` }), h("span", { className: "muted", textContent: best() === moves ? "New best!" : `Best: ${best()} moves` })); party(true); }
    };
    const reset = () => { deck = [...symbols, ...symbols].sort(() => Math.random() - .5); moves = matched = 0; open = []; locked = false; paint(); };
    const flip = (i) => {
      if (locked || open.includes(i) || deck[i] === "#") return;
      open.push(i); if (open.length === 2) { moves++; locked = true; const [a, b] = open; if (deck[a] === deck[b]) { deck[a] = deck[b] = "#"; matched += 2; open = []; locked = false; paint(); } else { paint(); setTimeout(() => { open = []; locked = false; if (sheetName === "memorymatch") paint(); }, 720); } } else paint();
    };
    fill(body, score, board, start); reset();
  }, { full: true });
}

function openReactionLab() {
  openSheet("reactionlab", "Reaction Lab", (body) => {
    let state = "ready", startAt = 0, delay = 0, timer = 0, attempts = 0, total = 0;
    const bestKey = "reactionBest", best = Number(store.get(bestKey, "0")) || 0;
    const stage = h("button", { type: "button", className: "reaction-stage ready", onclick: hit });
    const stats = h("div", { className: "reaction-stats" });
    const show = (text, hint, mode) => { stage.className = `reaction-stage ${mode}`; fill(stage, h("b", { textContent: text }), h("span", { textContent: hint })); fill(stats, h("span", { textContent: attempts ? `Average ${Math.round(total / attempts)} ms` : "5 rounds" }), h("span", { textContent: best ? `Best ${best} ms` : "Best —" })); };
    function hit() {
      if (state === "ready" || state === "result" || state === "early") { state = "waiting"; delay = 1200 + Math.random() * 3300; show("Wait for green…", "Hold steady. Tap only when the color changes.", "waiting"); timer = setTimeout(() => { if (sheetName !== "reactionlab") return; state = "go"; startAt = performance.now(); show("TAP!", "Hit the screen as fast as you can.", "go"); }, delay); }
      else if (state === "waiting") { clearTimeout(timer); state = "early"; show("Too soon!", "False start. Tap to try again.", "early"); }
      else if (state === "go") { const ms = Math.round(performance.now() - startAt); attempts++; total += ms; state = "result"; const b = Number(store.get(bestKey, "0")) || 0; if (!b || ms < b) store.set(bestKey, String(ms)); show(`${ms} ms`, ms < 220 ? "Lightning reflexes." : "Tap to run it again.", "result"); }
    }
    show("Tap to begin", "The screen will change after a random pause.", "ready"); fill(body, h("div", { className: "reaction-lab" }, stage, stats));
  }, { full: true });
}

function openColorLab() {
  openSheet("colorlab", "Color Lab", (body, tools) => {
    tools.append(btn("Surprise palette", "sm", async () => generate()));
    let palette = [], locked = [];
    const key = "colorPalettes", saved = () => { try { return JSON.parse(store.get(key, "[]")); } catch (e) { return []; } };
    const strip = h("div", { className: "palette-strip" }), favorites = h("div", { className: "palette-favorites" });
    const randomHex = () => "#" + Math.floor(Math.random() * 16777215).toString(16).padStart(6, "0").toUpperCase();
    const paintSaved = () => fill(favorites, h("div", { className: "lab", textContent: "Saved palettes" }), ...saved().slice(0, 8).map((colors, index) => h("button", { type: "button", className: "saved-palette", title: "Load palette", onclick: () => { palette = [...colors]; locked = [false, false, false, false, false]; paint(); } }, ...colors.map((c) => h("i", { style: `background:${c}` })), h("span", { textContent: `Palette ${saved().length - index}` }))));
    const paint = () => fill(strip, palette.map((color, i) => h("div", { className: "palette-color", style: `--swatch:${color}` }, h("button", { type: "button", title: `Copy ${color}`, onclick: async () => { try { await navigator.clipboard.writeText(color); toast(`Copied ${color}`, "good"); } catch (e) { toast(color); } } }, h("b", { textContent: color }), h("small", { textContent: "COPY" })), h("button", { type: "button", className: "palette-lock" + (locked[i] ? " locked" : ""), title: locked[i] ? "Unlock color" : "Lock color", ariaLabel: locked[i] ? "Unlock color" : "Lock color", textContent: locked[i] ? "Locked" : "Lock", onclick: () => { locked[i] = !locked[i]; paint(); } }))));
    function generate() { palette = palette.length ? palette.map((c, i) => locked[i] ? c : randomHex()) : Array.from({ length: 5 }, randomHex); locked = palette.map((_, i) => locked[i] || false); paint(); }
    const save = btn("Save palette", "main", async () => { const all = saved(); all.unshift([...palette]); store.set(key, JSON.stringify(all.slice(0, 8))); toast("Palette saved", "good"); paintSaved(); });
    fill(body, h("div", { className: "color-lab" }, h("p", { className: "muted", textContent: "Lock the colors you love, remix the rest, and tap a swatch to copy its hex code." }), strip, h("div", { className: "row" }, btn("Generate", "main", async () => generate()), save), favorites));
    generate(); paintSaved();
  }, { full: true });
}

function openStoryPortal() {
  openSheet("storyportal", "Story Portal", (body) => {
    const stories = [
      { title: "The Elevator to Elsewhere", intro: "At 2:17 a.m., the elevator opens onto a beach under two moons.", paths: [
        { first: "Step into the silver tide", scene: "The water parts around your ankles. A glass lighthouse blinks in the distance.", choices: [["Follow the lighthouse", "Inside, a sleepy astronomer offers you a map home. You leave with a new star tucked in your pocket."], ["Ask the tide a question", "The tide answers in your own voice: You already know the way. The moons drift closer, then become streetlights."]] },
        { first: "Press the button marked 0", scene: "The elevator hums downward through a garden of floating doors.", choices: [["Open the green door", "A tiny dragon is running a tea shop. It remembers you from a dream you have not had yet."], ["Stay in the elevator", "It stops at your floor, but your reflection steps out first and waves goodbye."]] }
      ] },
      { title: "The Borrowed Sun", intro: "The sunrise is late, and a small brass robot asks you to help find where it went.", paths: [
        { first: "Search the rooftops", scene: "A trail of warm golden feathers leads to a sleeping cloud.", choices: [["Wake the cloud gently", "It sneezes the sun into the sky. The whole city smells like toast."], ["Ride the cloud upward", "Above the weather, the sun is practicing a new color just for tomorrow."]] },
        { first: "Ask the robot", scene: "It opens its chest. A little sunrise is glowing inside, keeping its gears warm.", choices: [["Let the sun go", "The robot grows quiet, then bright. That is what I hoped you would choose."], ["Build it a home", "Together you make a lantern. The sunrise stays, and the city gets a new moon."]] }
      ] }
    ];
    let story = stories[Math.floor(Math.random() * stories.length)], page = 0, branch = 0, ending = 0;
    const render = () => {
      if (page === 0) return fill(body, h("div", { className: "story-page" }, lab("A POCKET-SIZED ADVENTURE"), h("h1", { textContent: story.title }), h("p", { textContent: story.intro }), ...story.paths.map((path, i) => btn(path.first, "main", async () => { branch = i; page = 1; render(); }))));
      if (page === 1) return fill(body, h("div", { className: "story-page" }, lab("CHOOSE YOUR NEXT MOVE"), h("h1", { textContent: story.title }), h("p", { textContent: story.paths[branch].scene }), ...story.paths[branch].choices.map(([label], i) => btn(label, "main", async () => { ending = i; page = 2; render(); }))));
      fill(body, h("div", { className: "story-page ending" }, lab("THE END (FOR NOW)"), h("h1", { textContent: story.title }), h("p", { textContent: story.paths[branch].choices[ending][1] }), btn("Open another portal", "main", async () => { story = stories[Math.floor(Math.random() * stories.length)]; page = 0; render(); })));
    };
    render();
  }, { full: true });
}

function openWordSprint() {
  openSheet("wordsprint", "Word Sprint", (body) => {
    const words = ["planet", "garden", "silver", "puzzle", "comet", "velvet", "window", "jungle", "signal", "marble", "rocket", "pocket", "thunder", "candle", "orbit", "castle", "mystery", "lantern", "crystal", "whisper"];
    let end = 0, score = 0, current = "", active = false, interval = 0;
    const answer = h("input", { className: "field", placeholder: "Type the unscrambled word", autocomplete: "off", ariaLabel: "Word answer" }), scrambled = h("div", { className: "word-scramble", textContent: "READY?" }), time = h("b", { className: "word-time" }), points = h("span", { className: "muted" });
    const scramble = (word) => { let a = word.split(""); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } if (a.join("") === word) a.push(a.shift()); return a.join("").toUpperCase(); };
    const next = () => { current = words[Math.floor(Math.random() * words.length)]; scrambled.textContent = scramble(current); answer.value = ""; answer.focus(); };
    const paint = () => { const left = Math.max(0, Math.ceil((end - Date.now()) / 1000)); time.textContent = `${left}s`; points.textContent = `${score} point${score === 1 ? "" : "s"}`; if (!left && active) { active = false; clearInterval(interval); interval = 0; scrambled.textContent = `TIME · ${score} POINTS`; } };
    const start = btn("Start 45-second round", "main", async () => { clearInterval(interval); score = 0; active = true; end = Date.now() + 45000; next(); paint(); interval = setInterval(() => { if (sheetName !== "wordsprint") { clearInterval(interval); return; } paint(); }, 200); });
    const submit = () => { if (!active || answer.value.trim().toLowerCase() !== current) return; score++; next(); paint(); };
    answer.onkeydown = (e) => { if (e.key === "Enter") submit(); }; answer.oninput = () => { if (answer.value.trim().toLowerCase() === current) submit(); };
    fill(body, h("div", { className: "word-sprint" }, h("div", { className: "row" }, time, h("span", { className: "grow" }), points), scrambled, answer, h("div", { className: "row" }, start, btn("Submit word", "", async () => submit())), h("p", { className: "muted small", textContent: "45 seconds. Type the letters in the right order. Correct answers advance automatically." })));
    paint();
  }, { full: true });
}

function openDungeonDive() {
  openSheet("dungeondive", "Dungeon Dive", (body) => {
    const size = 5, map = Array(size * size).fill(""), startAt = 0, exitAt = size * size - 1;
    let player = startAt, hp = 3, gems = 0, moves = 0, ended = false, revealed = new Set([startAt]);
    const gemSlots = new Set(), monsterSlots = new Set();
    while (gemSlots.size < 3) { const n = 1 + Math.floor(Math.random() * (size * size - 2)); gemSlots.add(n); }
    while (monsterSlots.size < 3) { const n = 1 + Math.floor(Math.random() * (size * size - 2)); if (!gemSlots.has(n)) monsterSlots.add(n); }
    const board = h("div", { className: "dungeon-grid" }), status = h("div", { className: "row" }), message = h("p", { className: "muted" });
    const paint = () => {
      fill(status, h("b", { className: "grow", textContent: `♥ ${hp}   ◆ ${gems}/3` }), h("span", { className: "muted", textContent: `${moves} steps` }));
      fill(board, map.map((_, i) => { const visible = revealed.has(i) || i === player || i === exitAt; let icon = visible ? (i === player ? "@" : i === exitAt ? (gems === 3 ? "▯" : "▣") : "·") : "?";
        if (visible && i !== player && i !== exitAt) icon = gemSlots.has(i) ? "◆" : monsterSlots.has(i) ? "M" : "·";
        return h("button", { type: "button", className: `dungeon-cell${visible ? " seen" : ""}${i === player ? " here" : ""}`, textContent: icon, ariaLabel: `Dungeon tile ${i + 1}`, onclick: () => move(i % size - player % size, Math.floor(i / size) - Math.floor(player / size)) }); }));
    };
    const move = (dx, dy) => {
      if (ended) return;
      if (Math.abs(dx) + Math.abs(dy) !== 1) return toast("Move one tile at a time");
      const x = player % size + dx, y = Math.floor(player / size) + dy; if (x < 0 || x >= size || y < 0 || y >= size) return;
      player = y * size + x; moves++; revealed.add(player);
      if (gemSlots.delete(player)) { gems++; message.textContent = "A crystal! It hums in your hand."; }
      if (monsterSlots.delete(player)) { hp--; message.textContent = hp ? "A cave sprite! You squeeze past, a little scratched." : "The sprites carried you back to the entrance. Try again!"; }
      if (hp <= 0) { ended = true; player = startAt; }
      if (player === exitAt && gems >= 3) { ended = true; message.textContent = `Treasure found in ${moves} steps. The dungeon remembers you.`; }
      else if (player === exitAt) message.textContent = `The exit needs 3 crystals. ${3 - gems} more to find.`;
      paint();
    };
    const arrows = h("div", { className: "dungeon-arrows" }, btn("↑", "sm", async () => move(0, -1)), h("div", {}, btn("←", "sm", async () => move(-1, 0)), btn("↓", "sm", async () => move(0, 1)), btn("→", "sm", async () => move(1, 0))));
    const reset = btn("New dungeon", "sm ghost", async () => { window.removeEventListener("keydown", keyboard); closeSheet(); setTimeout(() => openDungeonDive(), 100); });
    const keyboard = (e) => { if (sheetName !== "dungeondive") return; const m = { ArrowUp: [0, -1], w: [0, -1], ArrowDown: [0, 1], s: [0, 1], ArrowLeft: [-1, 0], a: [-1, 0], ArrowRight: [1, 0], d: [1, 0] }[e.key]; if (m) { e.preventDefault(); move(...m); } };
    window.addEventListener("keydown", keyboard);
    const cleanup = setInterval(() => { if (sheetName !== "dungeondive") { window.removeEventListener("keydown", keyboard); clearInterval(cleanup); } }, 700);
    fill(body, h("div", { className: "dungeon" }, status, board, message, arrows, reset, h("small", { className: "muted", textContent: "Find three crystals. Use the arrows or tap an adjacent tile. Sprites cost one heart. @ is you, ◆ a crystal, M a sprite, ▣ the door (▯ once it opens)." })));
    paint();
  }, { full: true });
}

function openWorldClock() {
  openSheet("worldclock", "World Clock", (body) => {
    const key = "worldClockZones", available = [["America/New_York", "New York"], ["America/Los_Angeles", "Los Angeles"], ["America/Chicago", "Chicago"], ["America/Denver", "Denver"], ["Europe/London", "London"], ["Europe/Paris", "Paris"], ["Asia/Tokyo", "Tokyo"], ["Asia/Kolkata", "Mumbai"], ["Australia/Sydney", "Sydney"], ["Pacific/Auckland", "Auckland"]];
    let zones; try { zones = JSON.parse(store.get(key, '["America/New_York","Europe/London","Asia/Tokyo"]')); } catch (e) { zones = ["America/New_York", "Europe/London", "Asia/Tokyo"]; }
    const list = h("div", { className: "clock-zones" }), pick = h("select", { className: "field", ariaLabel: "Add a time zone" }, ...available.map(([zone, city]) => h("option", { value: zone, textContent: city })));
    const paint = () => fill(list, zones.map((zone) => {
      const city = available.find((x) => x[0] === zone)?.[1] || zone.split("/").pop().replaceAll("_", " "), now = new Date();
      const details = h("div", {}, h("b", { textContent: city }), h("small", { className: "muted", textContent: new Intl.DateTimeFormat([], { timeZone: zone, weekday: "long", month: "short", day: "numeric" }).format(now) }));
      const clock = h("time", { className: "world-time", textContent: new Intl.DateTimeFormat([], { timeZone: zone, hour: "numeric", minute: "2-digit", second: "2-digit", hour12: true }).format(now) });
      const remove = btn("Remove", "sm ghost", async () => { zones = zones.filter((z) => z !== zone); store.set(key, JSON.stringify(zones)); paint(); });
      return h("div", { className: "clock-zone" }, details, clock, remove);
    }));
    const add = btn("Add city", "main", async () => { if (!zones.includes(pick.value)) { zones.push(pick.value); store.set(key, JSON.stringify(zones)); paint(); } });
    fill(body, h("div", { className: "row nowrap" }, pick, add), list, h("p", { className: "muted small", textContent: "Time updates locally using your device clock. No account or network call needed." })); paint();
    const tick = setInterval(() => { if (sheetName !== "worldclock") return clearInterval(tick); for (const row of list.children) { const z = zones[[...list.children].indexOf(row)]; if (z) row.querySelector("time").textContent = new Intl.DateTimeFormat([], { timeZone: z, hour: "numeric", minute: "2-digit", second: "2-digit", hour12: true }).format(new Date()); } }, 1000);
  }, { full: true });
}

function openBeatMachine() {
  openSheet("beatmachine", "Beat Machine", (body, tools) => {
    const key = "beatMachinePattern", names = ["Kick", "Snare", "Hat", "Tone"];
    let patterns = [[0, 4], [2, 6], [0, 1, 2, 3, 4, 5, 6, 7], [0, 3, 5, 7]];
    try { patterns = JSON.parse(store.get(key, JSON.stringify(patterns))); } catch (e) {}
    let tempo = 110, step = 0, playing = false, timer = 0, ctx = null;
    const grid = h("div", { className: "beat-grid" }), display = h("span", { className: "muted small" }), tempoInput = h("input", { type: "range", min: 70, max: 160, value: tempo, className: "beat-tempo", ariaLabel: "Tempo" });
    const paint = () => fill(grid, patterns.map((on, row) => {
      const steps = Array.from({ length: 8 }, (_, col) => h("button", { type: "button", className: `beat-step${on.includes(col) ? " on" : ""}${playing && step === col ? " now" : ""}`, ariaLabel: `${names[row]} step ${col + 1}`, "aria-pressed": String(on.includes(col)), onclick: () => { patterns[row] = on.includes(col) ? on.filter((n) => n !== col) : [...on, col]; store.set(key, JSON.stringify(patterns)); paint(); } }));
      return h("div", { className: "beat-row" }, h("b", { textContent: names[row] }), ...steps);
    }));
    const tone = (row, when) => {
      if (!ctx) return;
      const osc = ctx.createOscillator(), gain = ctx.createGain(); osc.connect(gain).connect(ctx.destination); gain.gain.setValueAtTime(.0001, when);
      if (row === 0) { osc.type = "sine"; osc.frequency.setValueAtTime(120, when); osc.frequency.exponentialRampToValueAtTime(42, when + .12); gain.gain.exponentialRampToValueAtTime(.7, when + .008); gain.gain.exponentialRampToValueAtTime(.0001, when + .16); osc.start(when); osc.stop(when + .17); }
      else if (row === 3) { osc.type = "triangle"; osc.frequency.value = [220, 261, 293, 349, 392, 440, 523, 587][step]; gain.gain.setValueAtTime(.0001, when); gain.gain.linearRampToValueAtTime(.12, when + .015); gain.gain.exponentialRampToValueAtTime(.0001, when + .18); osc.start(when); osc.stop(when + .19); }
      else { const buffer = ctx.createBuffer(1, Math.floor(ctx.sampleRate * .12), ctx.sampleRate), data = buffer.getChannelData(0); for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1; const src = ctx.createBufferSource(), filter = ctx.createBiquadFilter(); filter.type = row === 1 ? "bandpass" : "highpass"; filter.frequency.value = row === 1 ? 1800 : 8500; src.buffer = buffer; src.connect(filter).connect(gain); gain.gain.setValueAtTime(row === 1 ? .25 : .12, when); gain.gain.exponentialRampToValueAtTime(.0001, when + (row === 1 ? .11 : .045)); src.start(when); src.stop(when + .12); }
    };
    const halt = () => { playing = false; clearInterval(timer); timer = 0; display.textContent = "Stopped"; if (start) start.textContent = "Start loop"; paint(); };
    const start = btn("Start loop", "main", async () => {
      if (playing) return halt();
      ctx = ctx || new (window.AudioContext || window.webkitAudioContext)(); if (ctx.state === "suspended") await ctx.resume();
      playing = true; step = 7; const tick = () => { step = (step + 1) % 8; const at = ctx.currentTime + .01; patterns.forEach((row, i) => { if (row.includes(step)) tone(i, at); }); display.textContent = `Step ${step + 1} · ${tempo} BPM`; paint(); };
      tick(); timer = setInterval(() => { if (sheetName !== "beatmachine") return halt(); tick(); }, 60000 / tempo / 2); start.textContent = "Stop loop";
    });
    tempoInput.oninput = () => { tempo = Number(tempoInput.value); if (playing) { halt(); start.click(); } else display.textContent = `${tempo} BPM`; };
    const randomize = btn("Random beat", "sm", async () => { patterns = patterns.map((_, i) => Array.from({ length: 8 }, (_, n) => n).filter(() => Math.random() < [0.32, 0.2, 0.72, 0.2][i])); store.set(key, JSON.stringify(patterns)); paint(); });
    const clear = btn("Clear", "sm ghost", async () => { halt(); patterns = [[], [], [], []]; store.set(key, JSON.stringify(patterns)); start.textContent = "Start loop"; paint(); });
    fill(body, h("div", { className: "beat-machine" }, h("div", { className: "row beat-controls" }, h("span", { className: "lab", textContent: "TEMPO" }), tempoInput, h("b", { textContent: `${tempo} BPM` }), display), grid, h("div", { className: "row" }, start, randomize, clear), h("p", { className: "muted small", textContent: "Tap the 8-step grid to compose. Audio starts only after you press Start." })));
    paint();
  }, { full: true });
}
