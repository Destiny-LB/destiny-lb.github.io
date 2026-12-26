---
layout: none
---
/* 自研 Service Worker：静态资源缓存优先，HTML 网络优先，保证内容及时更新 */
const CACHE_NAME = 'destinylb-v{{ site.time | date: "%Y%m%d%H%M%S" }}';

const CORE_ASSETS = [
  '{{ "/assets/css/main.css" | relative_url }}',
  '{{ "/assets/js/main.js" | relative_url }}',
  '{{ "/assets/js/data/search.json" | relative_url }}',
  '{{ "/" | relative_url }}',
  '{{ "/404.html" | relative_url }}'
];
{%- for tab in site.tabs %}
CORE_ASSETS.push('{{ tab.url | relative_url }}');
{%- endfor %}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(CORE_ASSETS).catch(() => {}))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(
      keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))
    )).then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event.data === 'SKIP_WAITING') self.skipWaiting();
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== location.origin) return;

  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req)
        .then((res) => {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
          return res;
        })
        .catch(() => caches.match(req).then((res) => res || caches.match('{{ "/" | relative_url }}')))
    );
    return;
  }

  event.respondWith(
    caches.match(req).then((cached) => {
      if (cached) return cached;
      return fetch(req).then((res) => {
        if (res && res.status === 200 && res.type === 'basic') {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
        }
        return res;
      });
    })
  );
});
