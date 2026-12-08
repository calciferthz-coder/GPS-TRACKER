

"use strict";

// ======================================================
// CONFIGURACIÓN
// ======================================================


const API = "/api";

const COLORS = [
  "#2563eb", "#dc2626", "#16a34a", "#9333ea", "#ea580c",
  "#0891b2", "#be123c", "#4f46e5", "#65a30d", "#c026d3",
  "#0f766e", "#b45309", "#475569", "#db2777", "#0284c7"
];



const $ = (id) => document.getElementById(id);

// Centro aproximado de Tacna: se utiliza solo si no hay posiciones GPS.
const DEFAULT_CENTER = [-17.99, -70.25];
const DEFAULT_ZOOM = 12;

const map = L.map("map").setView(DEFAULT_CENTER, DEFAULT_ZOOM);

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap"
}).addTo(map);

const routeLayer = L.featureGroup().addTo(map);

let vehicles = [];
let routeData = [];
let playbackTimer = null;
let playbackIndex = 0;
let playbackVehicle = null;
let playbackMarker = null;

// ======================================================
// ESTADO DEL CALENDARIO DE ACTIVIDAD
// ======================================================

let calendarVehicleId = null;
let calendarYear = new Date().getFullYear();
let calendarMonth = new Date().getMonth() + 1;
let calendarDays = new Map();
let calendarRequestId = 0;

// ======================================================
// UTILIDADES
// ======================================================

function setStatus(message, type = "") {
  const element = $("status");
  element.textContent = message;
  element.className = "status " + type;
}

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;"
  })[char]);
}

function selectedVehicleIds() {
  return Array.from($("vehicle-select").selectedOptions)
    .map(option => option.value);
}

function formatDateTime(value) {
  if (!value) return "Sin fecha";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "Fecha inválida";

  return date.toLocaleString("es-PE", {
    dateStyle: "short",
    timeStyle: "medium"
  });
}

function distanceKm(a, b) {
  const earthRadius = 6371;
  const toRad = value => value * Math.PI / 180;

  const dLat = toRad(b.lat - a.lat);
  const dLon = toRad(b.lon - a.lon);

  const lat1 = toRad(a.lat);
  const lat2 = toRad(b.lat);

  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) *
    Math.sin(dLon / 2) ** 2;

  return 2 * earthRadius * Math.asin(Math.sqrt(h));
}

function calculateDistance(points) {
  let total = 0;

  for (let i = 1; i < points.length; i++) {
    total += distanceKm(points[i - 1], points[i]);
  }

  return total;
}

function pointTime(point) {
  return new Date(point.recorded_at).getTime();
}

function pointCoordinates(point) {
  return [Number(point.lat), Number(point.lon)];
}

function validCoordinates(lat, lon) {
  return Number.isFinite(lat) &&
    Number.isFinite(lon) &&
    lat >= -90 && lat <= 90 &&
    lon >= -180 && lon <= 180 &&
    !(lat === 0 && lon === 0);
}

// ======================================================
// API
// ======================================================

async function apiGet(url) {
  const response = await fetch(url, {
    method: "GET",
    credentials: "same-origin",
    headers: {
      "Accept": "application/json"
    }
  });

  if (!response.ok) {
    let detail = "";

    try {
      const body = await response.json();
      detail = body.detail || "";
    } catch (_) {
      // Respuesta sin JSON.
    }

    throw new Error(detail || `Error HTTP ${response.status}`);
  }

  return response.json();
}

async function loadVehicles() {
  const select = $("vehicle-select");

  try {
    vehicles = await apiGet(`${API}/vehicles`);

    select.innerHTML = "";

    const activeVehicles = vehicles.filter(v => v.active);

    if (activeVehicles.length === 0) {
      select.innerHTML =
        '<option disabled>No hay vehículos activos</option>';

      setStatus("No hay vehículos disponibles.");
      return;
    }

    activeVehicles.forEach(vehicle => {
      const option = document.createElement("option");

      option.value = vehicle.id;
      option.textContent = `${vehicle.name} (${vehicle.id})`;

      select.appendChild(option);
    });

    setStatus(`${activeVehicles.length} vehículos disponibles.`);

  } catch (error) {
    console.error(error);

    select.innerHTML =
      '<option disabled>Error al cargar vehículos</option>';

    setStatus(
      "No se pudo cargar la lista de vehículos: " + error.message,
      "error"
    );
  }
}

// ======================================================
// CENTRADO AUTOMÁTICO AL INGRESAR AL HISTORIAL
// ======================================================

async function centerOnLatestFleet() {
  try {
    const fleet = await apiGet(`${API}/fleet/latest`);

    const activeIds = new Set(
      vehicles.filter(v => v.active).map(v => v.id)
    );

    const coordinates = [];

    fleet.forEach(item => {
      if (!activeIds.has(item.vehicle?.id)) return;

      const position = item.position;

      if (!position) return;

      const lat = Number(position.lat);
      const lon = Number(position.lon);

      if (validCoordinates(lat, lon)) {
        coordinates.push([lat, lon]);
      }
    });

    // Esperar a que Leaflet conozca el tamaño real del mapa.
    requestAnimationFrame(() => {
      map.invalidateSize();

      if (coordinates.length === 0) {
        map.setView(DEFAULT_CENTER, DEFAULT_ZOOM);

        setStatus(
          "Vehículos cargados. Esperando posiciones GPS para centrar el mapa."
        );

        return;
      }

      if (coordinates.length === 1) {
        map.setView(coordinates[0], 16, {
          animate: true
        });

        return;
      }

      map.fitBounds(coordinates, {
        padding: [50, 50],
        maxZoom: 16,
        animate: true
      });
    });

  } catch (error) {
    console.error("Error al centrar flota:", error);

    map.setView(DEFAULT_CENTER, DEFAULT_ZOOM);
  }
}

// ======================================================
// FECHAS Y CONSULTA
// ======================================================

function getDateRange() {
  const date = $("date-from").value;
  const from = $("time-from").value;
  const until = $("time-until").value;

  if (!date || !from || !until) {
    throw new Error("Completa la fecha y las horas.");
  }

  const localStart = new Date(`${date}T${from}:00`);
  const localEnd = new Date(`${date}T${until}:00`);

  if (
    Number.isNaN(localStart.getTime()) ||
    Number.isNaN(localEnd.getTime())
  ) {
    throw new Error("La fecha u hora no es válida.");
  }

  if (localStart > localEnd) {
    throw new Error(
      "La hora inicial no puede ser posterior a la final."
    );
  }

  return {
    since: localStart.toISOString(),
    until: localEnd.toISOString()
  };
}

// ======================================================
// CALENDARIO DE ACTIVIDAD GPS
// ======================================================

function localDateString(year, month, day) {
  return [
    year,
    String(month).padStart(2, "0"),
    String(day).padStart(2, "0")
  ].join("-");
}

function selectedVehicle() {
  const ids = selectedVehicleIds();

  if (ids.length !== 1) {
    setStatus(
      "Selecciona solamente un vehículo para consultar su calendario.",
      "error"
    );
    return null;
  }

  return vehicles.find(vehicle => vehicle.id === ids[0]) || null;
}

async function openActivityCalendar(vehicleId) {
  const vehicle = vehicles.find(v => v.id === vehicleId);

  if (!vehicle) return;

  // El calendario trabaja con un único vehículo.
  const select = $("vehicle-select");

  Array.from(select.options).forEach(option => {
    option.selected = option.value === vehicleId;
  });

  calendarVehicleId = vehicleId;

  // Usar inicialmente el mes de la fecha seleccionada.
  const currentDate = $("date-from").value;

  if (currentDate) {
    const parts = currentDate.split("-").map(Number);
    calendarYear = parts[0];
    calendarMonth = parts[1];
  } else {
    const now = new Date();
    calendarYear = now.getFullYear();
    calendarMonth = now.getMonth() + 1;
  }

  $("calendar-vehicle-name").textContent =
    `${vehicle.name} (${vehicle.id})`;

  $("activity-calendar").hidden = false;

  await loadActivityCalendar();
}

async function loadActivityCalendar() {
  if (!calendarVehicleId) return;

  const requestId = ++calendarRequestId;

  const daysContainer = $("calendar-days");

  $("calendar-month").textContent =
    new Date(calendarYear, calendarMonth - 1, 1)
      .toLocaleDateString("es-PE", {
        month: "long",
        year: "numeric"
      });

  $("calendar-status").textContent = "Consultando actividad GPS...";

  daysContainer.innerHTML =
    '<div class="calendar-loading">Cargando calendario...</div>';

  try {
    const params = new URLSearchParams({
      year: String(calendarYear),
      month: String(calendarMonth)
    });

    const data = await apiGet(
      `${API}/vehicles/${encodeURIComponent(calendarVehicleId)}/activity?${params}`
    );

    // Evitar que una respuesta antigua sobrescriba el mes actual.
    if (requestId !== calendarRequestId) return;

    calendarDays = new Map(
      data.map(item => [item.date, Number(item.points)])
    );

    renderActivityCalendar();

  } catch (error) {
    if (requestId !== calendarRequestId) return;

    console.error("Error al cargar calendario:", error);

    daysContainer.innerHTML = "";

    $("calendar-status").textContent =
      "No se pudo cargar la actividad: " + error.message;
  }
}

function renderActivityCalendar() {
  const container = $("calendar-days");

  container.innerHTML = "";

  const firstDay = new Date(
    calendarYear,
    calendarMonth - 1,
    1
  );

  const totalDays = new Date(
    calendarYear,
    calendarMonth,
    0
  ).getDate();

  // Ajustar para que la semana empiece el lunes.
  const offset = (firstDay.getDay() + 6) % 7;

  for (let i = 0; i < offset; i++) {
    const empty = document.createElement("span");
    empty.className = "calendar-empty";
    container.appendChild(empty);
  }

  const selectedDate = $("date-from").value;

  for (let day = 1; day <= totalDays; day++) {
    const date = localDateString(
      calendarYear,
      calendarMonth,
      day
    );

    const points = calendarDays.get(date) || 0;

    const button = document.createElement("button");

    button.type = "button";
    button.className = "calendar-day";

    if (points > 0) {
      button.classList.add("has-activity");
      button.title = `${points} posiciones GPS`;
      button.setAttribute(
        "aria-label",
        `${day}, ${points} posiciones GPS`
      );
    } else {
      button.disabled = true;
      button.title = "Sin posiciones GPS";
    }

    if (date === selectedDate) {
      button.classList.add("selected");
    }

    button.innerHTML = `
      <span>${day}</span>
      ${points > 0
        ? '<i class="calendar-dot"></i>'
        : ''
      }
    `;

    if (points > 0) {
      button.addEventListener("click", async () => {
        await selectActivityDate(date);
      });
    }

    container.appendChild(button);
  }

  const totalPoints = Array.from(calendarDays.values())
    .reduce((sum, value) => sum + value, 0);

  $("calendar-status").textContent =
    calendarDays.size > 0
      ? `${calendarDays.size} días con actividad · ${totalPoints} posiciones registradas.`
      : "No hay posiciones GPS registradas en este mes.";
}

async function selectActivityDate(date) {
  if (!calendarVehicleId) return;

  $("date-from").value = date;

  // Resaltar el día seleccionado.
  renderActivityCalendar();

  // Consultar automáticamente el recorrido.
  await searchRoutes();
}

async function changeCalendarMonth(direction) {
  calendarMonth += direction;

  if (calendarMonth > 12) {
    calendarMonth = 1;
    calendarYear++;
  } else if (calendarMonth < 1) {
    calendarMonth = 12;
    calendarYear--;
  }

  await loadActivityCalendar();
}

function closeActivityCalendar() {
  $("activity-calendar").hidden = true;
  calendarVehicleId = null;
  calendarRequestId++;
}

async function searchRoutes() {
  stopPlayback();

  const ids = selectedVehicleIds();

  if (ids.length === 0) {
    setStatus("Selecciona al menos un vehículo.", "error");
    return;
  }

  let range;

  try {
    range = getDateRange();
  } catch (error) {
    setStatus(error.message, "error");
    return;
  }

  $("search-btn").disabled = true;
  $("search-btn").textContent = "Consultando...";

  setStatus("Consultando recorridos...");

  clearRoutes();

  try {
    const requests = ids.map(async (id) => {
      const params = new URLSearchParams({
        since: range.since,
        until: range.until,
        limit: "5000"
      });

      const points = await apiGet(
        `${API}/vehicles/${encodeURIComponent(id)}/track?${params}`
      );

      const vehicle = vehicles.find(v => v.id === id);

      return {
        id,
        name: vehicle?.name || id,
        points: points.filter(p =>
          validCoordinates(Number(p.lat), Number(p.lon)) &&
          Number.isFinite(pointTime(p))
        )
      };
    });

    const results = await Promise.all(requests);

    routeData = results.filter(item => item.points.length > 0);

    if (routeData.length === 0) {
      updateStats();
      renderResults();

      setStatus(
        "No se encontraron posiciones en el período seleccionado."
      );

      return;
    }

    drawRoutes();
    updateStats();
    renderResults();
    populatePlayback();

    const total = routeData.reduce(
      (sum, item) => sum + item.points.length,
      0
    );

    setStatus(
      `Consulta completada: ${routeData.length} vehículos y ${total} posiciones.`,
      "success"
    );

  } catch (error) {
    console.error(error);

    clearRoutes();

    setStatus(
      "No se pudieron consultar los recorridos: " + error.message,
      "error"
    );

  } finally {
    $("search-btn").disabled = false;
    $("search-btn").textContent = "Consultar recorridos";
  }
}

// ======================================================
// DIBUJO Y CENTRADO DE RECORRIDOS
// ======================================================

function clearRoutes() {
  routeLayer.clearLayers();

  routeData = [];
  playbackVehicle = null;
  playbackIndex = 0;

  if (playbackMarker) {
    map.removeLayer(playbackMarker);
    playbackMarker = null;
  }

  $("vehicle-results").textContent = "Sin resultados.";

  $("play-vehicle").innerHTML =
    '<option value="">Sin recorridos disponibles</option>';

  $("play-vehicle").disabled = true;
  $("play-btn").disabled = true;
  $("step-back").disabled = true;
  $("step-forward").disabled = true;
  $("play-range").disabled = true;
  $("play-range").value = 0;
  $("play-range").max = 0;

  $("play-counter").textContent = "0 / 0";
  $("play-time").textContent = "--:--:--";

  updateStats();
}

function focusRoute(item) {
  if (!item || !item.points.length) return;

  const coordinates = item.points.map(pointCoordinates);

  if (coordinates.length === 1) {
    map.setView(coordinates[0], 17, {
      animate: true
    });
  } else {
    map.fitBounds(coordinates, {
      padding: [55, 55],
      maxZoom: 17,
      animate: true
    });
  }

  setStatus(`Mostrando recorrido de ${item.name}.`, "success");
}

function drawRoutes() {
  const bounds = [];

  routeData.forEach((item, index) => {
    const color = COLORS[index % COLORS.length];

    const coordinates = item.points.map(pointCoordinates);

    if (coordinates.length === 0) return;

    bounds.push(...coordinates);

    if (coordinates.length > 1) {
      L.polyline(coordinates, {
        color,
        weight: 5,
        opacity: 0.8
      }).addTo(routeLayer);
    }

    const first = item.points[0];
    const last = item.points[item.points.length - 1];

    L.circleMarker(pointCoordinates(first), {
      radius: 7,
      color: "#ffffff",
      weight: 2,
      fillColor: "#16a34a",
      fillOpacity: 1
    })
      .bindPopup(
        `<strong>${escapeHTML(item.name)}</strong><br>` +
        `Inicio: ${escapeHTML(formatDateTime(first.recorded_at))}`
      )
      .addTo(routeLayer);

    L.circleMarker(pointCoordinates(last), {
      radius: 7,
      color: "#ffffff",
      weight: 2,
      fillColor: "#dc2626",
      fillOpacity: 1
    })
      .bindPopup(
        `<strong>${escapeHTML(item.name)}</strong><br>` +
        `Final: ${escapeHTML(formatDateTime(last.recorded_at))}`
      )
      .addTo(routeLayer);
  });

  if (bounds.length === 1) {
    map.setView(bounds[0], 17);
  } else if (bounds.length > 1) {
    map.fitBounds(bounds, {
      padding: [45, 45],
      maxZoom: 16,
      animate: true
    });
  }
}

// ======================================================
// RESULTADOS
// ======================================================

function updateStats() {
  const points = routeData.reduce(
    (sum, item) => sum + item.points.length,
    0
  );

  const distance = routeData.reduce(
    (sum, item) => sum + calculateDistance(item.points),
    0
  );

  $("stat-vehicles").textContent = routeData.length;
  $("stat-points").textContent = points;
  $("stat-distance").textContent = distance.toFixed(2) + " km";
}

function renderResults() {
  const container = $("vehicle-results");

  if (routeData.length === 0) {
    container.textContent = "No hay recorridos para mostrar.";
    return;
  }

  container.innerHTML = "";

  routeData.forEach((item, index) => {
    const color = COLORS[index % COLORS.length];
    const distance = calculateDistance(item.points);

    const element = document.createElement("div");

    element.className = "result-item";
    element.dataset.vehicleId = item.id;
    element.title = "Haz doble clic para centrar este recorrido";
    element.tabIndex = 0;
    element.setAttribute("role", "button");

    element.innerHTML = `
      <div class="result-title">
        <span class="color-mark"
              style="background:${color}"></span>
        ${escapeHTML(item.name)}
      </div>

      <div class="result-detail">
        Posiciones: ${item.points.length}<br>
        Distancia estimada: ${distance.toFixed(2)} km<br>
        Inicio: ${escapeHTML(formatDateTime(item.points[0].recorded_at))}<br>
        Final: ${escapeHTML(formatDateTime(item.points[item.points.length - 1].recorded_at))}
      </div>
    `;

    container.appendChild(element);
  });
}

// ======================================================
// INTERACCIÓN CON EL CALENDARIO Y RESULTADOS
// ======================================================

// Doble clic en un vehículo: abrir su calendario.
$("vehicle-select").addEventListener("dblclick", async () => {
  const vehicle = selectedVehicle();

  if (!vehicle) return;

  await openActivityCalendar(vehicle.id);
});

// Botón visible: alternativa al doble clic.
$("calendar-open").addEventListener("click", async () => {
  const vehicle = selectedVehicle();

  if (!vehicle) return;

  await openActivityCalendar(vehicle.id);
});

// Cerrar calendario.
$("calendar-close").addEventListener(
  "click",
  closeActivityCalendar
);

// Cambiar de mes.
$("calendar-prev").addEventListener(
  "click",
  () => changeCalendarMonth(-1)
);

$("calendar-next").addEventListener(
  "click",
  () => changeCalendarMonth(1)
);

// Doble clic en las tarjetas de resultados.
$("vehicle-results").addEventListener("dblclick", (event) => {
  const itemElement = event.target.closest(".result-item");

  if (!itemElement) return;

  const id = itemElement.dataset.vehicleId;
  const item = routeData.find(route => route.id === id);

  if (item) {
    focusRoute(item);
  }
});

// ======================================================
// REPRODUCCIÓN
// ======================================================

function populatePlayback() {
  const select = $("play-vehicle");

  select.innerHTML = "";

  routeData.forEach(item => {
    const option = document.createElement("option");

    option.value = item.id;
    option.textContent = item.name;

    select.appendChild(option);
  });

  select.disabled = routeData.length === 0;

  if (routeData.length > 0) {
    select.value = routeData[0].id;
    selectPlaybackVehicle();
  }
}

function selectPlaybackVehicle() {
  stopPlayback();

  const id = $("play-vehicle").value;

  playbackVehicle = routeData.find(item => item.id === id);

  playbackIndex = 0;

  if (!playbackVehicle) return;

  const max = playbackVehicle.points.length - 1;

  $("play-range").max = max;
  $("play-range").value = 0;
  $("play-range").disabled = false;

  const enabled = max >= 0;

  $("play-btn").disabled = !enabled;
  $("step-back").disabled = !enabled;
  $("step-forward").disabled = !enabled;

  if (playbackMarker) {
    map.removeLayer(playbackMarker);
  }

  const point = playbackVehicle.points[0];

  playbackMarker = L.circleMarker(pointCoordinates(point), {
    radius: 9,
    color: "#ffffff",
    weight: 3,
    fillColor: "#2563eb",
    fillOpacity: 1
  })
    .bindPopup("Posición reproducida")
    .addTo(map);

  updatePlayback();
}

function updatePlayback() {
  if (!playbackVehicle) return;

  const points = playbackVehicle.points;
  const point = points[playbackIndex];

  if (!point) return;

  const coordinates = pointCoordinates(point);

  playbackMarker.setLatLng(coordinates);

  $("play-range").value = playbackIndex;

  $("play-counter").textContent =
    `${playbackIndex + 1} / ${points.length}`;

  $("play-time").textContent =
    new Date(point.recorded_at).toLocaleTimeString("es-PE");

  const popup = `
    <strong>${escapeHTML(playbackVehicle.name)}</strong><br>
    Hora: ${escapeHTML(formatDateTime(point.recorded_at))}<br>
    Velocidad: ${Number(point.speed_kmh || 0).toFixed(1)} km/h
  `;

  playbackMarker.bindPopup(popup);
}

function stepPlayback(direction) {
  if (!playbackVehicle) return;

  const max = playbackVehicle.points.length - 1;

  playbackIndex = Math.max(
    0,
    Math.min(max, playbackIndex + direction)
  );

  updatePlayback();
}

function stopPlayback() {
  if (playbackTimer !== null) {
    clearInterval(playbackTimer);
    playbackTimer = null;
  }

  $("play-btn").textContent = "Reproducir";
}

function togglePlayback() {
  if (!playbackVehicle) return;

  if (playbackTimer !== null) {
    stopPlayback();
    return;
  }

  const max = playbackVehicle.points.length - 1;

  if (playbackIndex >= max) {
    playbackIndex = 0;
    updatePlayback();
  }

  const interval = Number($("play-speed").value);

  $("play-btn").textContent = "Pausar";

  playbackTimer = setInterval(() => {
    if (playbackIndex >= max) {
      stopPlayback();
      return;
    }

    playbackIndex++;
    updatePlayback();

  }, interval);
}

// ======================================================
// EVENTOS
// ======================================================

$("search-btn").addEventListener("click", searchRoutes);

$("clear-btn").addEventListener("click", () => {
  stopPlayback();
  clearRoutes();

  setStatus("Mapa limpiado.");
});

$("play-vehicle").addEventListener(
  "change",
  selectPlaybackVehicle
);

$("play-btn").addEventListener(
  "click",
  togglePlayback
);

$("step-back").addEventListener("click", () => {
  stopPlayback();
  stepPlayback(-1);
});

$("step-forward").addEventListener("click", () => {
  stopPlayback();
  stepPlayback(1);
});

$("play-range").addEventListener("input", () => {
  stopPlayback();
  playbackIndex = Number($("play-range").value);
  updatePlayback();
});

$("play-speed").addEventListener("change", () => {
  if (playbackTimer !== null) {
    stopPlayback();
    togglePlayback();
  }
});

// ======================================================
// INICIALIZACIÓN
// ======================================================

function initializeDate() {
  const now = new Date();

  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");

  $("date-from").value = `${year}-${month}-${day}`;
}

async function initializeHistory() {
  initializeDate();

  await loadVehicles();

  await centerOnLatestFleet();
}

initializeHistory();
