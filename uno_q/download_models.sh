#!/bin/sh
set -eu

BASE="${CYBERDECK_MODEL_BASE:-/home/arduino/unoq_shell}"
MODELS="$BASE/models"
CATALOG="${CYBERDECK_MODEL_CATALOG:-/home/arduino/unoq_stream/model_catalog.tsv}"

mkdir -p "$MODELS"

usage() {
  echo "Usage: $0 list | download <model-id> | download-all"
  echo
  echo "Set HF_TOKEN if a model repo requires accepted license terms."
}

lookup_model() {
  awk -F '\t' -v id="$1" 'NR > 1 && $1 == id { print; found=1 } END { exit(found ? 0 : 1) }' "$CATALOG"
}

list_models() {
  awk -F '\t' 'NR == 1 { next } { printf "%-14s  %-36s  %s\n", $1, $2, $4 }' "$CATALOG"
}

download_model() {
  row="$(lookup_model "$1")" || {
    echo "Unknown model id: $1" >&2
    exit 1
  }
  repo="$(printf '%s' "$row" | awk -F '\t' '{ print $5 }')"
  file="$(printf '%s' "$row" | awk -F '\t' '{ print $6 }')"
  target="$MODELS/$(printf '%s' "$row" | awk -F '\t' '{ print $3 }')"
  url="https://huggingface.co/$repo/resolve/main/$file?download=true"

  echo "Downloading $repo / $file"
  if [ -n "${HF_TOKEN:-}" ]; then
    curl -L --fail --continue-at - -H "Authorization: Bearer $HF_TOKEN" -o "$target" "$url"
  else
    curl -L --fail --continue-at - -o "$target" "$url"
  fi
}

case "${1:-}" in
  list)
    list_models
    ;;
  download)
    [ $# -eq 2 ] || {
      usage
      exit 2
    }
    download_model "$2"
    ;;
  download-all)
    awk -F '\t' 'NR > 1 { print $1 }' "$CATALOG" | while IFS= read -r id; do
      download_model "$id"
    done
    ;;
  *)
    usage
    exit 2
    ;;
esac
