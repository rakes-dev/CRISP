// CRISP — live screen overlay updates (face count, feed label, rec indicator).
(function () {
  "use strict";

  async function refreshLive() {
    try {
      const res = await fetch("/api/live/status", { headers: { "X-Requested-With": "fetch" } });
      if (!res.ok) return;
      const s = await res.json();

      document.querySelectorAll("[data-face-count]").forEach(function (el) { el.textContent = s.face_count; });
      document.querySelectorAll("[data-feed-label]").forEach(function (el) { el.textContent = s.feed_status; });
      document.querySelectorAll("[data-feed-status-kv]").forEach(function (el) { el.textContent = s.feed_status; });
      document.querySelectorAll("[data-rec]").forEach(function (el) {
        el.style.display = s.surveillance_active ? "block" : "none";
      });
      // Observation page: keep the "Capture & Add" button in step with feed health,
      // so the operator isn't blocked by a stale server-rendered disabled state.
      document.querySelectorAll("[data-capture-btn]").forEach(function (el) {
        el.disabled = (s.feed_status !== "Connected");
      });
    } catch (e) { /* transient */ }
  }

  refreshLive();
  setInterval(refreshLive, 1500);
})();
