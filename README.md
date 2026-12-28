# Destiny-LB 个人网站

基于 **Jekyll 4.4 + 自研主题** 的个人博客，托管在 GitHub Pages，通过 GitHub Actions 自动构建与部署。

本仓库已完全脱离 `jekyll-theme-chirpy` gem 和 `chirpy-starter`：布局、样式、脚本和搜索全部为自研实现，不依赖 Bootstrap、jQuery、Font Awesome CSS、Google Fonts 等外部资源。

## 目录结构

- `_layouts/`：页面布局（`default`、`home`、`post`、`page`、分类/标签/归档布局）
- `_includes/`：侧栏、顶栏、面板、文章卡片、分享、评论、统计、灯箱、内联图标（`icon.html`）等组件
- `assets/css/main.css`：全站样式（原生 CSS 变量，支持亮/暗双主题与响应式）
- `assets/js/main.js`：原生 JS 交互（主题切换、移动端抽屉、顶栏显隐、搜索、图片灯箱、目录、复制链接）
- `assets/fonts/`：自托管的 Lato / Source Sans Pro 字体（woff2）
- `assets/js/data/search.json`：搜索索引（构建时生成）
- `feed.xml`、`404.html`：订阅源、404 页面
- `_posts/`：文章；`_tabs/`：分类、标签、归档、友链、关于 5 个标签页

## 保留的配置与机制

- **图片 CDN**：`_config.yml` 中 `img_cdn` + 文章 front matter 的 `img_path`。正文里写相对文件名（如 `![赤壁](赤壁图.png)`），构建时自动拼成 `img_cdn/img_path/赤壁图.png` 的完整地址；头像同理。只改地址，不压缩、不改尺寸。
- **无离线缓存**：不使用 Service Worker 或 PWA manifest；页面中的迁移脚本会自动注销旧 Service Worker 并清除历史缓存，普通 favicon 与浏览器主题色保留。
- **评论**：Valine（`_config.yml` 中 `comments.valine` 的 `appId` / `appKey`），脚本固定使用 jsDelivr 上的 Valine 1.5.1。
- **统计**：Google Analytics 4（`google_analytics.id`）+ 百度统计（`baidu_analytics.id`，仅 `JEKYLL_ENV=production` 时输出）。
- **SEO / 订阅 / 站点地图**：`jekyll-seo-tag`、`jekyll-sitemap`、`jekyll-archives`、`jekyll-paginate`。

## 本地构建（可选）

需要 Ruby 3.1+ 与 Bundler：

```powershell
bundle install
bundle exec jekyll serve --livereload
```

日常写文章只需要推送 Markdown 到 `master` 分支，GitHub Actions 会自动完成构建与上线。

## 自动化验收

`tests/smoke.py` 会在 GitHub Actions 构建后、正式部署前执行：

- 检查关键页面、文章卡片、相关文章、搜索索引纯文本及 myCDN 原图。
- 使用 Chromium 实测全部文章的标题检索、关键词高亮、搜索结果首屏可见性、深浅色切换、正文灯箱和手机端抽屉导航。
- 检查手机端是否存在横向溢出。

Pull Request 会运行同样的构建与测试，但不会部署；任一验收失败都会阻止 `master` 上线。

本地构建后也可运行（需先安装 Playwright、Beautiful Soup 与 Chromium）：

```powershell
python tests/smoke.py --base-url http://127.0.0.1:4173 --site-dir _site
```

## 第三方资源声明

- 内联 SVG 图标路径来自 Font Awesome Free 6.2.1（CC BY 4.0）。
- Lato、Source Sans Pro 字体采用 SIL Open Font License 1.1。