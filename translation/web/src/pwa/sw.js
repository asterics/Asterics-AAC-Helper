/**
 * Service worker: keeps the files of the app, so that it starts without internet. vite.config.ts fills in the version
 * and the list of files. The language models are not kept here, see engine/store.ts.
 */
const PREFIX = 'translategrid-'; // other apps can have the same address, e.g. on GitHub Pages
const CACHE = PREFIX + '__VERSION__';
const FILES = ['__FILES__'];

self.addEventListener('install', (event) => {
  // all or nothing: if a file is missing, the old version stays
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(FILES.map((file) => new Request(file, { cache: 'reload' })))));
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    // the previous version is kept, because another tab may still need its files
    const old = (await caches.keys()).filter((name) => name.startsWith(PREFIX) && name !== CACHE);
    await Promise.all(old.slice(0, -1).map((name) => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener('message', (event) => {
  if (event.data === 'activate') self.skipWaiting();
});

async function answer(request) {
  const cache = await caches.open(CACHE);
  if (request.mode === 'navigate') return (await cache.match('./')) ?? fetch(request);
  const found = await cache.match(request);
  if (found) return found;
  for (const name of await caches.keys()) {
    const older = name.startsWith(PREFIX) && (await (await caches.open(name)).match(request));
    if (older) return older;
  }
  return fetch(request);
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  const { scope } = self.registration;
  if (request.method !== 'GET' || !request.url.startsWith(scope) || request.url.startsWith(`${scope}models/`)) return;
  if (request.mode === 'navigate' && ![scope, `${scope}index.html`].includes(request.url.split(/[?#]/)[0])) return;
  event.respondWith(answer(request));
});
