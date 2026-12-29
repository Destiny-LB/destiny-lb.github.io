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
- `_plugins/seo_metadata.rb`：构建时生成文章摘要、作者和 myCDN 原图分享元数据
- `tools/new-post.ps1`：Windows 新文章生成脚本
- `tests/content_checks.py`：文章 Front Matter、永久链接、分类标签与图片发布前检查
- `feed.xml`、`404.html`：订阅源、404 页面
- `_posts/`：文章；`_tabs/`：分类、标签、归档、友链、关于 5 个标签页

## 保留的配置与机制

- **图片 CDN**：`_config.yml` 中 `img_cdn` + 文章 front matter 的 `img_path`。正文里写相对文件名（如 `![赤壁](赤壁图.png)`），构建时自动拼成 `img_cdn/img_path/赤壁图.png` 的完整地址；头像同理。只改地址，不压缩、不改尺寸。
- **无离线缓存**：不使用 Service Worker 或 PWA manifest；页面中的迁移脚本会自动注销旧 Service Worker 并清除历史缓存，普通 favicon 与浏览器主题色保留。
- **评论**：Valine（`_config.yml` 中 `comments.valine` 的 `appId` / `appKey`），脚本固定使用 jsDelivr 上的 Valine 1.5.1。
- **统计**：Google Analytics 4（`google_analytics.id`）+ 百度统计（`baidu_analytics.id`，仅 `JEKYLL_ENV=production` 时输出）。
- **SEO / 订阅 / 站点地图**：`jekyll-seo-tag`、`jekyll-sitemap`、`jekyll-archives`、`jekyll-paginate`。

## 发布一篇新文章

1. 将**未经压缩的原图**放到 myCDN 仓库的 `img/<分类>/<图片文件名>`，并先推送 myCDN。分类目录与网站保持一致：`古文`、`诗词`、`音乐` 或 `文句`。
2. 在网站仓库根目录生成文章（分类必须已经存在）：

   ```powershell
   pwsh -File tools/new-post.ps1 `
     -Title "文章标题" `
     -Category "古文" `
     -Tags "赋","苏轼" `
     -ImageFile "题图.png"
   ```

   脚本默认使用当前 UTC+8 时间，文件名和永久链接使用文章标题。可选参数：`-Slug` 指定英文或中文链接名，`-Date` 用于补录历史文章，`-Description` 手动指定 SEO 摘要。脚本不会覆盖已有文章，也不会复制或压缩图片。
3. 在生成的 Markdown 中替换正文注释、完成写作。首张图片使用 `![准确的替代文字](题图.png)`，图片文件名与 myCDN 保持一致。
4. 推送前检查网站仓库及本地原图（两仓库为同级目录时）：

   ```powershell
   python tests/content_checks.py --source-dir . --cdn-root ..\myCDN
   ```

   没有 myCDN 本地副本时可省略 `--cdn-root`，CI 仍会检查线上 CDN 图片是否可访问。
5. 提交并推送 `master`。PR 与推送都会先执行内容检查；任一规则或构建验收失败都不会部署。

内容检查覆盖：必填字段、UTC+8 日期与文件名一致性、未来时间、重复永久链接、分类与目录一致性、全半角/大小写/空白差异造成的重复标签、图片替代文字、`img_path`，以及可选的 myCDN 本地原图存在性。未填写 `description` 时，构建插件会从正文自动生成；`image` 与 `author` 也支持在文章中手动覆盖。

## 本地构建（可选）

需要 Ruby 3.1+ 与 Bundler：

```powershell
bundle install
bundle exec jekyll serve --livereload
```

日常写文章只需要推送 Markdown 到 `master` 分支，GitHub Actions 会自动完成构建与上线。

## 自动化验收

`tests/content_checks.py` 在构建前检查文章源文件，`tests/smoke.py` 在构建后、正式部署前执行：

- 检查关键页面、文章卡片、相关文章、搜索索引纯文本及 myCDN 原图。
- 检查全站 Canonical、sitemap、robots，以及每篇文章的独立摘要、分享大图和 BlogPosting JSON-LD。
- 使用 Chromium 实测全部文章的标题检索、关键词高亮、搜索结果首屏可见性、深浅色切换、键盘焦点管理、正文灯箱和手机端抽屉导航。
- 检查文字对比度、减少动画偏好和手机端横向溢出。

Pull Request 会运行同样的构建与测试，但不会部署；任一验收失败都会阻止 `master` 上线。

本地构建后也可运行（需先安装 Playwright、Beautiful Soup 与 Chromium）：

```powershell
python tests/smoke.py --base-url http://127.0.0.1:4173 --site-dir _site
python -m unittest discover -s tests -p "test_*.py" -v
```

## 第三方资源声明

- 内联 SVG 图标主要路径来自 Font Awesome Free 6.2.1（CC BY 4.0）；小红书图标来自 Simple Icons，品牌标识权利归原权利人所有。
- Lato、Source Sans Pro 字体采用 SIL Open Font License 1.1。