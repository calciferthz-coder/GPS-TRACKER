(() => {
  "use strict";
  const cfg = JSON.parse(document.getElementById("client-config").textContent);
  const $ = (id) => document.getElementById(id);
  const map = L.map("geofence-map").setView(cfg.center, cfg.zoom);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom:19, attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}).addTo(map);
  const zonesLayer = L.layerGroup().addTo(map);
  let geofences = [], vehicles = [], groups = [], adminKey = "", colorTouched = false;
  let selectedVehicleIds = new Set();
  const editor = {open:false, editingId:null, lat:cfg.center[0], lon:cfg.center[1], marker:null, circle:null};

  function el(tag, cls, value) { const n=document.createElement(tag); if(cls)n.className=cls; if(value!==undefined)n.textContent=value; return n; }
  async function getJSON(url) { const r=await fetch(url,{credentials:"same-origin"}); if(!r.ok)throw new Error(`HTTP ${r.status}`); return r.json(); }
  async function adminFetch(url, options={}) {
    if(!adminKey){ const k=window.prompt("Introduce la clave administrativa:"); if(!k||!k.trim())throw new Error("Operación cancelada."); adminKey=k.trim(); }
    const headers={"X-Admin-Key":adminKey,...(options.body?{"Content-Type":"application/json"}:{})};
    const r=await fetch(url,{...options,headers,credentials:"same-origin"});
    if(r.status===401||r.status===403)adminKey="";
    if(r.status===204)return null;
    const data=await r.json().catch(()=>({}));
    if(!r.ok){const d=data.detail;throw new Error(Array.isArray(d)?d.map(i=>i.msg).join(", "):d||`Error HTTP ${r.status}`);}
    return data;
  }
  function renderMap(){
    zonesLayer.clearLayers();
    geofences.filter(g=>g.active&&GeoVisibility.isVisible(g)).forEach(g=>{
      const c=L.circle([g.lat,g.lon],{radius:g.radius_m,color:g.color||"#16a34a",weight:2,fillOpacity:.12,fillColor:g.color||"#16a34a"});
      c.bindTooltip(g.name).addTo(zonesLayer);
    });
  }
  const ICON_EYE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
  const ICON_EYE_OFF = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18M10.6 5.6a10 10 0 0 1 1.4-.1c6.4 0 10 6.5 10 6.5a17 17 0 0 1-3.2 4M6.4 7.5C3.8 9.3 2 12 2 12s3.6 6.5 10 6.5c1.5 0 2.8-.3 4-.8M9.9 10a3 3 0 0 0 4.1 4.1"/></svg>';
  const collapsed = new Set();

  function eyeButton(visible, label, onClick) {
    const b = el("button", `eye-btn${visible ? "" : " is-off"}`); b.type = "button";
    b.innerHTML = visible ? ICON_EYE : ICON_EYE_OFF; b.title = label;
    b.setAttribute("aria-label", label); b.setAttribute("aria-pressed", String(visible));
    b.addEventListener("click", onClick); return b;
  }

  function zoneCard(g) {
    const shown = GeoVisibility.isVisible(g);
    const card=el("article",`geo-card${g.active?"":" is-inactive"}${shown?"":" is-hidden"}`);
    const color=el("span","geo-color-dot"); color.style.background=g.color||"#16a34a";
    const body=el("button","geo-card-main"); body.type="button";
    const title=el("strong","geo-card-name",g.name);
    const sub=el("span","geo-card-meta",`${g.radius_m.toLocaleString("es-PE")} m · ${g.active?"Activa":"Inactiva"}`);
    const scope=el("span","geo-scope",g.scope==="all"?"Toda la flota":`${(g.vehicle_ids||[]).length} vehículos`);
    const rules=[g.alert_on_exit&&"avisa al salir",g.alert_on_enter&&"avisa al entrar",g.dwell_minutes&&`avisa tras ${g.dwell_minutes} min`].filter(Boolean); body.append(title,sub,scope); if(rules.length)body.append(el("span","geo-rules","Alertas: "+rules.join(" · "))); body.addEventListener("click",()=>map.flyTo([g.lat,g.lon],Math.max(map.getZoom(),16),{duration:.6}));
    const actions=el("div","geo-card-actions");
    const siblings=g.group_id==null?[]:geofences.filter(z=>z.group_id===g.group_id&&z.id!==g.id).map(z=>z.id);
    const eye=eyeButton(shown, shown?"Ocultar en el mapa":"Mostrar en el mapa", ()=>GeoVisibility.setZoneVisible(g,!shown,siblings));
    const edit=el("button","icon-action","Editar"); edit.type="button"; edit.addEventListener("click",()=>openEditor(g));
    const toggle=el("button","icon-action",g.active?"Desactivar":"Activar"); toggle.type="button"; toggle.addEventListener("click",async()=>{try{await adminFetch(`/api/geofences/${g.id}/active`,{method:"PATCH",body:JSON.stringify({active:!g.active})});await loadGeofences();}catch(e){alert(e.message);}});
    const del=el("button","icon-action danger","Eliminar"); del.type="button"; del.addEventListener("click",async()=>{if(!confirm(`¿Eliminar la geocerca «${g.name}»? Esta acción no se puede deshacer.`))return;try{await adminFetch(`/api/geofences/${g.id}`,{method:"DELETE"});await loadGeofences();}catch(e){alert(e.message);}});
    actions.append(eye,edit,toggle,del); card.append(color,body,actions);
    return card;
  }

  function sectionHead(key, label, color, zones, groupId) {
    const ids = zones.map(z=>z.id), state = GeoVisibility.groupState(groupId, ids);
    const head=el("div","geo-group-head");
    const tg=el("button","geo-group-toggle"); tg.type="button"; tg.setAttribute("aria-expanded",String(!collapsed.has(key)));
    const dot=el("span","geo-color-dot"); dot.style.background=color;
    tg.append(el("span","chev","▾"),dot,el("strong","",label),el("span","geo-group-count",String(zones.length)));
    tg.addEventListener("click",()=>{collapsed.has(key)?collapsed.delete(key):collapsed.add(key);renderList();});
    const eye=eyeButton(state!=="none", state==="none"?`Mostrar «${label}» en el mapa`:`Ocultar «${label}» en el mapa`,
      ()=>groupId==null?GeoVisibility.setZones(ids,state==="none"):GeoVisibility.setGroup(groupId,state==="none",ids));
    if(state==="some")eye.classList.add("is-partial");
    head.append(tg,eye); return head;
  }

  function renderList(){
    const query=$("geo-search-list").value.trim().toLowerCase(), showInactive=$("geo-show-inactive").checked;
    const shown=geofences.filter(g=>(showInactive||g.active)&&(!query||g.name.toLowerCase().includes(query)));
    $("geofence-count").textContent=`${shown.length} ${shown.length===1?"zona":"zonas"}`;
    const list=$("geofence-list"); list.replaceChildren();
    const empty=()=>list.append(el("p","geo-empty","No hay zonas que coincidan con la búsqueda."));
    if(!groups.length){ if(!shown.length)return empty(); shown.forEach(g=>list.append(zoneCard(g))); return; }
    const known=new Set(groups.map(x=>x.id));
    const sections=groups.map(gr=>({key:`g${gr.id}`,id:gr.id,name:gr.name,color:gr.color,zones:shown.filter(z=>z.group_id===gr.id)}));
    const loose=shown.filter(z=>z.group_id==null||!known.has(z.group_id));
    if(loose.length)sections.push({key:"none",id:null,name:"Sin grupo",color:"#94a3b8",zones:loose});
    const visibleSections=sections.filter(s=>s.zones.length||!query);
    if(!visibleSections.length)return empty();
    visibleSections.forEach(s=>{
      const box=el("section","geo-group"); box.append(sectionHead(s.key,s.name,s.color,s.zones,s.id));
      if(!collapsed.has(s.key)){ if(s.zones.length)s.zones.forEach(z=>box.append(zoneCard(z))); else box.append(el("p","geo-empty geo-empty-sm","Sin zonas en este grupo. Edita una zona para asignarla aquí.")); }
      list.append(box);
    });
  }
  async function loadGeofences(){try{geofences=await getJSON("/api/geofences?only_active=false");renderList();renderMap();}catch(e){console.error(e);$("geofence-count").textContent="Error";$("geofence-list").replaceChildren(el("p","geo-empty","No se pudieron cargar las geocercas."));}}
  async function loadVehicles(){try{vehicles=await getJSON("/api/vehicles");}catch(e){console.error("No se pudieron cargar vehículos",e);vehicles=[];}}
  /* ---------- Grupos de geocercas ---------- */
  const PRESETS=[["Comisarías","#dc2626"],["Garajes","#2563eb"],["Zonas prohibidas","#111827"],["Zonas de operación","#16a34a"]];
  const dlg=$("groups-dialog"), showGroupError=(e)=>{$("groups-error").textContent=e?e.message:"";};
  async function loadGroups(){try{groups=await getJSON("/api/geofence-groups");}catch(e){console.error("No se pudieron cargar los grupos",e);groups=[];}}
  function fillGroupSelect(selected){const s=$("geo-group");s.replaceChildren(new Option("Sin grupo",""),...groups.map(g=>new Option(g.name,String(g.id))));s.value=selected==null?"":String(selected);}
  async function refreshGroups(){const sel=$("geo-group").value;await loadGroups();await loadGeofences();renderGroupsDialog();fillGroupSelect(sel?Number(sel):null);}
  async function saveGroup(method,url,body){try{await adminFetch(url,{method,body:JSON.stringify(body)});showGroupError(null);await refreshGroups();}catch(e){showGroupError(e);}}
  function renderGroupsDialog(){
    const presets=$("groups-presets"); presets.replaceChildren();
    const have=new Set(groups.map(g=>g.name.toLowerCase()));
    PRESETS.filter(([n])=>!have.has(n.toLowerCase())).forEach(([n,c])=>{const b=el("button","preset-chip",`＋ ${n}`);b.type="button";b.addEventListener("click",()=>saveGroup("POST","/api/geofence-groups",{name:n,color:c}));presets.append(b);});
    presets.hidden=!presets.children.length;
    const ul=$("groups-list"); ul.replaceChildren();
    if(!groups.length){ul.append(el("li","geo-empty","Aún no hay grupos. Crea uno con los botones de arriba o con el formulario de abajo."));return;}
    groups.forEach(g=>{
      const li=el("li","gd-row");
      const color=document.createElement("input"); color.type="color"; color.value=g.color; color.setAttribute("aria-label",`Color de ${g.name}`);
      const name=document.createElement("input"); name.type="text"; name.value=g.name; name.maxLength=60; name.setAttribute("aria-label","Nombre del grupo");
      const count=el("span","gd-count",`${g.zone_count} ${g.zone_count===1?"zona":"zonas"}`);
      const save=el("button","icon-action","Guardar"); save.type="button"; save.disabled=true;
      const dirty=()=>{save.disabled=name.value.trim()===g.name&&color.value.toLowerCase()===g.color.toLowerCase();};
      name.addEventListener("input",dirty); color.addEventListener("input",dirty);
      save.addEventListener("click",()=>saveGroup("PATCH",`/api/geofence-groups/${g.id}`,{name:name.value.trim(),color:color.value}));
      const del=el("button","icon-action danger","Eliminar"); del.type="button";
      del.addEventListener("click",async()=>{
        if(!confirm(`¿Eliminar el grupo «${g.name}»?\n`+(g.zone_count?`Sus ${g.zone_count} zonas NO se borran: quedarán sin grupo.`:"No tiene zonas."))) return;
        try{await adminFetch(`/api/geofence-groups/${g.id}`,{method:"DELETE"});showGroupError(null);await refreshGroups();}catch(e){showGroupError(e);}
      });
      li.append(color,name,count,save,del); ul.append(li);
    });
  }
  const openGroups=()=>{showGroupError(null);renderGroupsDialog();dlg.showModal();};
  $("btn-groups").addEventListener("click",openGroups); $("geo-group-manage").addEventListener("click",openGroups); $("groups-close").addEventListener("click",()=>dlg.close());
  $("group-new").addEventListener("submit",async e=>{e.preventDefault();const n=$("group-new-name").value.trim();if(!n)return showGroupError(new Error("Escribe un nombre para el grupo."));await saveGroup("POST","/api/geofence-groups",{name:n,color:$("group-new-color").value});$("group-new-name").value="";});
  $("geo-group").addEventListener("change",e=>{const g=groups.find(x=>String(x.id)===e.target.value);if(g&&!editor.editingId&&!colorTouched){$("geo-color").value=g.color;updatePreview();}});
  document.addEventListener("geo:visibility",()=>{renderList();renderMap();});

  function checkedIds(){return [...selectedVehicleIds];}
  function updateCount(){$("geo-selected-count").textContent=`${checkedIds().length} taxis seleccionados`;}
  function renderVehicles(selected=[]){
    const box=$("geo-vehicle-checklist"), term=$("geo-vehicle-search").value.trim().toLowerCase();
    selectedVehicleIds = new Set(selected);
    box.replaceChildren();
    const filtered=vehicles.filter(v=>!term||`${v.name} ${v.id} ${v.plate||""}`.toLowerCase().includes(term));
    if(!filtered.length){box.append(el("p","geo-empty","No se encontraron vehículos."));return;}
    filtered.forEach(v=>{const label=el("label","vehicle-choice");const cb=document.createElement("input");cb.type="checkbox";cb.value=v.id;cb.checked=selectedVehicleIds.has(v.id);cb.addEventListener("change",()=>{if(cb.checked)selectedVehicleIds.add(v.id);else selectedVehicleIds.delete(v.id);updateCount();});label.append(cb,el("span","",`${v.name}${v.plate?` · ${v.plate}`:""}`));box.append(label);});
    updateCount();
  }
  function updatePreview(){
    if(!editor.open)return;
    const radius=Math.max(10,Number($("geo-radius").value)||100), color=$("geo-color").value||"#16a34a", ll=[editor.lat,editor.lon];
    $("geo-coords-label").textContent=`${editor.lat.toFixed(5)}, ${editor.lon.toFixed(5)}`;
    if(!editor.marker){editor.marker=L.marker(ll,{draggable:true}).addTo(map).on("drag",e=>{const p=e.target.getLatLng();editor.lat=p.lat;editor.lon=p.lng;editor.circle?.setLatLng(p);$("geo-coords-label").textContent=`${p.lat.toFixed(5)}, ${p.lng.toFixed(5)}`;});}else editor.marker.setLatLng(ll);
    if(!editor.circle){editor.circle=L.circle(ll,{radius,color,weight:2,dashArray:"6 6",fillColor:color,fillOpacity:.18}).addTo(map);}else{editor.circle.setLatLng(ll);editor.circle.setRadius(radius);editor.circle.setStyle({color,fillColor:color});}
  }
  function openEditor(g=null){
    editor.open=true;editor.editingId=g?g.id:null;const center=map.getCenter();editor.lat=g?g.lat:center.lat;editor.lon=g?g.lon:center.lng;
    $("editor-title").textContent=g?`Editar geocerca`:"Nueva geocerca";$("geo-id").value=g?g.id:"";$("geo-name").value=g?g.name:"";$("geo-radius").value=g?g.radius_m:150;$("geo-radius-slider").value=Math.min(3000,g?g.radius_m:150);$("geo-color").value=g?(g.color||"#16a34a"):"#16a34a";colorTouched=false;fillGroupSelect(g?g.group_id:null);
    $("geo-alert-exit").checked=!!(g&&g.alert_on_exit);$("geo-alert-enter").checked=!!(g&&g.alert_on_enter);const dwell=g&&g.dwell_minutes;$("geo-alert-dwell").checked=!!dwell;$("geo-dwell-min").value=dwell||20;$("geo-dwell-field").hidden=!dwell;const scope=g?g.scope:"all";document.querySelector(`input[name="geo-scope"][value="${scope}"]`).checked=true;$("geo-vehicles-picker").hidden=scope!=="specific";$("geo-vehicle-search").value="";renderVehicles(g?(g.vehicle_ids||[]):[]);
    $("geofence-editor").hidden=false;updatePreview();map.flyTo([editor.lat,editor.lon],Math.max(map.getZoom(),15),{duration:.5});
  }
  function closeEditor(){editor.open=false;editor.editingId=null;$("geofence-editor").hidden=true;if(editor.marker){map.removeLayer(editor.marker);editor.marker=null;}if(editor.circle){map.removeLayer(editor.circle);editor.circle=null;}}
  map.on("click",e=>{if(!editor.open)return;editor.lat=e.latlng.lat;editor.lon=e.latlng.lng;updatePreview();});
  $("btn-new-geofence").addEventListener("click",()=>openEditor());$("editor-close").addEventListener("click",closeEditor);$("editor-cancel").addEventListener("click",closeEditor);
  $("geo-search-list").addEventListener("input",renderList);$("geo-show-inactive").addEventListener("change",renderList);
  $("geo-radius").addEventListener("input",()=>{$("geo-radius-slider").value=Math.min(3000,Number($("geo-radius").value)||100);updatePreview();});
  $("geo-radius-slider").addEventListener("input",()=>{$("geo-radius").value=$("geo-radius-slider").value;updatePreview();});$("geo-color").addEventListener("input",()=>{colorTouched=true;updatePreview();});
  $("geo-use-center").addEventListener("click",()=>{const c=map.getCenter();editor.lat=c.lat;editor.lon=c.lng;updatePreview();});
  document.querySelectorAll('input[name="geo-scope"]').forEach(r=>r.addEventListener("change",e=>{$("geo-vehicles-picker").hidden=e.target.value!=="specific";}));
  $("geo-vehicle-search").addEventListener("input",()=>renderVehicles([...selectedVehicleIds]));
  $("geo-alert-dwell").addEventListener("change",e=>{$("geo-dwell-field").hidden=!e.target.checked;});
  $("geo-select-all").addEventListener("click",()=>{$("geo-vehicle-checklist").querySelectorAll('input[type="checkbox"]').forEach(x=>{x.checked=true;selectedVehicleIds.add(x.value);});updateCount();});
  $("geo-select-none").addEventListener("click",()=>{$("geo-vehicle-checklist").querySelectorAll('input[type="checkbox"]').forEach(x=>{x.checked=false;selectedVehicleIds.delete(x.value);});updateCount();});
  $("geofence-form").addEventListener("submit",async e=>{
    e.preventDefault();const scope=document.querySelector('input[name="geo-scope"]:checked').value, vehicle_ids=scope==="specific"?checkedIds():[];
    if(scope==="specific"&&!vehicle_ids.length){alert("Selecciona al menos un vehículo.");return;}
    const payload={name:$("geo-name").value.trim(),lat:editor.lat,lon:editor.lon,radius_m:Number($("geo-radius").value),scope,color:$("geo-color").value,vehicle_ids,group_id:$("geo-group").value?Number($("geo-group").value):null,alert_on_exit:$("geo-alert-exit").checked,alert_on_enter:$("geo-alert-enter").checked,dwell_minutes:$("geo-alert-dwell").checked?Math.max(1,Math.round(Number($("geo-dwell-min").value)||20)):null};
    const save=$("editor-save");save.disabled=true;save.textContent="Guardando...";
    try{if(editor.editingId)await adminFetch(`/api/geofences/${editor.editingId}`,{method:"PATCH",body:JSON.stringify(payload)});else await adminFetch("/api/geofences",{method:"POST",body:JSON.stringify(payload)});closeEditor();await loadGeofences();}
    catch(err){alert(`No se pudo guardar la geocerca: ${err.message}`);}finally{save.disabled=false;save.textContent="Guardar geocerca";}
  });
  Promise.all([loadVehicles(),loadGroups(),loadGeofences()]).then(()=>{renderList();renderMap();map.invalidateSize();});
})();
