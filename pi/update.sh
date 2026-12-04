#!/usr/bin/env bash
# Research Hub - put a newer version in place on the Pi, keeping everything you have.
#
# 1. Copy the new pi-hub-pi-*.zip to the Pi (USB stick, scp, or download).
# 2. Run:   bash update.sh ~/Downloads/pi-hub-pi-XXXX.zip
#
# Your settings (config.json), brain (memory.db, brain/), backups and the model are
# never in the zip, so they're left alone. A backup is made first anyway.
# Add UPDATE_LLAMA=1 to also fetch the newest llama.cpp.
set -euo pipefail
cd "$(dirname "$0")"
APP_DIR="$(pwd)"
ZIP="${1:-}"
[ -n "$ZIP" ] && [ -f "$ZIP" ] || { echo "Usage: bash update.sh path/to/pi-hub-pi-XXXX.zip"; exit 1; }

# Everything below sits inside { ... } so bash reads it all before running it: this file replaces itself half way through.
{
echo "== Backing up the brain first =="
mkdir -p backups
if [ -f memory.db ]; then
  .venv/bin/python - <<'PY'
import sqlite3, time
src = sqlite3.connect("memory.db"); dst = sqlite3.connect(f"backups/memory-{time.strftime('%Y%m%d-%H%M%S')}-before-update.db")
src.backup(dst); dst.close(); src.close()
PY
fi

echo "== Keeping a copy of the version you have now (to go back to if the new one won't start) =="
OLD="backups/code-before-update"
rm -rf "$OLD"; mkdir -p "$OLD"
cp "$APP_DIR"/*.py "$APP_DIR"/*.html "$APP_DIR"/*.sh "$OLD"/ 2>/dev/null || true
[ -d "$APP_DIR/ui" ] && cp -r "$APP_DIR/ui" "$OLD/ui"

echo "== Unpacking the new version =="
TMP="$(mktemp -d)"
unzip -q "$ZIP" -d "$TMP"
SRC="$(dirname "$(find "$TMP" -name app.py -path '*pi/app.py' | head -1)")"
[ -f "$SRC/app.py" ] || { echo "That zip doesn't contain pi/app.py"; exit 1; }
# Code and pages are copied. ui/mystuff.json (the words of your own files) comes along with ui/ when the zip has it.
cp "$SRC"/*.py "$SRC"/*.html "$SRC"/*.sh "$APP_DIR"/
if [ -d "$SRC/ui" ]; then                              # the touchscreen: Home and the four realms
  mkdir -p "$APP_DIR/ui"
  cp -r "$SRC"/ui/* "$APP_DIR/ui"/
fi
rm -f "$APP_DIR/classic.html" "$APP_DIR/theme.css"   # screens removed in this version
rm -rf "$TMP"
.venv/bin/pip install --quiet --upgrade aiohttp pypdf fsrs
.venv/bin/pip install --quiet indra-ocr || echo "The photo word reader (indra-ocr) did not install; photos still work without it."
.venv/bin/pip install --quiet pyserial || echo "pyserial (for the Pico hands, pi/hdmihands.py) did not install; everything else still works."

if [ "${UPDATE_LLAMA:-}" = "1" ]; then
  echo "== Fetching the newest llama.cpp =="
  rm -f "$HOME/llama.cpp/server-path"
  rm -rf "$HOME/llama.cpp/prebuilt"
  echo "Re-run install.sh to fetch and set it up (it keeps your settings)."
fi

echo "== Restarting =="
systemctl --user restart researchhub.service
PORT="$(.venv/bin/python -c "import json;print(json.load(open('config.json')).get('port', 8800))" 2>/dev/null || echo 8800)"
UP=""
for _ in $(seq 1 30); do                               # give it a minute to come up
  sleep 2
  if curl -fs -o /dev/null --max-time 3 "http://127.0.0.1:$PORT/"; then UP=1; break; fi
done
if [ -z "$UP" ]; then
  echo "!! The new version didn't start. Putting the old one back."
  cp "$OLD"/*.py "$OLD"/*.html "$OLD"/*.sh "$APP_DIR"/ 2>/dev/null || true
  [ -d "$OLD/ui" ] && cp -r "$OLD"/ui/* "$APP_DIR/ui"/
  systemctl --user restart researchhub.service
  echo "The old version is back and running. Nothing of yours was changed. Tell Claude what the log says:"
  journalctl --user -u researchhub.service -n 25 --no-pager || true
  exit 1
fi
bash doctor.sh || true
echo "Updated. Reload the touch screen page (or reboot) to see the new screens."
exit 0
}
