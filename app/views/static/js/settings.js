(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  let adminKey = "";

  async function api(path, options = {}) {
    const headers = { "X-Admin-Key": adminKey, ...(options.headers || {}) };
    if (options.body) headers["Content-Type"] = "application/json";
    const response = await fetch(path, { ...options, headers, credentials: "same-origin" });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
    return data;
  }

  function showStatus(id, message, isError = false) {
    const node = $(id);
    node.textContent = message;
    node.style.color = isError ? "#d92d20" : "";
  }

  function readConfigForm() {
    return {
      enabled: $("enabled").checked,
      retention_days: Number($("retention-days").value),
      interval_days: Number($("interval-days").value),
      run_hour: Number($("run-hour").value),
      run_minute: Number($("run-minute").value),
    };
  }

  function displayConfig(data) {
    $("enabled").checked = data.enabled;
    $("retention-days").value = data.retention_days;
    $("interval-days").value = data.interval_days;
    $("run-hour").value = data.run_hour;
    $("run-minute").value = data.run_minute;
    $("next-run").textContent = data.next_run_at
      ? `Próxima ejecución: ${new Date(data.next_run_at).toLocaleString()}`
      : "No hay una ejecución automática programada.";
  }

  async function loadConfig() {
    const data = await api("/api/admin/maintenance/config");
    displayConfig(data);
  }

  async function loadRuns() {
    const rows = await api("/api/admin/maintenance/runs?limit=50");
    const body = $("runs-body");
    body.replaceChildren();
    if (!rows.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 5; td.textContent = "Todavía no hay ejecuciones.";
      tr.appendChild(td); body.appendChild(tr); return;
    }
    for (const run of rows) {
      const tr = document.createElement("tr");
      const values = [
        run.started_at ? new Date(run.started_at).toLocaleString() : "—",
        run.trigger, run.status, String(run.deleted_count), run.message || "—"
      ];
      for (const value of values) {
        const td = document.createElement("td");
        td.textContent = value;
        tr.appendChild(td);
      }
      body.appendChild(tr);
    }
  }

  $("connect-btn").addEventListener("click", async () => {
    adminKey = $("admin-key").value.trim();
    if (!adminKey) { showStatus("connection-status", "Introduce la clave administrativa.", true); return; }
    try {
      await loadConfig();
      await loadRuns();
      showStatus("connection-status", "Conexión administrativa correcta.");
    } catch (err) {
      adminKey = "";
      showStatus("connection-status", err.message, true);
    }
  });

  $("config-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const data = await api("/api/admin/maintenance/config", {
        method: "PUT", body: JSON.stringify(readConfigForm())
      });
      displayConfig(data);
      showStatus("result", "Configuración guardada correctamente.");
    } catch (err) { showStatus("result", err.message, true); }
  });

  $("preview-btn").addEventListener("click", async () => {
    try {
      const days = Number($("retention-days").value);
      const data = await api(`/api/admin/maintenance/preview?retention_days=${days}`);
      showStatus("result",
        `Se eliminarían ${data.removable_records} registros anteriores a ${new Date(data.cutoff_at).toLocaleString()}. La última posición de cada vehículo se conservará.`);
    } catch (err) { showStatus("result", err.message, true); }
  });

  $("run-btn").addEventListener("click", async () => {
      const days = Number($("retention-days").value);

      if (!Number.isInteger(days) || days < 1 || days > 3650) {
          showStatus("result", "Los días de conservación deben estar entre 1 y 3650.", true);
          return;
      }

      const confirmed = window.confirm(
          `¿Ejecutar la limpieza utilizando ${days} días de conservación?\n\n` +
          "Se eliminarán los registros históricos anteriores a ese periodo, " +
          "conservando la última posición de cada vehículo.\n\n" +
          "Esta operación no modificará la configuración guardada."
      );

      if (!confirmed) return;

      try {
          const data = await api(
              `/api/admin/maintenance/run?retention_days=${days}`,
              { method: "POST" }
          );

          showStatus(
              "result",
              `Limpieza completada. Registros eliminados: ${data.deleted_count}.`
          );

          await loadRuns();

      } catch (err) {
          showStatus("result", err.message, true);
      }
  });

  $("refresh-runs").addEventListener("click", async () => {
    try { await loadRuns(); showStatus("result", "Historial actualizado."); }
    catch (err) { showStatus("result", err.message, true); }
  });
})();
