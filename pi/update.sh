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

echo "== Backing up the brain first =="
mkdir -p backups
if [ -f memory.db ]; then
  .venv/bin/python - <<'PY'
import sqlite3, time
src = sqlite3.connect("memory.db"); dst = sqlite3.connect(f"backups/memory-{time.strftime('%Y%m%d-%H%M%S')}-before-update.db")
src.backup(dst); dst.close(); src.close()
PY
fi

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

if [ "${UPDATE_LLAMA:-}" = "1" ]; then
  echo "== Fetching the newest llama.cpp =="
  rm -f "$HOME/llama.cpp/server-path"
  rm -rf "$HOME/llama.cpp/prebuilt"
  echo "Re-run install.sh to fetch and set it up (it keeps your settings)."
fi

echo "== Restarting =="
systemctl --user restart researchhub.service
sleep 3
bash doctor.sh || true
echo "Updated. Reload the touch screen page (or reboot) to see the new screens."
