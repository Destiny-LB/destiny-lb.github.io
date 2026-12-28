/* Destiny-LB 自研交互脚本（原生 JS，零外部依赖） */
(function () {
  'use strict';

  var doc = document.documentElement;
  var body = document.body;
  var $ = function (sel) { return document.querySelector(sel); };

  /* ---------- 1. 深浅色切换 ---------- */
  var modeBtn = $('.mode-toggle');
  if (modeBtn) {
    modeBtn.addEventListener('click', function () {
      var cur = doc.getAttribute('data-mode') === 'dark' ? 'dark' : 'light';
      var next = cur === 'dark' ? 'light' : 'dark';
      doc.setAttribute('data-mode', next);
      try { localStorage.setItem('mode', next); } catch (e) {}
    });
  }

  /* ---------- 2. 侧栏抽屉（移动端） ---------- */
  var sidebarTrigger = $('#sidebar-trigger');
  var mask = $('#mask');

  function closeOverlays() {
    body.classList.remove('sidebar-open');
    if (mask) mask.hidden = true;
  }

  if (sidebarTrigger) {
    sidebarTrigger.addEventListener('click', function () {
      var open = body.classList.toggle('sidebar-open');
      if (mask) mask.hidden = !open;
    });
  }
  if (mask) {
    mask.addEventListener('click', function () {
      closeOverlays();
      exitSearch();
    });
  }

  /* ---------- 3. 顶栏自动隐藏 & 回到顶部 ---------- */
  var backToTop = $('#back-to-top');
  var lastY = window.pageYOffset;

  window.addEventListener('scroll', function () {
    var y = window.pageYOffset;
    doc.classList.toggle('is-scrolled', y > 10);
    if (y > 80) {
      if (backToTop) backToTop.hidden = false;
      if (y > lastY + 4 && !body.classList.contains('searching')) {
        doc.setAttribute('data-topbar-visible', 'false');
        lastY = y;
      } else if (y < lastY - 4) {
        doc.setAttribute('data-topbar-visible', 'true');
        lastY = y;
      }
    } else {
      if (backToTop) backToTop.hidden = true;
      doc.setAttribute('data-topbar-visible', 'true');
      lastY = y;
    }
  }, { passive: true });

  if (backToTop) {
    backToTop.addEventListener('click', function () {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  /* ---------- 4. 搜索 ---------- */
  var searchTrigger = $('#search-trigger');
  var searchCancel = $('#search-cancel');
  var searchInput = $('#search-input');
  var searchPanel = $('#search-result-wrapper');
  var searchResults = $('#search-results');
  var searchHints = $('#search-hints');
  var searchIndex = null;
  var searchLoading = false;

  function loadIndex(cb) {
    if (searchIndex) { cb(); return; }
    if (searchLoading) return;
    searchLoading = true;
    var url = body.getAttribute('data-search-url') || '/assets/js/data/search.json';
    fetch(url)
      .then(function (r) { return r.json(); })
      .then(function (data) {
        searchIndex = data;
        searchLoading = false;
        cb();
      })
      .catch(function () { searchLoading = false; });
  }

  // 用文本节点和 <mark> 安全高亮，避免把文章内容作为 HTML 注入。
  function appendHighlightedText(element, text, tokens) {
    var lower = text.toLowerCase();
    var cursor = 0;
    while (cursor < text.length) {
      var next = -1;
      var matched = '';
      tokens.forEach(function (token) {
        var index = lower.indexOf(token, cursor);
        if (index !== -1 && (next === -1 || index < next)) {
          next = index;
          matched = token;
        }
      });
      if (next === -1) {
        element.appendChild(document.createTextNode(text.slice(cursor)));
        break;
      }
      if (next > cursor) {
        element.appendChild(document.createTextNode(text.slice(cursor, next)));
      }
      var mark = document.createElement('mark');
      mark.textContent = text.substr(next, matched.length);
      element.appendChild(mark);
      cursor = next + matched.length;
    }
  }

  function runSearch() {
    if (!searchInput || !searchResults) return;
    var q = searchInput.value.trim();
    if (!q) {
      searchResults.innerHTML = '';
      if (searchHints) searchHints.hidden = false;
      return;
    }
    if (searchHints) searchHints.hidden = true;

    var tokens = q.toLowerCase().split(/\s+/).filter(Boolean);
    var hits = [];
    (searchIndex || []).forEach(function (item) {
      var hay = (item.title + ' ' + item.categories.join(' ') + ' ' + item.tags.join(' ') + ' ' + item.content).toLowerCase();
      var ok = tokens.every(function (t) { return hay.indexOf(t) !== -1; });
      if (ok) hits.push(item);
    });

    if (!hits.length) {
      searchResults.innerHTML = '<p class="search-empty">搜索结果为空</p>';
      return;
    }

    searchResults.innerHTML = '';
    hits.slice(0, 50).forEach(function (item) {
      var card = document.createElement('article');
      card.className = 'search-result';

      var a = document.createElement('a');
      a.className = 'search-result-title';
      a.href = item.url;
      appendHighlightedText(a, item.title, tokens);
      card.appendChild(a);

      var meta = document.createElement('div');
      meta.className = 'search-result-meta';
      meta.textContent = item.date + (item.tags.length ? '  ·  ' + item.tags.join(', ') : '');
      card.appendChild(meta);

      var p = document.createElement('p');
      p.className = 'search-result-snippet';
      // 找到第一个关键词位置，截取上下文片段
      var contentLower = item.content.toLowerCase();
      var pos = -1;
      tokens.some(function (t) {
        var idx = contentLower.indexOf(t);
        if (idx !== -1 && (pos === -1 || idx < pos)) pos = idx;
        return false;
      });
      var start = pos > 40 ? pos - 40 : 0;
      var text = item.content.substr(start, 160);
      if (start > 0) text = '…' + text;
      if (start + 160 < item.content.length) text += '…';
      appendHighlightedText(p, text, tokens);
      card.appendChild(p);

      searchResults.appendChild(card);
    });
  }

  function enterSearch() {
    closeOverlays();
    body.classList.add('searching');
    if (searchPanel) searchPanel.hidden = false;
    if (mask) mask.hidden = true;
    if (searchInput) searchInput.focus();
    loadIndex(runSearch);
  }

  function exitSearch() {
    body.classList.remove('searching');
    if (searchPanel) searchPanel.hidden = true;
    if (searchInput) searchInput.value = '';
    if (searchResults) searchResults.innerHTML = '';
    if (searchHints) searchHints.hidden = false;
  }

  if (searchTrigger) searchTrigger.addEventListener('click', enterSearch);
  // 桌面端点击顶栏输入框时进入搜索模式，显示热门标签提示
  if (searchInput) {
    searchInput.addEventListener('focus', function () {
      if (!body.classList.contains('searching') && window.innerWidth >= 1200) {
        body.classList.add('searching');
        if (searchPanel) searchPanel.hidden = false;
        loadIndex(runSearch);
      }
    });
    searchInput.addEventListener('input', function () {
      loadIndex(runSearch);
    });
    searchInput.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') exitSearch();
    });
  }
  if (searchCancel) searchCancel.addEventListener('click', exitSearch);

  /* ---------- 5. 复制分享链接 ---------- */
  var copyBtn = $('#copy-link');
  if (copyBtn) {
    var timer = null;
    copyBtn.addEventListener('click', function () {
      var url = window.location.href;
      var done = function () {
        var oldTitle = copyBtn.getAttribute('title');
        copyBtn.setAttribute('title', copyBtn.getAttribute('data-title-succeed') || '链接已复制！');
        copyBtn.classList.add('copied');
        clearTimeout(timer);
        timer = setTimeout(function () {
          copyBtn.setAttribute('title', oldTitle || '分享链接');
          copyBtn.classList.remove('copied');
        }, 2000);
      };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(url).then(done).catch(function () { fallbackCopy(url, done); });
      } else {
        fallbackCopy(url, done);
      }
    });
  }

  function fallbackCopy(text, done) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); done(); } catch (e) {}
    body.removeChild(ta);
  }

  /* ---------- 6. 图片灯箱 ---------- */
  var lightbox = $('#lightbox');
  var lightboxImg = $('#lightbox-img');
  var lightboxCaption = $('#lightbox-caption');

  document.querySelectorAll('.post-content img').forEach(function (img) {
    if (img.closest('a')) return;
    img.addEventListener('click', function () {
      if (!lightbox || !lightboxImg) return;
      lightboxImg.src = img.currentSrc || img.src;
      lightboxImg.alt = img.alt || '';
      if (lightboxCaption) lightboxCaption.textContent = img.alt || '';
      lightbox.hidden = false;
      body.classList.add('no-scroll');
    });
  });

  if (lightbox) {
    lightbox.addEventListener('click', function () {
      lightbox.hidden = true;
      body.classList.remove('no-scroll');
      if (lightboxImg) lightboxImg.src = '';
    });
  }

  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    if (lightbox && !lightbox.hidden) {
      lightbox.hidden = true;
      body.classList.remove('no-scroll');
    }
    if (body.classList.contains('searching')) exitSearch();
    closeOverlays();
  });

  /* ---------- 7. 文章目录（无标题时不显示） ---------- */
  var toc = $('#toc');
  if (toc) {
    var headings = Array.prototype.slice.call(document.querySelectorAll('.post-content h2, .post-content h3, .post-content h4'));
    if (headings.length) {
      var ul = document.createElement('ul');
      headings.forEach(function (h, idx) {
        if (!h.id) h.id = 'heading-' + (idx + 1);
        var li = document.createElement('li');
        li.className = 'toc-' + h.tagName.toLowerCase();
        var a = document.createElement('a');
        a.href = '#' + h.id;
        a.textContent = h.textContent;
        li.appendChild(a);
        ul.appendChild(li);
      });
      toc.appendChild(ul);
      var wrapper = $('#toc-wrapper');
      if (wrapper) wrapper.hidden = false;

      var links = toc.querySelectorAll('a');
      var setActive = function () {
        var current = -1;
        headings.forEach(function (h, i) {
          if (h.getBoundingClientRect().top < 100) current = i;
        });
        links.forEach(function (a, i) {
          a.classList.toggle('active', i === current);
        });
      };
      window.addEventListener('scroll', setActive, { passive: true });
      setActive();
    }
  }

  /* ---------- 8. PWA：注册与更新提示 ---------- */
  var swUrl = body.getAttribute('data-sw-url');
  if (swUrl && 'serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register(swUrl).then(function (reg) {
        var notify = $('#notification');
        var updateBtn = $('#notification-update');

        var showPrompt = function (worker) {
          if (!notify || !updateBtn) return;
          notify.hidden = false;
          var closeBtn = notify.querySelector('.toast-close');
          if (closeBtn) closeBtn.onclick = function () { notify.hidden = true; };
          updateBtn.onclick = function () {
            worker.postMessage('SKIP_WAITING');
          };
        };

        if (reg.waiting) showPrompt(reg.waiting);

        reg.addEventListener('updatefound', function () {
          var newWorker = reg.installing;
          if (!newWorker) return;
          newWorker.addEventListener('statechange', function () {
            if (newWorker.state === 'installed' && navigator.serviceWorker.controller) {
              showPrompt(newWorker);
            }
          });
        });

        var refreshing = false;
        navigator.serviceWorker.addEventListener('controllerchange', function () {
          if (refreshing) return;
          refreshing = true;
          window.location.reload();
        });
      }).catch(function () {});
    });
  }
})();
