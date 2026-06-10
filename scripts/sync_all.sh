#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

python3 "$ROOT/scripts/sync_wechat_favorites.py" --inbox

if [[ -n "${X_USER_ACCESS_TOKEN:-}" ]]; then
  python3 "$ROOT/scripts/sync_x_bookmarks.py"
fi
