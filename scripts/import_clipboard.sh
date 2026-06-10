#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAMP="$(date +"%Y%m%d-%H%M%S")"
INBOX_FILE="$ROOT/exports/inbox/clipboard-$STAMP.txt"

mkdir -p "$ROOT/exports/inbox"
pbpaste > "$INBOX_FILE"

python3 "$ROOT/scripts/sync_wechat_favorites.py" --inbox
