/* JUKA service worker v2 — never cache personalized HTML or API responses. */
const CACHE = 'juka-static-v2';
const STATIC_ASSETS = [
  '/static/main.css',
  '/static/main.js',
  '/static/logo.png'
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE)
      .then(cache => cache.addAll(STATIC_ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(key => key.startsWith('juka-') && key !== CACHE).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // HTML, account pages, forms and APIs always go to the server.
  if (request.mode === 'navigate' || url.pathname.startsWith('/api/') ||
      url.pathname.startsWith('/accounts/') || url.pathname.startsWith('/payments/') ||
      url.pathname.startsWith('/orders/') || url.pathname.startsWith('/messages/')) return;

  if (!url.pathname.startsWith('/static/') && !url.pathname.startsWith('/media/')) return;

  // Static code/styles are network-first so releases appear immediately;
  // cached copies are only an offline fallback.
  if (url.pathname.endsWith('.css') || url.pathname.endsWith('.js')) {
    event.respondWith(
      fetch(request).then(response => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then(cache => cache.put(request, copy));
        }
        return response;
      }).catch(() => caches.match(request))
    );
    return;
  }

  // Images/media are cache-first after first successful request.
  event.respondWith(
    caches.match(request).then(cached => cached || fetch(request).then(response => {
      if (response.ok && response.type === 'basic') {
        const copy = response.clone();
        caches.open(CACHE).then(cache => cache.put(request, copy));
      }
      return response;
    }))
  );
});
