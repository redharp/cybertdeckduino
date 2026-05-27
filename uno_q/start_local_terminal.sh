#!/bin/sh
set -eu

BASE="/home/arduino/unoq_shell"
RUNTIME="$BASE/runtime"
MODEL="$BASE/models/qwen2.5-0.5b-instruct-q4_k_m.gguf"
APP="/home/arduino/unoq_stream/terminal_server.py"

export LD_LIBRARY_PATH="$RUNTIME"

pkill -f "[l]lama-server" 2>/dev/null || true
pkill -f "[t]erminal_server.py" 2>/dev/null || true
pkill -f "[f]rame_server.py" 2>/dev/null || true

nohup "$RUNTIME/llama-server" \
  -m "$MODEL" \
  --alias qwen-local \
  --host 127.0.0.1 \
  --port 8081 \
  --ctx-size 1024 \
  --threads 4 \
  --no-warmup \
  --jinja \
  >"$BASE/llama-server.log" 2>&1 </dev/null &

tries=0
while ! curl -fsS http://127.0.0.1:8081/health >/dev/null 2>&1; do
  tries=$((tries + 1))
  if [ "$tries" -gt 90 ]; then
    echo "Local Qwen server did not become ready." >&2
    exit 1
  fi
  sleep 1
done

nohup python3 "$APP" --port 8080 >"$BASE/terminal-server.log" 2>&1 </dev/null &
sleep 1
curl -fsS http://127.0.0.1:8080/status
