/* Destiny-LB 自研交互脚本（原生 JS，零外部依赖） */
(function () {
  'use strict';

  var doc = document.documentElement;
  var body = document.body;
  var $ = function (sel) { return document.querySelector(sel); };
  var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  var focusableSelector = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

  function getFocusable(container) {
    if (!container) return [];
    return Array.prototype.slice.call(container.querySelectorAll(focusableSelector)).filter(function (element) {
      return element.getClientRects().length > 0 && !element.closest('[hidden]') && !element.closest('[inert]');
    });
  }

  function focusWithoutScroll(element) {
    if (element && element.isConnected) element.focus({ preventScroll: true });
  }

  function trapFocus(event, elements, fallback) {
    if (event.key !== 'Tab') return;
    var visible = elements.filter(function (element) {
      return element && element.isConnected && element.getClientRects().length > 0;
    });
    if (!visible.length) {
      event.preventDefault();
      focusWithoutScroll(fallback);
      return;
    }
    var first = visible[0];
    var last = visible[visible.length - 1];
    var active = document.activeElement;
    if (visible.indexOf(active) === -1) {
      event.preventDefault();
      focusWithoutScroll(event.shiftKey ? last : first);
    } else if (event.shiftKey && active === first) {
      event.preventDefault();
      focusWithoutScroll(last);
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      focusWithoutScroll(first);
    }
  }

  /* ---------- 1. 深浅色切换 ---------- */
  var modeBtn = $('.mode-toggle');

  function updateModeButton() {
    if (!modeBtn) return;
    var dark = doc.getAttribute('data-mode') === 'dark';
    modeBtn.setAttribute('aria-pressed', String(dark));
    modeBtn.setAttribute('aria-label', dark ? '切换到浅色模式' : '切换到深色模式');
  }

  updateModeButton();
  if (modeBtn) {
    modeBtn.addEventListener('click', function () {
      var cur = doc.getAttribute('data-mode') === 'dark' ? 'dark' : 'light';
      var next = cur === 'dark' ? 'light' : 'dark';
      doc.setAttribute('data-mode', next);
      try { localStorage.setItem('mode', next); } catch (e) {}
      updateModeButton();
    });
  }

  /* ---------- 2. 侧栏抽屉（移动端） ---------- */
  var sidebar = $('#sidebar');
  var sidebarTrigger = $('#sidebar-trigger');
  var mask = $('#mask');
  var mobileSidebar = window.matchMedia('(max-width: 849px)');

  function syncSidebarA11y() {
    var mobile = mobileSidebar.matches;
    var open = mobile && body.classList.contains('sidebar-open');
    if (sidebar) {
      sidebar.inert = mobile && !open;
      if (open) {
        sidebar.setAttribute('role', 'dialog');
        sidebar.setAttribute('aria-modal', 'true');
      } else {
        sidebar.removeAttribute('role');
        sidebar.removeAttribute('aria-modal');
      }
    }
    if (sidebarTrigger) {
      sidebarTrigger.setAttribute('aria-expanded', String(open));
      sidebarTrigger.setAttribute('aria-label', open ? '关闭导航菜单' : '打开导航菜单');
    }
    if (mask && !open) mask.hidden = true;
  }

  function openSidebar() {
    if (!mobileSidebar.matches || !sidebar) return;
    exitSearch(false);
    body.classList.add('sidebar-open');
    if (mask) mask.hidden = false;
    syncSidebarA11y();
    var items = getFocusable(sidebar);
    focusWithoutScroll(items[0]);
  }

  function closeSidebar(restoreFocus) {
    var wasOpen = body.classList.contains('sidebar-open');
    body.classList.remove('sidebar-open');
    syncSidebarA11y();
    if (restoreFocus !== false && wasOpen) focusWithoutScroll(sidebarTrigger);
  }

  if (sidebarTrigger) {
    sidebarTrigger.addEventListener('click', function () {
      if (body.classList.contains('sidebar-open')) closeSidebar();
      else openSidebar();
    });
  }
  if (mask) mask.addEventListener('click', function () { closeSidebar(); });
  if (mobileSidebar.addEventListener) {
    mobileSidebar.addEventListener('change', function () {
      if (!mobileSidebar.matches) body.classList.remove('sidebar-open');
      syncSidebarA11y();
    });
  }
  syncSidebarA11y();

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
      window.scrollTo({ top: 0, behavior: reduceMotion.matches ? 'auto' : 'smooth' });
    });
  }

  /* ---------- 4. 搜索 ---------- */
  var searchTrigger = $('#search-trigger');
  var searchCancel = $('#search-cancel');
  var searchInput = $('#search-input');
  var searchPanel = $('#search-result-wrapper');
  var searchResults = $('#search-results');
  var searchHints = $('#search-hints');
  var searchStatus = $('#search-status');
  var searchIndex = null;
  var searchLoading = false;
  var searchReturnFocus = null;
  var restoringSearchFocus = false;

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
      if (searchStatus) searchStatus.textContent = '';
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
      if (searchStatus) searchStatus.textContent = '未找到相关文章';
      return;
    }

    if (searchStatus) {
      searchStatus.textContent = '找到 ' + hits.length + ' 篇相关文章' + (hits.length > 50 ? '，显示前 50 篇' : '');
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

  function updateSearchA11y(open) {
    if (searchTrigger) {
      searchTrigger.setAttribute('aria-expanded', String(open));
      searchTrigger.setAttribute('aria-label', open ? '关闭搜索' : '打开搜索');
    }
  }

  function enterSearch() {
    if (body.classList.contains('searching')) {
      focusWithoutScroll(searchInput);
      return;
    }
    searchReturnFocus = document.activeElement;
    closeSidebar(false);
    body.classList.add('searching');
    if (searchPanel) searchPanel.hidden = false;
    if (mask) mask.hidden = true;
    updateSearchA11y(true);
    focusWithoutScroll(searchInput);
    loadIndex(runSearch);
  }

  function exitSearch(restoreFocus) {
    var wasOpen = body.classList.contains('searching');
    body.classList.remove('searching');
    if (searchPanel) searchPanel.hidden = true;
    if (searchInput) searchInput.value = '';
    if (searchResults) searchResults.innerHTML = '';
    if (searchHints) searchHints.hidden = false;
    if (searchStatus) searchStatus.textContent = '';
    updateSearchA11y(false);
    if (!wasOpen || restoreFocus === false) return;

    var target = searchReturnFocus;
    if (!target || !target.isConnected || !target.getClientRects().length) {
      target = searchInput && searchInput.getClientRects().length ? searchInput : searchTrigger;
    }
    restoringSearchFocus = true;
    focusWithoutScroll(target);
    window.setTimeout(function () { restoringSearchFocus = false; }, 0);
    searchReturnFocus = null;
  }

  if (searchTrigger) searchTrigger.addEventListener('click', enterSearch);
  // 桌面端聚焦顶栏输入框时进入搜索模式；移动端由搜索按钮打开。
  if (searchInput) {
    searchInput.addEventListener('focus', function () {
      if (!restoringSearchFocus && !body.classList.contains('searching') && window.innerWidth >= 1200) {
        enterSearch();
      }
    });
    searchInput.addEventListener('input', function () {
      loadIndex(runSearch);
    });
  }
  if (searchCancel) searchCancel.addEventListener('click', function () { exitSearch(); });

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
  var lightboxStatus = $('#lightbox-status');
  var lightboxClose = lightbox ? lightbox.querySelector('.lightbox-close') : null;
  var lightboxPrev = lightbox ? lightbox.querySelector('.lightbox-prev') : null;
  var lightboxNext = lightbox ? lightbox.querySelector('.lightbox-next') : null;
  var lightboxReturnFocus = null;
  var lightboxIndex = 0;
  var postImages = Array.prototype.slice.call(document.querySelectorAll('.post-content img')).filter(function (img) {
    return !img.closest('a');
  });

  function renderLightbox(index) {
    if (!lightboxImg || !postImages.length) return;
    lightboxIndex = (index + postImages.length) % postImages.length;
    var img = postImages[lightboxIndex];
    lightboxImg.src = img.currentSrc || img.src;
    lightboxImg.alt = img.alt || '';
    if (lightboxCaption) lightboxCaption.textContent = img.alt || '';
    if (lightboxPrev) lightboxPrev.hidden = postImages.length < 2;
    if (lightboxNext) lightboxNext.hidden = postImages.length < 2;
    if (lightboxStatus) {
      lightboxStatus.textContent = '第 ' + (lightboxIndex + 1) + ' 张，共 ' + postImages.length + ' 张' + (img.alt ? '：' + img.alt : '');
    }
  }

  function openLightbox(index) {
    if (!lightbox || !lightboxImg) return;
    lightboxReturnFocus = postImages[index];
    renderLightbox(index);
    lightbox.hidden = false;
    body.classList.add('no-scroll');
    focusWithoutScroll(lightboxClose);
  }

  function closeLightbox() {
    if (!lightbox || lightbox.hidden) return;
    lightbox.hidden = true;
    body.classList.remove('no-scroll');
    if (lightboxImg) lightboxImg.src = '';
    if (lightboxStatus) lightboxStatus.textContent = '';
    focusWithoutScroll(lightboxReturnFocus);
    lightboxReturnFocus = null;
  }

  postImages.forEach(function (img, index) {
    img.setAttribute('tabindex', '0');
    img.setAttribute('role', 'button');
    img.setAttribute('aria-label', '查看图片' + (img.alt ? '：' + img.alt : ''));
    img.addEventListener('click', function () { openLightbox(index); });
    img.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openLightbox(index);
      }
    });
  });

  if (lightbox) {
    lightbox.addEventListener('click', function (event) {
      if (event.target === lightbox) closeLightbox();
    });
  }
  if (lightboxClose) lightboxClose.addEventListener('click', closeLightbox);
  if (lightboxPrev) lightboxPrev.addEventListener('click', function () { renderLightbox(lightboxIndex - 1); });
  if (lightboxNext) lightboxNext.addEventListener('click', function () { renderLightbox(lightboxIndex + 1); });

  document.addEventListener('keydown', function (event) {
    if (lightbox && !lightbox.hidden) {
      if (event.key === 'Escape') {
        event.preventDefault();
        closeLightbox();
      } else if (event.key === 'ArrowLeft' && postImages.length > 1) {
        event.preventDefault();
        renderLightbox(lightboxIndex - 1);
      } else if (event.key === 'ArrowRight' && postImages.length > 1) {
        event.preventDefault();
        renderLightbox(lightboxIndex + 1);
      } else if (event.key === 'Tab') {
        trapFocus(event, getFocusable(lightbox), lightboxClose);
      }
      return;
    }

    if (event.key === 'Escape') {
      if (body.classList.contains('searching')) {
        event.preventDefault();
        exitSearch();
        return;
      }
      if (body.classList.contains('sidebar-open')) {
        event.preventDefault();
        closeSidebar();
        return;
      }
    }

    if (event.key === 'Tab' && body.classList.contains('searching')) {
      var searchControls = [searchInput, searchCancel].concat(getFocusable(searchPanel));
      trapFocus(event, searchControls, searchInput);
    } else if (event.key === 'Tab' && body.classList.contains('sidebar-open') && mobileSidebar.matches) {
      trapFocus(event, getFocusable(sidebar), sidebarTrigger);
    }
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

})();
