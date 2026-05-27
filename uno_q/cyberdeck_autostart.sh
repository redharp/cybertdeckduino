#!/bin/sh
set -eu

BASE="/home/arduino/unoq_shell"
RUNTIME="$BASE/runtime"
MODEL="$BASE/models/qwen2.5-0.5b-instruct-q4_k_m.gguf"
APP="/home/arduino/unoq_stream/terminal_server.py"
CONFIG="/home/arduino/unoq_stream/cyberdeck.env"

if [ -f "$CONFIG" ]; then
  # shellcheck disable=SC1090
  . "$CONFIG"
fi

WIFI_SSID="${CYBERDECK_WIFI_SSID:-UnoQ-Stream}"
WIFI_PASSWORD="${CYBERDECK_WIFI_PASSWORD:-change-me-strong-password}"
KEYBOARD="${CYBERDECK_KEYBOARD_MAC:-}"

export LD_LIBRARY_PATH="$RUNTIME"

cleanup() {
  pkill -f "[l]lama-server" 2>/dev/null || true
  pkill -f "[t]erminal_server.py" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

start_hotspot() {
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
    nmcli -t -f DEVICE,TYPE device status | grep -q "^wlan0:wifi" && break
    sleep 2
  done
  nmcli connection up UnoQ-Stream >/dev/null 2>&1 && return 0
  nmcli device wifi hotspot ifname wlan0 con-name UnoQ-Stream ssid "$WIFI_SSID" password "$WIFI_PASSWORD" >/dev/null
}

keyboard_reconnect_loop() {
  [ -n "$KEYBOARD" ] || return 0
  while true; do
    bluetoothctl info "$KEYBOARD" 2>/dev/null | grep -q "Connected: yes" && {
      sleep 30
      continue
    }
    bluetoothctl show >/dev/null 2>&1 || {
      sleep 10
      continue
    }
    bluetoothctl power on >/dev/null 2>&1 || true
    bluetoothctl trust "$KEYBOARD" >/dev/null 2>&1 || true
    timeout 12 bluetoothctl connect "$KEYBOARD" >/dev/null 2>&1 || true
    sleep 20
  done
}

pkill -f "[l]lama-server" 2>/dev/null || true
pkill -f "[t]erminal_server.py" 2>/dev/null || true
pkill -f "[f]rame_server.py" 2>/dev/null || true

start_hotspot
keyboard_reconnect_loop &

"$RUNTIME/llama-server" \
  -m "$MODEL" \
  --alias qwen-local \
  --host 127.0.0.1 \
  --port 8081 \
  --ctx-size 1024 \
  --threads 4 \
  --no-warmup \
  --jinja \
  >"$BASE/llama-server.log" 2>&1 &
LLAMA_PID="$!"

tries=0
while ! curl -fsS http://127.0.0.1:8081/health >/dev/null 2>&1; do
  tries=$((tries + 1))
  if [ "$tries" -gt 90 ]; then
    echo "Local Qwen server did not become ready." >&2
    exit 1
  fi
  sleep 1
done

python3 "$APP" --port 8080 >"$BASE/terminal-server.log" 2>&1 &
TERMINAL_PID="$!"

wait "$TERMINAL_PID"
kill "$LLAMA_PID" 2>/dev/null || true
