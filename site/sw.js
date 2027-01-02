// Always ask the network first, so the news is never old. The saved copy is only for when there is no internet.
const CACHE = "kincik";
const FILES = ["./", "manifest.json", "icon.png", "gabarito-latin.woff2", "gabarito-latin-ext.woff2",
  "days/index.json", "latest.json"];

self.addEventListener("install", event => event.waitUntil((async () => {
  const cache = await caches.open(CACHE);
  await cache.addAll(FILES);
  const [newest] = await (await cache.match("days/index.json")).json();
  await cache.add(`days/${newest}.json`);
  await self.skipWaiting();
})()));

self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

async function save(request, response) {
  const cache = await caches.open(CACHE);
  await cache.put(request, response.clone());
  if (!request.url.endsWith("/days/index.json")) return;
  // The site keeps a week of papers, so the phone does too.
  const days = await response.json();
  for (const saved of await cache.keys()) {
    const day = saved.url.match(/\/days\/(\d{4}-\d\d-\d\d)\.json$/)?.[1];
    if (day && !days.includes(day)) await cache.delete(saved);
  }
}

self.addEventListener("fetch", event => {
  const { request } = event;
  if (request.method !== "GET" || !request.url.startsWith(self.registration.scope)) return;
  event.respondWith((async () => {
    try {
      const response = await fetch(request);
      if (response.ok) event.waitUntil(save(request, response.clone()).catch(() => {}));
      return response;
    } catch (error) {
      const saved = await caches.match(request, { ignoreSearch: true });
      if (saved) return saved;
      throw error;
    }
  })());
});
