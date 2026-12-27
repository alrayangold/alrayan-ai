// v4 - PWA: instant repeat loads (cache-first with 2s network race) + offline shell + owner push
var CACHE = "alrayan-shell-v3";
var SHELL = ["/", "/index.html", "/manifest.json", "/icon-192.png", "/icon-512.png", "/calc.html", "/tools.html"];
var NO_CACHE = ["/api/", "/chat", "/image", "/speak", "/vplan", "/account", "/admin", "/admin-api", "/topup", "/topup-api", "/generate", "/req", "/history", "/ads", "/imgs", "/img/", "/ai-embed", "/s/", "/status"];

self.addEventListener("install", function (e) {
  e.waitUntil(
    caches.open(CACHE).then(function (c) { return c.addAll(SHELL); }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (e) {
  e.waitUntil(
    caches.keys().then(function (ks) {
      return Promise.all(ks.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("fetch", function (e) {
  var u;
  try { u = new URL(e.request.url); } catch (x) { return; }
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  if (["/learn.html","/py-runner.html","/tour.js","/py","/py.html","/certificate.html","/certificate.js"].indexOf(u.pathname)!==-1) {
    e.respondWith(fetch(e.request,{cache:"no-store"})); return;
  }
  for (var i = 0; i < NO_CACHE.length; i++) {
    if (u.pathname === NO_CACHE[i] || u.pathname.indexOf(NO_CACHE[i]) === 0) return; // API & dynamic: always network
  }
  if (e.request.mode === "navigate") {
    // الصفحة بتظهر فورًا من الكاش لو النت بطيء، والنسخة الجديدة بتتحمّل في الخلفية
    e.respondWith(new Promise(function (resolve) {
      var done = false, cached = null;
      var timer = setTimeout(function () {
        if (!done && cached) { done = true; resolve(cached); }
      }, 2000);
      caches.match(e.request).then(function (m) { cached = m; });
      fetch(e.request).then(function (r) {
        var cp = r.clone();
        caches.open(CACHE).then(function (c) { c.put(e.request, cp); });
        if (!done) { done = true; clearTimeout(timer); resolve(r); }
      }).catch(function () {
        if (done) return;
        clearTimeout(timer);
        caches.match(e.request).then(function (m) {
          if (done) return;
          done = true;
          resolve(m || caches.match("/"));
        });
      });
    }));
    return;
  }
  e.respondWith(
    caches.match(e.request).then(function (m) {
      return m || fetch(e.request).then(function (r) {
        if (r.ok) {
          var cp = r.clone();
          caches.open(CACHE).then(function (c) { c.put(e.request, cp); });
        }
        return r;
      });
    })
  );
});

// الريان AI - owner push notifications
self.addEventListener("push", function (e) {
  var d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) {}
  e.waitUntil(self.registration.showNotification(d.title || "طلب جديد", {
    body: d.body || "",
    dir: "rtl",
    lang: "ar",
    icon: "/icon.png",
    badge: "/icon.png",
    data: { url: d.url || "/" }
  }));
});
self.addEventListener("notificationclick", function (e) {
  e.notification.close();
  var u = (e.notification.data && e.notification.data.url) || "/";
  e.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (ws) {
    for (var i = 0; i < ws.length; i++) {
      if (ws[i].url.indexOf("/manage") !== -1) { ws[i].focus(); ws[i].navigate(u); return; }
    }
    return clients.openWindow(u);
  }));
});
