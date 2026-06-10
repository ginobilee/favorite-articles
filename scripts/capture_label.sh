#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="${1:-}"
DURATION_SECONDS="${2:-600}"

if [[ -z "$LABEL" ]]; then
  printf "Usage: %s 标签名 [监听秒数]\n" "$0" >&2
  exit 2
fi

"$ROOT/scripts/set_label.sh" "$LABEL"
"$ROOT/scripts/watch_clipboard_links.sh" "$DURATION_SECONDS"
