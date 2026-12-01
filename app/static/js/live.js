// CRISP — live screen overlay updates (face count, feed label, rec indicator).
(function () {
  "use strict";

  const cameraButton = document.querySelector("[data-browser-camera]");
  if (cameraButton) {
    const message = document.querySelector("[data-camera-message]");
    const video = document.createElement("video");
    video.muted = true;
    video.playsInline = true;
    const canvas = document.createElement("canvas");
    const context = canvas.getContext("2d");
    let capture;
    let captureId;

    function stopCamera() {
      if (!capture) return;
      capture.abort();
      capture = null;
      video.srcObject?.getTracks().forEach(track => track.stop());
      video.srcObject = null;
      cameraButton.textContent = "Enable browser webcam";
    }

    cameraButton.addEventListener("click", async function () {
      if (capture) {
        stopCamera();
        message.textContent = "Device camera stopped.";
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia) {
        message.textContent = "Open CRISP on localhost or over HTTPS to use your device camera.";
        return;
      }
      const controller = new AbortController();
      capture = controller;
      captureId ||= crypto.randomUUID();
      cameraButton.textContent = "Stop browser webcam";
      message.textContent = "";
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: false, video: { width: { ideal: 640 }, height: { ideal: 480 } },
        });
        if (controller.signal.aborted) {
          stream.getTracks().forEach(track => track.stop());
          return;
        }
        video.srcObject = stream;
        await video.play();
        while (!controller.signal.aborted) {
          if (stream.getVideoTracks()[0].readyState === "ended") throw new Error("Device camera disconnected.");
          const scale = Math.min(1, 640 / Math.max(video.videoWidth, video.videoHeight));
          canvas.width = Math.round(video.videoWidth * scale);
          canvas.height = Math.round(video.videoHeight * scale);
          context.drawImage(video, 0, 0, canvas.width, canvas.height);
          const frame = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.8));
          if (!frame) throw new Error("Could not capture a camera frame.");
          const response = await fetch("/api/live/browser-camera/" + captureId, {
            method: "POST", body: frame, signal: controller.signal,
          });
          if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || "Could not send the camera frame.");
          }
          await new Promise(resolve => setTimeout(resolve, 125));
        }
      } catch (error) {
        if (capture === controller) {
          stopCamera();
          message.textContent = error.message || "Could not start the device camera.";
        }
      }
    });
    window.addEventListener("pagehide", stopCamera);
  }

  async function refreshLive() {
    try {
      const res = await fetch("/api/live/status", { headers: { "X-Requested-With": "fetch" } });
      if (!res.ok) return;
      const s = await res.json();
      const sources = { device: "Device camera", ip: "IP webcam", browser: "Browser webcam" };
      document.querySelectorAll("[data-camera-source]").forEach(function (el) {
        el.textContent = sources[s.camera_source] || "Waiting for camera";
      });
      if (cameraButton) {
        cameraButton.disabled = s.camera_source === "device" || s.camera_source === "ip";
      }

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
