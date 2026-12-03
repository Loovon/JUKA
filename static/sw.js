/* JUKA service worker v4.
 * HTML, personalised pages, APIs, uploaded media, messages and payments always
 * use the network. Static files with manifest hashes are immutable and safe.
 */
const CACHE = 'juka-static-v4';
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
  if (url.origin !== self.location.origin || request.mode === 'navigate') return;
  if (!url.pathname.startsWith('/static/')) return;
  if (!/\\.[a-f0-9]{12}\\./i.test(url.pathname)) return;

  event.respondWith(
    caches.open(CACHE).then(async cache => {
      const cached = await cache.match(request);
      if (cached) return cached;
      const response = await fetch(request);
      if (response.ok && response.type === 'basic') await cache.put(request, response.clone());
      return response;
    })
  );
});
