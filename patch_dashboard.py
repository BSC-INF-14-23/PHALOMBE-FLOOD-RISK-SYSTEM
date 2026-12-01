from pathlib import Path
import re

p = Path("frontend/index.html")
html = p.read_text(encoding="utf-8")

# Add Leaflet CSS and dashboard-specific styles
if "leaflet@1.9.4" not in html:
    html = html.replace(
        "</head>",
        """
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
#overview-map { position:relative; }
#overview-map > svg { display:none !important; }
#dashboard-leaflet { position:absolute; inset:0; z-index:1; min-height:320px; }
#overview-map .map-note { z-index:500; background:rgba(255,255,255,.92); padding:7px 10px; border-radius:6px; }
.leaflet-popup-content-wrapper { border-radius:8px; }
.leaflet-popup-content { font:13px/1.5 Inter,Arial,sans-serif; }
.dash-stat { background:#fff; border:1px solid #e5e9f0; border-radius:10px; padding:14px; }
.dash-stat strong { display:block; font-size:25px; margin-top:6px; }
.dash-stat small { color:#687386; }
.dash-risk-row { display:flex; align-items:center; gap:8px; margin:9px 0; font-size:13px; }
.dash-risk-dot { width:11px; height:11px; border-radius:50%; flex:none; }
.dash-bar-track { height:9px; background:#edf0f4; border-radius:10px; overflow:hidden; flex:1; }
.dash-bar-fill { height:100%; border-radius:10px; }
.dash-table-note { color:#687386; font-size:12px; margin-top:8px; }
.leaflet-control-layers { border-radius:8px !important; }
</style>
</head>"""
    )

# Add Leaflet JavaScript before the dashboard script
if "leaflet@1.9.4/dist/leaflet.js" not in html:
    html = html.replace(
        "</body>",
        '<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>\n</body>'
    )

# Replace the illustrative SVG with the actual Leaflet map container
html, svg_count = re.subn(
    r"<svg\b[\s\S]*?</svg>",
    '<div id="dashboard-leaflet" aria-label="Interactive Phalombe geographic information map"></div>',
    html,
    count=1
)
if svg_count != 1:
    raise SystemExit("STOP: Could not locate the dashboard SVG. No changes saved.")

html = html.replace(
    "Placeholder picture: Leaflet map to be added",
    "Interactive GIS map | DCCMS 2022 reference classification"
)
html = html.replace('id="overview-map" role="img"', 'id="overview-map" role="region"')

# Replace the old dashboard JavaScript block containing CONFIG
new_js = r"""
<script>
(() => {
  "use strict";

  const API = "/api/gis/";
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({
    "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
  })[c]);

  const COLORS = {
    Medium:"#e76f51",
    Low:"#f4d35e",
    Negligible:"#7fb069",
    Unknown:"#9aa3b2"
  };

  let map = null;
  let resizeTimer = null;

  async function getLayer(name) {
    const response = await fetch(API + name);
    if (!response.ok) throw new Error("Could not load " + name + " (" + response.status + ")");
    return response.json();
  }

  function riskOf(properties) {
    const value = String(properties?.flood_risk || "Unknown").trim();
    return COLORS[value] ? value : "Unknown";
  }

  function featureCount(collection) {
    return collection?.features?.length || 0;
  }

  function initMap() {
    if (map || !window.L) return;

    map = L.map("dashboard-leaflet", {
      zoomControl:true,
      preferCanvas:true
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom:19,
      attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
    }).addTo(map);

    map.setView([-15.70, 35.67], 10);
  }

  function addGeoJson(collection, options) {
    if (!collection || !collection.features?.length) return null;
    return L.geoJSON(collection, options);
  }

  function popupForTA(p) {
    return `
      <strong>${esc(p.adm3_name || "Traditional Authority")}</strong><br>
      Reference flood risk: <b>${esc(p.flood_risk || "Not classified")}</b><br>
      Likelihood: ${esc(p.flood_likelihood || "Not stated")}<br>
      Source: ${esc(p.risk_source || "DCCMS")} (${esc(p.source_year || "2022")})<br>
      <small>Administrative-area reference classification, not a precise flood boundary.</small>
    `;
  }

  function popupForSettlement(p) {
    return `
      <strong>${esc(p.name || "Unnamed mapped settlement")}</strong><br>
      Traditional Authority: ${esc(p.adm3_name || "Not recorded")}<br>
      TA reference risk: ${esc(p.flood_risk || "Unknown")}<br>
      Population: ${Number(p.population) > 0 ? esc(p.population) : "Not recorded"}<br>
      <small>Settlement location from OpenStreetMap. Risk class inherited from its TA.</small>
    `;
  }

  function renderMapLayers(data) {
    initMap();

    const overlays = {};

    const flood = addGeoJson(data.flood, {
      style: feature => {
        const risk = riskOf(feature.properties);
        return {
          color:COLORS[risk],
          weight:2,
          opacity:0.95,
          fillColor:COLORS[risk],
          fillOpacity:0.34
        };
      },
      onEachFeature:(feature, layer) => layer.bindPopup(popupForTA(feature.properties))
    });
    if (flood) overlays["DCCMS TA flood-risk classification"] = flood;

    const admin = addGeoJson(data.admin, {
      style: {
        color:"#34445b",
        weight:1.5,
        opacity:0.9,
        fillOpacity:0
      },
      onEachFeature:(feature, layer) => {
        const p = feature.properties || {};
        layer.bindPopup(`<strong>${esc(p.adm3_name || "Traditional Authority")}</strong><br>Area: ${p.area_sqkm ? Number(p.area_sqkm).toFixed(1) + " km²" : "Not available"}`);
      }
    });
    if (admin) overlays["Traditional Authority boundaries"] = admin;

    const settlements = addGeoJson(data.settlements, {
      pointToLayer:(feature, latlng) => L.circleMarker(latlng, {
        radius:5,
        color:"#ffffff",
        weight:1.3,
        fillColor:"#2457a7",
        fillOpacity:0.95
      }),
      onEachFeature:(feature, layer) => layer.bindPopup(popupForSettlement(feature.properties || {}))
    });
    if (settlements) overlays["Mapped settlements"] = settlements;

    const waterways = addGeoJson(data.waterways, {
      style:{color:"#279bd1",weight:2,opacity:0.85},
      onEachFeature:(feature, layer) => {
        const p = feature.properties || {};
        layer.bindPopup(`<strong>${esc(p.name || "Unnamed waterway")}</strong><br>Type: ${esc(p.fclass || "Waterway")}`);
      }
    });
    if (waterways) overlays["Waterways"] = waterways;

    const waterBodies = addGeoJson(data.waterBodies, {
      style:{color:"#168ac2",weight:1.5,fillColor:"#52b8e8",fillOpacity:0.45},
      onEachFeature:(feature, layer) => {
        const p = feature.properties || {};
        layer.bindPopup(`<strong>${esc(p.name || "Water body")}</strong><br>Type: ${esc(p.fclass || "Water body")}`);
      }
    });
    if (waterBodies) overlays["Water bodies"] = waterBodies;

    // Keep the map readable on initial load.
    if (flood) flood.addTo(map);
    if (admin) admin.addTo(map);
    if (settlements) settlements.addTo(map);
    if (waterways) waterways.addTo(map);
    if (waterBodies) waterBodies.addTo(map);

    L.control.layers(null, overlays, {collapsed:false, position:"topright"}).addTo(map);

    const boundary = addGeoJson(data.boundary, {
      style:{color:"#172b4d",weight:3,fillOpacity:0}
    });
    if (boundary) {
      boundary.addTo(map);
      const bounds = boundary.getBounds();
      if (bounds.isValid()) map.fitBounds(bounds, {padding:[25,25]});
    }

    const legend = L.control({position:"bottomleft"});
    legend.onAdd = () => {
      const div = L.DomUtil.create("div");
      div.style.cssText = "background:white;padding:10px 12px;border-radius:8px;box-shadow:0 1px 6px #0003;font:12px Inter,Arial;line-height:1.8";
      div.innerHTML = `
        <b>TA reference flood risk</b><br>
        <span style="color:${COLORS.Medium}">●</span> Medium<br>
        <span style="color:${COLORS.Low}">●</span> Low<br>
        <span style="color:${COLORS.Negligible}">●</span> Negligible<br>
        <span style="color:#2457a7">●</span> Mapped settlement
      `;
      return div;
    };
    legend.addTo(map);

    setTimeout(() => map.invalidateSize(), 250);
  }

  function renderSummary(data) {
    const settlements = featureCount(data.settlements);
    const tas = featureCount(data.flood);
    const medium = data.flood.features.filter(f => riskOf(f.properties) === "Medium").length;

    $("summary-row").innerHTML = `
      <div class="dash-stat"><small>Mapped settlements</small><strong>${settlements}</strong><small>OSM mapped features</small></div>
      <div class="dash-stat"><small>Traditional Authorities</small><strong>${tas}</strong><small>With reference risk classification</small></div>
      <div class="dash-stat"><small>Medium-risk TAs</small><strong>${medium}</strong><small>DCCMS 2022 classification</small></div>
      <div class="dash-stat"><small>Verified evacuation centres</small><strong>Not integrated</strong><small>No verified centre dataset connected</small></div>
    `;
  }

  function renderRisk(data) {
    const counts = {Medium:0, Low:0, Negligible:0};
    data.flood.features.forEach(f => {
      const risk = riskOf(f.properties);
      if (counts[risk] !== undefined) counts[risk]++;
    });

    const total = Math.max(1, data.flood.features.length);
    $("risk-bar").innerHTML = ["Medium","Low","Negligible"].map(risk =>
      `<span title="${risk}: ${counts[risk]} TAs" style="display:inline-block;width:${counts[risk] / total * 100}%;height:100%;background:${COLORS[risk]}"></span>`
    ).join("");

    $("risk-list").innerHTML = ["Medium","Low","Negligible"].map(risk => `
      <div class="dash-risk-row">
        <span class="dash-risk-dot" style="background:${COLORS[risk]}"></span>
        <span style="flex:1">${risk}</span>
        <b>${counts[risk]} TAs</b>
      </div>
    `).join("") + `<p class="dash-table-note">DCCMS Phalombe Climate Risk Map (2022). These are Traditional Authority classifications, not precise flood extents or live conditions.</p>`;
  }

  function renderChart(data) {
    const counts = {};
    data.settlements.features.forEach(f => {
      const ta = f.properties?.adm3_name || "Unassigned";
      counts[ta] = (counts[ta] || 0) + 1;
    });

    const entries = Object.entries(counts).sort((a,b) => b[1] - a[1]);
    const max = Math.max(1, ...entries.map(x => x[1]));

    $("ta-chart").innerHTML = `
      <div style="font-size:12px;color:#687386;margin-bottom:12px">Mapped OSM settlement features by Traditional Authority — not population totals.</div>
      ${entries.map(([name,count]) => `
        <div style="display:flex;align-items:center;gap:10px;margin:10px 0;font-size:12px">
          <span style="width:115px;flex:none">${esc(name)}</span>
          <div class="dash-bar-track"><div class="dash-bar-fill" style="width:${count/max*100}%;background:#3268ae"></div></div>
          <b style="width:28px;text-align:right">${count}</b>
        </div>
      `).join("")}
    `;
  }

  function renderAreas(data) {
    const riskByTA = {};
    data.flood.features.forEach(f => {
      const p = f.properties || {};
      riskByTA[p.adm3_name] = riskOf(p);
    });

    const rows = data.settlements.features
      .filter(f => riskByTA[f.properties?.adm3_name] === "Medium")
      .slice(0, 8);

    $("areas-body").innerHTML = rows.length ? rows.map(f => {
      const p = f.properties || {};
      return `<tr>
        <td>${esc(p.name || "Unnamed settlement")}</td>
        <td>${esc(p.adm3_name || "Not recorded")}</td>
        <td>Not assessed</td>
        <td><span style="color:${COLORS.Medium};font-weight:600">Medium (TA-level)</span></td>
      </tr>`;
    }).join("") : `<tr><td colspan="4">No mapped settlements matched to Medium-risk TAs in this dataset.</td></tr>`;

    $("areas-count").textContent = `${rows.length} mapped settlements shown`;
  }

  function openAbout() {
    const dialog = $("about-dialog");
    if (!dialog) return;
    dialog.innerHTML = `
      <div style="padding:22px;max-width:540px">
        <h2>About this dashboard</h2>
        <p>This is a prototype decision-support system for exploring flood-risk reference information and mapped geographic features in Phalombe District, Malawi.</p>
        <h3>Data sources</h3>
        <ul>
          <li>DCCMS Phalombe Climate Risk Map (2022): Traditional Authority-level flood-risk classifications.</li>
          <li>OpenStreetMap: mapped settlements, waterways and water bodies.</li>
          <li>Administrative boundaries: mapped Traditional Authority and district boundaries.</li>
        </ul>
        <p><b>Important limitation:</b> TA-level risk classifications are not precise flood inundation boundaries, settlement-level predictions or real-time flood conditions. OSM settlement data may be incomplete. Population values of zero indicate that population was not recorded, not that nobody lives there.</p>
        <p>Evacuation centres and safe routes have not been verified or integrated into this dashboard. Do not use this prototype for real emergency decisions.</p>
        <button id="about-close" type="button">Close</button>
      </div>`;
    if (typeof dialog.showModal === "function") dialog.showModal();
  }

  function showToast(message) {
    const toast = $("toast");
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add("show");
    setTimeout(() => toast.classList.remove("show"), 3200);
  }

  async function init() {
    try {
      const [boundary, admin, flood, settlements, waterways, waterBodies] = await Promise.all([
        getLayer("boundary"),
        getLayer("administrative-areas"),
        getLayer("flood-risk"),
        getLayer("settlements"),
        getLayer("waterways"),
        getLayer("water-bodies")
      ]);

      const data = {boundary, admin, flood, settlements, waterways, waterBodies};

      renderSummary(data);
      renderRisk(data);
      renderChart(data);
      renderAreas(data);
      renderMapLayers(data);
      console.log("Phalombe Dashboard: live GIS layers loaded", {
        boundary:featureCount(boundary),
        TAs:featureCount(admin),
        floodRisk:featureCount(flood),
        settlements:featureCount(settlements),
        waterways:featureCount(waterways),
        waterBodies:featureCount(waterBodies)
      });
    } catch (error) {
      console.error(error);
      $("summary-row").innerHTML = `<div class="dash-stat">Dashboard data could not load: ${esc(error.message)}</div>`;
      showToast("Could not load GIS data. Check that Flask is running.");
    }
  }

  // Preserve the existing sidebar behaviour.
  const app = $("app");
  const menuBtn = $("menu-toggle");
  const scrim = $("scrim");
  const WIDE = window.matchMedia("(min-width: 1281px)");

  function applyLayout() {
    if (!app) return;
    app.classList.remove("rail", "menu-open");
    if (WIDE.matches) app.classList.add("rail");
    if (map) setTimeout(() => map.invalidateSize(), 300);
  }

  function closeMenu() {
    if (!app) return;
    app.classList.remove("menu-open");
    if (menuBtn) {
      menuBtn.setAttribute("aria-expanded", "false");
      menuBtn.setAttribute("aria-label", "Open menu");
    }
  }

  if (menuBtn) menuBtn.addEventListener("click", () => {
    if (WIDE.matches) {
      app.classList.toggle("rail");
    } else {
      app.classList.toggle("menu-open");
      const open = app.classList.contains("menu-open");
      menuBtn.setAttribute("aria-expanded", String(open));
      menuBtn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    }
    if (map) setTimeout(() => map.invalidateSize(), 350);
  });

  if (scrim) scrim.addEventListener("click", closeMenu);
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") closeMenu();
  });
  WIDE.addEventListener("change", applyLayout);
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => map?.invalidateSize(), 200);
  });

  const aboutBtn = $("about-btn");
  if (aboutBtn) aboutBtn.addEventListener("click", openAbout);

  const dialog = $("about-dialog");
  if (dialog) dialog.addEventListener("click", event => {
    if (event.target === dialog) dialog.close();
  });

  applyLayout();
  init();
})();
</script>
"""

pattern = r"<script>\s*[\s\S]*?const CONFIG\s*=\s*\{[\s\S]*?</script>"
html, script_count = re.subn(pattern, lambda m: new_js, html, count=1)
if script_count != 1:
    raise SystemExit("STOP: Could not identify the old dashboard script. No changes saved.")

p.write_text(html, encoding="utf-8")
print("Dashboard Leaflet patch applied.")
print("Backup: frontend/index.backup-before-leaflet.html")
