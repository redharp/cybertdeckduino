#!/bin/sh
set -eu

CONFIG="${CYBERDECK_CONFIG:-/home/arduino/unoq_stream/cyberdeck.env}"
CATALOG="${CYBERDECK_MODEL_CATALOG:-/home/arduino/unoq_stream/model_catalog.tsv}"

usage() {
  echo "Usage: $0 list | set <model-id>"
}

lookup_model() {
  awk -F '\t' -v id="$1" 'NR > 1 && $1 == id { print; found=1 } END { exit(found ? 0 : 1) }' "$CATALOG"
}

list_models() {
  awk -F '\t' 'NR == 1 { next } { printf "%-14s  %-36s  ctx=%s\n", $1, $2, $4 }' "$CATALOG"
}

set_key() {
  key="$1"
  value="$2"
  tmp="$(mktemp)"
  touch "$CONFIG"
  if grep -q "^$key=" "$CONFIG"; then
    sed "s|^$key=.*|$key=$value|" "$CONFIG" >"$tmp"
  else
    cat "$CONFIG" >"$tmp"
    printf '%s=%s\n' "$key" "$value" >>"$tmp"
  fi
  cat "$tmp" >"$CONFIG"
  rm -f "$tmp"
}

set_model() {
  row="$(lookup_model "$1")" || {
    echo "Unknown model id: $1" >&2
    exit 1
  }
  name="$(printf '%s' "$row" | awk -F '\t' '{ print $2 }')"
  file="$(printf '%s' "$row" | awk -F '\t' '{ print $3 }')"
  ctx="$(printf '%s' "$row" | awk -F '\t' '{ print $4 }')"
  alias="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9' '-')"

  set_key CYBERDECK_MODEL_FILE "$file"
  set_key CYBERDECK_MODEL_NAME "$name"
  set_key CYBERDECK_MODEL_ALIAS "$alias"
  set_key CYBERDECK_MODEL_CTX "$ctx"

  echo "Selected $name"
  echo "Restart with: sudo systemctl restart unoq-cyberdeck"
}

case "${1:-}" in
  list)
    list_models
    ;;
  set)
    [ $# -eq 2 ] || {
      usage
      exit 2
    }
    set_model "$2"
    ;;
  *)
    usage
    exit 2
    ;;
esac
