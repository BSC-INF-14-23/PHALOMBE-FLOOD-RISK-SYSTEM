from pathlib import Path
import re
import shutil

file = Path("frontend/evacuation-planning.html")
html = file.read_text(encoding="utf-8")

backup = Path("frontend/evacuation-planning.backup-before-leaflet.html")
if not backup.exists():
    shutil.copy2(file, backup)

# 1. Replace the illustrative SVG with a real Leaflet map container
svg_pattern = r'<svg id="map-svg"[\s\S]*?</svg>'
replacement = '<div id="planning-leaflet" aria-label="Interactive Phalombe evacuation planning map"></div>'

html, svg_count = re.subn(svg_pattern, replacement, html, count=1)
if svg_count != 1:
    raise SystemExit("STOP: Could not find the original map SVG. No changes saved.")

html = html.replace(
    "Illustrative layout, not real boundaries",
    "Real GIS reference layers | Sample evacuation locations are unverified"
)

# 2. Add Leaflet styling
leaflet_css = """
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
#planning-leaflet { position:absolute; inset:0; width:100%; height:100%; z-index:1; background:#e8edf0; }
#planning-map .map-ctrl { z-index:700; }
#planning-map .map-note { z-index:650; max-width:75%; }
#planning-map .leaflet-control-layers { font-size:12px; }
#planning-map .leaflet-popup-content { line-height:1.5; }
#planning-map .leaflet-container { font-family:inherit; }
</style>
"""
if "leaflet@1.9.4/dist/leaflet.css" not in html:
    html = html.replace("</head>", leaflet_css + "\n</head>", 1)

# 3. Replace the old demo JavaScript
new_script = r"""
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
/* ===== Real GIS evacuation planning ===== */
const API = "/api";
const state = {
  settlements: [],
  centres: [],
  selectedStart: null,
  selectedCentre: null,
  map: null,
  startMarker: null,
  centreMarker: null,
  routeLine: null,
  settlementLayer: null,
  centreLayer: null
};

const $ = id => document.getElementById(id);

function notify(message) {
  const toast = $("toast");
  if (toast) {
    toast.textContent = message;
    toast.classList.add("show");
    setTimeout(() => toast.classList.remove("show"), 3500);
  } else {
    console.info(message);
  }
}

async function getJSON(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url} returned ${response.status}`);
  return response.json();
}

function haversine(a, b) {
  const rad = n => n * Math.PI / 180;
  const dLat = rad(b.lat - a.lat);
  const dLon = rad(b.lng - a.lng);
  const x = Math.sin(dLat / 2) ** 2 +
    Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) *
    Math.sin(dLon / 2) ** 2;
  return 6371 * 2 * Math.atan2(Math.sqrt(x), Math.sqrt(1 - x));
}

function featurePoint(feature) {
  const c = feature?.geometry?.coordinates;
  if (!c || feature.geometry.type !== "Point") return null;
  const lng = Number(c[0]), lat = Number(c[1]);
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) return null;
  return { lat, lng };
}

function riskColour(value) {
  const v = String(value || "").toLowerCase();
  if (v.includes("medium")) return "#ed8b24";
  if (v.includes("low")) return "#299b69";
  if (v.includes("negligible")) return "#75a9d1";
  if (v.includes("high")) return "#d93025";
  return "#89939e";
}

function initMap() {
  if (!window.L) throw new Error("Leaflet did not load. Check your internet connection.");

  state.map = L.map("planning-leaflet", {
    zoomControl: false,
    preferCanvas: true
  }).setView([-15.82, 35.62], 10);

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
  }).addTo(state.map);

  const overlays = {};

  const addGeoLayer = async (name, label, style, visible = false) => {
    try {
      const data = await getJSON(`${API}/gis/${name}`);
      const layer = L.geoJSON(data, {
        style: style || {
          color: "#718096",
          weight: 1,
          fillOpacity: 0.08
        },
        onEachFeature: (feature, item) => {
          const p = feature.properties || {};
          const title = p.name || p.adm3_name || p.TA || label;
          const risk = p.flood_risk || p.risk_level || "";
          item.bindPopup(
            `<strong>${String(title)}</strong>` +
            (risk ? `<br>Flood-risk reference: ${String(risk)}` : "")
          );
        }
      });
      overlays[label] = layer;
      if (visible) layer.addTo(state.map);
      return layer;
    } catch (error) {
      console.warn(`Could not load ${label}:`, error);
      return null;
    }
  };

  return (async () => {
    await addGeoLayer("boundary", "Phalombe boundary", {
      color: "#263b53", weight: 3, fillOpacity: 0.015
    }, true);

    await addGeoLayer("administrative-areas", "Administrative areas", {
      color: "#8392a5", weight: 1.2, fillOpacity: 0.025, dashArray: "5 4"
    }, true);

    await addGeoLayer("flood-risk", "DCCMS flood-risk reference", feature => {
      const p = feature.properties || {};
      const colour = riskColour(p.flood_risk || p.risk_level || p.classification);
      return { color: colour, weight: 1.5, fillColor: colour, fillOpacity: 0.22 };
    }, true);

    await addGeoLayer("roads", "Road network", {
      color: "#b18b53", weight: 1.1, opacity: 0.7
    }, false);

    await addGeoLayer("waterways", "Waterways", {
      color: "#3998c7", weight: 1.5, opacity: 0.8
    }, true);

    await addGeoLayer("water-bodies", "Water bodies", {
      color: "#278bb7", weight: 1.2, fillColor: "#70c4e6", fillOpacity: 0.35
    }, true);

    state.settlementLayer = L.layerGroup().addTo(state.map);
    state.centreLayer = L.layerGroup().addTo(state.map);

    if (Object.keys(overlays).length) {
      L.control.layers(null, overlays, { collapsed: true }).addTo(state.map);
    }
  })();
}

function loadSettlements(geojson) {
  const features = (geojson.features || []).filter(f => featurePoint(f));
  state.settlements = features.map((feature, index) => {
    const p = feature.properties || {};
    return {
      id: String(p.osm_id || index),
      name: p.name || `Unnamed settlement ${index + 1}`,
      ta: p.adm3_name || "Traditional Authority not recorded",
      risk: p.flood_risk || "Unknown",
      point: featurePoint(feature),
      properties: p
    };
  });

  const select = $("start-select");
  if (select) {
    select.innerHTML = state.settlements.map(s =>
      `<option value="${s.id}">${escapeHTML(s.name)} — ${escapeHTML(s.ta)}</option>`
    ).join("");
  }

  state.settlementLayer.clearLayers();
  state.settlements.forEach(s => {
    L.circleMarker([s.point.lat, s.point.lng], {
      radius: 4,
      color: "#ffffff",
      weight: 1,
      fillColor: "#2463a6",
      fillOpacity: 0.9
    }).bindPopup(
      `<strong>${escapeHTML(s.name)}</strong><br>` +
      `${escapeHTML(s.ta)}<br>` +
      `Traditional Authority flood-risk reference: ${escapeHTML(s.risk)}<br>` +
      `<small>This is not a settlement-level flood prediction.</small>`
    ).addTo(state.settlementLayer);
  });

  if (state.settlements.length) {
    state.selectedStart = state.settlements[0];
    if (select) select.value = state.selectedStart.id;
  }
}

function loadCentres(response) {
  state.centres = (response.data || []).map(c => ({
    id: String(c.centre_id),
    name: c.centre_name,
    type: c.centre_type || "Unspecified",
    lat: Number(c.latitude),
    lng: Number(c.longitude),
    status: c.verification_status || "Requires verification",
    source: c.source || "Synthetic demonstration data"
  })).filter(c => Number.isFinite(c.lat) && Number.isFinite(c.lng));

  const select = $("dest-select");
  if (select) {
    select.innerHTML =
      '<option value="nearest">Nearest sample location (unverified)</option>' +
      state.centres.map(c =>
        `<option value="${c.id}">${escapeHTML(c.name)} — SAMPLE</option>`
      ).join("");
    select.value = "nearest";
  }

  state.centreLayer.clearLayers();
  state.centres.forEach(c => {
    L.circleMarker([c.lat, c.lng], {
      radius: 9,
      color: "#ffffff",
      weight: 2,
      fillColor: "#e17b24",
      fillOpacity: 1
    }).bindPopup(
      `<strong>${escapeHTML(c.name)}</strong><br>` +
      `${escapeHTML(c.type)}<br>` +
      `<strong>Sample location — requires verification</strong><br>` +
      `<small>Not confirmed as a safe evacuation centre.</small>`
    ).addTo(state.centreLayer);
  });
}

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;",
    '"': "&quot;", "'": "&#39;"
  })[ch]);
}

function nearestCentre(settlement) {
  if (!settlement || !state.centres.length) return null;
  return [...state.centres].sort((a, b) =>
    haversine(settlement.point, a) - haversine(settlement.point, b)
  )[0];
}

function selectedCentre() {
  const value = $("dest-select")?.value || "nearest";
  if (value === "nearest") return nearestCentre(state.selectedStart);
  return state.centres.find(c => c.id === value) || null;
}

function updateDetails(centre) {
  const panel = $("centre-details");
  if (panel) {
    panel.innerHTML = centre
      ? `<strong>${escapeHTML(centre.name)}</strong>
         <div>${escapeHTML(centre.type)}</div>
         <div class="centre-badge">Requires verification</div>
         <small>Sample demonstration location. Safety and suitability have not been assessed.</small>`
      : `<strong>No potential centre available</strong>
         <small>No centre coordinates were returned by the backend.</small>`;
  }

  const zone = $("dest-zone");
  if (zone) zone.textContent = "Unknown — not assessed";

  const warning = $("warning");
  if (warning) {
    warning.textContent = centre
      ? "Important: this destination is synthetic and unverified. Do not treat it as a confirmed safe evacuation centre."
      : "No potential destination is currently available.";
  }
}

function updateRoute() {
  const start = state.selectedStart;
  const centre = selectedCentre();

  if (state.routeLine) state.map.removeLayer(state.routeLine);
  if (state.startMarker) state.map.removeLayer(state.startMarker);
  if (state.centreMarker) state.map.removeLayer(state.centreMarker);

  updateDetails(centre);

  if (!start || !centre) {
    const distance = $("distance");
    if (distance) distance.textContent = "—";
    const note = $("distance-note");
    if (note) note.textContent = "Select a settlement and an available sample destination.";
    return;
  }

  const a = [start.point.lat, start.point.lng];
  const b = [centre.lat, centre.lng];
  const km = haversine(start.point, centre);

  state.routeLine = L.polyline([a, b], {
    color: "#1759bd",
    weight: 4,
    opacity: 0.9,
    dashArray: "10 8"
  }).addTo(state.map);

  state.startMarker = L.circleMarker(a, {
    radius: 9, color: "#fff", weight: 2, fillColor: "#1759bd", fillOpacity: 1
  }).addTo(state.map).bindPopup(`<strong>Start:</strong> ${escapeHTML(start.name)}`);

  state.centreMarker = L.circleMarker(b, {
    radius: 11, color: "#fff", weight: 2, fillColor: "#e17b24", fillOpacity: 1
  }).addTo(state.map).bindPopup(
    `<strong>Potential destination:</strong> ${escapeHTML(centre.name)}<br>Unverified sample location`
  );

  const distance = $("distance");
  if (distance) distance.textContent = `${km.toFixed(2)} km`;

  const note = $("distance-note");
  if (note) note.textContent =
    "Straight-line distance only. This is not a road route or travel-time estimate.";

  state.map.fitBounds([a, b], { padding: [55, 55], maxZoom: 12 });
}

function resetPlan() {
  const start = $("start-select");
  const dest = $("dest-select");
  if (start && state.settlements.length) start.value = state.settlements[0].id;
  if (dest) dest.value = "nearest";
  state.selectedStart = state.settlements[0] || null;
  updateRoute();
}

async function init() {
  try {
    await initMap();

    const [settlements, centres] = await Promise.all([
      getJSON(`${API}/gis/settlements`),
      getJSON(`${API}/evacuation-centres`)
    ]);

    loadSettlements(settlements);
    loadCentres(centres);

    const startSelect = $("start-select");
    const destSelect = $("dest-select");

    if (startSelect) {
      startSelect.addEventListener("change", () => {
        state.selectedStart =
          state.settlements.find(s => s.id === startSelect.value) || null;
        updateRoute();
      });
    }

    if (destSelect) destSelect.addEventListener("change", updateRoute);

    $("find-route")?.addEventListener("click", () => {
      updateRoute();
      notify("Straight-line preview displayed. No road route or safe destination has been verified.");
    });

    $("zoom-in")?.addEventListener("click", () => state.map.zoomIn());
    $("zoom-out")?.addEventListener("click", () => state.map.zoomOut());

    $("reset-plan")?.addEventListener("click", resetPlan);
    $("reset-btn")?.addEventListener("click", resetPlan);

    updateRoute();

    const about = $("about-dialog");
    $("about-btn")?.addEventListener("click", () => about?.showModal?.());
    $("about-close")?.addEventListener("click", () => about?.close?.());

    setTimeout(() => state.map.invalidateSize(), 250);

    console.log("Evacuation Planning Leaflet map loaded.", {
      settlements: state.settlements.length,
      sampleCentres: state.centres.length
    });
  } catch (error) {
    console.error("Evacuation Planning initialisation failed:", error);
    notify("Map loading failed. Check the browser console and internet connection.");
  }
}

document.addEventListener("DOMContentLoaded", init);
</script>
"""

script_pattern = r'<script\b[^>]*>[\s\S]*?/\* ===== Config ===== \*/[\s\S]*?</script>'
html, script_count = re.subn(script_pattern, new_script, html, count=1)

if script_count != 1:
    raise SystemExit("STOP: Could not safely identify the existing planning JavaScript. No changes saved.")

file.write_text(html, encoding="utf-8")

print("SUCCESS: Evacuation Planning page patched.")
print(f"Backup: {backup}")
print("Leaflet map container:", "planning-leaflet" in html)
print("Real settlements API:", "/api/gis/settlements" in html)
print("Evacuation centres API:", "/api/evacuation-centres" in html)
