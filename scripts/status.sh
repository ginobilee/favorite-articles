#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "Folder: $ROOT"
echo "Articles: $(find "$ROOT/articles" -type f -name '*.md' 2>/dev/null | wc -l | tr -d ' ')"
echo "Inbox files: $(find "$ROOT/exports/inbox" -type f ! -name '.gitkeep' 2>/dev/null | wc -l | tr -d ' ')"
echo "Processed files: $(find "$ROOT/exports/processed" -type f ! -name '.gitkeep' 2>/dev/null | wc -l | tr -d ' ')"

if [[ -f "$ROOT/metadata/sync-config.json" ]]; then
  python3 - "$ROOT/metadata/sync-config.json" <<'PY'
import json
import sys
from pathlib import Path

data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
print(f"Target label: {data.get('target_label') or '(not set)'}")
print(f"X label: {data.get('x_label') or 'x-bookmarks'}")
print(f"X user id: {data.get('x_user_id') or '(not set)'}")
print(f"X folder id: {data.get('x_bookmark_folder_id') or '(not set)'}")
print(f"Download images: {data.get('download_images')}")
PY
fi

if [[ -f "$ROOT/metadata/articles.json" ]]; then
  python3 - "$ROOT/metadata/articles.json" <<'PY'
import json
import sys
from collections import Counter
from pathlib import Path

items = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
counts = Counter(item.get("source", "wechat") for item in items)
if counts:
    print("Sources: " + ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))
PY
fi
