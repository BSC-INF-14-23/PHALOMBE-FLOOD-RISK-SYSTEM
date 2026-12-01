from pathlib import Path
import re
import shutil

path = Path("frontend/evacuation-centres.html")
html = path.read_text(encoding="utf-8")

# Safety backup
backup = path.with_name("evacuation-centres.backup-before-leaflet.html")
if not backup.exists():
    shutil.copy2(path, backup)

# 1. Replace the SVG map with a Leaflet map container
pattern = r'(?s)<div class="map-frame" id="centres-map"[^>]*>.*?</div>\s*(?=<!-- 3\. Centres table)'
replacement = '''<div class="map-frame" id="centres-map" role="region" aria-label="Phalombe GIS map showing potential evacuation centre sample locations">
        <div id="centres-leaflet"></div>
        <div class="map-note">Real GIS reference layers · Blue markers are synthetic sample locations</div>
      </div>

      '''
html, n = re.subn(pattern, replacement, html, count=1)
if n != 1:
    raise SystemExit("STOP: Could not safely locate the map container.")

# 2. Add Leaflet CSS and map-specific styling
leaflet_css = '<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">'
if "leaflet@1.9.4/dist/leaflet.css" not in html:
    html = html.replace("</head>", leaflet_css + "\n</head>", 1)

map_css = """
#centres-leaflet { position:absolute; inset:0; width:100%; height:100%; z-index:1; background:#e8edf0; }
#centres-map .map-note { z-index:600; pointer-events:none; }
.centre-marker { display:block; width:17px; height:17px; border-radius:50%; background:#1D5FD1; border:3px solid #fff; box-shadow:0 1px 7px rgba(0,0,0,.55); }
.centre-marker.dim { opacity:.2; }
.centre-marker.selected { background:#F28C28; transform:scale(1.35); }
.centre-popup-title { font-weight:700; margin-bottom:5px; }
.centre-popup-warning { color:#a15b00; font-weight:600; margin-top:5px; }
.leaflet-control-layers { border-radius:8px !important; }
"""
html = html.replace("</style>", map_css + "\n</style>", 1)

# 3. Add Leaflet JS before the page script
leaflet_js = '<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>\n'
if "leaflet@1.9.4/dist/leaflet.js" not in html:
    html = html.replace("<script>", leaflet_js + "<script>", 1)

# 4. Replace the page JavaScript with API-backed centre data and Leaflet
new_script = r'''<script>
/* ===== Configuration ===== */
const CONFIG = { API_BASE: "/api", GIS_BASE: "/api/gis" };

const state = {
  centres: [],
  selectedId: null,
  query: "",
  ta: "all",
  type: "all",
  status: "all",
  exposure: "all"
};

const STATUS_LABEL = {
  verify: "Requires verification",
  exposed: "Potentially flood-exposed",
  verified: "Verification status unavailable"
};
const STATUS_COLOR = {
  verify: "#1D5FD1",
  exposed: "#D93025",
  verified: "#7A8294"
};
const STATUS_NOTE = {
  verify: "This is an illustrative sample location. Its suitability, access, condition and flood safety have not been verified.",
  exposed: "Potential flood exposure requires assessment. Do not treat this location as a safe shelter.",
  verified: "No verified suitability information is available for this record."
};
const PAGE_FILES = {
  dashboard: "index.html",
  "flood-map": "flood-map.html",
  centres: "evacuation-centres.html",
  planning: "evacuation-planning.html"
};

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({
    "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
  }[c]));
}

/* ===== Leaflet map ===== */
const map = L.map("centres-leaflet", {
  zoomControl: true,
  preferCanvas: true
}).setView([-15.8, 35.63], 10);

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
}).addTo(map);

const centreMarkers = new Map();
const overlayLayers = {};

function riskStyle(feature) {
  const p = feature.properties || {};
  const risk = String(p.risk_class || p.risk_level || "").toLowerCase();
  const styles = {
    medium: {color:"#e76f51", fillColor:"#e76f51"},
    low: {color:"#d5a928", fillColor:"#f4d35e"},
    negligible: {color:"#7fb069", fillColor:"#7fb069"}
  };
  return {
    ... (styles[risk] || {color:"#8993a2", fillColor:"#b5bdc7"}),
    weight: 1.5,
    opacity: .9,
    fillOpacity: .32
  };
}

function addGeoJson(name, label, style, pointStyle) {
  return fetch(CONFIG.GIS_BASE + "/" + name)
    .then(r => {
      if (!r.ok) throw new Error(label + " layer returned HTTP " + r.status);
      return r.json();
    })
    .then(data => {
      const layer = L.geoJSON(data, {
        style: style || undefined,
        pointToLayer: pointStyle || undefined,
        onEachFeature: (feature, layerFeature) => {
          const p = feature.properties || {};
          const details = Object.entries(p)
            .filter(([k,v]) => v !== null && v !== undefined && String(v).trim() !== "")
            .slice(0, 7)
            .map(([k,v]) => "<b>" + escapeHtml(k.replaceAll("_"," ")) + ":</b> " + escapeHtml(v))
            .join("<br>");
          if (details) layerFeature.bindPopup("<div style='max-width:260px'>" + details + "</div>");
        }
      });
      overlayLayers[label] = layer;
      return layer;
    })
    .catch(err => {
      console.warn("Could not load " + label + ":", err);
      return null;
    });
}

async function loadMapLayers() {
  const boundary = await addGeoJson("boundary", "District boundary", {
    color:"#26384a", weight:3, fill:false, opacity:.9
  });

  const admin = await addGeoJson("administrative-areas", "Traditional Authority areas", feature => ({
    color:"#60758b", weight:1, fillColor:"#dce5ed", fillOpacity:.08
  }));

  const flood = await addGeoJson("flood-risk", "DCCMS flood-risk classification", riskStyle);

  const settlements = await addGeoJson("settlements", "Mapped settlements", null,
    (feature, latlng) => L.circleMarker(latlng, {
      radius:3, color:"#26384a", weight:1, fillColor:"#fff", fillOpacity:.9
    })
  );

  const waterways = await addGeoJson("waterways", "Waterways", {
    color:"#258ac0", weight:1.7, opacity:.8
  });

  const waterBodies = await addGeoJson("water-bodies", "Water bodies", {
    color:"#258ac0", weight:1, fillColor:"#55b9df", fillOpacity:.45
  });

  // Add useful reference layers without overwhelming the map.
  [boundary, admin, flood, settlements, waterways, waterBodies]
    .filter(Boolean)
    .forEach(layer => layer.addTo(map));

  L.control.layers(
    {"OpenStreetMap": L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom:19,
      attribution:'&copy; OpenStreetMap contributors'
    })},
    overlayLayers,
    {collapsed:false}
  ).addTo(map);

  if (boundary && boundary.getBounds().isValid()) {
    map.fitBounds(boundary.getBounds(), {padding:[20,20]});
  }
}

/* ===== Centre data ===== */
async function getCentres() {
  const response = await fetch(CONFIG.API_BASE + "/evacuation-centres");
  if (!response.ok) throw new Error("Evacuation-centres API returned HTTP " + response.status);

  const payload = await response.json();
  const records = Array.isArray(payload) ? payload : (payload.data || []);

  return records.map(c => ({
    id: Number(c.centre_id),
    name: c.centre_name || "Unnamed sample location",
    ta: c.traditional_authority || c.ta || "Not provided",
    type: c.centre_type || "Unspecified",
    status: "verify",
    exposure: "Unknown",
    latitude: Number(c.latitude),
    longitude: Number(c.longitude),
    location_description: c.location_description || "No location description supplied",
    source: c.source || "Source not supplied",
    verification_status: c.verification_status || "Requires verification"
  })).filter(c =>
    Number.isFinite(c.latitude) &&
    Number.isFinite(c.longitude) &&
    c.latitude >= -90 && c.latitude <= 90 &&
    c.longitude >= -180 && c.longitude <= 180
  );
}

function matches(c) {
  const q = state.query.trim().toLowerCase();
  const textOk = !q || [c.name, c.ta, c.type].some(v =>
    String(v).toLowerCase().includes(q)
  );
  return textOk &&
    (state.ta === "all" || c.ta === state.ta) &&
    (state.type === "all" || c.type === state.type) &&
    (state.status === "all" || c.status === state.status) &&
    (state.exposure === "all" || c.exposure === state.exposure);
}

/* ===== Leaflet centre markers ===== */
function drawMarkers() {
  state.centres.forEach(c => {
    const icon = L.divIcon({
      className: "",
      html: '<span class="centre-marker" data-id="' + c.id + '"></span>',
      iconSize: [23,23],
      iconAnchor: [11,11]
    });

    const marker = L.marker([c.latitude, c.longitude], {
      icon,
      title: c.name,
      keyboard: true
    });

    marker.bindPopup(
      '<div class="centre-popup-title">' + escapeHtml(c.name) + '</div>' +
      '<b>Type:</b> ' + escapeHtml(c.type) + '<br>' +
      '<b>TA:</b> ' + escapeHtml(c.ta) + '<br>' +
      '<b>Status:</b> Requires verification<br>' +
      '<b>Flood exposure:</b> Unknown' +
      '<div class="centre-popup-warning">Synthetic demonstration location — not a verified shelter.</div>'
    );

    marker.on("click", () => selectCentre(c.id));
    marker.addTo(map);
    centreMarkers.set(c.id, marker);
  });
}

/* ===== Table, chips and filters ===== */
function renderChips() {
  const count = status => state.centres.filter(c =>
    status === "all" || c.status === status
  ).length;

  ["all", "verify", "exposed", "verified"].forEach(status => {
    const el = document.getElementById("n-" + status);
    if (el) el.textContent = count(status);
  });

  document.querySelectorAll(".chip").forEach(b =>
    b.setAttribute("aria-pressed", String(b.dataset.status === state.status))
  );
}

function renderTable() {
  const rows = state.centres.filter(matches);
  document.getElementById("shown-count").textContent =
    rows.length + " of " + state.centres.length + " shown";

  document.getElementById("centres-body").innerHTML = rows.map(c => `
    <tr data-id="${c.id}" class="${c.id === state.selectedId ? "selected" : ""}">
      <td class="name">${escapeHtml(c.name)}</td>
      <td>${escapeHtml(c.ta)}</td>
      <td>${escapeHtml(c.type)}</td>
      <td><span class="badge badge-verify">Requires verification</span></td>
      <td>Unknown</td>
      <td><button class="small-btn" data-details="${c.id}">Details</button></td>
    </tr>`).join("");

  document.getElementById("empty").hidden = rows.length > 0;

  document.querySelectorAll("#centres-body tr").forEach(tr =>
    tr.addEventListener("click", () => selectCentre(Number(tr.dataset.id)))
  );
  document.querySelectorAll("[data-details]").forEach(b =>
    b.addEventListener("click", e => {
      e.stopPropagation();
      selectCentre(Number(b.dataset.details));
    })
  );

  state.centres.forEach(c => {
    const marker = centreMarkers.get(c.id);
    if (!marker) return;
    const el = marker.getElement();
    const dot = el && el.querySelector(".centre-marker");
    if (dot) dot.classList.toggle("dim", !matches(c));
  });

  renderChips();
}

/* ===== Centre selection and details ===== */
function selectCentre(id) {
  state.selectedId = id;

  document.querySelectorAll(".centre-marker").forEach(el =>
    el.classList.toggle("selected", Number(el.dataset.id) === id)
  );
  document.querySelectorAll("#centres-body tr").forEach(tr =>
    tr.classList.toggle("selected", Number(tr.dataset.id) === id)
  );

  const marker = centreMarkers.get(id);
  if (marker) {
    map.setView(marker.getLatLng(), Math.max(map.getZoom(), 13));
    marker.openPopup();
  }
  renderDrawer();
}

function renderDrawer() {
  const drawer = document.getElementById("drawer");
  const c = state.centres.find(x => x.id === state.selectedId);
  if (!c) {
    drawer.classList.remove("open");
    return;
  }

  drawer.innerHTML = `
    <div class="drawer-head">
      <h2 class="card-title">Centre details</h2>
      <button class="icon-btn" id="close-drawer" aria-label="Close details">×</button>
    </div>
    <div class="drawer-name">${escapeHtml(c.name)}</div>
    <div><span class="badge badge-verify">Requires verification</span></div>
    <div style="margin-top:10px">
      <div class="info-row"><span>Type</span><span>${escapeHtml(c.type)}</span></div>
      <div class="info-row"><span>Traditional Authority</span><span>${escapeHtml(c.ta)}</span></div>
      <div class="info-row"><span>Flood exposure</span><span>Unknown</span></div>
      <div class="info-row"><span>Coordinates</span><span>${c.latitude.toFixed(5)}, ${c.longitude.toFixed(5)}</span></div>
      <div class="info-row"><span>Location note</span><span>${escapeHtml(c.location_description)}</span></div>
    </div>
    <div class="notice notice-verify">${STATUS_NOTE.verify}</div>
    <p class="table-note">Source: ${escapeHtml(c.source)}</p>
    <div class="drawer-actions">
      <button class="btn" id="plan-btn">Plan evacuation</button>
      <button class="btn btn-secondary" id="close-btn">Close</button>
    </div>`;

  drawer.classList.add("open");

  const close = () => {
    state.selectedId = null;
    document.querySelectorAll(".centre-marker.selected, #centres-body tr.selected")
      .forEach(el => el.classList.remove("selected"));
    renderDrawer();
  };

  document.getElementById("close-drawer").addEventListener("click", close);
  document.getElementById("close-btn").addEventListener("click", close);
  document.getElementById("plan-btn").addEventListener("click", () => {
    window.location.href = PAGE_FILES.planning + "?to=" + c.id;
  });
}

/* ===== Filters ===== */
function fillSelect(id, values) {
  const select = document.getElementById(id);
  [...new Set(values)].sort().forEach(value => {
    if (!value || value === "Not provided") return;
    const option = document.createElement("option");
    option.value = value;
    option.textContent = value;
    select.appendChild(option);
  });
}

document.getElementById("search").addEventListener("input", e => {
  state.query = e.target.value;
  renderTable();
});
document.getElementById("f-ta").addEventListener("change", e => {
  state.ta = e.target.value;
  renderTable();
});
document.getElementById("f-type").addEventListener("change", e => {
  state.type = e.target.value;
  renderTable();
});
document.getElementById("f-exposure").addEventListener("change", e => {
  state.exposure = e.target.value;
  renderTable();
});
document.querySelectorAll(".chip").forEach(b =>
  b.addEventListener("click", () => {
    state.status = b.dataset.status;
    renderTable();
  })
);

/* ===== About dialog ===== */
const aboutDialog = document.getElementById("about-dialog");
document.getElementById("about-btn").addEventListener("click", () => {
  setMenuOpen(false);
  aboutDialog.showModal();
});
document.getElementById("about-close").addEventListener("click", () => aboutDialog.close());

/* ===== Menu behaviour ===== */
const app = document.getElementById("app");
const menuBtn = document.getElementById("menu-toggle");
const WIDE = window.matchMedia("(min-width: 1281px)");

function setMenuOpen(open) {
  app.classList.toggle("menu-open", open);
  menuBtn.setAttribute("aria-expanded", String(open));
  menuBtn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
  setTimeout(() => map.invalidateSize(), 220);
}

function applyLayout() {
  app.classList.toggle("rail", !WIDE.matches);
  setMenuOpen(false);
}

menuBtn.addEventListener("click", () => {
  if (WIDE.matches) {
    app.classList.toggle("rail");
    setTimeout(() => map.invalidateSize(), 220);
  } else {
    setMenuOpen(!app.classList.contains("menu-open"));
  }
});
document.getElementById("scrim").addEventListener("click", () => setMenuOpen(false));
document.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  setMenuOpen(false);
  if (state.selectedId) document.getElementById("close-btn")?.click();
});
WIDE.addEventListener("change", applyLayout);
applyLayout();

/* ===== Toast ===== */
let toastTimer;
function showToast(message) {
  const toast = document.getElementById("toast");
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 3000);
}

/* ===== Initialisation ===== */
(async function init() {
  try {
    await loadMapLayers();
    state.centres = await getCentres();

    fillSelect("f-ta", state.centres.map(c => c.ta));
    fillSelect("f-type", state.centres.map(c => c.type));

    drawMarkers();
    renderTable();

    if (state.centres.length) {
      const group = L.featureGroup([...centreMarkers.values()]);
      // Keep the district-wide view while showing all illustrative sample markers.
      if (!overlayLayers["District boundary"]) map.fitBounds(group.getBounds(), {padding:[30,30]});
    }

    setTimeout(() => map.invalidateSize(), 250);
  } catch (error) {
    console.error(error);
    showToast("Could not load centre records. Check the Flask API.");
  }
})();
</script>'''

html, n = re.subn(r'(?s)<script>\s*/\* ===== Config ===== \*/.*?</script>', new_script, html, count=1)
if n != 1:
    raise SystemExit("STOP: Could not safely replace the existing page script.")

# 5. Correct the page's data description
html = html.replace(
    "Everything on this page is made-up demonstration data. Centre names, types, statuses and exposure levels are placeholders, not real Phalombe records.",
    "The map uses real reference GIS layers for Phalombe. The three potential-centre records and their coordinates are synthetic demonstration data, not verified real facilities."
)
html = html.replace(
    "Schools and other buildings are listed as potential centres only. None has been verified as a safe shelter.",
    "All displayed sample centre locations require field verification. No location on this page is confirmed as a safe shelter."
)
html = html.replace(
    "Schools are listed as potential centres only. None has been verified as a safe shelter.",
    "Sample centre coordinates are illustrative only. None has been verified as a safe shelter."
)

# Save only after every replacement passed
path.write_text(html, encoding="utf-8")
print("SUCCESS: Potential Evacuation Centres page converted to Leaflet.")
print("Backup:", backup)
print("Leaflet CSS:", "leaflet@1.9.4/dist/leaflet.css" in html)
print("Leaflet JS:", "leaflet@1.9.4/dist/leaflet.js" in html)
print("Real GIS endpoints:", all(x in html for x in [
    'addGeoJson("boundary"',
    'addGeoJson("administrative-areas"',
    'addGeoJson("flood-risk"',
    'addGeoJson("settlements"',
    'addGeoJson("waterways"',
    'addGeoJson("water-bodies"'
]))
