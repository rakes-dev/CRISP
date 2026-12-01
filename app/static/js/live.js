// CRISP — live screen overlay updates (face count, feed label, rec indicator).
(function () {
  "use strict";

  const cameraButton = document.querySelector("[data-browser-camera]");
  const sourceLabels = { device: "Device camera", ip: "IP webcam", browser: "Browser webcam" };
  let activeSource;
  if (cameraButton) {
    const message = document.querySelector("[data-camera-message]");
    cameraButton.addEventListener("click", function () {
      if (activeSource === "device" || activeSource === "ip") {
        message.textContent = sourceLabels[activeSource] + " is active. The browser webcam is available when that feed drops.";
        return;
      }
      const cameraWindow = window.open("", "crisp-browser-camera", "popup,width=480,height=430");
      if (!cameraWindow) {
        message.textContent = "Allow pop-ups for CRISP, then click again to open the webcam controls.";
        return;
      }
      if (cameraWindow.location.href === "about:blank") {
        cameraWindow.location.replace("/live/browser-camera");
      }
      cameraWindow.focus();
      message.textContent = "Start the webcam in the camera window and keep it open while you navigate CRISP.";
    });
  }

  async function refreshLive() {
    try {
      const res = await fetch("/api/live/status", { headers: { "X-Requested-With": "fetch" } });
      if (!res.ok) return;
      const s = await res.json();
      activeSource = s.camera_source;
      document.querySelectorAll("[data-camera-source]").forEach(function (el) {
        el.textContent = sourceLabels[activeSource] || "Waiting for camera";
      });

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
