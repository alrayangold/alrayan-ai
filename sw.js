// v2 - force redeploy for env vars
// الريان AI - service worker for owner push notifications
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
