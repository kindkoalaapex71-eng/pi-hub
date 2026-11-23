#!/usr/bin/env bash
# Research Hub - health check for the Raspberry Pi. Safe to run any time; it changes nothing.
#   bash doctor.sh
# Prints OK / WARN / FAIL lines with what to do. Never prints passwords or tokens.
cd "$(dirname "$0")"
APP_DIR="$(pwd)"
ok()   { printf '  \033[32mOK\033[0m    %s\n' "$*"; }
warn() { printf '  \033[33mWARN\033[0m  %s\n' "$*"; }
fail() { printf '  \033[31mFAIL\033[0m  %s\n' "$*"; }

echo "== The Pi =="
MODEL="$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || echo unknown)"
case "$MODEL" in *"Raspberry Pi 5"*) ok "$MODEL";; *) warn "$MODEL (tuned for a Raspberry Pi 5)";; esac
TEMP=$(( $(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 0) / 1000 ))
if [ "$TEMP" -ge 80 ]; then fail "Temperature ${TEMP}°C: fit the Active Cooler / check the fan"
elif [ "$TEMP" -ge 70 ]; then warn "Temperature ${TEMP}°C (fine while the brain is thinking, high when idle)"
else ok "Temperature ${TEMP}°C"; fi
if command -v vcgencmd >/dev/null; then
  T="$(vcgencmd get_throttled | cut -d= -f2)"
  if [ "$((T & 0x1))" -ne 0 ]; then fail "Under-voltage right now: use the official 27 W USB-C supply"
  elif [ "$((T & 0x10000))" -ne 0 ]; then warn "Under-voltage happened since boot: the power supply is borderline"
  else ok "Power supply"; fi
fi
AVAIL=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo); TOTAL=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
[ "$AVAIL" -lt 500 ] && warn "Only ${AVAIL} MB of ${TOTAL} MB RAM free" || ok "RAM ${AVAIL} MB free of ${TOTAL} MB"
FREE=$(df -Pm "$APP_DIR" | awk 'NR==2 {print int($4/1024)}')
[ "$FREE" -lt 2 ] && fail "Only ${FREE} GB disk free" || ok "Disk ${FREE} GB free"

echo "== Services =="
for s in brain-llm researchhub; do
  if systemctl --user is-active --quiet "$s"; then ok "$s is running"
  else fail "$s isn't running. See why:  journalctl --user -u $s -n 30"; fi
done
H="$(curl -s -m 3 http://127.0.0.1:8080/health)"
case "$H" in *ok*) ok "Local brain model loaded";; *loading*) warn "Local brain still loading (normal for ~1 min after boot)";; *) fail "Local brain not answering on 8080";; esac
if ls models/*.gguf >/dev/null 2>&1; then ok "Model file: $(ls models/*.gguf | head -1 | xargs -n1 basename)"; else fail "No model in models/ (run install.sh again)"; fi

echo "== The app =="
S="$(curl -s -m 15 http://127.0.0.1:8800/api/status)"
if [ -z "$S" ]; then fail "Touch app not answering on 8800"; else
  echo "$S" | python3 -c '
import json, sys
s = json.load(sys.stdin)
def line(kind, text): print(f"  {kind:<5} {text}")
G, Y, R = "\033[32mOK\033[0m   ", "\033[33mWARN\033[0m ", "\033[31mFAIL\033[0m "
line(G if s.get("brain") else R, "Brain (local AI)")
line(G if s.get("hub") else Y, "PC hub (chat tabs)" + ("" if s.get("hub") else ": PC off or asleep, Tailscale down, or hub token not set (Connectors > Basics)"))
line(G if s.get("voice") else Y, "Voice" + ("" if s.get("voice") else ": no Groq key yet (Connectors > Basics)"))
line(G if s.get("bluetooth") else Y, "Bluetooth speaker" + ("" if s.get("bluetooth") else ": none connected (replies stay silent)"))
cp, jw = s.get("connector_problems") or 0, s.get("jobs_waiting") or 0
if cp: line(Y, f"{cp} connector(s) report a problem (see the Connectors page)")
if jw: line(Y if jw > 10 else G, f"{jw} Organizer jobs waiting")
'
fi

echo "== Network =="
if command -v tailscale >/dev/null && tailscale status >/dev/null 2>&1; then
  ok "Tailscale up as $(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null)"
  tailscale serve status 2>/dev/null | grep -q 8800 && ok "Shared on your tailnet (remote control works)" || warn "Not shared on the tailnet: sudo tailscale serve --bg 8800"
else warn "Tailscale not connected: sudo tailscale up"; fi

echo "== Mic and backups =="
if command -v arecord >/dev/null && arecord -l 2>/dev/null | grep -q card; then ok "Microphone found"; else warn "No microphone found (plug in the USB mic)"; fi
LAST="$(ls -t backups/memory-*.db 2>/dev/null | head -1)"
[ -n "$LAST" ] && ok "Last backup: $(basename "$LAST")" || warn "No backup yet (made automatically once a day, or Connectors > Back up now)"
