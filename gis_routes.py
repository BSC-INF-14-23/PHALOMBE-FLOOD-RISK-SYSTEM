"""
gis_routes.py  -  serves the prepared GIS GeoJSON files to the Leaflet map.

Drop this file next to your Flask app and register it ONCE:

    from gis_routes import gis_bp
    app.register_blueprint(gis_bp)

Files are read from outputs/web_integration/geojson of the GIS project.
Set the environment variable PHALOMBE_GEOJSON_DIR to point at that folder
(or edit DEFAULT_GEOJSON_DIR below). Nothing is written to SQLite and no
existing route is touched.

Endpoints (all GET, all return a GeoJSON FeatureCollection in EPSG:4326):
    /api/gis/boundary
    /api/gis/administrative-areas
    /api/gis/flood-risk
    /api/gis/settlements
    /api/gis/roads
    /api/gis/waterways
    /api/gis/water-bodies
    /api/gis/status          (which files are present and their feature counts)
"""
import json
import math
import os
from pathlib import Path

from flask import Blueprint, Response, jsonify, request
from shapely.geometry import LineString, Point, shape, mapping

DEFAULT_GEOJSON_DIR = (
    Path(__file__).resolve().parent
    / "data"
    / "processed"
    / "real_gis"
    / "geojson"
)
GEOJSON_DIR = Path(os.environ.get("PHALOMBE_GEOJSON_DIR", DEFAULT_GEOJSON_DIR))

LAYER_FILES = {
    "boundary": "phalombe_boundary.geojson",
    "administrative-areas": "administrative_areas.geojson",
    "flood-risk": "flood_risk_areas.geojson",
    "settlements": "settlements.geojson",
    "settlements-susceptibility": "settlements_susceptibility.geojson",
    "susceptibility-zones": "flood_susceptibility.geojson",
    "roads": "roads.geojson",
    "waterways": "waterways.geojson",
    "water-bodies": "water_bodies.geojson",
}

gis_bp = Blueprint("gis", __name__, url_prefix="/api/gis")

# path -> (mtime, raw bytes). Re-read automatically when the file changes.
_cache = {}


def _read_layer(name):
    path = GEOJSON_DIR / LAYER_FILES[name]
    if not path.is_file():
        raise FileNotFoundError(path.name)
    mtime = path.stat().st_mtime
    hit = _cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1], mtime
    raw = path.read_bytes()
    data = json.loads(raw)  # validates JSON
    if data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
        raise ValueError(f"{path.name} is not a GeoJSON FeatureCollection")
    _cache[path] = (mtime, raw)
    return raw, mtime


def _error(status, message):
    return jsonify({"error": message}), status


@gis_bp.route("/<name>")
def gis_layer(name):
    if name == "status":
        return gis_status()
    if name not in LAYER_FILES:
        return _error(404, f"Unknown GIS layer '{name}'. Available: {', '.join(LAYER_FILES)}")
    try:
        raw, mtime = _read_layer(name)
    except FileNotFoundError as exc:
        return _error(404, f"GIS file not found: {exc}. Run the web export script first.")
    except (ValueError, json.JSONDecodeError) as exc:
        return _error(500, f"GIS file is invalid: {exc}")
    etag = f'"{int(mtime)}-{len(raw)}"'
    if request.headers.get("If-None-Match") == etag:
        return Response(status=304)
    resp = Response(raw, mimetype="application/geo+json")
    resp.headers["ETag"] = etag
    resp.headers["Cache-Control"] = "public, max-age=300"
    return resp


def gis_status():
    report = {}
    for name in LAYER_FILES:
        try:
            raw, _ = _read_layer(name)
            report[name] = {"available": True, "features": len(json.loads(raw)["features"])}
        except Exception as exc:  # report, never crash
            report[name] = {"available": False, "problem": str(exc)}
    return jsonify({"geojson_dir": str(GEOJSON_DIR), "layers": report})


@gis_bp.route("/metadata")
def gis_metadata():
    """Expose the lineage and known limitations of the source layers."""
    return jsonify({
        "analysis_crs": "EPSG:32736 (recommended for metric analysis)",
        "delivery_crs": "EPSG:4326",
        "sources": {
            "district_boundary": {"file": LAYER_FILES["boundary"], "source": "geoBoundaries Malawi ADM2, locally processed", "features": 1},
            "administrative_areas": {"file": LAYER_FILES["administrative-areas"], "source": "geoBoundaries Malawi ADM3, locally processed", "features": 7},
            "flood_risk_reference": {"file": LAYER_FILES["flood-risk"], "source": "DCCMS Phalombe Climate Risk Map (2022), TA-level reference", "features": 7, "limitation": "Not local susceptibility, observed inundation, depth, probability or return period."},
            "settlements": {"file": LAYER_FILES["settlements"], "source": "Existing processed settlement layer (126 features); population field provenance requires source-side review", "features": 126},
            "roads": {"file": LAYER_FILES["roads"], "source": "Existing processed OpenStreetMap extract", "features": 12136},
            "waterways": {"file": LAYER_FILES["waterways"], "source": "Existing processed OpenStreetMap extract", "features": 333},
            "water_bodies": {"file": LAYER_FILES["water-bodies"], "source": "Existing processed OpenStreetMap extract", "features": 61},
            "elevation": {"available": True, "source": "Copernicus DEM GLO-30 DSM", "resolution_m": 30, "file": "research/flood_susceptibility_pipeline/phalombe_flood_outputs/data_raw/dem"},
            "modelled_susceptibility": {"available": (Path(__file__).resolve().parent / "data" / "processed" / "real_gis" / "geojson" / "flood_susceptibility.geojson").is_file(), "source": "PHB-FSM-v1.0 terrain model; see model_metadata.json", "web_classes": 3},
            "evacuation_facilities": {"available": False, "effect": "No facility layer with defensible provenance is available; sample DB records are excluded from GIS planning."}
        }
    })


@gis_bp.route("/destinations")
def gis_destinations():
    """TA centroid destination choices; explicitly not evacuation facilities."""
    try:
        data = json.loads((GEOJSON_DIR / LAYER_FILES["administrative-areas"]).read_text(encoding="utf-8"))
        items = []
        for feature in data.get("features", []):
            p = feature.get("properties", {})
            items.append({"centre_id": p.get("adm3_pcode") or p.get("adm3_name"),
                          "centre_name": p.get("adm3_name") or "Unnamed area",
                          "centre_type": "Traditional Authority area centroid",
                          "latitude": p.get("center_lat"), "longitude": p.get("center_lon"),
                          "verification_status": "Area centroid preview; not a facility",
                          "source": "geoBoundaries ADM3"})
        return jsonify({"status": "success", "count": len(items), "data": items,
                        "message": "Destinations are TA centroid previews, not evacuation facilities."})
    except (OSError, ValueError, KeyError) as exc:
        return _error(503, f"Administrative destinations unavailable: {exc}")


@gis_bp.route("/evacuation-plan", methods=["POST"])
def evacuation_plan():
    """Return a straight-line preview with raster and TA-level reference risk context."""
    payload = request.get_json(silent=True) or {}
    try:
        origin = Point(float(payload["origin"]["lng"]), float(payload["origin"]["lat"]))
        destination = Point(float(payload["destination"]["lng"]), float(payload["destination"]["lat"]))
    except (KeyError, TypeError, ValueError):
        return _error(400, "Provide origin and destination with numeric lat and lng.")
    if not all(math.isfinite(v) for v in (origin.x, origin.y, destination.x, destination.y)) or not (-180 <= origin.x <= 180 and -90 <= origin.y <= 90 and -180 <= destination.x <= 180 and -90 <= destination.y <= 90):
        return _error(400, "Coordinates are outside valid longitude/latitude ranges.")
    try:
        admins = json.loads((GEOJSON_DIR / LAYER_FILES["administrative-areas"]).read_text(encoding="utf-8"))["features"]
        risks = json.loads((GEOJSON_DIR / LAYER_FILES["flood-risk"]).read_text(encoding="utf-8"))["features"]
    except (OSError, ValueError, KeyError) as exc:
        return _error(503, f"Planning context unavailable: {exc}")

    def area_for(point):
        return next((f for f in admins if shape(f["geometry"]).covers(point)), None)
    def risk_for(area):
        if not area:
            return None
        p = area.get("properties", {})
        return next((r.get("properties", {}) for r in risks if r.get("properties", {}).get("adm3_pcode") == p.get("adm3_pcode")), None)

    line = LineString([origin, destination])
    crossed = []
    for feature in risks:
        polygon = shape(feature["geometry"])
        if line.intersects(polygon):
            props = feature.get("properties", {})
            crossed.append({"area": props.get("adm3_name"), "reference_category": props.get("flood_risk"), "source": props.get("risk_source"), "level_type": props.get("risk_level_type")})
    a, b = area_for(origin), area_for(destination)
    def label(area): return (area or {}).get("properties", {}).get("adm3_name")
    def risk_label(area):
        r = risk_for(area)
        return (r or {}).get("flood_risk")
    hazard_segments = []
    route_class_share = {"High": 0.0, "Medium": 0.0, "Low": 0.0, "Unclassified": 0.0}
    origin_modelled = destination_modelled = "Unclassified"
    try:
        import numpy as np
        import rasterio
        from pyproj import Transformer
        import shapely
        class_raster = (Path(__file__).resolve().parent / "research" / "flood_susceptibility_pipeline" /
                        "phalombe_flood_outputs" / "products" / "rasters" / "susceptibility_class_3level_30m_utm36s.tif")
        if class_raster.is_file():
            to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32736", always_xy=True).transform
            to_wgs = Transformer.from_crs("EPSG:32736", "EPSG:4326", always_xy=True).transform
            def project_coords(coords):
                x, y = to_utm(coords[:, 0], coords[:, 1])
                return np.column_stack((x, y))
            def geographic_coords(coords):
                x, y = to_wgs(coords[:, 0], coords[:, 1])
                return np.column_stack((x, y))
            projected_line = shapely.transform(line, project_coords)
            length_m = projected_line.length
            steps = max(1, int(math.ceil(length_m / 30)))
            projected_points = [projected_line.interpolate(length_m * i / steps) for i in range(steps + 1)]
            category_by_code = {0: "Unclassified", 1: "Low", 2: "Medium", 3: "High"}
            with rasterio.open(class_raster) as src:
                values = [int(v[0]) for v in src.sample([(p.x, p.y) for p in projected_points])]
            categories = [category_by_code.get(v, "Unclassified") for v in values]
            origin_modelled, destination_modelled = categories[0], categories[-1]
            total = max(1, len(categories))
            route_class_share = {k: round(100 * categories.count(k) / total, 1) for k in route_class_share}
            start = 0
            for i in range(1, len(categories) + 1):
                if i == len(categories) or categories[i] != categories[start]:
                    category = categories[start]
                    if category in ("High", "Medium"):
                        segment = LineString([projected_points[start], projected_points[i - 1]])
                        hazard_segments.append({"type": "Feature", "geometry": mapping(shapely.transform(segment, geographic_coords)),
                                                "properties": {"susceptibility": category, "route_type": "straight_line_preview"}})
                    start = i
    except Exception as exc:
        route_class_share = None
        model_sampling_problem = str(exc)
    else:
        model_sampling_problem = None
    return jsonify({
        "route_type": "straight_line_preview",
        "route": {"type": "Feature", "geometry": mapping(line), "properties": {"label": "Approximate straight-line preview; not a road route"}},
        "straight_line_distance_km": round(line.length * 111.32 * math.cos(math.radians((origin.y + destination.y) / 2)), 2),
        "origin_area": label(a), "origin_ta_reference": risk_label(a),
        "destination_area": label(b), "destination_ta_reference": risk_label(b),
        "intersected_ta_references": crossed,
        "origin_modelled_susceptibility": origin_modelled,
        "destination_modelled_susceptibility": destination_modelled,
        "straight_line_susceptibility_share_pct": route_class_share,
        "potentially_hazardous_segments": {"type": "FeatureCollection", "features": hazard_segments},
        "model_sampling_problem": model_sampling_problem,
        "warning": "The line is not a road route. Raster classes describe relative terrain susceptibility, not a forecast or confirmed hazard. Roads, live conditions, waterway crossings, facility suitability and field verification are not assessed; do not infer a safe destination."
    })
