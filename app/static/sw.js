// Minimális service worker: a statikus fájlokat gyorsítótárazza, az oldalakat mindig a hálózatról kéri
// (a személyes adatok nem kerülnek gyorsítótárba). Offline esetén egy egyszerű üzenetet mutat.
const CACHE = "ajandek-static-v3";
const ASSETS = ["/static/style.css?v=3", "/static/app.js?v=3", "/static/icons/icon.svg"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(ASSETS)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (url.pathname.startsWith("/static/")) {
    e.respondWith(caches.match(req).then((hit) => hit || fetch(req)));
  } else if (req.mode === "navigate") {
    e.respondWith(
      fetch(req).catch(() =>
        new Response(
          '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
          '<title>Offline</title><body style="font-family:system-ui;text-align:center;padding:4rem 1rem">' +
          "<h1>🎁</h1><p>Nincs internetkapcsolat. Próbáld újra kicsit később.</p></body>",
          { headers: { "Content-Type": "text/html; charset=utf-8" } }
        )
      )
    );
  }
});
