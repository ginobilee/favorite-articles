#!/usr/bin/env python3
"""Import WeChat public-account articles and X bookmarks from links or exports."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import sys
import time
from typing import Iterable
from urllib import parse, request
from urllib.error import URLError


ROOT = Path(__file__).resolve().parents[1]
ARTICLES_DIR = ROOT / "articles"
ASSETS_DIR = ROOT / "assets"
INBOX_DIR = ROOT / "exports" / "inbox"
PROCESSED_DIR = ROOT / "exports" / "processed"
METADATA_DIR = ROOT / "metadata"
INDEX_FILE = METADATA_DIR / "articles.json"
CONFIG_FILE = METADATA_DIR / "sync-config.json"

WECHAT_URL_RE = re.compile(r"https?://mp\.weixin\.qq\.com/[^\s<>'\")]+")
X_URL_RE = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/[A-Za-z0-9_]+/status/[0-9]+[^\s<>'\")]*")
BLOCK_TAGS = {
    "address",
    "article",
    "aside",
    "blockquote",
    "div",
    "figcaption",
    "figure",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "li",
    "main",
    "p",
    "section",
    "tr",
    "ul",
    "ol",
}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


def now_iso() -> str:
    return dt.datetime.now().replace(microsecond=0).isoformat()


def ensure_dirs() -> None:
    for path in [ARTICLES_DIR, ASSETS_DIR, INBOX_DIR, PROCESSED_DIR, METADATA_DIR]:
        path.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    if CONFIG_FILE.exists():
        with CONFIG_FILE.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "target_label": "",
        "download_images": True,
        "archive_processed_inbox_files": True,
        "request_delay_seconds": 1.0,
    }


def load_index() -> list[dict]:
    if not INDEX_FILE.exists():
        return []
    with INDEX_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def save_index(index: list[dict]) -> None:
    INDEX_FILE.write_text(
        json.dumps(sorted(index, key=lambda item: item.get("imported_at", "")), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def sanitize_filename(value: str, fallback: str = "untitled", max_len: int = 90) -> str:
    value = html.unescape(value or "").strip()
    value = re.sub(r"[\x00-\x1f/\\:*?\"<>|]+", "_", value)
    value = re.sub(r"\s+", "_", value)
    value = value.strip("._- ")
    if not value:
        value = fallback
    return value[:max_len].rstrip("._- ")


def canonicalize_url(url: str) -> str:
    url = html.unescape(url.strip())
    parsed = parse.urlsplit(url)
    query = parse.parse_qsl(parsed.query, keep_blank_values=True)
    keep = []
    drop_keys = {
        "scene",
        "subscene",
        "clicktime",
        "enterid",
        "ascene",
        "devicetype",
        "version",
        "nettype",
        "abtest_cookie",
        "lang",
        "exportkey",
        "pass_ticket",
    }
    for key, value in query:
        if key not in drop_keys:
            keep.append((key, value))
    clean_query = parse.urlencode(keep, doseq=True)
    return parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, clean_query, ""))


def canonicalize_x_url(url: str) -> str:
    url = html.unescape(url.strip()).rstrip(".,;。；，")
    parsed = parse.urlsplit(url)
    host = "x.com"
    path_parts = [part for part in parsed.path.split("/") if part]
    if len(path_parts) >= 3 and path_parts[1] == "status":
        path = f"/{path_parts[0]}/status/{path_parts[2]}"
    else:
        path = parsed.path
    return parse.urlunsplit(("https", host, path, "", ""))


def article_id(source_url: str, title: str = "", account: str = "", published_at: str = "") -> str:
    basis = canonicalize_url(source_url) if source_url else "|".join([title, account, published_at])
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


def decode_js_value(raw: str) -> str:
    try:
        return json.loads(f'"{raw}"')
    except Exception:
        return html.unescape(raw.encode("utf-8", "ignore").decode("unicode_escape", "ignore"))


def find_js_var(page_html: str, *names: str) -> str:
    for name in names:
        match = re.search(rf"var\s+{re.escape(name)}\s*=\s*(['\"])(.*?)\1", page_html, re.S)
        if match:
            return decode_js_value(match.group(2)).strip()
    return ""


def parse_publish_date(page_html: str) -> str:
    timestamp = find_js_var(page_html, "ct", "ori_create_time")
    if timestamp and timestamp.isdigit():
        value = int(timestamp[:10])
        try:
            return dt.datetime.fromtimestamp(value).date().isoformat()
        except (OverflowError, OSError, ValueError):
            pass
    match = re.search(r"publish_time[\"']?\s*[:=]\s*[\"']([^\"']+)", page_html)
    if match:
        text = match.group(1).strip()
        date_match = re.search(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", text)
        if date_match:
            return date_match.group(0).replace("/", "-")
    return dt.date.today().isoformat()


class MetadataParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = {key.lower(): value or "" for key, value in attrs}
        if tag == "meta":
            key = attrs_dict.get("property") or attrs_dict.get("name")
            content = attrs_dict.get("content")
            if key and content:
                self.meta[key.lower()] = content.strip()
        elif tag == "title":
            self.in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)

    @property
    def title(self) -> str:
        return " ".join(part.strip() for part in self.title_parts if part.strip())


class ArticleContentParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.collecting = False
        self.depth = 0
        self.parts: list[str] = []
        self.images: list[str] = []
        self.link_stack: list[str] = []

    def newline(self) -> None:
        if not self.parts or self.parts[-1].endswith("\n"):
            return
        self.parts.append("\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = {key.lower(): value or "" for key, value in attrs}
        if not self.collecting and attrs_dict.get("id") == "js_content":
            self.collecting = True
            self.depth = 1
            self.newline()
            return
        if not self.collecting:
            return

        if tag not in VOID_TAGS:
            self.depth += 1
        if tag in BLOCK_TAGS:
            self.newline()
        elif tag == "br":
            self.newline()
        elif tag == "img":
            src = attrs_dict.get("data-src") or attrs_dict.get("src")
            if src:
                src = html.unescape(src)
                self.images.append(src)
                self.parts.append(f"\n![image]({src})\n")
        elif tag == "a":
            href = attrs_dict.get("href", "").strip()
            self.link_stack.append(html.unescape(href))

    def handle_endtag(self, tag: str) -> None:
        if not self.collecting:
            return
        if tag in BLOCK_TAGS:
            self.newline()
        if tag == "a" and self.link_stack:
            href = self.link_stack.pop()
            if href and href.startswith(("http://", "https://")):
                self.parts.append(f" ({href})")
        if tag not in VOID_TAGS:
            self.depth -= 1
            if self.depth <= 0:
                self.collecting = False

    def handle_data(self, data: str) -> None:
        if not self.collecting:
            return
        text = re.sub(r"[ \t\r\f\v]+", " ", data)
        if text.strip():
            self.parts.append(text)

    @property
    def markdown(self) -> str:
        text = "".join(self.parts)
        text = re.sub(r"\n{3,}", "\n\n", text)
        lines = [line.strip() for line in text.splitlines()]
        return "\n".join(line for line in lines if line).strip()


def parse_article_html(page_html: str, source_url: str = "") -> dict:
    metadata = MetadataParser()
    metadata.feed(page_html)

    content = ArticleContentParser()
    content.feed(page_html)

    title = (
        metadata.meta.get("og:title")
        or find_js_var(page_html, "msg_title")
        or metadata.title.replace(" - 微信公众平台", "").strip()
        or "Untitled"
    )
    account = (
        metadata.meta.get("og:article:author")
        or find_js_var(page_html, "nickname", "user_name")
        or "unknown-account"
    )
    source_url = source_url or metadata.meta.get("og:url", "")
    published_at = parse_publish_date(page_html)

    return {
        "title": html.unescape(title).strip(),
        "account": html.unescape(account).strip(),
        "published_at": published_at,
        "source_url": canonicalize_url(source_url) if source_url else "",
        "body": content.markdown,
        "images": list(dict.fromkeys(content.images)),
    }


def fetch_url(url: str) -> str:
    req = request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/605.1.15 Safari/605.1.15",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    with request.urlopen(req, timeout=30) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, "replace")


def download_asset(url: str, asset_dir: Path, index: int, referer: str) -> tuple[str, str] | None:
    if not url.startswith(("http://", "https://")):
        return None
    parsed = parse.urlsplit(url)
    suffix = Path(parsed.path).suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"}:
        suffix = ".jpg"
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]
    filename = f"{index:03d}_{digest}{suffix}"
    target = asset_dir / filename
    if target.exists():
        return url, f"../assets/{asset_dir.name}/{filename}"
    req = request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/605.1.15 Safari/605.1.15",
            "Referer": referer or "https://mp.weixin.qq.com/",
        },
    )
    try:
        with request.urlopen(req, timeout=30) as resp:
            target.write_bytes(resp.read())
    except Exception:
        return None
    return url, f"../assets/{asset_dir.name}/{filename}"


def x_post_from_url(url: str) -> dict:
    canonical_url = canonicalize_x_url(url)
    parsed = parse.urlsplit(canonical_url)
    path_parts = [part for part in parsed.path.split("/") if part]
    username = path_parts[0] if path_parts else "unknown"
    post_id = path_parts[2] if len(path_parts) >= 3 else article_id(canonical_url)
    title = f"X Post {post_id}"
    return {
        "title": title,
        "account": f"@{username}",
        "published_at": dt.date.today().isoformat(),
        "source_url": canonical_url,
        "body": f"[Open original X post]({canonical_url})\n\n_This entry was imported from a bookmarked X URL. Use `scripts/sync_x_bookmarks.py` with an X API user access token to fetch full bookmark text automatically._",
        "images": [],
        "source": "x",
        "x_post_id": post_id,
    }


def write_article(article: dict, config: dict) -> dict:
    item_id = article_id(article.get("source_url", ""), article["title"], article["account"], article["published_at"])
    source = article.get("source", "wechat")
    wechat_label = config.get("target_label", "") if source == "wechat" else ""
    x_label = config.get("x_label", "x-bookmarks") if source == "x" else ""
    label = wechat_label or x_label
    account_slug = sanitize_filename(article["account"], "unknown-account", 40)
    title_slug = sanitize_filename(article["title"], "untitled", 70)
    filename = f"{article['published_at']}_{account_slug}_{title_slug}.md"
    target = ARTICLES_DIR / filename
    if target.exists():
        suffix = item_id[:8]
        target = ARTICLES_DIR / f"{article['published_at']}_{account_slug}_{title_slug}_{suffix}.md"

    asset_slug = target.stem
    asset_dir = ASSETS_DIR / asset_slug
    body = article.get("body", "").strip()
    downloaded_assets: list[str] = []
    if config.get("download_images", True) and article.get("images"):
        asset_dir.mkdir(parents=True, exist_ok=True)
        for idx, image_url in enumerate(article["images"], start=1):
            result = download_asset(image_url, asset_dir, idx, article.get("source_url", ""))
            if result:
                original, local = result
                body = body.replace(original, local)
                downloaded_assets.append(local)
            time.sleep(0.1)
        if not any(asset_dir.iterdir()):
            asset_dir.rmdir()

    metadata_lines = [
        "---",
        f'title: "{article["title"].replace(chr(34), chr(39))}"',
        f'account: "{article["account"].replace(chr(34), chr(39))}"',
        f'published_at: "{article["published_at"]}"',
        f'source_url: "{article.get("source_url", "")}"',
        f'imported_at: "{now_iso()}"',
        f'source: "{source}"',
        f'label: "{label}"',
        f'wechat_label: "{wechat_label}"',
        f'x_label: "{x_label}"',
        f'id: "{item_id}"',
        "---",
        "",
        f"# {article['title']}",
        "",
    ]
    if not body:
        body = "_未能自动提取正文。请检查原始链接或 HTML 导出文件。_"
    target.write_text("\n".join(metadata_lines) + body + "\n", encoding="utf-8")

    return {
        "id": item_id,
        "title": article["title"],
        "account": article["account"],
        "published_at": article["published_at"],
        "source_url": article.get("source_url", ""),
        "article_path": str(target.relative_to(ROOT)),
        "asset_paths": downloaded_assets,
        "imported_at": now_iso(),
        "source": source,
        "label": label,
        "wechat_label": wechat_label,
        "x_label": x_label,
    }
    if article.get("x_post_id"):
        record["x_post_id"] = article["x_post_id"]
    return record


def urls_from_text(text: str) -> tuple[list[str], list[str]]:
    wechat_urls = [canonicalize_url(match.group(0).rstrip(".,;。；，")) for match in WECHAT_URL_RE.finditer(text)]
    x_urls = [canonicalize_x_url(match.group(0)) for match in X_URL_RE.finditer(text)]
    return list(dict.fromkeys(wechat_urls)), list(dict.fromkeys(x_urls))


def read_inbox_file(path: Path) -> tuple[list[str], list[dict]]:
    suffix = path.suffix.lower()
    if suffix == ".webloc":
        with path.open("rb") as f:
            data = plistlib.load(f)
        url = data.get("URL")
        if url and X_URL_RE.search(url):
            return [], [x_post_from_url(url)]
        return ([canonicalize_url(url)] if url else []), []

    text = path.read_text(encoding="utf-8", errors="replace")
    urls, x_urls = urls_from_text(text)
    local_articles: list[dict] = []
    local_articles.extend(x_post_from_url(url) for url in x_urls)
    if suffix in {".html", ".htm"} or "id=\"js_content\"" in text or "id='js_content'" in text:
        local_articles.append(parse_article_html(text))
    return urls, local_articles


def discover_inputs(args: argparse.Namespace) -> tuple[list[str], list[tuple[Path, dict]], list[Path]]:
    urls: list[str] = []
    local_articles: list[tuple[Path, dict]] = []
    inbox_files: list[Path] = []

    for url in args.url or []:
        if X_URL_RE.search(url):
            local_articles.append((Path("<url>"), x_post_from_url(url)))
        else:
            urls.append(canonicalize_url(url))

    files = [Path(item).expanduser() for item in (args.file or [])]
    if args.inbox or (not args.url and not args.file):
        files.extend(sorted(path for path in INBOX_DIR.iterdir() if path.is_file() and not path.name.startswith(".")))

    for path in files:
        if not path.exists():
            print(f"Missing file: {path}", file=sys.stderr)
            continue
        found_urls, found_articles = read_inbox_file(path)
        urls.extend(found_urls)
        local_articles.extend((path, article) for article in found_articles)
        if path.is_relative_to(INBOX_DIR):
            inbox_files.append(path)

    return list(dict.fromkeys(urls)), local_articles, inbox_files


def archive_inbox_files(paths: Iterable[Path]) -> None:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    for path in paths:
        target = PROCESSED_DIR / f"{stamp}_{path.name}"
        counter = 1
        while target.exists():
            target = PROCESSED_DIR / f"{stamp}_{counter}_{path.name}"
            counter += 1
        shutil.move(str(path), str(target))


def sync(args: argparse.Namespace) -> int:
    ensure_dirs()
    config = load_config()
    index = load_index()
    known_ids = {item.get("id") for item in index}

    urls, local_articles, inbox_files = discover_inputs(args)
    imported: list[dict] = []
    skipped = 0
    errors: list[str] = []

    for source_path, article in local_articles:
        item_id = article_id(article.get("source_url", ""), article["title"], article["account"], article["published_at"])
        if item_id in known_ids:
            skipped += 1
            continue
        try:
            record = write_article(article, config)
            record["source_file"] = str(source_path.relative_to(ROOT)) if source_path.is_relative_to(ROOT) else str(source_path)
            index.append(record)
            known_ids.add(record["id"])
            imported.append(record)
        except Exception as exc:
            errors.append(f"{source_path}: {exc}")

    for idx, url in enumerate(urls, start=1):
        item_id = article_id(url)
        if item_id in known_ids:
            skipped += 1
            continue
        try:
            page_html = fetch_url(url)
            article = parse_article_html(page_html, url)
            record = write_article(article, config)
            index.append(record)
            known_ids.add(record["id"])
            imported.append(record)
            if idx < len(urls):
                time.sleep(float(config.get("request_delay_seconds", 1.0)))
        except (URLError, TimeoutError, ValueError, OSError) as exc:
            errors.append(f"{url}: {exc}")
        except Exception as exc:
            errors.append(f"{url}: {exc}")

    if imported:
        save_index(index)

    if imported and config.get("archive_processed_inbox_files", True):
        archive_inbox_files(inbox_files)

    print(f"Imported: {len(imported)}")
    print(f"Skipped duplicates: {skipped}")
    print(f"Errors: {len(errors)}")
    for error in errors:
        print(f"- {error}", file=sys.stderr)
    return 1 if errors and not imported else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sync WeChat public-account articles and X post links into this folder.")
    parser.add_argument("--url", action="append", help="WeChat article or X post URL. Can be repeated.")
    parser.add_argument("--file", action="append", help="Text, HTML, .url, or .webloc file to import. Can be repeated.")
    parser.add_argument("--inbox", action="store_true", help="Scan exports/inbox for files to import.")
    return parser


if __name__ == "__main__":
    raise SystemExit(sync(build_parser().parse_args()))
