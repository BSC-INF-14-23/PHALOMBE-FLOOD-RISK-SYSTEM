
from flask import Blueprint, jsonify

from backend.database.database import get_connection


# Create nearest-centre API blueprint
nearest_centre_bp = Blueprint(
    "nearest_centres",
    __name__
)


# ==========================================
# GET NEAREST EVACUATION CENTRES
# ==========================================

@nearest_centre_bp.route(
    "/api/nearest-centres",
    methods=["GET"]
)
def get_nearest_centres():

    connection = get_connection()

    try:

        rows = connection.execute(
            """
            SELECT
                n.result_id,

                s.settlement_id,
                s.settlement_name,
                s.risk_level AS settlement_risk_level,

                c.centre_id,
                c.centre_name,
                c.centre_type,
                c.verification_status,

                n.distance_km,
                n.analysis_method

            FROM nearest_centre_results n

            INNER JOIN settlements s
                ON n.settlement_id = s.settlement_id

            INNER JOIN evacuation_centres c
                ON n.centre_id = c.centre_id

            ORDER BY s.settlement_name ASC
            """
        ).fetchall()

        results = [
            dict(row) for row in rows
        ]

        return jsonify({
            "status": "success",
            "count": len(results),
            "distance_type": "Straight-line distance",
            "data": results
        }), 200

    except Exception as error:

        return jsonify({
            "status": "error",
            "message": "Could not retrieve nearest-centre results.",
            "error": str(error)
        }), 500

    finally:
        connection.close()
