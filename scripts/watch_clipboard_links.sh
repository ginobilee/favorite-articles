#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DURATION_SECONDS="${1:-600}"
STAMP="$(date +"%Y%m%d-%H%M%S")"
INBOX_FILE="$ROOT/exports/inbox/clipboard-watch-$STAMP.txt"
SEEN_FILE="$ROOT/metadata/clipboard-watch-seen.txt"

mkdir -p "$ROOT/exports/inbox" "$ROOT/metadata"
touch "$INBOX_FILE" "$SEEN_FILE"

echo "Watching clipboard for WeChat and X links for ${DURATION_SECONDS}s..."
echo "Press Ctrl-C to stop early."

end_at=$(( $(date +%s) + DURATION_SECONDS ))

while [[ "$(date +%s)" -lt "$end_at" ]]; do
  clip="$(pbpaste || true)"
  url="$(printf "%s" "$clip" | grep -Eo 'https?://(mp\.weixin\.qq\.com/[^[:space:]<>'"'"'")]+|((www\.)?(x|twitter)\.com/[A-Za-z0-9_]+/status/[0-9]+[^[:space:]<>'"'"'")]*))' || true)"
  if [[ -n "${url:-}" ]]; then
    while IFS= read -r item; do
      [[ -z "$item" ]] && continue
      if ! grep -Fxq "$item" "$SEEN_FILE"; then
        printf "%s\n" "$item" >> "$INBOX_FILE"
        printf "%s\n" "$item" >> "$SEEN_FILE"
        echo "Captured: $item"
        python3 "$ROOT/scripts/sync_wechat_favorites.py" --inbox || true
      fi
    done <<< "$url"
  fi
  sleep 2
done

echo "Done. Captured links were sent through exports/inbox."
