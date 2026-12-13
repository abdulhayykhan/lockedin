/* lockedin Web Push service worker.
   Push only arrives for categories the student opted into, after an
   operator configures VAPID keys on the server. No offline caching is
   claimed here. */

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
      data: { url: payload.url || "dashboard.html" },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "dashboard.html";
  event.waitUntil(
    clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      for (const client of windows) {
        if ("focus" in client) {
          client.navigate(url);
          return client.focus();
        }
      }
      return clients.openWindow(url);
    })
  );
});
