/* GPS Tracker · visibilidad de geocercas en el mapa (compartido por /  y /geocercas).

   - Se guarda en ESTE navegador (localStorage); cada persona/equipo elige qué ve.
   - Solo afecta lo que se DIBUJA: las alertas siguen funcionando aunque una zona esté oculta.
   - Se guarda lo OCULTO (no lo visible), así las zonas nuevas aparecen visibles por defecto.
   - Cada cambio emite el evento «geo:visibility» en document (y se sincroniza entre pestañas). */
window.GeoVisibility = (() => {
  "use strict";
  const KEY = "gps.geo.hidden.v1";
  const hidden = { zones: new Set(), groups: new Set() };
  const notify = () => document.dispatchEvent(new CustomEvent("geo:visibility"));

  function load() {
    hidden.zones.clear();
    hidden.groups.clear();
    try {
      const d = JSON.parse(localStorage.getItem(KEY) || "{}");
      (d.zones || []).forEach((id) => hidden.zones.add(id));
      (d.groups || []).forEach((id) => hidden.groups.add(id));
    } catch { /* sin almacenamiento: todo visible */ }
  }
  function save() {
    try { localStorage.setItem(KEY, JSON.stringify({ zones: [...hidden.zones], groups: [...hidden.groups] })); } catch { /* ignorar */ }
    notify();
  }
  const flag = (set, id, hide) => (hide ? set.add(id) : set.delete(id));

  load();
  window.addEventListener("storage", (e) => { if (e.key === KEY) { load(); notify(); } });

  return {
    /** ¿Debe dibujarse esta geocerca? (ni ella ni su grupo están ocultos) */
    isVisible: (g) => !hidden.zones.has(g.id) && !(g.group_id != null && hidden.groups.has(g.group_id)),

    /** "all" | "some" | "none": cuántas zonas del grupo se ven (groupId null = zonas sin grupo). */
    groupState(groupId, zoneIds) {
      if (groupId != null && hidden.groups.has(groupId)) return "none";
      const shown = zoneIds.filter((id) => !hidden.zones.has(id)).length;
      return shown === zoneIds.length ? "all" : shown === 0 ? "none" : "some";
    },

    /** Muestra u oculta UNA zona. Si su grupo estaba oculto y se la muestra, el grupo se reabre
        solo con esa zona (el resto de hermanas pasan a ocultas una por una). */
    setZoneVisible(zone, visible, siblingIds = []) {
      if (visible && zone.group_id != null && hidden.groups.has(zone.group_id)) {
        hidden.groups.delete(zone.group_id);
        siblingIds.forEach((id) => hidden.zones.add(id));
      }
      flag(hidden.zones, zone.id, !visible);
      save();
    },

    /** Muestra u oculta un GRUPO entero. Al mostrarlo se muestran también todas sus zonas. */
    setGroup(groupId, visible, zoneIds = []) {
      flag(hidden.groups, groupId, !visible);
      if (visible) zoneIds.forEach((id) => hidden.zones.delete(id));
      save();
    },

    /** Para las zonas «sin grupo» (que no tienen interruptor propio). */
    setZones(ids, visible) { ids.forEach((id) => flag(hidden.zones, id, !visible)); save(); },

    showAll() { hidden.zones.clear(); hidden.groups.clear(); save(); },
    hideAll(zoneIds, groupIds) { zoneIds.forEach((id) => hidden.zones.add(id)); groupIds.forEach((id) => hidden.groups.add(id)); save(); },
  };
})();
