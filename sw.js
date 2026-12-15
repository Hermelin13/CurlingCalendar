const CACHE_NAME = 'cb-butchers-shell-20261215-hammer2';
const CORE_ASSETS = [
  './',
  './index.html',
  './stats.html',
  './opponents.html',
  './mobile-touch.css',
  './styles.css',
  './stats.css',
  './app.js',
  './stats.js',
  './advanced-stats.js',
  './pwa.js',
  './stats.html?v=20261215-hammer2',
  './opponents.html?v=20261215-hammer2',
  './stats.css?v=20261215-hammer2',
  './advanced-stats.js?v=20261215-hammer2',
  './pwa.js?v=20261215-hammer2',
  './site.webmanifest',
  './config/config.json',
  './favicon.ico',
  './assets/cb-butchers-logo.png',
  './assets/favicon-16x16.png',
  './assets/favicon-32x32.png',
  './assets/icon-192.png',
  './assets/icon-512.png',
  './assets/apple-touch-icon.png'
];

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    await Promise.allSettled(
      CORE_ASSETS.map(url => cache.add(new Request(url, { cache: 'reload' })))
    );
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys
      .filter(key => key.startsWith('cb-butchers-shell-') && key !== CACHE_NAME)
      .map(key => caches.delete(key)));
    await self.clients.claim();
  })());
});

async function networkFirst(request) {
  const cache = await caches.open(CACHE_NAME);
  try {
    const response = await fetch(request, { cache: 'no-cache' });
    if (response && response.ok) {
      cache.put(request, response.clone()).catch(() => {});
    }
    return response;
  } catch (error) {
    const versionedAnalysisAsset = /\/(advanced-stats\.js|stats\.css|pwa\.js)$/.test(new URL(request.url).pathname) && new URL(request.url).searchParams.has('v');
    const cached = await cache.match(request, { ignoreSearch: !versionedAnalysisAsset });
    if (cached) return cached;
    throw error;
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(CACHE_NAME);
  const cached = await cache.match(request, { ignoreSearch: true });
  if (cached) return cached;
  const response = await fetch(request);
  if (response && response.ok) {
    cache.put(request, response.clone()).catch(() => {});
  }
  return response;
}

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);

  // API and all external data sources stay network-only so attendance,
  // events, results and standings are never served from an old SW cache.
  if (url.origin !== self.location.origin || url.pathname.startsWith('/api/')) {
    return;
  }

  if (request.mode === 'navigate') {
    event.respondWith((async () => {
      try {
        return await networkFirst(request);
      } catch (error) {
        const cache = await caches.open(CACHE_NAME);
        if (url.pathname.endsWith('/opponents.html')) {
          return (await cache.match('./opponents.html')) || Response.error();
        }
        if (url.pathname.endsWith('/stats.html')) {
          return (await cache.match('./stats.html')) || Response.error();
        }
        return (await cache.match('./index.html')) || Response.error();
      }
    })());
    return;
  }

  if (['script', 'style', 'worker'].includes(request.destination)) {
    event.respondWith(networkFirst(request));
    return;
  }

  if (['image', 'font'].includes(request.destination)) {
    event.respondWith(cacheFirst(request));
  }
});
