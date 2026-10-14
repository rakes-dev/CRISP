// CRISP — verification popup + alert lifecycle actions.
(function () {
  "use strict";

  const postJSON = (window.CRISP && window.CRISP.postJSON) || async function (url) {
    const res = await fetch(url, { method: "POST" });
    return { ok: res.ok, status: res.status, body: await res.json().catch(() => null) };
  };

  const modal = document.getElementById("verify-modal");

  // ---- Verification popup -------------------------------------------------
  if (modal) {
    const el = {
      type: modal.querySelector("[data-v-type]"),
      reference: modal.querySelector("[data-v-reference]"),
      snapshot: modal.querySelector("[data-v-snapshot]"),
      name: modal.querySelector("[data-v-name]"),
      confidence: modal.querySelector("[data-v-confidence]"),
      confirm: modal.querySelector("[data-v-confirm]"),
      dismiss: modal.querySelector("[data-v-dismiss]"),
      handledWrap: modal.querySelector("[data-v-handled-wrap]"),
      handled: modal.querySelector("[data-v-handled]"),
      queue: modal.querySelector("[data-v-queue]"),
    };

    let current = null;          // alert currently displayed
    let busy = false;            // an action is in flight
    const dismissedLocally = new Set();
    const PLACEHOLDER = "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='120' height='160'><rect width='120' height='160' fill='%231E2C3C'/><text x='60' y='84' fill='%235d6f84' font-size='11' text-anchor='middle' font-family='monospace'>no image</text></svg>";

    function confidenceClass(v) {
      if (v >= 0.7) return "confidence high";
      if (v >= 0.6) return "confidence mid";
      return "confidence low";
    }

    function show(alert, queueCount) {
      current = alert;
      el.type.textContent = alert.match_type;
      el.reference.src = alert.reference_image || PLACEHOLDER;
      el.snapshot.src = alert.snapshot || PLACEHOLDER;
      el.name.textContent = alert.source_name;
      el.confidence.textContent = (alert.confidence * 100).toFixed(1) + "%";
      el.confidence.className = confidenceClass(alert.confidence);
      el.handledWrap.style.display = "none";
      el.confirm.disabled = false;
      el.dismiss.disabled = false;
      el.queue.textContent = queueCount > 1 ? (queueCount - 1) + " pending verification": "";
      modal.classList.add("show");
    }

    function hide() {
      modal.classList.remove("show");
      current = null;
    }

    async function poll() {
      if (busy || current) return; // don't interrupt an open verification
      try {
        const res = await fetch("/api/alerts/pending", { headers: { "X-Requested-With": "fetch" } });
        if (!res.ok) return;
        const data = await res.json();
        const queue = (data.alerts || []).filter(a => !dismissedLocally.has(a.alert_id));
        if (queue.length > 0) show(queue[0], queue.length);
      } catch (e) { /* transient */ }
    }

    el.confirm.addEventListener("click", async function () {
      if (!current || busy) return;
      busy = true; el.confirm.disabled = true; el.dismiss.disabled = true;
      const r = await postJSON("/api/alerts/" + current.alert_id + "/confirm");
      busy = false;
      if (r.ok) {
        // Watchlist matches can then be marked Handled for the session.
        if (current.match_type === "Watchlist" && current.session_id) {
          el.handledWrap.style.display = "block";
        } else {
          dismissedLocally.add(current.alert_id);
          hide();
        }
      } else { el.confirm.disabled = false; el.dismiss.disabled = false; }
    });

    el.dismiss.addEventListener("click", async function () {
      if (!current || busy) return;
      busy = true; el.confirm.disabled = true; el.dismiss.disabled = true;
      const id = current.alert_id;
      const r = await postJSON("/api/alerts/" + id + "/dismiss");
      busy = false;
      if (r.ok) { dismissedLocally.add(id); hide(); }
      else { el.confirm.disabled = false; el.dismiss.disabled = false; }
    });

    el.handled.addEventListener("click", async function () {
      if (!current || busy) return;
      busy = true; el.handled.disabled = true;
      const id = current.alert_id;
      await postJSON("/api/alerts/" + id + "/handled");
      busy = false; el.handled.disabled = false;
      dismissedLocally.add(id);
      hide();
    });

    poll();
    setInterval(poll, 2500);
  }

  // ---- Alerts page table actions -----------------------------------------
  // Feature-detect the alerts table rather than relying on a global flag that is set
  // by a later inline <script>: this handler binds reliably regardless of script order.
  if (document.getElementById("alerts-table")) {
    document.addEventListener("click", async function (ev) {
      const btn = ev.target.closest("[data-action][data-alert-id]");
      if (!btn) return;
      const action = btn.getAttribute("data-action");
      const id = btn.getAttribute("data-alert-id");
      btn.disabled = true;
      const r = await postJSON("/api/alerts/" + id + "/" + action);
      if (r.ok) {
        window.location.reload();
      } else {
        btn.disabled = false;
        const msg = r.body && r.body.error ? r.body.error : "Action failed";
        alert(msg);
      }
    });
  }
})();
