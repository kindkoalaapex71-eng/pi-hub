#!/usr/bin/env bash
# Research Hub - one-time setup on the Raspberry Pi.
# Run from inside the "pi" folder:   bash install.sh
# Safe to run again. NOTE: written for Raspberry Pi OS (64-bit, desktop), Pi 5 with 8 GB best.
# It has not been run on real hardware yet, so read the output as it goes.
#
# Model size: Qwen2.5 3B (about 2.1 GB, best at tool calling) on an 8 GB or 16 GB Pi 5;
# the 1.5B model (about 1.1 GB) is picked automatically on 4 GB or less.
# Force one with:   BRAIN=small bash install.sh   or   BRAIN=big bash install.sh
set -euo pipefail
cd "$(dirname "$0")"
APP_DIR="$(pwd)"

MODEL_NAME="$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || echo unknown)"
MEM_MB="$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)"
echo "This is: $MODEL_NAME, ${MEM_MB} MB RAM"
case "$MODEL_NAME" in
  *"Raspberry Pi 5"*) ;;
  *) echo "Note: built and tuned for a Raspberry Pi 5. It should still work, but the local brain may be slow." ;;
esac
if [ -z "${BRAIN:-}" ] && [ "$MEM_MB" -lt 6000 ]; then BRAIN=small; echo "Under 6 GB RAM: using the smaller 1.5B model."; fi
LLM_EXTRA=""
if [ "${BRAIN:-}" = "minicpm" ]; then
  # MiniCPM5 2B (OpenBMB, Apache 2.0): stronger at tools and code than the Qwen models, but it thinks before every answer,
  # so it suits the background jobs (Lookout, night shift) better than chat. Run with:  BRAIN=minicpm ./install.sh
  # Without --min-p 0 and --repeat-penalty 1.15 it repeats itself forever (OpenBMB's own note).
  MODEL_REPO="openbmb/MiniCPM5-2B-GGUF"; LLM_EXTRA=" --min-p 0 --repeat-penalty 1.15"
  if [ "$MEM_MB" -lt 6000 ]; then MODEL_FILE="MiniCPM5-2B-Q4_K_M.gguf"; else MODEL_FILE="MiniCPM5-2B-Q8_0.gguf"; fi
elif [ "${BRAIN:-}" = "small" ]; then
  MODEL_FILE="qwen2.5-1.5b-instruct-q4_k_m.gguf"; MODEL_REPO="Qwen/Qwen2.5-1.5B-Instruct-GGUF"
else
  MODEL_FILE="qwen2.5-3b-instruct-q4_k_m.gguf"; MODEL_REPO="Qwen/Qwen2.5-3B-Instruct-GGUF"
fi
LLAMA_DIR="$HOME/llama.cpp"

echo "== 1/6 System packages =="
sudo apt-get update
sudo apt-get install -y python3-venv curl git cmake build-essential espeak-ng pulseaudio-utils unzip alsa-utils ffmpeg fonts-noto-color-emoji
sudo apt-get install -y chromium || sudo apt-get install -y chromium-browser
BROWSER="$(command -v chromium || command -v chromium-browser)"

echo "== 2/6 Python environment =="
python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade pip aiohttp pypdf fsrs
.venv/bin/pip install --quiet gpiozero lgpio || echo "The talk button's GPIO library didn't install; everything else still works."
.venv/bin/pip install --quiet indra-ocr || echo "The photo word reader (indra-ocr) did not install; photos still work, just without reading their words on the Pi."
.venv/bin/pip install --quiet pyserial || echo "pyserial (for the Pico hands, pi/hdmihands.py) did not install; everything else still works."

echo "== 3/6 Tailscale =="
if ! command -v tailscale >/dev/null; then curl -fsSL https://tailscale.com/install.sh | sh; fi
echo "If this Pi isn't on your tailnet yet, run:  sudo tailscale up"

echo "== 4/6 Local brain: llama.cpp + $MODEL_FILE =="
# Try the ready-made ARM64 build first; if it won't run on this OS, compile it (10-20 min).
LLAMA_BIN=""
if [ -f "$LLAMA_DIR/server-path" ] && "$(cat "$LLAMA_DIR/server-path")" --version >/dev/null 2>&1; then
  LLAMA_BIN="$(cat "$LLAMA_DIR/server-path")"
fi
if [ -z "$LLAMA_BIN" ]; then
  mkdir -p "$LLAMA_DIR/prebuilt"
  URL="$(curl -fsSL 'https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10' | python3 -c '
import json, sys
for rel in json.load(sys.stdin):
    for a in rel.get("assets", []):
        if a["name"].endswith("-bin-ubuntu-arm64.tar.gz"):
            print(a["browser_download_url"]); raise SystemExit
' || true)"
  if [ -n "$URL" ] && curl -fsSL "$URL" | tar -xz -C "$LLAMA_DIR/prebuilt"; then
    CAND="$(find "$LLAMA_DIR/prebuilt" -name llama-server -type f | head -1)"
    if [ -n "$CAND" ] && LD_LIBRARY_PATH="$(dirname "$CAND")" "$CAND" --version >/dev/null 2>&1; then LLAMA_BIN="$CAND"; fi
  fi
fi
if [ -z "$LLAMA_BIN" ]; then
  echo "Ready-made build didn't run here; compiling llama.cpp instead (10-20 min)..."
  [ -d "$LLAMA_DIR/src" ] || git clone --depth 1 https://github.com/ggml-org/llama.cpp "$LLAMA_DIR/src"
  cmake -S "$LLAMA_DIR/src" -B "$LLAMA_DIR/src/build" -DCMAKE_BUILD_TYPE=Release -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
  cmake --build "$LLAMA_DIR/src/build" --target llama-server -j"$(nproc)"
  LLAMA_BIN="$LLAMA_DIR/src/build/bin/llama-server"
fi
echo "$LLAMA_BIN" > "$LLAMA_DIR/server-path"
echo "Using $LLAMA_BIN"
mkdir -p models
if [ ! -f "models/$MODEL_FILE" ]; then
  curl -fL --retry 3 -o "models/$MODEL_FILE.part" "https://huggingface.co/$MODEL_REPO/resolve/main/$MODEL_FILE"
  mv "models/$MODEL_FILE.part" "models/$MODEL_FILE"
fi

# Offline voice: whisper.cpp with the small English model, so the mic still works with no internet (OFFLINE_VOICE=0 skips it).
WHISPER_DIR="$HOME/whisper.cpp"; WHISPER_BIN="$WHISPER_DIR/build/bin/whisper-server"; WHISPER_MODEL="ggml-base.en.bin"
if [ "${OFFLINE_VOICE:-1}" != "0" ]; then
  echo "== Offline voice: whisper.cpp + $WHISPER_MODEL =="
  if ! "$WHISPER_BIN" --help >/dev/null 2>&1; then
    [ -d "$WHISPER_DIR" ] || git clone --depth 1 https://github.com/ggml-org/whisper.cpp "$WHISPER_DIR"
    cmake -S "$WHISPER_DIR" -B "$WHISPER_DIR/build" -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF || true
    cmake --build "$WHISPER_DIR/build" --target whisper-server -j"$(nproc)" || echo "Offline voice didn't build; the mic will still work online."
  fi
  if [ ! -f "models/$WHISPER_MODEL" ]; then
    curl -fL --retry 3 -o "models/$WHISPER_MODEL.part" "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/$WHISPER_MODEL" \
      && mv "models/$WHISPER_MODEL.part" "models/$WHISPER_MODEL" || echo "Couldn't download the offline voice model."
  fi
fi

echo "== 5/6 Settings =="
if [ ! -f config.json ]; then
  python3 - <<'PY'
import json, secrets
json.dump({"pi_token": secrets.token_urlsafe(24)}, open("config.json", "w"), indent=2)
PY
  chmod 600 config.json
  echo "Made config.json. Everything else (PC hub, voice, Gmail, Telegram...) is set on the Connectors page."
else
  echo "config.json already exists, leaving it alone."
fi

echo "== 6/6 Start on boot =="
mkdir -p ~/.config/systemd/user ~/.config/autostart
# Offline voice. --convert lets it take the browser's recordings (needs ffmpeg). Only listens on this Pi.
if [ -x "$WHISPER_BIN" ] && [ -f "$APP_DIR/models/$WHISPER_MODEL" ]; then
cat > ~/.config/systemd/user/hub-voice.service <<EOF
[Unit]
Description=Research Hub offline voice (whisper.cpp)

[Service]
WorkingDirectory=$WHISPER_DIR
ExecStart=$WHISPER_BIN -m $APP_DIR/models/$WHISPER_MODEL -t 3 --convert --host 127.0.0.1 --port 8081
Nice=5
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now hub-voice.service || true
fi
# The local brain. 4 threads = all Pi 5 cores; 8k tokens of context.
cat > ~/.config/systemd/user/brain-llm.service <<EOF
[Unit]
Description=Research Hub local brain (llama-server)

[Service]
Environment=LD_LIBRARY_PATH=$(dirname "$LLAMA_BIN")
# -np 1: one conversation slot, so the cached Organizer instructions are reused on every request.
ExecStart=$LLAMA_BIN -m $APP_DIR/models/$MODEL_FILE --jinja -c 8192 -np 1 -t 4$LLM_EXTRA --host 127.0.0.1 --port 8080
Nice=5
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
EOF
cat > ~/.config/systemd/user/researchhub.service <<EOF
[Unit]
Description=Research Hub touch app
After=network-online.target brain-llm.service

[Service]
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/.venv/bin/python $APP_DIR/app.py
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
EOF
sudo loginctl enable-linger "$USER"   # keep both running even before anyone logs in
systemctl --user daemon-reload
systemctl --user enable --now brain-llm.service researchhub.service

# Full-screen touch page when the desktop starts. The media flag lets the page
# use the USB mic without a permission popup. The page waits for the app to be up.
KIOSK="$APP_DIR/kiosk.sh"
cat > "$KIOSK" <<EOF
#!/usr/bin/env bash
for i in \$(seq 1 60); do curl -s -o /dev/null http://localhost:8800 && break; sleep 1; done
exec $BROWSER --kiosk --app=http://localhost:8800 --use-fake-ui-for-media-stream --noerrdialogs --disable-session-crashed-bubble --password-store=basic --touch-events=enabled
EOF
chmod +x "$KIOSK"
cat > ~/.config/autostart/researchhub.desktop <<EOF
[Desktop Entry]
Type=Application
Name=Research Hub
Exec=$KIOSK
EOF
# Raspberry Pi OS Bookworm and later use the labwc desktop, which has its own autostart file.
if command -v labwc >/dev/null; then
  mkdir -p ~/.config/labwc
  touch ~/.config/labwc/autostart
  grep -qF "$KIOSK" ~/.config/labwc/autostart || echo "$KIOSK &" >> ~/.config/labwc/autostart
fi
# Keep the touch screen on (no blanking after 10 minutes).
sudo raspi-config nonint do_blanking 1 2>/dev/null || true

echo "== Remote control over Tailscale =="
# Shares the touch app on your tailnet only (not the internet). Remote use needs pi_token.
sudo tailscale serve --bg 8800 || echo "tailscale serve failed; run 'sudo tailscale up' first, then: sudo tailscale serve --bg 8800"
echo "From your phone or laptop (on Tailscale), open  https://<this Pi's tailnet name>/#token=<pi_token>"
echo "Show the token with:  python3 -c 'import json; print(json.load(open(\"config.json\"))[\"pi_token\"])'"

echo
echo "Done. Reboot, and the Research Hub screen should open by itself."
echo "Then tap  ⚙ Connectors  to add the PC hub token, voice, Gmail, Telegram and the rest."
echo "The local brain takes about a minute to load after boot; its dot turns green when ready."
echo "To leave full screen: Alt+F4 on a keyboard."
echo "Bluetooth speaker: pair it once from the desktop's Bluetooth menu (or 'bluetoothctl')."
echo "Use the official 27 W USB-C supply and the Active Cooler: the local brain works the CPU hard."
echo "On a power bank, add this line to /boot/firmware/config.txt so USB ports get full power:"
echo "    usb_max_current_enable=1"
echo "Health check any time:  bash $APP_DIR/doctor.sh"
