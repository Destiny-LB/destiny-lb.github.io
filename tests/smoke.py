#!/usr/bin/env python3
"""个人网站上线前冒烟验收：静态产物检查 + 真实浏览器交互检查。"""

from __future__ import annotations

import argparse
import json
import re
import time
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

    home = BeautifulSoup((site_dir / "index.html").read_text(encoding="utf-8"), "html.parser")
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
    for path in post_pages:
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        title = soup.select_one("article.post h1.page-title")
        check(title is not None and title.get_text(strip=True), f"文章标题为空: {path.parent.name}")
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
        for image in soup.select(".post-content img[src]"):
            src = image["src"]
            if "cdn.jsdelivr.net/gh/Destiny-LB/myCDN" in src:
                cdn_images.add(src)
                check(image.get("loading") == "lazy", f"正文图片未延迟加载: {src}")

    check(cdn_images, "未发现 myCDN 正文原图，无法执行图片验收")
    for image_url in sorted(cdn_images):
        check_url(image_url)

    print(f"[静态] {len(required_pages)} 个关键页面、{len(previews)} 张首页卡片通过")
    print(f"[静态] {len(search_data)} 条搜索索引、{len(post_pages)} 篇文章通过")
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

        page.locator(".mode-toggle").click()
        check(page.locator("html").get_attribute("data-mode") == "dark", "未切换到暗色模式")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(250)
        check(page.locator("html").get_attribute("data-mode") == "dark", "暗色模式刷新后未保留")
        print("[浏览器] 深浅色切换及持久化通过")

        page.goto(f"{base_url}/posts/赤壁赋/", wait_until="domcontentloaded", timeout=45_000)
        image = page.locator(".post-content img").first
        image.wait_for(state="visible")
        image.click()
        check(page.locator("#lightbox").is_visible(), "点击图片未打开灯箱")
        check("myCDN" in page.locator("#lightbox-img").get_attribute("src"), "灯箱未使用原图地址")
        page.keyboard.press("Escape")
        check(page.locator("#lightbox").is_hidden(), "Escape 未关闭灯箱")
        print("[浏览器] 正文原图灯箱通过")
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
        button.click()
        phone.wait_for_timeout(350)
        check("sidebar-open" in (phone.locator("body").get_attribute("class") or ""), "菜单未展开")
        check(phone.locator("#mask").is_visible(), "菜单展开后遮罩不可见")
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
        print("[浏览器] 手机菜单、遮罩、导航和横向溢出检查通过")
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
