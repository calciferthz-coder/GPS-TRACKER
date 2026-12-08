/* Barra de navegación: muestra cuántas alertas están pendientes (en todas las páginas). */
(() => {
  "use strict";
  const badge = document.getElementById("alert-badge");
  if (!badge) return;

  async function refresh() {
    try {
      const r = await fetch("/api/alerts/summary", { credentials: "same-origin" });
      if (!r.ok) return;
      const { pending } = await r.json();
      badge.textContent = pending > 99 ? "99+" : String(pending);
      badge.hidden = !pending;
      badge.parentElement.setAttribute("aria-label", pending ? `Alertas, ${pending} pendientes` : "Alertas");
    } catch { /* sin red: se reintenta en el siguiente ciclo */ }
  }

  refresh();
  setInterval(refresh, 30000);
  document.addEventListener("alerts:changed", refresh);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
})();
