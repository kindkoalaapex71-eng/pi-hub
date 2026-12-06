# Third-party browser libraries

Copied unchanged from the npm registry (checked against the registry's sha512) by `fetch_vendor.py`. Each folder keeps its licence.

- katex 0.19.1 (MIT), from https://registry.npmjs.org/katex/-/katex-0.19.1.tgz, sha512-jG8uKntjSEcm2EpQOh0Xtur… , 23 files
- diff2html 3.4.56 (MIT), from https://registry.npmjs.org/diff2html/-/diff2html-3.4.56.tgz, sha512-u9gfn+BlbHcyO7vItCIC4z4… , 3 files
- simple-keyboard 3.8.206 (MIT), from https://registry.npmjs.org/simple-keyboard/-/simple-keyboard-3.8.206.tgz, sha512-DSeSTr+tYLFf/vdho3gSauw… , 3 files
- canvas-confetti 1.9.4 (ISC), from https://registry.npmjs.org/canvas-confetti/-/canvas-confetti-1.9.4.tgz, sha512-yxQbJkAVrFXWNbTUjPqjF7G… , 2 files
- jsxgraph 1.14.3 ((MIT OR LGPL-3.0-or-later)), from https://registry.npmjs.org/jsxgraph/-/jsxgraph-1.14.3.tgz, sha512-0JMGdESQnIrOZ6rN+N2qzcj… , 4 files
- perfect-freehand 1.2.3 (MIT), from https://registry.npmjs.org/perfect-freehand/-/perfect-freehand-1.2.3.tgz, sha512-bHZSfqDHGNlPpgH2yxXgPHl… , 3 files

## Radiant backgrounds (copied by hand, not by `fetch_vendor.py`)

- radiant (MIT, (c) 2025 Paul Bakaus), from https://github.com/pbakaus/radiant at commit 59e9f48c0ad9a3db2fbeb8898b4390d5a1eabb40 (`static/<name>.html`, via raw.githubusercontent.com), copied unchanged on 2026-11-25. Each file is one self-contained HTML page with one inline script: no network calls, no external scripts, fonts or images. They take `{type: "param", name, value}` messages. `LICENSE` is the project's licence.
  - moonlit-ripple.html  sha256 5bb56ae846518e3065aa42ce33b9e9117d081b41cbc485284fd52172444ccbf3 (idle clock)
  - aurora-veil.html     sha256 59ac137ebf40cb6225843012afdf26c40e67afe7bcd4cb4df92cddacd4d25acf (Research)
  - shifting-veils.html  sha256 8f8a64699c87f2454ac68b3120b347765383d3b76da8bf66ddcb5eb70d2ca5ca (School)
  - stardust-veil.html   sha256 50496737eaa1cd1d938bcafeb0897cfaaa2d12448dad3d3886ded5e24f92011c (Office / Coding)
  - LICENSE              sha256 d4a7cc1cd9f4b1644c54cba3d29c0f4031a05ae1c0eda3ef74eaebfd3452de24

## Kind Koala UI language (our own, copied from the office, not by `fetch_vendor.py`)

- uilang/ holds `uilang.js`, `uilang.css` and `uilang_spec.json`, exact copies of the office's `kindkoala/web/uilang.js`, `kindkoala/web/uilang.css` and `kindkoala/uilang_spec.json` (detceti repo). The assistant draws answer cards with them (`ui/hub-uilang.js`, `pi/uiprompt.py`). Never edit them here: change the office files, then run `hub\.venv\Scripts\python tools\sync_uilang.py`. `tests/test_uilang.py` fails while the copies differ from the office's.
