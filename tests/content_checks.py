#!/usr/bin/env python3
"""文章发布前检查；仅使用 Python 标准库，不要求本地安装 Ruby 或 PyYAML。"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

SITE_TIMEZONE = timezone(timedelta(hours=8))
DATE_FORMAT = "%Y-%m-%d %H:%M:%S %z"
FILENAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)\.md$")
FRONT_MATTER_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$")
MARKDOWN_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+[^)]*)?\)")


def parse_scalar(value: str) -> str:
    value = value.strip()
    if value.startswith('"'):
        return str(json.loads(value))
    if value.startswith("'"):
        if not value.endswith("'") or len(value) < 2:
            raise ValueError("单引号字符串未闭合")
        return value[1:-1].replace("''", "'")
    return value


def split_inline_list(value: str) -> list[str]:
    value = value.strip()
    if not (value.startswith("[") and value.endswith("]")):
        raise ValueError("分类和标签必须使用行内数组，例如 [诗词,苏轼]")
    inner = value[1:-1].strip()
    if not inner:
        return []
    parts: list[str] = []
    current: list[str] = []
    quote = ""
    escaped = False
    for char in inner:
        if escaped:
            current.append(char)
            escaped = False
            continue
        if char == "\\" and quote == '"':
            current.append(char)
            escaped = True
            continue
        if char in ('"', "'"):
            if quote == char:
                quote = ""
            elif not quote:
                quote = char
            current.append(char)
            continue
        if char == "," and not quote:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if quote:
        raise ValueError("数组中的引号未闭合")
    parts.append("".join(current).strip())
    return [parse_scalar(part) for part in parts]


def read_front_matter(path: Path) -> tuple[dict[str, str], str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("文件必须以 Front Matter 分隔线 --- 开头")
    try:
        end = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
    except StopIteration as exc:
        raise ValueError("Front Matter 缺少结束分隔线 ---") from exc

    data: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = FRONT_MATTER_KEY_RE.match(line)
        if match:
            key, value = match.groups()
            if key in data:
                raise ValueError(f"Front Matter 字段重复: {key}")
            data[key] = value.strip()
        elif line[:1].isspace():
            # 允许多行 description 等字段的缩进内容；本站必填字段均为单行。
            continue
        else:
            raise ValueError(f"无法解析 Front Matter 行: {line}")
    return data, "\n".join(lines[end + 1 :])


def normalize_label(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value).casefold())


def parse_post_date(value: str) -> datetime:
    parsed = datetime.strptime(parse_scalar(value), DATE_FORMAT)
    if parsed.utcoffset() != timedelta(hours=8):
        raise ValueError("日期必须使用 +0800 时区")
    return parsed


def validate_source(
    source_dir: Path,
    cdn_root: Path | None = None,
    now: datetime | None = None,
) -> tuple[dict[str, int], list[str]]:
    source_dir = source_dir.resolve()
    posts_root = source_dir / "_posts"
    errors: list[str] = []
    stats = {"posts": 0, "categories": 0, "tags": 0, "images": 0, "cdn_files": 0}
    if not posts_root.is_dir():
        return stats, [f"文章目录不存在: {posts_root}"]

    allowed_categories = {path.name for path in posts_root.iterdir() if path.is_dir()}
    current_time = now or datetime.now(SITE_TIMEZONE)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=SITE_TIMEZONE)
    current_time = current_time.astimezone(SITE_TIMEZONE)

    slug_owners: dict[str, Path] = {}
    tag_spellings: dict[str, tuple[str, Path]] = {}
    categories_seen: set[str] = set()
    tags_seen: set[str] = set()
    image_count = 0
    cdn_file_count = 0

    for path in sorted(posts_root.rglob("*.md")):
        relative = path.relative_to(source_dir)
        stats["posts"] += 1

        def error(message: str) -> None:
            errors.append(f"{relative}: {message}")

        try:
            data, content = read_front_matter(path)
        except (OSError, UnicodeError, ValueError) as exc:
            error(str(exc))
            continue

        try:
            title = parse_scalar(data.get("title", "")).strip()
            if not title:
                error("title 不能为空")
        except ValueError as exc:
            error(f"title 格式错误: {exc}")

        try:
            if "date" not in data:
                raise ValueError("缺少 date")
            published = parse_post_date(data["date"])
            if published > current_time + timedelta(minutes=5):
                error("发布日期晚于当前时间超过 5 分钟，疑似未来文章")
            filename_match = FILENAME_RE.match(path.name)
            if not filename_match:
                error("文件名必须为 YYYY-MM-DD-Slug.md")
            else:
                filename_date, slug = filename_match.groups()
                if filename_date != published.strftime("%Y-%m-%d"):
                    error("文件名日期与 Front Matter 日期不一致")
                if re.search(r"[\s<>:\"/\\|?*#%\[\]()]", slug):
                    error("Slug 包含空白或 URL 不安全字符")
                slug_key = unicodedata.normalize("NFKC", slug).casefold()
                if slug_key in slug_owners:
                    error(f"永久链接与 {slug_owners[slug_key].relative_to(source_dir)} 重复")
                else:
                    slug_owners[slug_key] = path
        except ValueError as exc:
            error(f"date 格式错误，应为 YYYY-MM-DD HH:MM:SS +0800: {exc}")

        categories: list[str] = []
        try:
            categories = split_inline_list(data.get("categories", ""))
            if len(categories) != 1 or not categories[0].strip():
                error("categories 必须且只能包含一个分类")
                categories = []
            elif categories[0] not in allowed_categories:
                error(f"分类不存在，已有分类为: {'、'.join(sorted(allowed_categories))}")
            elif path.parent.name != categories[0]:
                error(f"文章目录 {path.parent.name} 与分类 {categories[0]} 不一致")
            if categories:
                categories_seen.add(categories[0])
                if len({normalize_label(item) for item in categories}) != len(categories):
                    error("分类存在全半角、大小写或空白差异造成的重复")
        except ValueError as exc:
            error(f"categories 格式错误: {exc}")

        tags: list[str] = []
        try:
            tags = split_inline_list(data.get("tags", ""))
            if not tags or any(not tag.strip() for tag in tags):
                error("tags 至少包含一个非空标签")
                tags = []
            normalized = [normalize_label(tag) for tag in tags]
            if len(set(normalized)) != len(normalized):
                error("文章内存在重复标签")
            for tag, key in zip(tags, normalized):
                tags_seen.add(tag)
                previous = tag_spellings.get(key)
                if previous and previous[0] != tag:
                    error(f"标签 {tag!r} 与 {previous[1].relative_to(source_dir)} 中的 {previous[0]!r} 疑似重复")
                else:
                    tag_spellings[key] = (tag, path)
        except ValueError as exc:
            error(f"tags 格式错误: {exc}")

        if "description" in data:
            raw_description = data["description"].strip()
            try:
                empty_description = not raw_description or (
                    raw_description not in {">", ">-", ">+", "|", "|-", "|+"}
                    and not parse_scalar(raw_description).strip()
                )
            except ValueError as exc:
                error(f"description 格式错误: {exc}")
                empty_description = False
            if empty_description:
                error("description 如填写则不能为空；不需要时请删除该字段以自动生成")

        expected_img_path = f"/img/{categories[0]}" if categories else ""
        img_path = data.get("img_path", "")
        try:
            img_path = parse_scalar(img_path)
        except ValueError as exc:
            error(f"img_path 格式错误: {exc}")
        if expected_img_path and img_path != expected_img_path:
            error(f"img_path 应为 {expected_img_path}")
        if ".." in PurePosixPath(img_path).parts or "\\" in img_path:
            error("img_path 不能包含 .. 或反斜杠")

        images = MARKDOWN_IMAGE_RE.findall(content)
        if not images:
            error("每篇文章至少需要一张带替代文字的 Markdown 题图")
        for alt, src in images:
            image_count += 1
            if not alt.strip():
                error(f"图片缺少替代文字: {src}")
            image_path = PurePosixPath(src)
            if image_path.is_absolute() or ".." in image_path.parts:
                error(f"正文图片必须使用安全的相对文件名: {src}")
            if cdn_root is not None:
                local_image = cdn_root.resolve() / img_path.lstrip("/") / unquote(src)
                if not local_image.is_file():
                    error(f"myCDN 本地原图不存在: {local_image}")
                else:
                    cdn_file_count += 1

    stats["categories"] = len(categories_seen)
    stats["tags"] = len(tags_seen)
    stats["images"] = image_count
    stats["cdn_files"] = cdn_file_count
    return stats, errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=Path("."), help="网站仓库根目录")
    parser.add_argument("--cdn-root", type=Path, help="可选：myCDN 仓库根目录，用于检查本地原图")
    parser.add_argument("--now", help="可选：覆盖当前时间，格式为 YYYY-MM-DD HH:MM:SS +0800")
    args = parser.parse_args()
    now = parse_post_date(args.now) if args.now else None
    if args.cdn_root is not None and not args.cdn_root.is_dir():
        parser.error(f"myCDN 目录不存在: {args.cdn_root}")

    stats, errors = validate_source(args.source_dir, args.cdn_root, now)
    if errors:
        for error in errors:
            print(f"[内容错误] {error}", file=sys.stderr)
        print(f"内容检查失败：{len(errors)} 项问题。", file=sys.stderr)
        raise SystemExit(1)
    if not stats["posts"]:
        print("内容检查失败：未找到文章。", file=sys.stderr)
        raise SystemExit(1)
    message = (
        f"内容检查通过：{stats['posts']} 篇文章，{stats['categories']} 个分类，"
        f"{stats['tags']} 个标签，{stats['images']} 张正文图片。"
    )
    if args.cdn_root is not None:
        message += f" 已核对 {stats['cdn_files']} 张 myCDN 本地原图。"
    print(message)


if __name__ == "__main__":
    main()
