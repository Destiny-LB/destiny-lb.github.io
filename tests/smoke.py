#!/usr/bin/env python3
"""个人网站上线前冒烟验收：静态产物检查 + 真实浏览器交互检查。"""

from __future__ import annotations

import argparse
import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import Request, urlopen


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def iri_to_uri(url: str) -> str:
    """把 HTML 中可能出现的中文 IRI 安全转换成可请求的 URI。"""
    parts = urlsplit(url)
    return urlunsplit(
        (
            parts.scheme,
            parts.netloc.encode("idna").decode("ascii"),
            quote(parts.path, safe="/%"),
            quote(parts.query, safe="=&%"),
            quote(parts.fragment, safe=""),
        )
    )


def check_url(url: str, attempts: int = 3) -> None:
    """优先 HEAD；服务端不支持时退化为带 Range 的 GET，避免下载整图。"""
    uri = iri_to_uri(url)
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            request = Request(
                uri,
                method="HEAD",
                headers={"User-Agent": "destinylb-smoke-test/1.0"},
            )
            with urlopen(request, timeout=20) as response:
                check(200 <= response.status < 400, f"图片返回异常状态 {response.status}: {url}")
            return
        except HTTPError as exc:
            last_error = exc
            if exc.code not in (400, 403, 405, 501):
                if attempt == attempts - 1:
                    break
                time.sleep(1)
                continue
            try:
                request = Request(
                    uri,
                    headers={
                        "User-Agent": "destinylb-smoke-test/1.0",
                        "Range": "bytes=0-0",
                    },
                )
                with urlopen(request, timeout=20) as response:
                    check(
                        200 <= response.status < 400,
                        f"图片返回异常状态 {response.status}: {url}",
                    )
                return
            except (HTTPError, URLError, TimeoutError) as get_exc:
                last_error = get_exc
        except (URLError, TimeoutError) as exc:
            last_error = exc
        if attempt < attempts - 1:
            time.sleep(1)
    raise AssertionError(f"CDN 图片不可访问: {url} ({last_error})")


def color_channels(value: str) -> list[float]:
    channels = [float(channel) for channel in re.findall(r"[\d.]+", value)[:3]]
    check(len(channels) == 3, f"无法解析颜色: {value}")
    return channels


def contrast_ratio(foreground: str, background: str) -> float:
    def luminance(color: str) -> float:
        channels = [channel / 255 for channel in color_channels(color)]
        linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4 for channel in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    first, second = luminance(foreground), luminance(background)
    lighter, darker = max(first, second), min(first, second)
    return (lighter + 0.05) / (darker + 0.05)


def check_text_contrast(page, selectors: list[tuple[str, str]]) -> None:
    for text_selector, background_selector in selectors:
        colors = page.evaluate(
            """([textSelector, backgroundSelector]) => ({
              foreground: getComputedStyle(document.querySelector(textSelector)).color,
              background: getComputedStyle(document.querySelector(backgroundSelector)).backgroundColor
            })""",
            [text_selector, background_selector],
        )
        ratio = contrast_ratio(colors["foreground"], colors["background"])
        check(ratio >= 4.5, f"{text_selector} 文字对比度不足: {ratio:.2f}:1")


def run_static_checks(site_dir: Path) -> None:
    from bs4 import BeautifulSoup

    check(site_dir.is_dir(), f"构建目录不存在: {site_dir}")
    check(not (site_dir / "sw.js").exists(), "仍存在 Service Worker 文件")
    check(
        not (site_dir / "assets/img/favicons/site.webmanifest").exists(),
        "仍存在 PWA manifest",
    )

    required_pages = [
        "index.html",
        "categories/index.html",
        "tags/index.html",
        "archives/index.html",
        "about/index.html",
        "links/index.html",
        "404.html",
    ]
    for relative in required_pages:
        path = site_dir / relative
        check(path.is_file(), f"缺少关键页面: {relative}")
        html = path.read_text(encoding="utf-8")
        check("{{" not in html and "{%" not in html, f"页面存在未渲染 Liquid: {relative}")
        check("serviceWorker.register" not in html, f"页面仍注册 Service Worker: {relative}")
        check('rel="manifest"' not in html, f"页面仍引用 PWA manifest: {relative}")
        check("data-sw-url" not in html, f"页面仍包含 Service Worker 配置: {relative}")
        soup = BeautifulSoup(html, "html.parser")
        check(soup.html is not None and soup.body is not None, f"页面结构不完整: {relative}")
        for control_id in ("sidebar-trigger", "search-trigger", "back-to-top"):
            control = soup.find(id=control_id)
            check(control is not None, f"{relative} 缺少控件 #{control_id}")
            check(control.find("svg") is not None, f"{relative} 的 #{control_id} 没有 SVG 图标")
        skip_link = soup.find(id="skip-link")
        check(skip_link is not None and skip_link.get("href") == "#main", f"{relative} 缺少跳到正文链接")
        check(soup.find(id="main", tabindex="-1") is not None, f"{relative} 正文区域不可接收跳转焦点")
        sidebar_trigger = soup.find(id="sidebar-trigger")
        check(
            sidebar_trigger.get("aria-controls") == "sidebar"
            and sidebar_trigger.get("aria-expanded") == "false",
            f"{relative} 移动菜单缺少展开状态语义",
        )
        search_trigger = soup.find(id="search-trigger")
        check(
            search_trigger.get("aria-controls") == "search-result-wrapper"
            and search_trigger.get("aria-expanded") == "false",
            f"{relative} 搜索按钮缺少展开状态语义",
        )
        check(soup.find(id="search-status", role="status") is not None, f"{relative} 缺少搜索状态播报")
        lightbox = soup.find(id="lightbox", role="dialog")
        check(
            lightbox is not None and lightbox.get("aria-modal") == "true",
            f"{relative} 灯箱缺少模态对话框语义",
        )

    home = BeautifulSoup((site_dir / "index.html").read_text(encoding="utf-8"), "html.parser")
    check(home.select_one('#sidebar a.nav-link[href="/tags/"]') is None, "侧栏仍显示不需要的标签入口")
    previews = home.select("article.post-preview")
    check(previews, "首页没有文章卡片")
    markdown_image = re.compile(r"!\[[^\]]*\]\(")
    markdown_link = re.compile(r"(?<!!)\[[^\]]+\]\([^)]+\)")
    for card in previews:
        title = card.select_one(".card-title")
        link = card.select_one("a.card-link[href]")
        check(title is not None and title.get_text(strip=True), "首页存在无标题文章卡片")
        check(link is not None, f"首页文章卡片缺少链接: {title}")
        excerpt = card.select_one(".card-text")
        check(excerpt is not None, "首页文章卡片缺少摘要容器")
        check(
            not markdown_image.search(excerpt.get_text()) and not markdown_link.search(excerpt.get_text()),
            "首页摘要泄露 Markdown 语法",
        )

    about = BeautifulSoup((site_dir / "about/index.html").read_text(encoding="utf-8"), "html.parser")
    social_items = about.select(".social-links li")
    check(len(social_items) == 4, "关于页社交入口数量异常")
    for item in social_items:
        check(item.find("svg") is not None and item.find("path") is not None, "关于页存在未渲染的社交图标")
    about_xiaohongshu = about.find("a", href=re.compile(r"^https://www\.xiaohongshu\.com/"))
    check(about_xiaohongshu is not None, "关于页缺少小红书链接")
    about_xiaohongshu_icon = about_xiaohongshu.find_parent("li").find("svg")
    check(
        about_xiaohongshu_icon.find("path").get("d", "").startswith("M22.405 9.879"),
        "关于页小红书图标不正确",
    )

    xiaohongshu_link = home.find("a", href=re.compile(r"^https://www\.xiaohongshu\.com/"))
    check(xiaohongshu_link is not None, "侧栏缺少小红书链接")
    xiaohongshu_svg = xiaohongshu_link.find("svg")
    check(xiaohongshu_svg is not None, "小红书链接缺少 SVG 图标")
    check(
        (xiaohongshu_svg.get("viewBox") or xiaohongshu_svg.get("viewbox")) == "0 0 24 24",
        "小红书图标未使用专用 24×24 矢量标识",
    )
    check(xiaohongshu_svg.find("path").get("d", "").startswith("M22.405 9.879"), "小红书图标路径不正确")

    search_path = site_dir / "assets/js/data/search.json"
    check(search_path.is_file(), "缺少搜索索引 search.json")
    search_data = json.loads(search_path.read_text(encoding="utf-8"))
    check(isinstance(search_data, list) and search_data, "搜索索引为空或不是数组")
    for index, item in enumerate(search_data):
        for field in ("title", "url", "date", "categories", "tags", "snippet", "content"):
            check(field in item, f"搜索索引第 {index + 1} 项缺少字段 {field}")
        check(item["title"] and item["url"], f"搜索索引第 {index + 1} 项标题或 URL 为空")
        for field in ("snippet", "content"):
            text = item[field]
            check(
                not markdown_image.search(text) and not markdown_link.search(text),
                f"搜索索引第 {index + 1} 项 {field} 泄露 Markdown 语法",
            )

    post_pages = sorted((site_dir / "posts").glob("*/index.html"))
    check(post_pages, "未找到文章详情页")
    check(
        len(search_data) == len(post_pages),
        f"搜索索引文章数不一致: 索引 {len(search_data)} 条，文章 {len(post_pages)} 篇",
    )
    cdn_images: set[str] = set()
    post_canonicals: set[str] = set()
    site_description = "Destiny-LB 的个人网站，记录诗词、古文、音乐与生活。"
    for path in post_pages:
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        title = soup.select_one("article.post h1.page-title")
        check(title is not None and title.get_text(strip=True), f"文章标题为空: {path.parent.name}")

        canonical = soup.find("link", rel="canonical")
        check(canonical is not None, f"文章缺少 Canonical: {path.parent.name}")
        canonical_url = canonical.get("href", "")
        check(canonical_url.startswith("https://destiny-lb.top/posts/"), f"文章 Canonical 非绝对文章地址: {path.parent.name}")
        post_canonicals.add(canonical_url)

        description_tag = soup.find("meta", attrs={"name": "description"})
        description = description_tag.get("content", "").strip() if description_tag else ""
        check(description and description != site_description, f"文章仍使用全站通用摘要或摘要为空: {path.parent.name}")
        check(not markdown_image.search(description) and not markdown_link.search(description), f"文章 SEO 摘要泄露 Markdown: {path.parent.name}")
        og_description = soup.find("meta", property="og:description")
        check(og_description is not None and og_description.get("content") == description, f"Open Graph 摘要与文章摘要不一致: {path.parent.name}")
        og_image = soup.find("meta", property="og:image")
        twitter_image = soup.find("meta", attrs={"name": "twitter:image"})
        twitter_card = soup.find("meta", attrs={"name": "twitter:card"})
        check(og_image is not None, f"文章缺少 og:image: {path.parent.name}")
        share_image = og_image.get("content", "")
        check(share_image.startswith("https://cdn.jsdelivr.net/gh/Destiny-LB/myCDN/"), f"分享图不是 myCDN 绝对地址: {path.parent.name}")
        check(twitter_image is not None and twitter_image.get("content") == share_image, f"Twitter 分享图与 og:image 不一致: {path.parent.name}")
        check(twitter_card is not None and twitter_card.get("content") == "summary_large_image", f"Twitter 未使用大图分享卡: {path.parent.name}")

        structured_data = []
        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            structured_data.append(json.loads(script.get_text()))
        blog_posting = next((item for item in structured_data if item.get("@type") == "BlogPosting"), None)
        check(blog_posting is not None, f"文章缺少 BlogPosting JSON-LD: {path.parent.name}")
        check(blog_posting.get("headline") == title.get_text(strip=True), f"BlogPosting 标题不一致: {path.parent.name}")
        check(blog_posting.get("description") == description, f"BlogPosting 摘要与 meta 摘要不一致: {path.parent.name}")
        check(blog_posting.get("datePublished"), f"BlogPosting 缺少发布日期: {path.parent.name}")
        author = blog_posting.get("author")
        author_name = author.get("name") if isinstance(author, dict) else author
        check(author_name == "Destiny-LB", f"BlogPosting 缺少正确作者: {path.parent.name}")
        json_image = blog_posting.get("image")
        if isinstance(json_image, list):
            json_image = json_image[0] if json_image else None
        if isinstance(json_image, dict):
            json_image = json_image.get("url")
        check(json_image and iri_to_uri(json_image) == iri_to_uri(share_image), f"BlogPosting 图片与分享图不一致: {path.parent.name}")
        main_entity = blog_posting.get("mainEntityOfPage", {})
        check(main_entity.get("@id") == canonical_url, f"BlogPosting 主页面地址与 Canonical 不一致: {path.parent.name}")

        post_image_urls: set[str] = set()
        for image in soup.select(".post-content img[src]"):
            src = image["src"]
            if "cdn.jsdelivr.net/gh/Destiny-LB/myCDN" in src:
                normalized = iri_to_uri(src)
                cdn_images.add(normalized)
                post_image_urls.add(normalized)
                check(image.get("loading") == "lazy", f"正文图片未延迟加载: {src}")
        check(iri_to_uri(share_image) in post_image_urls, f"分享图不是文章正文中的原图: {path.parent.name}")
        cdn_images.add(iri_to_uri(share_image))

        related_cards = soup.select("article.related-card")
        check(related_cards, f"文章缺少相关文章: {path.parent.name}")
        for card in related_cards:
            related_title = card.select_one(".card-title")
            related_link = card.select_one("a.card-link[href]")
            related_excerpt = card.select_one(".card-text")
            check(
                related_title is not None and related_title.get_text(strip=True),
                f"相关文章存在空标题: {path.parent.name}",
            )
            check(related_link is not None, f"相关文章存在空链接: {path.parent.name}")
            check(related_excerpt is not None, f"相关文章缺少摘要: {path.parent.name}")
            check(
                not markdown_image.search(related_excerpt.get_text())
                and not markdown_link.search(related_excerpt.get_text()),
                f"相关文章摘要泄露 Markdown 语法: {path.parent.name}",
            )

    canonicals: dict[str, Path] = {}
    for path in site_dir.rglob("*.html"):
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        canonical = soup.find("link", rel="canonical")
        check(canonical is not None, f"页面缺少 Canonical: {path.relative_to(site_dir)}")
        url = canonical.get("href", "")
        check(url.startswith("https://destiny-lb.top/"), f"Canonical 不是本站绝对地址: {url}")
        check(url not in canonicals, f"Canonical 重复: {url} ({canonicals.get(url)} 与 {path})")
        canonicals[url] = path

    sitemap_path = site_dir / "sitemap.xml"
    check(sitemap_path.is_file(), "缺少 sitemap.xml")
    sitemap = ET.parse(sitemap_path).getroot()
    namespace = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locations = [element.text for element in sitemap.findall("sm:url/sm:loc", namespace)]
    check(len(locations) == len(set(locations)), "sitemap.xml 存在重复 URL")
    for canonical_url in post_canonicals:
        check(canonical_url in locations, f"sitemap.xml 缺少文章: {canonical_url}")
    robots_path = site_dir / "robots.txt"
    check(robots_path.is_file(), "缺少 robots.txt")
    robots = robots_path.read_text(encoding="utf-8")
    check("User-agent: *" in robots, "robots.txt 缺少通用 User-agent")
    check("Sitemap: https://destiny-lb.top/sitemap.xml" in robots, "robots.txt 的 Sitemap 地址不正确")
    check((site_dir / "feed.xml").is_file(), "缺少 feed.xml")

    check(cdn_images, "未发现 myCDN 正文原图，无法执行图片验收")
    for image_url in sorted(cdn_images):
        check_url(image_url)

    print(f"[静态] {len(required_pages)} 个关键页面、{len(previews)} 张首页卡片通过")
    print(f"[静态] {len(search_data)} 条搜索索引、{len(post_pages)} 篇文章通过")
    print(f"[静态] {len(canonicals)} 个 Canonical、sitemap、robots 及 {len(post_pages)} 篇 BlogPosting/分享图通过")
    print(f"[静态] {len(cdn_images)} 张 myCDN 原图可访问")


def run_browser_checks(base_url: str) -> None:
    from playwright.sync_api import sync_playwright

    base_url = base_url.rstrip("/")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)

        desktop = browser.new_context(
            viewport={"width": 1440, "height": 900},
        )
        page = desktop.new_page()
        page.goto(f"{base_url}/", wait_until="domcontentloaded", timeout=45_000)
        page.wait_for_selector("#post-list")
        check(page.locator("article.post-preview").count() > 0, "浏览器首页没有文章")

        page.keyboard.press("Tab")
        check(page.evaluate("document.activeElement.id") == "skip-link", "首个 Tab 未聚焦跳到正文链接")
        page.keyboard.press("Enter")
        check(page.evaluate("document.activeElement.id") == "main", "跳到正文后焦点未进入 main")
        check_text_contrast(page, [("body", "body"), (".site-subtitle", "#sidebar"), (".footer", "body")])
        print("[浏览器] 跳转到正文与浅色文字对比度通过")

        light_colors = page.evaluate(
            """['body', '#sidebar', '.search-wrapper'].map(selector => {
              const value = getComputedStyle(document.querySelector(selector)).backgroundColor;
              return {selector, channels: (value.match(/[\\d.]+/g) || []).slice(0, 3).map(Number)};
            })"""
        )
        body_color = next(item["channels"] for item in light_colors if item["selector"] == "body")
        check(body_color == [255, 255, 255], f"浅色正文背景不是纯白: {body_color}")
        for item in light_colors:
            channels = item["channels"]
            check(
                len(channels) == 3 and len(set(channels)) == 1,
                f"浅色背景不是白色/中性灰: {item['selector']}={channels}",
            )
        print("[浏览器] 浅色白色与中性灰背景通过")
        page.wait_for_function(
            "navigator.serviceWorker.getRegistrations().then(registrations => registrations.length === 0)"
        )
        page.wait_for_function(
            "caches.keys().then(keys => !keys.some(key => key.startsWith('destinylb-')))"
        )
        print("[浏览器] 无 Service Worker 注册与旧离线缓存")

        search_input = page.locator("#search-input")
        search_input.fill("苏轼")
        page.wait_for_function(
            "document.querySelectorAll('#search-results .search-result').length > 0",
            timeout=15_000,
        )
        result_text = page.locator("#search-results").inner_text()
        check("赤壁赋" in result_text, "搜索“苏轼”未找到《赤壁赋》")
        check(not re.search(r"!?\[[^\]]*\]\([^)]+\)", result_text), "搜索结果泄露 Markdown 语法")
        check(page.locator("#search-results mark").count() > 0, "搜索结果没有关键词高亮")
        first_result_top = page.locator("#search-results .search-result").first.evaluate(
            "element => element.getBoundingClientRect().top"
        )
        check(first_result_top < 900, f"搜索结果未出现在首屏: top={first_result_top}")
        check(page.locator("#search-trigger").get_attribute("aria-expanded") == "true", "搜索打开后未同步 aria-expanded")
        check("找到" in page.locator("#search-status").inner_text(), "搜索结果数量未提供给读屏状态")
        page.locator("#search-results .search-result-title").last.focus()
        page.keyboard.press("Tab")
        check(page.evaluate("document.activeElement.id") == "search-input", "搜索焦点未循环回输入框")
        page.keyboard.press("Shift+Tab")
        check(
            page.evaluate("document.querySelector('#search-result-wrapper').contains(document.activeElement)"),
            "搜索反向 Tab 未约束在搜索区域内",
        )
        search_input.focus()
        search_items = page.evaluate(
            "fetch(document.body.getAttribute('data-search-url') || '/assets/js/data/search.json')"
            ".then(response => response.json())"
        )
        for item in search_items:
            search_input.fill(item["title"])
            page.wait_for_function(
                "title => Array.from(document.querySelectorAll('#search-results .search-result-title'))"
                ".some(link => link.textContent === title)",
                arg=item["title"],
                timeout=10_000,
            )
        print(f"[浏览器] 桌面搜索、摘要清理、关键词高亮及 {len(search_items)} 篇标题检索通过")
        search_input.press("Escape")
        check(page.locator("#search-result-wrapper").is_hidden(), "Escape 未关闭搜索面板")
        check(page.locator("#search-trigger").get_attribute("aria-expanded") == "false", "搜索关闭后未复位 aria-expanded")
        check(page.evaluate("document.activeElement.id") == "search-input", "搜索关闭后未恢复输入框焦点")

        page.locator(".mode-toggle").click()
        check(page.locator("html").get_attribute("data-mode") == "dark", "未切换到暗色模式")
        check(page.locator(".mode-toggle").get_attribute("aria-pressed") == "true", "主题按钮未同步 aria-pressed")
        check(page.locator(".mode-toggle").get_attribute("aria-label") == "切换到浅色模式", "主题按钮未更新可访问名称")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(250)
        check(page.locator("html").get_attribute("data-mode") == "dark", "暗色模式刷新后未保留")
        check_text_contrast(page, [("body", "body"), (".site-subtitle", "#sidebar"), (".footer", "body")])
        page.emulate_media(reduced_motion="reduce")
        check(page.evaluate("getComputedStyle(document.documentElement).scrollBehavior") == "auto", "减少动画偏好未关闭平滑滚动")
        check(page.evaluate("getComputedStyle(document.querySelector('#back-to-top')).animationName") == "none", "减少动画偏好未关闭 CSS 动画")
        page.emulate_media(reduced_motion="no-preference")
        print("[浏览器] 深浅色状态、暗色对比度及减少动画偏好通过")

        def duplicate_post_image(route):
            from bs4 import BeautifulSoup

            response = route.fetch()
            soup = BeautifulSoup(response.text(), "html.parser")
            original = soup.select_one(".post-content img")
            if original is not None:
                clone = BeautifulSoup(str(original), "html.parser").find("img")
                clone["alt"] = "键盘切换测试图"
                original.insert_after(clone)
            route.fulfill(response=response, body=str(soup))

        # 当前文章均只有一张题图；仅在测试响应中注入第二张，覆盖多图键盘切换分支。
        page.route("**/posts/*/", duplicate_post_image)
        page.goto(f"{base_url}/posts/赤壁赋/", wait_until="domcontentloaded", timeout=45_000)
        check(page.locator(".post-content img").count() == 2, "多图测试夹具未注入")
        image = page.locator(".post-content img").first
        image.wait_for(state="visible")
        check(image.get_attribute("role") == "button", "正文图片缺少键盘按钮语义")
        check(image.get_attribute("tabindex") == "0", "正文图片不可通过 Tab 聚焦")
        image.focus()
        page.keyboard.press("Enter")
        check(page.locator("#lightbox").is_visible(), "Enter 未打开图片灯箱")
        check("myCDN" in page.locator("#lightbox-img").get_attribute("src"), "灯箱未使用原图地址")
        check(page.evaluate("document.activeElement.classList.contains('lightbox-close')"), "灯箱打开后焦点未进入弹层")
        check(page.locator(".lightbox-prev").is_visible(), "多图灯箱未显示上一张按钮")
        page.keyboard.press("ArrowRight")
        check(page.locator("#lightbox-img").get_attribute("alt") == "键盘切换测试图", "右方向键未切换到下一张图片")
        check("第 2 张" in page.locator("#lightbox-status").inner_text(), "多图切换未更新读屏状态")
        page.keyboard.press("ArrowLeft")
        check(page.locator("#lightbox-img").get_attribute("alt") != "键盘切换测试图", "左方向键未返回上一张图片")
        page.locator(".lightbox-next").focus()
        page.keyboard.press("Tab")
        check(page.evaluate("document.activeElement.classList.contains('lightbox-close')"), "灯箱焦点未从末项循环到首项")
        page.keyboard.press("Shift+Tab")
        check(page.evaluate("document.activeElement.classList.contains('lightbox-next')"), "灯箱反向焦点未循环到末项")
        page.keyboard.press("Escape")
        check(page.locator("#lightbox").is_hidden(), "Escape 未关闭灯箱")
        check(page.evaluate("document.activeElement === document.querySelector('.post-content img')"), "灯箱关闭后未恢复图片焦点")
        page.keyboard.press("Space")
        check(page.locator("#lightbox").is_visible(), "Space 未打开图片灯箱")
        page.locator(".lightbox-close").click()
        check(page.locator("#lightbox").is_hidden(), "关闭按钮未关闭灯箱")
        print("[浏览器] 原图灯箱键盘打开、方向键切换、焦点约束、Escape 与焦点恢复通过")
        desktop.close()

        mobile = browser.new_context(
            viewport={"width": 390, "height": 844},
            is_mobile=True,
            has_touch=True,
        )
        phone = mobile.new_page()
        phone.goto(f"{base_url}/", wait_until="domcontentloaded", timeout=45_000)
        button = phone.locator("#sidebar-trigger")
        check(button.is_visible(), "手机端菜单按钮不可见")
        check(button.locator("svg").count() == 1, "手机端菜单按钮缺少图标")
        check(phone.locator("#sidebar").evaluate("element => element.inert"), "关闭的移动侧栏仍可被键盘访问")
        button.click()
        phone.wait_for_timeout(350)
        check("sidebar-open" in (phone.locator("body").get_attribute("class") or ""), "菜单未展开")
        check(phone.locator("#mask").is_visible(), "菜单展开后遮罩不可见")
        check(button.get_attribute("aria-expanded") == "true", "菜单展开后未同步 aria-expanded")
        check(phone.locator("#sidebar").get_attribute("aria-modal") == "true", "移动菜单缺少模态语义")
        check(phone.locator("#sidebar").evaluate("element => element.contains(document.activeElement)"), "菜单打开后焦点未进入侧栏")
        first_item = phone.locator("#sidebar a[href], #sidebar button").first
        last_item = phone.locator("#sidebar a[href], #sidebar button").last
        last_item.focus()
        phone.keyboard.press("Tab")
        check(first_item.evaluate("element => document.activeElement === element"), "移动菜单焦点未循环到首项")
        phone.keyboard.press("Shift+Tab")
        check(last_item.evaluate("element => document.activeElement === element"), "移动菜单反向焦点未循环到末项")
        phone.keyboard.press("Escape")
        check("sidebar-open" not in (phone.locator("body").get_attribute("class") or ""), "Escape 未关闭移动菜单")
        check(button.get_attribute("aria-expanded") == "false", "菜单关闭后未复位 aria-expanded")
        check(phone.locator("#sidebar").evaluate("element => element.inert"), "关闭后移动侧栏未恢复 inert")
        check(button.evaluate("element => document.activeElement === element"), "菜单关闭后未恢复按钮焦点")

        button.click()
        phone.wait_for_timeout(350)
        phone.mouse.click(370, 400)
        phone.wait_for_timeout(350)
        check("sidebar-open" not in (phone.locator("body").get_attribute("class") or ""), "遮罩未关闭菜单")

        button.click()
        phone.wait_for_timeout(350)
        phone.locator('#sidebar a[href="/categories/"]').click()
        phone.wait_for_url("**/categories/", timeout=15_000)
        check("sidebar-open" not in (phone.locator("body").get_attribute("class") or ""), "导航后菜单未关闭")
        widths = phone.evaluate("[innerWidth, document.documentElement.scrollWidth]")
        check(widths[1] <= widths[0] + 1, f"手机端横向溢出: innerWidth={widths[0]}, scrollWidth={widths[1]}")
        print("[浏览器] 手机菜单语义、焦点循环、Escape、遮罩、导航和横向溢出通过")
        mobile.close()
        browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:4173", help="预览站点地址")
    parser.add_argument("--site-dir", type=Path, help="可选：Jekyll 构建产物目录")
    args = parser.parse_args()

    if args.site_dir:
        run_static_checks(args.site_dir.resolve())
    run_browser_checks(args.base_url)
    print("全部冒烟验收通过。")


if __name__ == "__main__":
    main()
