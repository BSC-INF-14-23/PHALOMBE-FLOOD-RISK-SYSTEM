
import json
from pathlib import Path

from flask import Blueprint, jsonify



# Create the evacuation centres API blueprint
evacuation_centre_bp = Blueprint(
    "evacuation_centres",
    __name__
)


# ==========================================
# GET ALL EVACUATION CENTRES
# ==========================================

@evacuation_centre_bp.route(
    "/api/evacuation-centres",
    methods=["GET"]
)
def get_evacuation_centres():

    # Do not expose historic sample rows as real Phalombe facilities. A reviewed
    # GIS facility layer takes precedence; absent that, report an empty collection.
    facility_file = (Path(__file__).resolve().parents[2] / "data" / "processed" / "real_gis" / "geojson" / "evacuation_facilities.geojson")
    if facility_file.is_file():
        try:
            geojson = json.loads(facility_file.read_text(encoding="utf-8"))
            features = geojson.get("features", [])
            return jsonify({"status": "success", "count": len(features), "data": [
                {**(f.get("properties") or {}), "geometry": f.get("geometry")} for f in features
            ], "source": "processed GIS facility layer", "verification_status": "Requires field verification"}), 200
        except (OSError, ValueError) as error:
            return jsonify({"status": "error", "message": "Evacuation facility layer is invalid.", "error": str(error)}), 500

    return jsonify({"status": "success", "count": 0, "data": [], "source": None,
                    "message": "No sourced candidate facility dataset is available. Synthetic database sample locations are intentionally excluded."}), 200

