/* lockedin Web Push service worker.
   Push only arrives for categories the student opted into, after an
   operator configures VAPID keys on the server. No offline caching is
   claimed here. */

/** Only same-origin paths may be opened from a notification. */
function safeTargetUrl(raw) {
  try {
    const url = new URL(String(raw || "dashboard.html"), self.location.origin);
    if (url.origin !== self.location.origin) return "dashboard.html";
    return url.pathname + url.search + url.hash;
  } catch {
    return "dashboard.html";
  }
}

self.addEventListener("push", (event) => {
  let payload = { title: "lockedin", body: "You have a new update." };
  try {
    if (event.data) payload = { ...payload, ...event.data.json() };
  } catch (err) {
    if (event.data) payload.body = event.data.text();
  }
  event.waitUntil(
    self.registration.showNotification(payload.title || "lockedin", {
      body: payload.body || "",
      icon: "icons/apple-touch-icon.png",
      badge: "icons/favicon.svg",
      data: { url: safeTargetUrl(payload.url) },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = safeTargetUrl(event.notification.data && event.notification.data.url);
  event.waitUntil(
    clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      for (const client of windows) {
        if ("focus" in client) {
          return client.navigate(url).then(() => client.focus());
        }
      }
      return clients.openWindow(url);
    })
  );
});
