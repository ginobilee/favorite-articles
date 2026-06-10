#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMPDIR="$(mktemp -d)"
WORK="$TMPDIR/wechat-favorites-articles"

cp -R "$ROOT" "$WORK"
cd "$WORK"

find articles -type f -name '*.md' -delete 2>/dev/null || true
rm -f metadata/articles.json

cat > exports/inbox/sample.html <<'HTML'
<!doctype html>
<html>
<head>
<meta property="og:title" content="测试公众号文章">
<meta property="og:article:author" content="测试公众号">
<script>var ct = "1780840800";</script>
</head>
<body>
<div id="js_content">
<p>第一段正文。</p>
<p>第二段正文，包含 <a href="https://example.com">链接</a>。</p>
</div>
</body>
</html>
HTML

cat > exports/inbox/x-links.txt <<'TXT'
https://x.com/example/status/1234567890123456789
TXT

python3 scripts/sync_wechat_favorites.py --inbox >/tmp/wechat-favorites-self-test.log

article_count="$(find articles -type f -name '*.md' | wc -l | tr -d ' ')"
index_report="$(python3 - <<'PY'
import json
from pathlib import Path
path = Path("metadata/articles.json")
items = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
print(len(items))
print(sum(1 for item in items if item.get("source") == "wechat" and item.get("wechat_label") == "投资"))
print(sum(1 for item in items if item.get("source") == "x" and item.get("x_label") == "x-bookmarks" and not item.get("wechat_label")))
PY
)"
index_count="$(printf "%s\n" "$index_report" | sed -n '1p')"
wechat_label_count="$(printf "%s\n" "$index_report" | sed -n '2p')"
x_label_count="$(printf "%s\n" "$index_report" | sed -n '3p')"

if [[ "$article_count" != "2" || "$index_count" != "2" || "$wechat_label_count" != "1" || "$x_label_count" != "1" ]]; then
  echo "Self test failed."
  cat /tmp/wechat-favorites-self-test.log
  exit 1
fi

echo "Self test passed."
