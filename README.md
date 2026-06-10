# Favorite Articles Sync

用于同步和整理微信收藏里的公众号文章，以及 X 上收藏的帖子或文章链接。

微信收藏的“标签”没有公开同步接口，所以这个目录采用一个稳定的本地流程：

1. 在微信里进入收藏，筛选目标标签。
2. 把该标签下的公众号文章链接或导出的 HTML 放进 `exports/inbox/`。
3. 本地同步脚本自动抓取正文、下载图片、去重，并保存到 `articles/`。

X 收藏有两种同步方式：

1. 无 X API：复制收藏帖子链接到 `exports/inbox/`，本地会保存为 Markdown 记录。
2. 有 X API：使用官方 Bookmarks API 批量读取书签，保存帖子正文和元数据。

## 目录

- `articles/`: 自动生成的文章和收藏记录 Markdown。
- `assets/`: 自动下载的文章图片等资源。
- `exports/inbox/`: 待导入文件。可放 `.txt`、`.md`、`.html`、`.webloc`。
- `exports/processed/`: 已导入的原始文件。
- `metadata/`: 配置、索引和同步日志。
- `scripts/`: 同步和定时任务脚本。

## 首次配置

设置目标标签名：

```bash
scripts/set_label.sh 待读文章
```

这会写入 `metadata/sync-config.json`：

```json
{
  "target_label": "投资",
  "x_label": "x-bookmarks",
  "x_user_id": "",
  "x_bookmark_folder_id": "",
  "download_images": true,
  "archive_processed_inbox_files": true,
  "request_delay_seconds": 1.0
}
```

`target_label` 会写入文章元数据。微信收藏数据库在本机是加密格式，因此真正的标签筛选仍在微信收藏界面完成。

`x_label` 会写入 X 收藏记录的元数据。`x_user_id` 和 `x_bookmark_folder_id` 只在使用 X API 时需要。

## 手动同步一次

方式一：把链接放入 inbox。

```bash
printf '%s\n' 'https://mp.weixin.qq.com/s/...' > exports/inbox/links.txt
printf '%s\n' 'https://x.com/someone/status/1234567890' >> exports/inbox/links.txt
python3 scripts/sync_wechat_favorites.py --inbox
```

方式二：直接投递一个或多个链接：

```bash
scripts/add_links.sh 'https://mp.weixin.qq.com/s/...'
scripts/add_links.sh 'https://x.com/someone/status/1234567890'
```

也可以从文件或粘贴内容导入：

```bash
scripts/add_links.sh links.txt
pbpaste | scripts/add_links.sh
```

方式三：在微信里复制文章链接到剪贴板后运行：

```bash
scripts/import_clipboard.sh
```

方式四：按标签启动采集。适合先在微信收藏里选中目标标签，然后逐篇复制文章链接：

```bash
scripts/capture_label.sh 投资 600
```

这会先把本地标签设为 `投资`，再监听剪贴板 10 分钟。

方式五：监听剪贴板 10 分钟：

```bash
scripts/watch_clipboard_links.sh 600
```

这个监听脚本同时支持微信文章链接和 X 帖子链接。

方式六：直接传入链接：

```bash
python3 scripts/sync_wechat_favorites.py --url 'https://mp.weixin.qq.com/s/...'
python3 scripts/sync_wechat_favorites.py --url 'https://x.com/someone/status/1234567890'
```

## X API 同步

如果你有 X Developer App 和 OAuth 2.0 用户访问令牌，可以直接同步 X Bookmarks：

```bash
X_USER_ACCESS_TOKEN='你的用户访问令牌' python3 scripts/sync_x_bookmarks.py --limit 100
```

也可以指定用户 ID 和 Bookmark Folder：

```bash
X_USER_ACCESS_TOKEN='你的用户访问令牌' python3 scripts/sync_x_bookmarks.py --user-id '123456789' --folder-id 'folder_id'
```

如果不指定 `--user-id`，脚本会先调用 X 的 `/2/users/me` 获取当前用户 ID。

## 定时自动同步

安装本机定时任务，每 15 分钟扫描一次 `exports/inbox/`：

```bash
scripts/install_launch_agent.sh
```

也可以指定间隔秒数，例如每 5 分钟：

```bash
scripts/install_launch_agent.sh 300
```

取消定时任务：

```bash
scripts/uninstall_launch_agent.sh
```

日志位置：

- `metadata/sync.log`
- `metadata/sync-error.log`

查看当前状态：

```bash
scripts/status.sh
```

运行自检：

```bash
scripts/self_test.sh
```

重新探查本机微信收藏数据是否可直接读取：

```bash
scripts/probe_wechat_storage.sh
```

## 输出格式

文章文件命名：

```text
YYYY-MM-DD_公众号名_文章标题.md
```

每篇记录会带有标题、来源账号、发布时间、原文链接、导入时间、来源类型、标签和内部 ID。

文章索引保存在：

```text
metadata/articles.json
```

## 适合的微信操作方式

在微信桌面端：

1. 打开收藏。
2. 选择目标标签。
3. 逐篇打开公众号文章。
4. 复制文章链接。
5. 把链接粘贴进 `exports/inbox/*.txt`，或运行 `scripts/capture_label.sh 投资 600` 后连续复制链接。

如果后续需要完全免手动点击的版本，可以继续做微信界面自动化；那需要先确认你的微信版本、目标标签名，以及 macOS 是否允许辅助功能控制微信。当前本机的微信收藏库存在 `favorite.db`，但它不是标准 SQLite，无法直接读取标签关系。诊断结果可通过 `scripts/probe_wechat_storage.sh` 重新生成。

## 适合的 X 操作方式

没有 X API 时：

1. 打开 X Bookmarks。
2. 打开要保存的帖子。
3. 复制帖子链接。
4. 把链接放进 `exports/inbox/*.txt`，或运行 `scripts/watch_clipboard_links.sh 600` 后连续复制链接。

有 X API 时，直接运行 `scripts/sync_x_bookmarks.py`。X 的官方 Bookmarks API 需要已认证用户的 OAuth 2.0 访问令牌。
