/* PiterDrop service worker: powloka offline + odbior plikow z menu "Udostepnij". */
const VERSION = "pd-v1";
const SHELL = ["./", "index.html", "app.css", "app.js", "manifest.webmanifest", "icon.svg",
               "icon-192.png", "icon-512.png", "apple-touch-icon.png"];
const SHARE_CACHE = "pd-share";

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION && k !== SHARE_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

async function takeShare(request) {
  const form = await request.formData();
  const cache = await caches.open(SHARE_CACHE);
  for (const k of await cache.keys()) await cache.delete(k);
  let n = 0;
  for (const f of form.getAll("files")) {
    if (!(f instanceof File)) continue;
    await cache.put("/_shared/" + n, new Response(f, { headers: {
      "X-Name": encodeURIComponent(f.name || "plik"),
      "Content-Type": f.type || "application/octet-stream",
      "X-Modified": String(f.lastModified || Date.now()) } }));
    n++;
  }
  const text = [form.get("title"), form.get("text"), form.get("url")].filter(Boolean).join("\n");
  if (text && !n) {
    const stamp = new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-");
    await cache.put("/_shared/0", new Response(text, { headers: {
      "X-Name": encodeURIComponent("notatka-" + stamp + ".txt"),
      "Content-Type": "text/plain", "X-Modified": String(Date.now()) } }));
    n = 1;
  }
  return Response.redirect("/?shared=" + n, 303);
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (req.method === "POST" && url.pathname === "/share") { e.respondWith(takeShare(req)); return; }
  if (req.method !== "GET") return;
  // Dane (/drop/...) nigdy nie ida z cache - zawsze swiezo z serwera.
  const inShell = SHELL.some((p) => new URL(p, self.registration.scope).pathname === url.pathname);
  if (!inShell) return;
  e.respondWith(
    fetch(req).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(req, copy)); }
      return res;
    }).catch(() => caches.match(req, { ignoreSearch: true }).then((r) => r || caches.match("index.html")))
  );
});
