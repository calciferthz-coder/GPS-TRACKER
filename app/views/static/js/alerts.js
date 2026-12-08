/* GPS Tracker · página de alertas (con filtro por vehículo y por tipo) */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const list = $("alert-list"), empty = $("alert-empty"), ackAll = $("ack-all");
  const selVehicle = $("filter-vehicle"), selKind = $("filter-kind");

  const query = new URLSearchParams(location.search);
  const state = { status: "pending", vehicle: query.get("vehicle") || "", kind: query.get("kind") || "" };
  let names = {};   // id -> nombre del vehículo

  const path = {
    exit: "M9 4H5v16h4M16 8l4 4-4 4M20 12H8",
    enter: "M15 4h4v16h-4M11 8l4 4-4 4M15 12H4",
    dwell: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2",
  };
  const label = { exit: "Salida de zona", enter: "Entrada a zona", dwell: "Permanencia larga" };
  const fmt = new Intl.DateTimeFormat("es-PE", { dateStyle: "medium", timeStyle: "short" });

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const who = (id) => names[id] || id;

  function ago(date) {
    const s = Math.max(0, (Date.now() - date.getTime()) / 1000);
    if (s < 60) return "hace un momento";
    if (s < 3600) return `hace ${Math.floor(s / 60)} min`;
    if (s < 86400) return `hace ${Math.floor(s / 3600)} h`;
    return `hace ${Math.floor(s / 86400)} d`;
  }

  async function api(url, options = {}) {
    const r = await fetch(url, { credentials: "same-origin", ...options });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.status === 204 ? null : r.json();
  }

  function syncUrl() {
    const p = new URLSearchParams();
    if (state.vehicle) p.set("vehicle", state.vehicle);
    if (state.kind) p.set("kind", state.kind);
    history.replaceState(null, "", p.toString() ? `?${p}` : location.pathname);
  }

  /* Lista de vehículos del filtro, con cuántas alertas pendientes tiene cada uno. */
  async function loadFilters() {
    try {
      const [vehicles, summary] = await Promise.all([api("/api/vehicles"), api("/api/alerts/summary")]);
      names = Object.fromEntries(vehicles.map((v) => [v.id, v.name]));
      const counts = summary.by_vehicle || {};

      const options = [new Option(`Todos los vehículos${summary.pending ? ` (${summary.pending} pendientes)` : ""}`, "")];
      const ids = vehicles.map((v) => v.id);
      if (state.vehicle && !ids.includes(state.vehicle)) ids.push(state.vehicle);   // vehículo ya inactivo
      ids.forEach((id) => {
        const n = counts[id] || 0;
        options.push(new Option(`${who(id)} · ${id}${n ? ` (${n} pendientes)` : ""}`, id));
      });
      selVehicle.replaceChildren(...options);
      selVehicle.value = state.vehicle;

      $("retention-note").textContent = summary.retention_days > 0
        ? `Las alertas se conservan ${summary.retention_days} días y después se eliminan automáticamente.`
        : "Las alertas se conservan sin límite de tiempo.";
    } catch { /* se reintenta en el siguiente ciclo */ }
  }

  function card(a) {
    const when = new Date(a.occurred_at);
    const li = el("article", `alert-card sev-${a.severity}${a.acknowledged_at ? " seen" : ""}`);

    const icon = el("div", "a-icon");
    icon.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path[a.kind]}"/></svg>`;

    li.append(icon,
      el("p", "a-msg", a.message),
      el("div", "a-time", `${ago(when)} · ${fmt.format(when)}`),
      el("div", "a-meta", `${label[a.kind]} · ${a.vehicle_name || who(a.vehicle_id)}`));

    if (!a.acknowledged_at) {
      const actions = el("div", "a-actions");
      const btn = el("button", "btn btn-sm", "Marcar como vista");
      btn.type = "button";
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          await api(`/api/alerts/${a.id}/ack`, { method: "POST" });
          document.dispatchEvent(new CustomEvent("alerts:changed"));
        } catch { btn.disabled = false; }
      });
      actions.append(btn);
      li.append(actions);
    }
    return li;
  }

  function paintHeader(pending) {
    const name = state.vehicle ? who(state.vehicle) : "";
    $("page-title").textContent = name ? `Alertas de ${name}` : "Alertas";
    ackAll.textContent = name ? `Marcar las de ${name} como vistas` : "Marcar todas como vistas";
    ackAll.hidden = pending === 0;
    document.title = `${pending ? `(${pending}) ` : ""}${name ? `Alertas de ${name}` : "Alertas"} | GPS Tracker`;
  }

  async function load() {
    const p = new URLSearchParams({ status: state.status, limit: "200" });
    if (state.vehicle) p.set("vehicle_id", state.vehicle);
    if (state.kind) p.set("kind", state.kind);
    try {
      const items = await api(`/api/alerts?${p}`);
      list.replaceChildren(...items.map(card));
      empty.hidden = items.length > 0;
      const filtered = state.vehicle || state.kind;
      $("empty-title").textContent = state.status === "pending"
        ? (filtered ? "No hay alertas pendientes con este filtro" : "No hay alertas pendientes")
        : (filtered ? "No hay alertas registradas con este filtro" : "Aún no hay alertas registradas");
      paintHeader(items.filter((a) => !a.acknowledged_at).length);
    } catch {
      list.replaceChildren(el("p", "empty", "No se pudieron cargar las alertas. Reintentando…"));
    }
  }

  const refresh = () => Promise.all([loadFilters(), load()]);

  selVehicle.addEventListener("change", () => { state.vehicle = selVehicle.value; syncUrl(); load(); });
  selKind.addEventListener("change", () => { state.kind = selKind.value; syncUrl(); load(); });

  document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => {
    state.status = tab.dataset.status;
    document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-pressed", String(t === tab)));
    load();
  }));

  ackAll.addEventListener("click", async () => {
    ackAll.disabled = true;
    try {
      const q = state.vehicle ? `?vehicle_id=${encodeURIComponent(state.vehicle)}` : "";
      await api(`/api/alerts/ack-all${q}`, { method: "POST" });
      document.dispatchEvent(new CustomEvent("alerts:changed"));
    } finally { ackAll.disabled = false; }
  });

  document.addEventListener("alerts:changed", refresh);
  setInterval(refresh, 20000);
  selKind.value = state.kind;
  refresh();
})();
