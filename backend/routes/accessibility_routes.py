
from flask import Blueprint, jsonify

from backend.database.database import get_connection


# Create accessibility API blueprint
accessibility_bp = Blueprint(
    "accessibility",
    __name__
)


# ==========================================
# GET ACCESSIBILITY RESULTS
# ==========================================

@accessibility_bp.route(
    "/api/accessibility",
    methods=["GET"]
)
def get_accessibility_results():

    connection = get_connection()

    try:

        rows = connection.execute(
            """
            SELECT
                a.accessibility_id,

                s.settlement_id,
                s.settlement_name,
                s.risk_level AS settlement_risk_level,

                c.centre_id,
                c.centre_name,
                c.centre_type,

                a.route_distance_km,
                a.accessibility_status,
                a.route_exposure_status,
                a.analysis_notes

            FROM accessibility_results a

            INNER JOIN settlements s
                ON a.settlement_id = s.settlement_id

            INNER JOIN evacuation_centres c
                ON a.centre_id = c.centre_id

            ORDER BY s.settlement_name ASC
            """
        ).fetchall()

        results = [
            dict(row) for row in rows
        ]

        return jsonify({
            "status": "success",
            "count": len(results),
            "data": results
        }), 200

    except Exception as error:

        return jsonify({
            "status": "error",
            "message": "Could not retrieve accessibility results.",
            "error": str(error)
        }), 500

    finally:
        connection.close()
