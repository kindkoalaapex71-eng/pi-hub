# More repo candidates, batch B (2026-11-21)

Candidates only. Nothing here is installed, cloned or run. Stars, license, last push and archived flag came from the GitHub API on 2026-11-21 (unauthenticated). README lines, PyPI wheel names and jsDelivr file checks are the evidence in the "Runs on" column. Not repeated from `useful-repos-2026-11-20.md` or the do-not list.

General rule for browser libraries: download the one dist file once and put it in `pi/ui/vendor/<name>/` like KaTeX (so the Pi needs no internet). CDN lines below only prove a no-bundler build exists.

## 1. Learning / School

| Repo | What it does | Where it goes in Pi Hub | Runs on + evidence | Install effort | Stars | License | Verdict |
|---|---|---|---|---|---|---|---|
| [jsxgraph/jsxgraph](https://github.com/jsxgraph/jsxgraph) | Interactive geometry, function graphs, sliders, calculus constructions (Desmos/GeoGebra-like) | School > Study: "Graph it" page, and an Apps tile; also an embed LearnHarness answers can link to | Chromium, no bundler. README L38-42: `<script src="https://cdn.jsdelivr.net/npm/jsxgraph/distrib/jsxgraphcore.js">`; L17 "supports multi-touch events" | Low: one vendored JS + CSS, ~40 lines in `hub-realms.js` | 1501 | LGPL-3.0 (flag: load the file unmodified as a separate vendor file, do not edit it) | USE NOW |
| [steveruizok/perfect-freehand](https://github.com/steveruizok/perfect-freehand) | Turns pointer points into smooth, pressure-style ink strokes | Apps > Whiteboard (replaces jagged canvas lines), handwriting notes in School > Notes | ES module, no bundler (jsDelivr `dist/esm/index.mjs` returned 200); README L262-309 shows output as SVG path data. Pointer events = touch | Low: vendor one .mjs, `import` it in `hub-x.js` | 5821 | MIT | USE NOW |
| [RapidAI/RapidOCR](https://github.com/RapidAI/RapidOCR) | Offline OCR (PaddleOCR models via ONNX), reads photographed worksheets | Pi Python side, new endpoint feeding School > Notes ("Photo to text") and Inbox | Python. README L58: `pip install rapidocr onnxruntime`; PyPI `rapidocr-3.10.0-py3-none-any.whl`. onnxruntime ships aarch64 Linux wheels (not shown in the RapidOCR README; verify on the Pi with a test image) | Medium: pip + model download (~15 MB), photo from USB camera or upload | 8587 | Apache-2.0 | TRY |
| [3dmol/3Dmol.js](https://github.com/3dmol/3Dmol.js) | WebGL 3D molecule viewer (PDB/SDF), rotate and zoom by touch | School > Study chemistry cards, Research notebook for science-fair chem/bio | Chromium. README L28: `<script src="https://3Dmol.org/build/3Dmol-min.js">`; also on cdnjs. Needs WebGL (Pi 5 Chromium has it) | Low: one vendored file | 1038 | BSD-3 per README L8 (GitHub API says NOASSERTION; check LICENSE) | TRY |
| [liabru/matter-js](https://github.com/liabru/matter-js) | 2D physics engine (bodies, gravity, springs) for tiny physics sims | Apps > "Physics sandbox" and visual demos for School > Study; could also feed Idea Lab | Chromium. README L112 "Mobile-compatible (touch, responsive)"; L121 plain build file include | Low: vendored file + one small sim page | 18666 | MIT | TRY |

## 2. Research realm and science fair

| Repo | What it does | Where it goes in Pi Hub | Runs on + evidence | Install effort | Stars | License | Verdict |
|---|---|---|---|---|---|---|---|
| [leeoniya/uPlot](https://github.com/leeoniya/uPlot) | Tiny (~50 KB) fast time-series chart | Research > Notebook: plot experiment readings; Home weekly recap sparkline | Chromium. README L3 links `dist/uPlot.iife.min.js` (IIFE build, no bundler) plus a CSS file | Low | 10664 | MIT | USE NOW |
| [chartjs/Chart.js](https://github.com/chartjs/Chart.js) | Bar/line/pie/scatter charts, tap tooltips | Research > Notebook charts, Study quiz stats, habit streaks | Chromium. jsDelivr `chart.js/dist/chart.umd.js` returned 200 (UMD build for `<script>`) | Low | 67816 | MIT | USE NOW (pick this or uPlot first; uPlot for live sensor data, Chart.js for everything else) |
| [adafruit/Adafruit_Blinka](https://github.com/adafruit/Adafruit_Blinka) | CircuitPython API on Linux boards; unlocks hundreds of sensor drivers (temp, light, pH ADC) | Research: "Experiment logger" backend in `pi/app.py`, readings saved to SQLite, charted with uPlot | Python on Raspberry Pi. README L53 "detects Raspberry Pi" and L88 `pip3 install Adafruit-Blinka`; MIT; pure Python | Medium: wiring a sensor plus pip, I2C enable | 541 | MIT | TRY (gpiozero is already in the old list; this is for I2C sensors) |
| [raspberrypi/picamera2](https://github.com/raspberrypi/picamera2) | Official Pi camera library | Research/School: photograph a worksheet or experiment, feeds RapidOCR and Notebook | Pi OS. README L25: `sudo apt install python3-picamera2`; Pi Foundation project | Low if a Pi camera is attached | 1254 | BSD-2 | TRY (needs camera hardware; a USB webcam works via other routes) |
| [lukasschwab/arxiv.py](https://github.com/lukasschwab/arxiv.py) | arXiv search client | Research > Ask: "Find papers" button, add to Memory | Python. README L13 `pip install arxiv`; pure Python; no key | Low | 1566 | MIT | USE NOW |
| [J535D165/pyalex](https://github.com/J535D165/pyalex) | OpenAlex client (250M works, citations, abstracts) | Research > Memory: citation lookup and related-work list | Python, `pip install pyalex` (README L57). FLAG: README L81 says a free API key is now required (free: 100,000 credits per day) | Low; sign up for a free key, no payment | 433 | MIT | TRY |
| [danielnsilva/semanticscholar](https://github.com/danielnsilva/semanticscholar) | Semantic Scholar API client (TLDRs, recommendations) | Research > Memory: "Similar papers", paper TLDRs | Python, `pip install semanticscholar` (README L24). Works without a key at low rate; free key optional | Low | 484 | MIT | LATER (overlaps pyalex; pick one first) |

## 3. Touch UI and fun

| Repo | What it does | Where it goes in Pi Hub | Runs on + evidence | Install effort | Stars | License | Verdict |
|---|---|---|---|---|---|---|---|
| [hodgef/simple-keyboard](https://github.com/hodgef/simple-keyboard) | On-screen virtual keyboard, layouts, themes | Global: pops up when an input is focused in the kiosk (Ask, Notes, Tasks, search) | Chromium. README L16: "use simple-keyboard as a `<script>` tag from a CDN"; touch-first | Low-medium: vendored JS+CSS, focus handler in `hub-x.js`, style to match realm looks | 2461 | MIT | USE NOW (a touch kiosk with no USB keyboard needs this) |
| [catdad/canvas-confetti](https://github.com/catdad/canvas-confetti) | Confetti burst on a canvas | Rating a flashcard "Easy", finishing a Focus timer, all quiz answers correct, Idea Lab wins | Chromium. README links the jsDelivr package; single script, no dependencies | Very low | 12870 | ISC | USE NOW (note: last push 2025-10-25, inside 12 months) |
| [LottieFiles/dotlottie-web](https://github.com/LottieFiles/dotlottie-web) | Play Lottie / dotLottie animations on canvas (WebGL2 or software) | Mascot reactions, empty states, idle clock animation | Chromium. README L34 "Software (Canvas2D), WebGL2" backends; L4 shows jsDelivr distribution. Check the README for the exact `<script type=module>` URL before vendoring (it ships WASM, so vendor the .wasm too) | Medium (WASM file + ESM import) | 953 | MIT | LATER |
| [tsparticles/tsparticles](https://github.com/tsparticles/tsparticles) | Particle backgrounds (snow, stars, fireflies) | Idle clock screen and realm banners as ambient animation | Chromium. README L5 "browser ready", L9-10 jsDelivr and cdnjs listings (bundle builds exist) | Low-medium; watch CPU on the Pi (keep particle count low) | 9123 | MIT | TRY |
| [mebjas/html5-qrcode](https://github.com/mebjas/html5-qrcode) | Scan QR/barcodes with the camera or from an image file | Office: scan a volunteer sign-in QR; School: scan a book barcode into Notes | Chromium; camera works on `localhost` kiosk without HTTPS. README L23 "scanning with camera as well as local files". README L10 note says it is in maintenance mode; last push 2025-12-01 | Low | 6253 | Apache-2.0 | TRY (needs a camera) |

## 4. Office / nonprofit, local

| Repo | What it does | Where it goes in Pi Hub | Runs on + evidence | Install effort | Stars | License | Verdict |
|---|---|---|---|---|---|---|---|
| [Kozea/WeasyPrint](https://github.com/Kozea/WeasyPrint) | HTML+CSS to PDF (flyers, sign-in sheets, volunteer certificates, science-fair handouts) | Office: "Make flyer / sign-in sheet" button in `pi/app.py` or on the PC hub; print or save PDF | Python 3.11+ (README); BSD. Needs Pango from apt (`libpango-1.0-0`); I did not confirm an aarch64 package line in the README, but it is pure Python and Pango is in Pi OS repos. Verify on the Pi | Medium: pip + apt libpango | 9802 | BSD-3 | USE NOW |
| [python-caldav/caldav](https://github.com/python-caldav/caldav) | CalDAV client (Nextcloud, Radicale, iCloud, Google via CalDAV) | Office > Today and School > Due: two-way calendar sync | Python. PyPI `caldav-3.7.0-py3-none-any.whl` (pure Python, runs on ARM64). Needs a CalDAV server account (Google requires OAuth; Radicale/Nextcloud are free and self-hosted) | Medium (credentials and a server) | 414 | Apache-2.0 | LATER |
| [lincolnloop/python-qrcode](https://github.com/lincolnloop/python-qrcode) | Generate QR codes | Office: volunteer sign-up QR on a flyer; Connect app share-the-hub QR | Python. README L2 "Pure python QR Code generator", L10 `pip install qrcode`, optional pillow | Very low | 4961 | BSD (API reports NOASSERTION; check LICENSE) | USE NOW |

## Dropped

- kerrickstaley/genanki: last push 2024-12-30 (over 12 months). Alternative: write the Anki .apkg format by hand or use Anki's own export.
- nimiq/qr-scanner: last push 2024-03-30, stale. html5-qrcode replaces it.
- Bowserinator/Periodic-Table-JSON, piqnt/planck.js, kazuhikoarase/qrcode-generator: GitHub API rate limit hit before I could check stars/date/license, so they are not verified. Can be re-checked.
- mauriciopoppe/function-plot: alive and MIT, but it is built on D3 and JSXGraph already covers the same job. Skipped, not rejected.
- taye/interact.js: alive (MIT, jsDelivr script line in README), but the kiosk already has its own touch handling; not needed now.
- Open-Meteo (weather), Home Assistant REST, Spotify control: these are APIs/services, not repos checked here. Open-Meteo needs no key and could be called straight from `pi/app.py`.
- Weaker but not dropped, to confirm on the Pi: RapidOCR aarch64 (onnxruntime wheel) and WeasyPrint's Pango dependency.

Note: no GPL or AGPL repos here. Only JSXGraph is LGPL (vendor unmodified); 3Dmol and python-qrcode need a LICENSE check because GitHub reports NOASSERTION.

## Adopted 2026-11-21

Added to the touchscreen, copied unchanged into `pi/ui/vendor/` (see its README for versions and checksums):

- **simple-keyboard 3.8.206** (MIT): the on-screen keyboard.
- **JSXGraph 1.14.3** (MIT or LGPL, used under MIT, unmodified): the Graph app.
- **canvas-confetti 1.9.4** (ISC): confetti for an Easy card, a finished timer and a full habits list.
- **perfect-freehand 1.2.3** (MIT): the smooth pen on the Whiteboard.

Not added yet, and why:

- **Things that install on the Pi itself** (litestream, log2ram, zram-config, Beszel, Uptime Kuma, restic, llama-swap, ik_llama.cpp): they change the Pi's system, so they should be set up with the Pi in front of you, one at a time.
- **Developer tools** (ruff, py-spy, pre-commit, aiohttp-devtools, sqlite-utils, ccusage): useful on the PC, nothing to add to the app.
- **uvloop, orjson, aiojobs**: no slow spot has been measured that they would fix.
- **RapidOCR, WeasyPrint, Blinka, picamera2, hailo-apps**: need the real Pi (camera, sensors or an Arm build) to try.
- **arxiv.py, semanticscholar, pyalex, caldav, 3Dmol.js, matter-js, tsparticles, dotlottie-web, html5-qrcode, python-qrcode, uPlot, Chart.js**: good candidates for a later round.
