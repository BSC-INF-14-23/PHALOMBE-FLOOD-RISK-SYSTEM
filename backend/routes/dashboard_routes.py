
from flask import Blueprint, jsonify

from backend.database.database import get_connection


# Create dashboard API blueprint
dashboard_bp = Blueprint(
    "dashboard",
    __name__
)


# ==========================================
# GET DASHBOARD SUMMARY
# ==========================================

@dashboard_bp.route(
    "/api/dashboard/summary",
    methods=["GET"]
)
def get_dashboard_summary():

    connection = get_connection()

    try:

        # ----------------------------------
        # 1. TOTAL SETTLEMENTS
        # ----------------------------------

        total_settlements = connection.execute(
            """
            SELECT COUNT(*)
            FROM settlements
            """
        ).fetchone()[0]


        # ----------------------------------
        # 2. SETTLEMENTS WITH FLOOD EXPOSURE
        # ----------------------------------

        exposed_settlements = connection.execute(
            """
            SELECT COUNT(*)
            FROM settlements
            WHERE risk_level IN ('High', 'Medium', 'Low')
            """
        ).fetchone()[0]


        # ----------------------------------
        # 3. TOTAL EVACUATION CENTRES
        # ----------------------------------

        total_centres = connection.execute(
            """
            SELECT COUNT(*)
            FROM evacuation_centres
            """
        ).fetchone()[0]


        # ----------------------------------
        # 4. CENTRES REQUIRING VERIFICATION
        # ----------------------------------

        centres_requiring_verification = connection.execute(
            """
            SELECT COUNT(*)
            FROM evacuation_centres
            WHERE verification_status = 'Requires verification'
            """
        ).fetchone()[0]


        # ----------------------------------
        # 5. SETTLEMENT RISK BREAKDOWN
        # ----------------------------------

        risk_rows = connection.execute(
            """
            SELECT
                risk_level,
                COUNT(*) AS total
            FROM settlements
            GROUP BY risk_level
            ORDER BY risk_level ASC
            """
        ).fetchall()

        risk_breakdown = {
            row["risk_level"]: row["total"]
            for row in risk_rows
        }


        # ----------------------------------
        # 6. RESPONSE
        # ----------------------------------

        return jsonify({

            "status": "success",

            "data_status": "SYNTHETIC DEMONSTRATION DATA - NOT REAL PHALOMBE DATA",

            "summary": {

                "total_settlements": total_settlements,

                "settlements_with_recorded_flood_zone_exposure":
                    exposed_settlements,

                "total_potential_evacuation_centres":
                    total_centres,

                "centres_requiring_verification":
                    centres_requiring_verification

            },

            "settlement_risk_breakdown": risk_breakdown

        }), 200


    except Exception as error:

        return jsonify({

            "status": "error",

            "message": "Could not retrieve dashboard summary.",

            "error": str(error)

        }), 500


    finally:

        connection.close()
