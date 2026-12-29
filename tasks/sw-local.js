// Offline copy for a-gentle-mole-local.html (the no-internet two-phone version). After one visit with internet,
// these files load from the phone even without a connection. Network first, so updates arrive when online.
const CACHE = 'agm-local-v1';
const FILES = ['a-gentle-mole-local.html', 'a-gentle-mole-phones-game.html', 'vendor/qrcode.js', 'vendor/jsQR.min.js'];
self.addEventListener('install', e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || !FILES.some(f => u.pathname.endsWith('/' + f))) return;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); } return r; })
    .catch(() => caches.match(e.request, { ignoreSearch: true })));
});
