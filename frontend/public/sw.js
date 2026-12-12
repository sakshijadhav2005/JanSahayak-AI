// Service worker for opt-in scheme alerts only. It caches nothing and sees no personal data:
// a push carries a scheme id, a title and a line of text, already in the person's language.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = {};
  }
  const schemeId = typeof data.scheme_id === "string" ? data.scheme_id : "";
  event.waitUntil(
    self.registration.showNotification(String(data.title || "JanSahayak"), {
      body: String(data.body || ""),
      tag: schemeId ? `scheme-${schemeId}` : "jansahayak",
      data: { url: schemeId ? `/#/scheme/${encodeURIComponent(schemeId)}` : "/" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url || "/", self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      const open = windows.find((w) => new URL(w.url).origin === self.location.origin);
      if (open) return open.navigate(url).then((w) => (w || open).focus());
      return self.clients.openWindow(url);
    }),
  );
});
