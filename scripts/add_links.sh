#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAMP="$(date +"%Y%m%d-%H%M%S")"
INBOX_FILE="$ROOT/exports/inbox/manual-links-$STAMP.txt"

mkdir -p "$ROOT/exports/inbox"

if [[ "$#" -gt 0 ]]; then
  for item in "$@"; do
    if [[ -f "$item" ]]; then
      cat "$item" >> "$INBOX_FILE"
      printf "\n" >> "$INBOX_FILE"
    else
      printf "%s\n" "$item" >> "$INBOX_FILE"
    fi
  done
else
  cat > "$INBOX_FILE"
fi

python3 "$ROOT/scripts/sync_wechat_favorites.py" --inbox
