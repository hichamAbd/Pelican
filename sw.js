// Hands the profile made on this page to Safari as if it were a normal download. It caches nothing else and calls no server.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {
  if (!new URL(e.request.url).pathname.endsWith('/pelican.mobileconfig')) return;
  e.respondWith(caches.open('pelican-profile').then((c) => c.match('pelican.mobileconfig')).then((r) => r || new Response('', { status: 404 })));
});
