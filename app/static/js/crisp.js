// CRISP — shared client utilities.
(function () {
  "use strict";

  window.CRISP = window.CRISP || {};

  // POST helper returning parsed JSON (no <form> needed).
  window.CRISP.postJSON = async function (url) {
    const res = await fetch(url, { method: "POST", headers: { "X-Requested-With": "fetch" } });
    let body = null;
    try { body = await res.json(); } catch (e) { body = null; }
    return { ok: res.ok, status: res.status, body: body };
  };

  // Map a feed status string to a dot class.
  function dotClass(status) {
    if (status === "Connected") return "dot live";
    if (status === "Reconnecting") return "dot warn";
    return "dot down";
  }

  // Keep the operations bar (feed health, session, surveillance) current everywhere.
  async function refreshOpsBar() {
    try {
      const res = await fetch("/api/live/status", { headers: { "X-Requested-With": "fetch" } });
      if (!res.ok) return;
      const s = await res.json();

      document.querySelectorAll("[data-feed-status]").forEach(function (el) { el.textContent = s.feed_status; });
      document.querySelectorAll("#ops-feed .dot").forEach(function (el) { el.className = dotClass(s.feed_status); });

      document.querySelectorAll("[data-surv]").forEach(function (el) {
        el.textContent = s.surveillance_active ? "ON" : "off";
        el.style.color = s.surveillance_active ? "var(--ok)" : "var(--faint)";
      });

      document.querySelectorAll("[data-session-name]").forEach(function (el) {
        if (s.active_session_id) { el.textContent = "#" + s.active_session_id; el.style.color = ""; }
        else { el.textContent = "none active"; el.style.color = "var(--faint)"; }
      });

      // expose for other modules
      window.CRISP.status = s;
    } catch (e) { /* transient */ }
  }

  if (document.querySelector(".ops-bar")) {
    refreshOpsBar();
    setInterval(refreshOpsBar, 3000);
  }
})();
