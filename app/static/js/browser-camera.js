(function () {
  "use strict";
  const cameraButton = document.querySelector("[data-browser-camera]");
  if (cameraButton) {
    const message = document.querySelector("[data-camera-message]");
    const video = document.querySelector("[data-camera-preview]");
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
        message.textContent = "Browser webcam stopped.";
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia) {
        message.textContent = "Open CRISP on localhost or over HTTPS to use your device camera.";
        return;
      }
      const controller = new AbortController();
      capture = controller;
      cameraButton.textContent = "Cancel webcam setup";
      message.textContent = "Waiting for camera permission. Check your browser’s address bar.";
      try {
        captureId ||= crypto.randomUUID();
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: false, video: { width: { ideal: 640 }, height: { ideal: 480 } },
        });
        if (controller.signal.aborted) {
          stream.getTracks().forEach(track => track.stop());
          return;
        }
        message.textContent = "Camera access granted. Connecting to CRISP…";
        video.srcObject = stream;
        await video.play();
        let connected = false;
        while (!controller.signal.aborted) {
          if (stream.getVideoTracks()[0].readyState === "ended") throw new Error("Device camera disconnected.");
          const scale = Math.min(1, 640 / Math.max(video.videoWidth, video.videoHeight));
          canvas.width = Math.round(video.videoWidth * scale);
          canvas.height = Math.round(video.videoHeight * scale);
          context.drawImage(video, 0, 0, canvas.width, canvas.height);
          const frame = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.8));
          if (controller.signal.aborted) break;
          if (!frame) throw new Error("Could not capture a camera frame.");
          const response = await fetch("/api/live/browser-camera/" + captureId, {
            method: "POST", body: frame, signal: controller.signal,
          });
          if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || "Could not send the camera frame.");
          }
          if (!connected && !controller.signal.aborted) {
            connected = true;
            cameraButton.textContent = "Stop browser webcam";
            message.textContent = "Browser webcam is live.";
          }
          await new Promise(resolve => setTimeout(resolve, 125));
        }
      } catch (error) {
        if (capture === controller) {
          stopCamera();
          const cameraErrors = {
            NotAllowedError: "Camera permission was denied. Allow camera access in this site’s browser settings, then try again.",
            NotFoundError: "No webcam was found on this device.",
            NotReadableError: "The webcam could not be opened. Close other apps using it and try again.",
          };
          message.textContent = cameraErrors[error.name] || error.message || "Could not start the browser webcam.";
        }
      }
    });
    window.addEventListener("pagehide", stopCamera);
  }

})();
