// 離線外殼：快取網頁本身（HTML/CSS/JS/圖示）。經文與音檔由 app.js 用 Cache Storage 自己管理。
const VERSION = 'v4';
const SHELL = 'jiulian-shell-' + VERSION;
const DATA_CACHE = 'jiulian-data-v1';
const FILES = ['./', 'index.html', 'style.css', 'app.js', 'manifest.webmanifest', 'icons/icon-192.png', 'icons/icon-512.png', 'icons/apple-touch-icon.png'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith('jiulian-shell-') && k !== SHELL).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;

  // 經文內的小圖：優先用已下載的（離線時才看得到）
  if (url.pathname.includes('/data/images/')) {
    e.respondWith(
      caches.open(DATA_CACHE).then((c) => c.match(url.origin + url.pathname)).then((hit) => hit || fetch(req)),
    );
    return;
  }
  if (url.pathname.includes('/data/')) return; // 其餘資料由網頁程式自己處理

  // 網頁外殼：先給快取、背景更新（下次開啟就是新版）
  e.respondWith(
    caches.open(SHELL).then(async (c) => {
      const hit = await c.match(req, { ignoreSearch: true });
      const net = fetch(req)
        .then((res) => {
          if (res.ok) c.put(req, res.clone());
          return res;
        })
        .catch(() => null);
      if (hit) return hit;
      const res = await net;
      return res || (req.mode === 'navigate' ? c.match('index.html') : Response.error());
    }),
  );
});
