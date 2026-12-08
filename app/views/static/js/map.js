/* ============================================================
   VISTA del mapa en tiempo real.

   Funciones:
   1. Carga el estado actual de la flota.
   2. Consulta las estelas recientes.
   3. Actualiza marcadores mediante WebSocket.
   4. Refresca el estado de conexión.
   5. Permite cambiar el nombre de vehículos (PATCH).
   6. Centra el mapa automáticamente en la flota.
   7. Doble clic en la lista para localizar un vehículo.
   ============================================================ */

(() => {
  "use strict";

  const cfg = JSON.parse(
    document.getElementById("client-config").textContent
  );

  const $ = (id) => document.getElementById(id);

  const els = {
    list: $("vehicle-list"),
    empty: $("empty"),
    summary: $("summary"),
    conn: $("conn"),
    follow: $("follow"),
    geofences: $("geofences"),
    trails: $("trails"),
    search: $("search"),
    noResults: $("no-results"),
  };

  const state = {
    vehicles: new Map(),
    selectedId: null,
    fitted: false,
    userInteracted: false,
    reconnectDelay: 1000,
    hasConnectedOnce: false,
    filter: "all",
    query: "",
    alertCounts: {},
    wsPathIdx: 0,
  };

  // La clave se conserva únicamente en memoria mientras
  // esta página permanezca abierta.
  let adminKey = "";

  // ----------------------------------------------------------
  // MAPA BASE
  // ----------------------------------------------------------

  const map = L.map("map").setView(cfg.center, cfg.zoom);

  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);

  // Capa para las geocercas. Permanece oculta hasta que
  // el usuario active "Mostrar geocercas".
  const geofenceLayer = L.layerGroup();

  // Detectar si el usuario comienza a explorar manualmente.
  const mapContainer = map.getContainer();

  map.on("dragstart", () => {
    state.userInteracted = true;
  });

  mapContainer.addEventListener("wheel", () => {
    state.userInteracted = true;
  }, { passive: true });

  mapContainer.addEventListener("pointerdown", () => {
    state.userInteracted = true;
  });

  // ----------------------------------------------------------
  // GEOCERCAS: SOLO VISUALIZACIÓN EN TIEMPO REAL
  // La administración se realiza en /geocercas.
  // ----------------------------------------------------------
  let allGeofences = [];
  let allGroups = [];

  function haversineMeters(lat1, lon1, lat2, lon2) {
    const R = 6371000;
    const toRad = (d) => (d * Math.PI) / 180;
    const dLat = toRad(lat2 - lat1);
    const dLon = toRad(lon2 - lon1);
    const a = Math.sin(dLat / 2) ** 2 +
      Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
    return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function geofencesForVehicle(vehicleId) {
    return allGeofences.filter((g) => g.active &&
      (g.scope === "all" || (Array.isArray(g.vehicle_ids) && g.vehicle_ids.includes(vehicleId))));
  }

  function activeZonesContainingVehicle(vehicleId, lat, lon) {
    return geofencesForVehicle(vehicleId).filter((g) =>
      haversineMeters(lat, lon, g.lat, g.lon) <= g.radius_m);
  }

  function renderGeofenceOverlay() {
    geofenceLayer.clearLayers();
    allGeofences.filter((g) => g.active && GeoVisibility.isVisible(g)).forEach((g) => {
      const color = g.color || "#16a34a";
      L.circle([g.lat, g.lon], {
        radius: g.radius_m, color, weight: 2, opacity: 0.85,
        fillColor: color, fillOpacity: 0.10,
      }).bindTooltip(g.name).addTo(geofenceLayer);
    });
  }

  /* ---------- Panel «Geocercas en el mapa»: mostrar u ocultar zonas sueltas o grupos enteros ---------- */
  const gpPanel = $("geo-panel"), gpBody = $("gp-body"), gpToggle = $("geo-panel-toggle");
  const gpOpen = new Set();   // grupos desplegados (se conservan al redibujar)

  function geoSections() {
    const known = new Set(allGroups.map((g) => g.id));
    const sections = allGroups.map((g) => ({ id: g.id, name: g.name, color: g.color, zones: allGeofences.filter((z) => z.group_id === g.id) }));
    const loose = allGeofences.filter((z) => z.group_id == null || !known.has(z.group_id));
    if (loose.length) sections.push({ id: null, name: "Sin grupo", color: "#8a93a3", zones: loose });
    return sections.filter((s) => s.zones.length);
  }

  /* Si se muestra algo y la capa «Geocercas» estaba apagada, se enciende sola. */
  function ensureLayerOn() {
    if (!els.geofences.checked) {
      els.geofences.checked = true;
      els.geofences.dispatchEvent(new Event("change"));
    }
  }

  function renderGeoPanel() {
    gpBody.replaceChildren();
    const sections = geoSections();
    if (!sections.length) {
      gpBody.append(el("p", "gp-empty", "Aún no hay geocercas activas."));
      return;
    }
    sections.forEach((s) => {
      const key = String(s.id);
      const ids = s.zones.map((z) => z.id);
      const state = GeoVisibility.groupState(s.id, ids);

      const det = el("details", "gp-group");
      det.open = gpOpen.has(key);
      det.addEventListener("toggle", () => (det.open ? gpOpen.add(key) : gpOpen.delete(key)));

      const sum = el("summary");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = state !== "none";
      cb.indeterminate = state === "some";
      cb.setAttribute("aria-label", `Mostrar ${s.name}`);
      cb.addEventListener("click", (e) => e.stopPropagation());
      cb.addEventListener("change", () => {
        if (s.id == null) GeoVisibility.setZones(ids, cb.checked);
        else GeoVisibility.setGroup(s.id, cb.checked, ids);
        if (cb.checked) ensureLayerOn();
      });
      const dot = el("span", "gp-dot"); dot.style.background = s.color;
      sum.append(cb, dot, el("span", "gp-name", s.name), el("span", "gp-count", String(s.zones.length)));
      det.append(sum);

      s.zones.forEach((z) => {
        const row = el("label", "gp-zone");
        const zc = document.createElement("input");
        zc.type = "checkbox";
        zc.checked = GeoVisibility.isVisible(z);
        zc.addEventListener("change", () => {
          const siblings = s.zones.filter((o) => o.id !== z.id).map((o) => o.id);
          GeoVisibility.setZoneVisible(z, zc.checked, siblings);
          if (zc.checked) ensureLayerOn();
        });
        const zdot = el("span", "gp-dot"); zdot.style.background = z.color || "#16a34a";
        row.append(zc, zdot, el("span", "gp-name", z.name));
        det.append(row);
      });
      gpBody.append(det);
    });
  }

  function setGeoPanel(open) {
    gpPanel.hidden = !open;
    gpToggle.setAttribute("aria-expanded", String(open));
  }
  gpToggle.addEventListener("click", () => setGeoPanel(gpPanel.hidden));
  document.addEventListener("click", (e) => {
    if (!gpPanel.hidden && !gpPanel.contains(e.target) && !gpToggle.contains(e.target)) setGeoPanel(false);
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !gpPanel.hidden) { setGeoPanel(false); gpToggle.focus(); } });
  $("gp-show-all").addEventListener("click", () => { GeoVisibility.showAll(); ensureLayerOn(); });
  $("gp-hide-all").addEventListener("click", () => GeoVisibility.hideAll(allGeofences.map((g) => g.id), allGroups.map((g) => g.id)));
  document.addEventListener("geo:visibility", () => { renderGeofenceOverlay(); renderGeoPanel(); });

  async function loadGeofences() {
    try {
      [allGeofences, allGroups] = await Promise.all([
        getJSON("/api/geofences?only_active=true"),
        getJSON("/api/geofence-groups").catch(() => []),   // servidor sin grupos: todo «sin grupo»
      ]);
      renderGeofenceOverlay();
      renderGeoPanel();
      refreshAll();
    } catch (error) {
      console.error("No se pudieron cargar las geocercas:", error);
    }
  }

  // ----------------------------------------------------------
  // UTILIDADES
  // ----------------------------------------------------------

  function colorFor(id) {
    let h = 0;
    for (const ch of id) {
      h = (h * 31 + ch.charCodeAt(0)) >>> 0;
    }
    return `hsl(${(h % 360)} 68% 42%)`;
  }

  function fmtAge(seconds) {
    if (seconds < 5) return "ahora";
    if (seconds < 60) return `hace ${Math.floor(seconds)} s`;
    if (seconds < 3600) return `hace ${Math.floor(seconds / 60)} min`;
    if (seconds < 86400) return `hace ${Math.floor(seconds / 3600)} h`;
    return `hace ${Math.floor(seconds / 86400)} d`;
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function validPosition(pos) {
    return pos &&
      Number.isFinite(Number(pos.lat)) &&
      Number.isFinite(Number(pos.lon)) &&
      Number(pos.lat) >= -90 &&
      Number(pos.lat) <= 90 &&
      Number(pos.lon) >= -180 &&
      Number(pos.lon) <= 180;
  }

  function markerIcon(entry) {
    const pin = el(
      "div",
      `pin ${entry.online ? "online" : "offline"}${
        entry.id === state.selectedId ? " selected" : ""
      }`
    );

    pin.style.setProperty("--c", entry.color);
    pin.appendChild(el("span", "pin-label", entry.item.vehicle.name));

    return L.divIcon({
      className: "",
      html: pin.outerHTML,
      iconSize: [18, 18],
      iconAnchor: [9, 9],
    });
  }

  // ----------------------------------------------------------
  // CAMBIAR NOMBRE DEL VEHÍCULO
  // ----------------------------------------------------------

  const dlg = $("rename-dialog");
  const SVG_EDIT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4"/></svg>';

  const WS_PATHS = ["/ws/fleet", "/api/realtime"];
  const SVG_BELL = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 17V11a6 6 0 0 1 12 0v6l1.5 2h-15L6 17zM10 21h4"/></svg>';

  /* Alertas pendientes por vehículo (numerito en la campana de cada fila). */
  async function loadAlertCounts() {
    try {
      const r = await fetch("/api/alerts/summary", { credentials: "same-origin" });
      if (!r.ok) return;
      state.alertCounts = (await r.json()).by_vehicle || {};
      paintAlertCounts();
    } catch { /* se reintenta en el siguiente ciclo */ }
  }

  function paintAlertCounts() {
    for (const [id, entry] of state.vehicles) {
      const n = state.alertCounts[id] || 0;
      entry.dom.badge.textContent = n > 99 ? "99+" : String(n);
      entry.dom.badge.hidden = !n;
      entry.dom.bell.title = n ? `Ver alertas de este vehículo (${n} pendientes)` : "Ver alertas de este vehículo";
    }
  }

  function toast(msg, kind = "", ms = 4000) {
    const t = el("div", `toast ${kind}`, msg);
    $("toasts").appendChild(t);
    setTimeout(() => t.remove(), ms);
  }

  function renameVehicle(id) {
    const entry = state.vehicles.get(id);
    if (!entry) return;
    $("rename-title").textContent = `Renombrar ${entry.item.vehicle.plate || id}`;
    $("rename-name").value = entry.item.vehicle.name;
    $("rename-key").value = adminKey;
    $("rename-error").textContent = "";
    dlg.dataset.id = id;
    dlg.showModal();
    $("rename-name").select();
  }

  $("rename-cancel").addEventListener("click", () => dlg.close());

  $("rename-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const id = dlg.dataset.id;
    const entry = state.vehicles.get(id);
    const name = $("rename-name").value.trim();
    const key = $("rename-key").value.trim();
    const err = $("rename-error");
    if (!entry) return dlg.close();
    if (!name) { err.textContent = "Escribe un nombre para el vehículo."; return; }
    if (!key) { err.textContent = "Introduce la clave de administrador."; return; }
    if (name === entry.item.vehicle.name) return dlg.close();

    const save = $("rename-save");
    save.disabled = true;
    try {
      const response = await fetch(`/api/vehicles/${encodeURIComponent(id)}`, {
        method: "PATCH",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-Admin-Key": key },
        body: JSON.stringify({ name }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = Array.isArray(data.detail) ? data.detail.map((i) => i.msg).join(", ") : data.detail;
        if (response.status === 401 || response.status === 403) {
          adminKey = "";
          throw new Error("La clave de administrador no es correcta.");
        }
        throw new Error(detail || `Error HTTP ${response.status}`);
      }
      adminKey = key;
      entry.item.vehicle.name = data.name;
      refreshEntry(entry);
      dlg.close();
      toast(`Nombre guardado: ${data.name}`, "ok");
    } catch (error) {
      err.textContent = error.message;
    } finally {
      save.disabled = false;
    }
  });

  // ----------------------------------------------------------
  // DATOS -> ENTRADAS
  // ----------------------------------------------------------

  function upsert(item) {
    const id = item.vehicle.id;
    let entry = state.vehicles.get(id);

    if (!entry) {
      entry = {
        id,
        item,
        color: colorFor(id),
        online: false,
        lastSeen: null,
        marker: null,
        trail: L.polyline([], {
          color: colorFor(id),
          weight: 4,
          opacity: 0.75,
        }),
        points: [],
        dom: buildListItem(id),
      };

      state.vehicles.set(id, entry);

      if (els.trails.checked) {
        entry.trail.addTo(map);
      }
    }

    entry.item = item;
    const pos = item.position;

    if (validPosition(pos)) {
      entry.lastSeen = Date.now() - (item.seconds_since_update || 0) * 1000;
      const ll = [Number(pos.lat), Number(pos.lon)];

      if (!entry.marker) {
        entry.marker = L.marker(ll, {
          icon: markerIcon(entry),
          keyboard: false,
        })
          .on("click", () => select(id, true))
          .addTo(map);
      } else {
        entry.marker.setLatLng(ll);
      }

      pushTrailPoint(entry, ll);

      if (state.selectedId === id && els.follow.checked) {
        map.panTo(ll);
      }
    }

    refreshEntry(entry);
    toggleEmpty();

    return entry;
  }

  function pushTrailPoint(entry, ll) {
    const last = entry.points[entry.points.length - 1];
    if (last && last[0] === ll[0] && last[1] === ll[1]) return;

    entry.points.push(ll);
    if (entry.points.length > cfg.trailPoints) {
      entry.points.shift();
    }
    entry.trail.setLatLngs(entry.points);
  }

  // ----------------------------------------------------------
  // LISTA LATERAL
  // ----------------------------------------------------------

  function buildListItem(id) {
    const li = el("li", "vehicle offline");
    li.dataset.id = id;
    li.style.setProperty("--c", colorFor(id));

    const pick = el("button", "v-select");
    pick.type = "button";
    const dot = el("span", "dot");
    const title = el("div", "name");
    const name = el("span", "vehicle-name");
    const plate = el("span", "plate");
    title.append(name, plate);
    const speed = el("div", "speed");
    const meta = el("div", "meta");
    const seen = el("div", "seen");
    pick.append(dot, title, speed, meta, seen);

    const edit = el("button", "edit-name");
    edit.type = "button";
    edit.innerHTML = SVG_EDIT;
    edit.title = "Renombrar vehículo";
    edit.setAttribute("aria-label", `Renombrar ${id}`);
    edit.addEventListener("click", () => renameVehicle(id));

    const bell = el("a", "alerts-link");
    bell.href = `/alertas?vehicle=${encodeURIComponent(id)}`;
    bell.title = "Ver alertas de este vehículo";
    bell.setAttribute("aria-label", `Ver alertas de ${id}`);
    bell.innerHTML = SVG_BELL;
    const badge = el("span", "n");
    badge.hidden = true;
    bell.append(badge);

    const tools = el("div", "v-tools");
    tools.append(bell, edit);

    li.append(pick, tools);
    els.list.appendChild(li);
    return { li, name, plate, speed, meta, seen, edit, bell, badge };
  }

  function matches(entry) {
    if (state.filter === "online" && !entry.online) return false;
    if (state.filter === "offline" && entry.online) return false;
    const q = state.query;
    if (!q) return true;
    const v = entry.item.vehicle;
    return `${v.name} ${v.plate || ""} ${v.id}`.toLowerCase().includes(q);
  }

  function refreshEntry(entry) {
    const { item, dom } = entry;
    const pos = item.position;

    dom.name.textContent = item.vehicle.name;
    dom.plate.textContent = item.vehicle.plate || "";
    dom.plate.hidden = !item.vehicle.plate;
    dom.meta.className = "meta";

    if (!validPosition(pos)) {
      entry.online = false;
      dom.speed.textContent = "";
      dom.meta.textContent = "Aún sin posición GPS";
      dom.seen.textContent = "";
    } else {
      const ageS = (Date.now() - entry.lastSeen) / 1000;
      entry.online = ageS <= cfg.offlineAfterS;
      const moving = entry.online && pos.speed_kmh > 0;

      dom.speed.textContent = !entry.online ? "—" : moving ? `${Math.round(pos.speed_kmh)} km/h` : "0 km/h";

      dom.meta.textContent = !entry.online ? "Sin señal" : moving ? "En movimiento" : "Detenido";
      dom.meta.classList.add(!entry.online ? "status-off" : moving ? "status-moving" : "x");

      const zones = activeZonesContainingVehicle(entry.id, Number(pos.lat), Number(pos.lon));
      if (zones.length) {
        const pill = el("span", "geo-pill", zones.map((z) => z.name).join(", "));
        dom.meta.append(pill);
      }

      dom.seen.textContent = entry.online ? fmtAge(ageS) : `última vez ${fmtAge(ageS)}`;
      dom.seen.title = `Hora GPS: ${new Date(pos.recorded_at).toLocaleString()}`;
    }

    dom.li.classList.toggle("offline", !entry.online);
    dom.li.classList.toggle("selected", entry.id === state.selectedId);
    dom.li.hidden = !matches(entry);

    if (entry.marker) entry.marker.setIcon(markerIcon(entry));
  }

  function refreshAll() {
    let online = 0, visible = 0;
    for (const entry of state.vehicles.values()) {
      refreshEntry(entry);
      if (entry.online) online++;
      if (!entry.dom.li.hidden) visible++;
    }
    const total = state.vehicles.size;
    $("n-online").textContent = total ? online : "–";
    $("n-offline").textContent = total ? total - online : "–";
    $("n-total").textContent = total || "–";
    els.noResults.hidden = !(total > 0 && visible === 0);
    paintAlertCounts();
  }

  function toggleEmpty() {
    els.empty.hidden = state.vehicles.size > 0;
  }

  // ----------------------------------------------------------
  // SELECCIÓN Y LOCALIZACIÓN
  // ----------------------------------------------------------

  function setSheet(open) {
    document.body.dataset.sheet = open ? "open" : "peek";
    $("sheet-toggle").setAttribute("aria-expanded", String(open));
  }
  $("sheet-toggle").addEventListener("click", () => setSheet(document.body.dataset.sheet !== "open"));

  function select(id, centerMap = false) {
    state.selectedId = id;
    const entry = state.vehicles.get(id);
    if (!entry) return;

    if (centerMap) {
      if (entry.marker) {
        map.flyTo(entry.marker.getLatLng(), Math.max(map.getZoom(), 16), { duration: 0.8 });
        if (matchMedia("(max-width: 800px)").matches) setSheet(false);
      } else {
        toast(`${entry.item.vehicle.name} todavía no reporta una posición GPS.`, "warn");
      }
    }
    refreshAll();
  }

  els.list.addEventListener("click", (ev) => {
    const li = ev.target.closest(".vehicle");
    if (!li || !ev.target.closest(".v-select")) return;
    select(li.dataset.id, true);
  });

  els.search.addEventListener("input", () => {
    state.query = els.search.value.trim().toLowerCase();
    refreshAll();
  });

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      state.filter = tab.dataset.filter;
      document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-pressed", String(t === tab)));
      refreshAll();
    });
  });

  els.geofences.addEventListener("change", () => {
    if (els.geofences.checked) {
      geofenceLayer.addTo(map);
    } else {
      geofenceLayer.remove();
    }
  });

  els.trails.addEventListener("change", () => {
    for (const entry of state.vehicles.values()) {
      if (els.trails.checked) {
        entry.trail.addTo(map);
      } else {
        entry.trail.remove();
      }
    }
  });

  // ----------------------------------------------------------
  // CARGA INICIAL REST
  // ----------------------------------------------------------

  async function getJSON(url) {
    const res = await fetch(url, { credentials: "same-origin" });
    if (!res.ok) throw new Error(`${url} -> HTTP ${res.status}`);
    return res.json();
  }

  function fitToFleet() {
    if (state.fitted || state.userInteracted) return;
    const lls = [];
    for (const entry of state.vehicles.values()) {
      if (entry.marker) lls.push(entry.marker.getLatLng());
    }
    if (lls.length > 0) {
      map.fitBounds(L.latLngBounds(lls), { padding: [50, 50], maxZoom: 16 });
      state.fitted = true;
    }
  }

  async function loadFleet() {
    try {
      const fleet = await getJSON("/api/fleet/latest");
      fleet.forEach(upsert);

      await Promise.all(
        fleet.map(async (item) => {
          const id = item.vehicle.id;
          const track = await getJSON(`/api/vehicles/${encodeURIComponent(id)}/track?limit=${cfg.trailPoints}`);
          const entry = state.vehicles.get(id);
          if (!entry) return;

          entry.points = track.filter(validPosition).map((p) => [Number(p.lat), Number(p.lon)]);
          entry.trail.setLatLngs(entry.points);
        })
      );

      fitToFleet();
      refreshAll();
    } catch (err) {
      console.error(err);
      toast("No se pudo cargar la flota. Recarga la página.", "warn");
    }
  }

  // ----------------------------------------------------------
  // WEBSOCKET (TIEMPO REAL)
  // ----------------------------------------------------------

  function connectWS() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    // Rutas posibles del WebSocket según la versión del servidor; si una no conecta, se prueba la otra.
    const path = WS_PATHS[state.wsPathIdx % WS_PATHS.length];
    let opened = false;
    const ws = new WebSocket(`${proto}//${location.host}${path}`);

    ws.onopen = () => {
      els.conn.textContent = "Conectado";
      els.conn.className = "badge badge-live";
      state.reconnectDelay = 1000;
      state.hasConnectedOnce = true;
      opened = true;
      state.wsOpen = true;
      // Ping cada 25 s: evita que proxies (ngrok) cierren la conexión por inactividad.
      clearInterval(state.pingTimer);
      state.pingTimer = setInterval(() => { if (ws.readyState === WebSocket.OPEN) ws.send("ping"); }, 25000);
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        // El servidor envía "update" (se acepta también "position" por compatibilidad).
        if ((msg.type === "update" || msg.type === "position") && msg.item) {
          upsert(msg.item);
          refreshAll();
        } else if (msg.type === "alert" && msg.alert) {
          toast(msg.alert.message, msg.alert.kind === "dwell" ? "danger" : "warn", 12000);
          document.dispatchEvent(new CustomEvent("alerts:changed"));
        }
      } catch (e) {
        console.error("Error al procesar mensaje WS:", e);
      }
    };

    ws.onclose = () => {
      state.wsOpen = false;
      clearInterval(state.pingTimer);
      if (!opened) state.wsPathIdx++;   // nunca llegó a abrir: la próxima vez, la otra ruta
      els.conn.textContent = "Reconectando…";
      els.conn.className = "badge badge-off";
      setTimeout(connectWS, state.reconnectDelay);
      state.reconnectDelay = Math.min(state.reconnectDelay * 2, 30000);
    };

    ws.onerror = () => {
      ws.close();
    };
  }

  // Inicialización global al cargar la vista
  loadGeofences().then(() => {
    loadFleet();
    connectWS();
    loadAlertCounts();
  });

  // Temporizador periódico para refrescar el estado de los vehículos (tiempos transcurridos)
  setInterval(refreshAll, 5000);

  // Respaldo: si el WebSocket está caído, se consulta la flota cada 15 s para que el mapa no se congele.
  async function pollFleet() {
    if (state.wsOpen) return;
    try {
      (await getJSON("/api/fleet/latest")).forEach(upsert);
      refreshAll();
    } catch { /* se reintenta en el siguiente ciclo */ }
  }
  setInterval(pollFleet, 15000);
  document.addEventListener("alerts:changed", loadAlertCounts);
  setInterval(loadAlertCounts, 60000);

})();
