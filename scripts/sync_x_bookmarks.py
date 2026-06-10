#!/usr/bin/env python3
"""Sync X bookmarks through the official X API."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import sys
import time
from urllib import parse, request
from urllib.error import HTTPError, URLError

from sync_wechat_favorites import (
    CONFIG_FILE,
    INDEX_FILE,
    ROOT,
    article_id,
    ensure_dirs,
    load_config,
    load_index,
    save_index,
    write_article,
)


API_ROOT = "https://api.x.com/2"


def api_get(path: str, token: str, params: dict[str, str]) -> dict:
    url = f"{API_ROOT}{path}?{parse.urlencode(params)}"
    req = request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "wechat-favorites-articles/1.0",
        },
    )
    with request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_me(token: str) -> str:
    data = api_get("/users/me", token, {"user.fields": "id,username,name"})
    return data["data"]["id"]


def bookmark_endpoint(user_id: str, folder_id: str | None) -> str:
    if folder_id:
        return f"/users/{user_id}/bookmarks/folders/{folder_id}"
    return f"/users/{user_id}/bookmarks"


def iter_bookmarks(token: str, user_id: str, folder_id: str | None, limit: int) -> list[dict]:
    items: list[dict] = []
    next_token = ""
    endpoint = bookmark_endpoint(user_id, folder_id)

    while True:
        params = {
            "max_results": str(min(100, max(1, limit - len(items)))),
            "tweet.fields": "id,text,created_at,author_id,entities,note_tweet,article",
            "expansions": "author_id,attachments.media_keys,article.cover_media,article.media_entities",
            "user.fields": "id,name,username",
            "media.fields": "media_key,type,url,preview_image_url",
        }
        if next_token:
            params["pagination_token"] = next_token
        data = api_get(endpoint, token, params)
        users = {user["id"]: user for user in data.get("includes", {}).get("users", [])}
        media = {item["media_key"]: item for item in data.get("includes", {}).get("media", [])}

        for post in data.get("data", []):
            post["_author"] = users.get(post.get("author_id"), {})
            post["_media"] = media
            items.append(post)
            if len(items) >= limit:
                return items

        next_token = data.get("meta", {}).get("next_token", "")
        if not next_token:
            return items
        time.sleep(0.5)


def post_text(post: dict) -> str:
    note = post.get("note_tweet", {})
    if isinstance(note, dict) and note.get("text"):
        return note["text"]
    return post.get("text", "")


def post_images(post: dict) -> list[str]:
    media_by_key = post.get("_media", {})
    keys = post.get("attachments", {}).get("media_keys", [])
    urls: list[str] = []
    for key in keys:
        item = media_by_key.get(key, {})
        url = item.get("url") or item.get("preview_image_url")
        if url:
            urls.append(url)
    return urls


def article_from_post(post: dict, label: str) -> dict:
    author = post.get("_author") or {}
    username = author.get("username") or post.get("author_id") or "unknown"
    name = author.get("name") or username
    created_at = post.get("created_at", dt.date.today().isoformat())
    published_at = created_at[:10]
    source_url = f"https://x.com/{username}/status/{post['id']}"
    text = post_text(post).strip()
    title_seed = text.splitlines()[0] if text else f"X Post {post['id']}"
    title = title_seed[:80]
    body = [text or "_No post text returned by X API._", "", f"[Open original X post]({source_url})"]
    if label:
        body.extend(["", f"X bookmark label: `{label}`"])
    return {
        "title": title,
        "account": f"@{username} / {name}",
        "published_at": published_at,
        "source_url": source_url,
        "body": "\n".join(body),
        "images": post_images(post),
        "source": "x",
        "x_post_id": post["id"],
    }


def sync(args: argparse.Namespace) -> int:
    ensure_dirs()
    config = load_config()
    token = args.token or os.environ.get("X_USER_ACCESS_TOKEN") or config.get("x_user_access_token")
    if not token:
        print("Missing X user access token. Set X_USER_ACCESS_TOKEN or x_user_access_token in metadata/sync-config.json.", file=sys.stderr)
        return 2

    try:
        user_id = args.user_id or os.environ.get("X_USER_ID") or config.get("x_user_id") or get_me(token)
        folder_id = args.folder_id or config.get("x_bookmark_folder_id")
        label = args.label or config.get("x_label") or "x-bookmarks"
        posts = iter_bookmarks(token, user_id, folder_id, args.limit)
    except (HTTPError, URLError, KeyError, TimeoutError) as exc:
        print(f"X API error: {exc}", file=sys.stderr)
        return 1

    index = load_index()
    known_ids = {item.get("id") for item in index}
    imported = 0
    skipped = 0

    x_config = dict(config)
    x_config["x_label"] = label

    for post in posts:
        source_url = f"https://x.com/{post.get('_author', {}).get('username', 'i')}/status/{post['id']}"
        item_id = article_id(source_url)
        if item_id in known_ids:
            skipped += 1
            continue
        record = write_article(article_from_post(post, label), x_config)
        index.append(record)
        known_ids.add(record["id"])
        imported += 1

    if imported:
        save_index(index)

    print(f"Imported: {imported}")
    print(f"Skipped duplicates: {skipped}")
    print(f"Fetched bookmarks: {len(posts)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sync X bookmarks through the official X API.")
    parser.add_argument("--token", help="OAuth 2.0 user access token. Defaults to X_USER_ACCESS_TOKEN.")
    parser.add_argument("--user-id", help="Authenticated X user id. Defaults to X_USER_ID or /2/users/me.")
    parser.add_argument("--folder-id", help="Optional X bookmark folder id.")
    parser.add_argument("--label", help="Label stored in local metadata. Defaults to x-bookmarks.")
    parser.add_argument("--limit", type=int, default=100, help="Maximum bookmarks to fetch.")
    return parser


if __name__ == "__main__":
    raise SystemExit(sync(build_parser().parse_args()))
