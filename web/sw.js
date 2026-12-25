// Lets Pelican open at once, even when the server can't be reached. It never keeps a shared text or file.
// With every change: the same number here, in js/app.js and in version.json.
const CACHE = 'pelican-v4';
const FILES = [
  './', 'manifest.webmanifest', 'css/app.css', 'js/app.js', 'js/words.js', 'js/shortcut.js', 'fonts/bitter.woff',
  'icons/pelican.svg', 'icons/icon-180.png', 'icons/icon-192.png', 'icons/icon-512.png', 'icons/icon-maskable-512.png',
];
self.addEventListener('install', (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES.map((f) => new Request(f, { cache: 'reload' }))))));
self.addEventListener('activate', (e) => e.waitUntil(caches.keys()
  .then((keys) => Promise.all(keys.filter((k) => k.startsWith('pelican-') && k !== CACHE).map((k) => caches.delete(k))))
  .then(() => self.clients.claim())));
self.addEventListener('message', (e) => { if (e.data === 'skipWaiting') self.skipWaiting(); });
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url), scope = new URL('./', self.location).pathname;
  if (e.request.method !== 'GET' || url.origin !== location.origin || !url.pathname.startsWith(scope) || url.pathname.endsWith('/version.json')) return;
  e.respondWith(caches.open(CACHE).then((c) => c.match(e.request.mode === 'navigate' ? './' : e.request, { ignoreSearch: true })).then((hit) => hit || fetch(e.request)));
});
