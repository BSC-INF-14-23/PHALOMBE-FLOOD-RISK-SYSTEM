
from flask import Blueprint, jsonify

from backend.database.database import get_connection


# Create the flood zones API blueprint
flood_zone_bp = Blueprint(
    "flood_zones",
    __name__
)


# ==========================================
# GET ALL FLOOD ZONES
# ==========================================

@flood_zone_bp.route("/api/flood-zones", methods=["GET"])
def get_flood_zones():

    connection = get_connection()

    try:

        rows = connection.execute(
            """
            SELECT
                flood_zone_id,
                external_id,
                zone_name,
                risk_level,
                description,
                source,
                source_layer
            FROM flood_zones
            ORDER BY zone_name ASC
            """
        ).fetchall()

        flood_zones = [
            dict(row) for row in rows
        ]

        return jsonify({
            "status": "success",
            "count": len(flood_zones),
            "data": flood_zones
        }), 200

    except Exception as error:

        return jsonify({
            "status": "error",
            "message": "Could not retrieve flood zones.",
            "error": str(error)
        }), 500

    finally:
        connection.close()
