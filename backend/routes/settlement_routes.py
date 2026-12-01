
from flask import Blueprint, jsonify

from backend.database.database import get_connection


# Create the settlements API blueprint
settlement_bp = Blueprint(
    "settlements",
    __name__
)


# ==========================================
# GET ALL SETTLEMENTS
# ==========================================

@settlement_bp.route("/api/settlements", methods=["GET"])
def get_settlements():

    connection = get_connection()

    try:
        # Retrieve all settlements from SQLite
        rows = connection.execute(
            """
            SELECT
                settlement_id,
                external_id,
                settlement_name,
                traditional_authority,
                latitude,
                longitude,
                risk_level,
                source
            FROM settlements
            ORDER BY settlement_name ASC
            """
        ).fetchall()

        # Convert database rows into dictionaries
        settlements = [
            dict(row) for row in rows
        ]

        # Return JSON response
        return jsonify({
            "status": "success",
            "count": len(settlements),
            "data": settlements
        }), 200

    except Exception as error:

        return jsonify({
            "status": "error",
            "message": "Could not retrieve settlements.",
            "error": str(error)
        }), 500

    finally:
        connection.close()
