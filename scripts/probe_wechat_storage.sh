#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPORT="$ROOT/metadata/wechat-storage-probe.txt"
WECHAT_ROOT="$HOME/Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files"

mkdir -p "$ROOT/metadata"

{
  echo "Probe time: $(date '+%Y-%m-%d %H:%M:%S')"
  echo "WeChat root: $WECHAT_ROOT"
  echo

  if [[ ! -d "$WECHAT_ROOT" ]]; then
    echo "WeChat xwechat_files directory not found."
    exit 0
  fi

  echo "Favorite database candidates:"
  find "$WECHAT_ROOT" -path '*/db_storage/favorite/*' -type f 2>/dev/null | sort || true
  echo

  fav_db="$(find "$WECHAT_ROOT" -path '*/db_storage/favorite/favorite.db' -type f 2>/dev/null | head -1 || true)"
  if [[ -n "$fav_db" ]]; then
    echo "favorite.db: $fav_db"
    echo "Header:"
    xxd -l 64 "$fav_db" || true
    echo
    echo "sqlite3 check:"
    sqlite3 "$fav_db" '.tables' 2>&1 || true
  else
    echo "favorite.db not found."
  fi
  echo

  echo "Plain mp.weixin.qq.com URLs under favorite storage:"
  favorite_dirs="$(find "$WECHAT_ROOT" \( -path '*/db_storage/favorite' -o -path '*/business/favorite' \) -type d 2>/dev/null | tr '\n' ' ')"
  if [[ -n "$favorite_dirs" ]]; then
    if command -v rg >/dev/null 2>&1; then
      # shellcheck disable=SC2086
      rg -a -l 'mp\.weixin\.qq\.com' $favorite_dirs 2>/dev/null | head -80 || true
    else
      # shellcheck disable=SC2086
      grep -R -I -l 'mp.weixin.qq.com' $favorite_dirs 2>/dev/null | head -80 || true
    fi
  else
    echo "Favorite storage directories not found."
  fi
  echo

  echo "Plain mp.weixin.qq.com URLs under broader WeChat files:"
  if command -v rg >/dev/null 2>&1; then
    rg -a -l 'mp\.weixin\.qq\.com' "$WECHAT_ROOT" 2>/dev/null | head -80 || true
  else
    grep -R -I -l 'mp.weixin.qq.com' "$WECHAT_ROOT" 2>/dev/null | head -80 || true
  fi
} > "$REPORT"

cat "$REPORT"
