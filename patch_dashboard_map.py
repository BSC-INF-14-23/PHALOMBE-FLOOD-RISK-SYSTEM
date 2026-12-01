from pathlib import Path
import re

path = Path("frontend/index.html")
html = path.read_text(encoding="utf-8")

# Safety checks: only patch the restored original dashboard.
if 'id="overview-map"' not in html:
    raise SystemExit("STOP: overview-map not found.")

if "dashboard-leaflet" in html:
    raise SystemExit("STOP: Leaflet patch already exists. No changes made.")

# 1. Replace ONLY the contents of the dashboard map container.
pattern = (
    r'(<div class="map-frame" id="overview-map"[^>]*>)'
    r'[\s\S]*?'
    r'(<div class="map-note">)[\s\S]*?(</div>\s*</div>)'
)

replacement = (
    r'\1'
    '<div id="dashboard-leaflet" '
    'aria-label="Interactive map of Phalombe District"></div>'
    r'\2'
    'DCCMS 2022 reference risk | OpenStreetMap geographic features'
    r'\3'
)

html, count = re.subn(pattern, replacement, html, count=1)
if count != 1:
    raise SystemExit("STOP: Could not safely identify the map container. No changes saved.")

# 2. Add Leaflet CSS and map-only styles.
html = html.replace(
    "</style>",
    """
#dashboard-leaflet {
  position:absolute;
  inset:0;
  width:100%;
  height:100%;
  z-index:1;
}
#overview-map .map-note {
  z-index:500;
  pointer-events:none;
}
.leaflet-popup-content {
  font-family:Inter,Arial,sans-serif;
  font-size:12px;
  line-height:1.5;
}
.leaflet-control-layers {
  border-radius:7px;
}
</style>""",
    1
)

# 3. Add Leaflet stylesheet.
html = html.replace(
    "</head>",
    """
<link rel="stylesheet"
 href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
</head>""",
    1
)

# 4. Add Leaflet library and an independent map script at the bottom.
map_script = r"""
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
(async function startPhalombeDashboardMap() {
  const container = document.getElementById("dashboard-leaflet");

  if (!container) {
    console.error("Dashboard map container was not found.");
    return;
  }

  if (!window.L) {
    container.innerHTML =
      '<div style="padding:20px;color:#a33">Leaflet could not load. Check your internet connection.</div>';
    return;
  }

  const map = L.map(container, {
    zoomControl: true,
    preferCanvas: true
  });

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; OpenStreetMap contributors'
  }).addTo(map);

  map.setView([-15.70, 35.67], 10);

  const colors = {
    Medium: "#e76f51",
    Low: "#f4d35e",
    Negligible: "#7fb069",
    Unknown: "#9aa3b2"
  };

  const escapeHTML = value => String(value ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;",
    '"': "&quot;", "'": "&#39;"
  })[c]);

  async function loadLayer(name) {
    const response = await fetch("/api/gis/" + name);
    if (!response.ok) {
      throw new Error(name + " returned HTTP " + response.status);
    }
    return response.json();
  }

  try {
    const [boundary, admin, flood, settlements, waterways, waterBodies] =
      await Promise.all([
        loadLayer("boundary"),
        loadLayer("administrative-areas"),
        loadLayer("flood-risk"),
        loadLayer("settlements"),
        loadLayer("waterways"),
        loadLayer("water-bodies")
      ]);

    const overlays = {};

    // DCCMS reference flood-risk classification by Traditional Authority.
    const floodLayer = L.geoJSON(flood, {
      style: feature => {
        const risk = feature.properties?.flood_risk || "Unknown";
        const color = colors[risk] || colors.Unknown;
        return {
          color,
          weight: 2,
          fillColor: color,
          fillOpacity: 0.38
        };
      },
      onEachFeature: (feature, layer) => {
        const p = feature.properties || {};
        layer.bindPopup(`
          <b>${escapeHTML(p.adm3_name || "Traditional Authority")}</b><br>
          Reference flood risk: <b>${escapeHTML(p.flood_risk || "Unknown")}</b><br>
          Likelihood: ${escapeHTML(p.flood_likelihood || "Not stated")}<br>
          Source: ${escapeHTML(p.risk_source || "DCCMS")}
          (${escapeHTML(p.source_year || "2022")})<br>
          <small>TA-level reference classification, not a precise flood boundary.</small>
        `);
      }
    }).addTo(map);
    overlays["DCCMS TA flood-risk classes"] = floodLayer;

    // Administrative boundaries.
    const adminLayer = L.geoJSON(admin, {
      style: {
        color: "#35445c",
        weight: 1.5,
        fillOpacity: 0
      },
      onEachFeature: (feature, layer) => {
        const p = feature.properties || {};
        layer.bindPopup(
          "<b>" + escapeHTML(p.adm3_name || "Traditional Authority") + "</b>"
        );
      }
    }).addTo(map);
    overlays["Traditional Authority boundaries"] = adminLayer;

    // Mapped OpenStreetMap settlement points.
    const settlementLayer = L.geoJSON(settlements, {
      pointToLayer: (feature, latlng) => L.circleMarker(latlng, {
        radius: 4,
        color: "#ffffff",
        weight: 1,
        fillColor: "#2457a7",
        fillOpacity: 0.95
      }),
      onEachFeature: (feature, layer) => {
        const p = feature.properties || {};
        layer.bindPopup(`
          <b>${escapeHTML(p.name || "Unnamed settlement")}</b><br>
          Traditional Authority: ${escapeHTML(p.adm3_name || "Not recorded")}<br>
          TA reference risk: ${escapeHTML(p.flood_risk || "Unknown")}<br>
          Population: ${Number(p.population) > 0
            ? escapeHTML(p.population) : "Not recorded"}<br>
          <small>Mapped OSM location; risk inherited from its TA.</small>
        `);
      }
    }).addTo(map);
    overlays["Mapped settlements"] = settlementLayer;

    // Waterways.
    const waterwayLayer = L.geoJSON(waterways, {
      style: {
        color: "#279bd1",
        weight: 2,
        opacity: 0.9
      },
      onEachFeature: (feature, layer) => {
        const p = feature.properties || {};
        layer.bindPopup(
          "<b>" + escapeHTML(p.name || "Unnamed waterway") +
          "</b><br>Type: " + escapeHTML(p.fclass || "Waterway")
        );
      }
    });
    overlays["Waterways"] = waterwayLayer;

    // Water bodies.
    const waterBodyLayer = L.geoJSON(waterBodies, {
      style: {
        color: "#168ac2",
        weight: 1.5,
        fillColor: "#52b8e8",
        fillOpacity: 0.45
      }
    });
    overlays["Water bodies"] = waterBodyLayer;

    L.control.layers(null, overlays, {
      collapsed: false,
      position: "topright"
    }).addTo(map);

    // District boundary and automatic map extent.
    const boundaryLayer = L.geoJSON(boundary, {
      style: {
        color: "#172b4d",
        weight: 3,
        fillOpacity: 0
      }
    }).addTo(map);

    const bounds = boundaryLayer.getBounds();
    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [25, 25] });
    }

    // Map legend.
    const legend = L.control({ position: "bottomleft" });
    legend.onAdd = function() {
      const div = L.DomUtil.create("div");
      div.style.cssText =
        "background:white;padding:10px 12px;border-radius:7px;" +
        "box-shadow:0 1px 6px #0003;font:12px/1.8 Arial,sans-serif";
      div.innerHTML = `
        <b>TA reference flood risk</b><br>
        <span style="color:${colors.Medium}">●</span> Medium<br>
        <span style="color:${colors.Low}">●</span> Low<br>
        <span style="color:${colors.Negligible}">●</span> Negligible<br>
        <span style="color:#2457a7">●</span> Mapped settlement
      `;
      return div;
    };
    legend.addTo(map);

    // Resize correctly when the dashboard layout changes.
    setTimeout(() => map.invalidateSize(), 300);
    window.addEventListener("resize", () => map.invalidateSize());

    console.log("Dashboard Leaflet map loaded:", {
      boundary: boundary.features?.length || 0,
      administrativeAreas: admin.features?.length || 0,
      floodRiskAreas: flood.features?.length || 0,
      settlements: settlements.features?.length || 0,
      waterways: waterways.features?.length || 0,
      waterBodies: waterBodies.features?.length || 0
    });

  } catch (error) {
    console.error("Dashboard map loading failed:", error);
    container.innerHTML =
      '<div style="padding:18px;color:#a33;background:white">' +
      '<b>Map data could not be loaded.</b><br>' +
      escapeHTML(error.message) +
      '</div>';
  }
})();
</script>
"""

html = html.replace("</body>", map_script + "\n</body>", 1)

# Confirm key pieces exist before saving.
checks = [
    'id="dashboard-leaflet"',
    'leaflet@1.9.4/dist/leaflet.css',
    'leaflet@1.9.4/dist/leaflet.js',
    'loadLayer("flood-risk")'
]
for item in checks:
    if item not in html:
        raise SystemExit("STOP: Validation failed: " + item)

path.write_text(html, encoding="utf-8")
print("SUCCESS: Dashboard map container and Leaflet integration added.")
print("Existing dashboard JavaScript was not replaced.")

