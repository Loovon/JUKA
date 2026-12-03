/* JUKA service worker v3.
 * Never cache HTML, authenticated pages, APIs, offers, messages or payments.
 * Hashed static files are immutable; uploaded media is stale-while-revalidate.
 */
const CACHE = 'juka-runtime-v3';
const PREFIX = 'juka-';

self.addEventListener('install', event => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(key => key.startsWith(PREFIX) && key !== CACHE).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  const path = url.pathname;
  if (request.mode === 'navigate' ||
      path.startsWith('/api/') ||
      path.startsWith('/accounts/') ||
      path.startsWith('/payments/') ||
      path.startsWith('/orders/') ||
      path.startsWith('/messages/') ||
      path.startsWith('/seller/') ||
      path.startsWith('/customers/')) return;

  const isStatic = path.startsWith('/static/');
  const isMedia = path.startsWith('/media/');
  if (!isStatic && !isMedia) return;

  const isHashedAsset = isStatic && /\.[a-f0-9]{8,}\./i.test(path);
  if (isHashedAsset) {
    event.respondWith(
      caches.open(CACHE).then(async cache => {
        const cached = await cache.match(request);
        if (cached) return cached;
        const response = await fetch(request);
        if (response.ok) await cache.put(request, response.clone());
        return response;
      })
    );
    return;
  }

  if (isMedia) {
    event.respondWith(
      caches.open(CACHE).then(async cache => {
        const cached = await cache.match(request);
        const refresh = fetch(request).then(response => {
          if (response.ok && response.type === 'basic') cache.put(request, response.clone());
          return response;
        });
        return cached || refresh;
      })
    );
  }
});
