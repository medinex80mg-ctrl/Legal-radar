const CACHE_NAME = "lexforum-shell-v3";
const APP_SHELL = ["./", "./index.html", "./styles.css", "./app.js", "./manifest.webmanifest", "./assets/icon.svg", "./assets/icon-192.png", "./assets/icon-512.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key)))).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.endsWith("/data/legislation.json") || request.mode === "navigate" || /\.(html|css|js|webmanifest|svg)$/.test(url.pathname)) {
    event.respondWith((async () => {
      try {
        const response = await fetch(request);
        if (response.ok) {
          await (await caches.open(CACHE_NAME)).put(request, response.clone());
          return response;
        }
        const cached = await caches.match(request);
        if (cached) return cached;
        return response;
      } catch {
        const cached = await caches.match(request);
        if (cached) return cached;
        if (request.mode === "navigate") {
          return (await caches.match(new URL("./index.html", self.registration.scope))) || Response.error();
        }
        return Response.error();
      }
    })());
    return;
  }
  event.respondWith(caches.match(request).then((cached) => cached || fetch(request)));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = event.notification.data?.url;
  if (typeof target !== "string") return;
  let url;
  try {
    url = new URL(target);
  } catch {
    return;
  }
  if (url.protocol !== "https:" || !["boe.es", "www.boe.es", "eur-lex.europa.eu"].includes(url.hostname)) return;
  event.waitUntil(self.clients.openWindow(url.href));
});
