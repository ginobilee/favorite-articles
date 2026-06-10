#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG="$ROOT/metadata/sync-config.json"
LABEL="${1:-}"

if [[ -z "$LABEL" ]]; then
  printf "Usage: %s 标签名\n" "$0" >&2
  exit 2
fi

mkdir -p "$ROOT/metadata"

python3 - "$CONFIG" "$LABEL" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
label = sys.argv[2]

if path.exists():
    data = json.loads(path.read_text(encoding="utf-8"))
else:
    data = {}

data.setdefault("download_images", True)
data.setdefault("archive_processed_inbox_files", True)
data.setdefault("request_delay_seconds", 1.0)
data["target_label"] = label

path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY

echo "Target label set to: $LABEL"
