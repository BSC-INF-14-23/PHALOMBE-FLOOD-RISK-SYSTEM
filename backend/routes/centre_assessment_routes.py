
from flask import Blueprint, jsonify

from backend.database.database import get_connection


# Create centre assessments API blueprint
centre_assessment_bp = Blueprint(
    "centre_assessments",
    __name__
)


# ==========================================
# GET ALL CENTRE ASSESSMENTS
# ==========================================

@centre_assessment_bp.route(
    "/api/centre-assessments",
    methods=["GET"]
)
def get_centre_assessments():

    connection = get_connection()

    try:

        rows = connection.execute(
            """
            SELECT
                a.assessment_id,

                c.centre_id,
                c.centre_name,
                c.centre_type,
                c.verification_status,

                a.flood_exposure_status,
                a.suitability_status,
                a.assessment_notes,
                a.assessment_date

            FROM centre_assessments a

            INNER JOIN evacuation_centres c
                ON a.centre_id = c.centre_id

            ORDER BY c.centre_name ASC
            """
        ).fetchall()

        assessments = [
            dict(row) for row in rows
        ]

        return jsonify({
            "status": "success",
            "count": len(assessments),
            "data": assessments
        }), 200

    except Exception as error:

        return jsonify({
            "status": "error",
            "message": "Could not retrieve centre assessments.",
            "error": str(error)
        }), 500

    finally:
        connection.close()
