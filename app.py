
from pathlib import Path
import os

from flask import Flask, jsonify, send_from_directory

# Existing API blueprints
from backend.routes.settlement_routes import settlement_bp
from backend.routes.flood_zone_routes import flood_zone_bp
from backend.routes.evacuation_centre_routes import evacuation_centre_bp
from backend.routes.nearest_centre_routes import nearest_centre_bp
from backend.routes.accessibility_routes import accessibility_bp
from backend.routes.centre_assessment_routes import centre_assessment_bp
from backend.routes.dashboard_routes import dashboard_bp

# GIS blueprint
from gis_routes import gis_bp


# ==========================================
# APPLICATION CONFIGURATION
# ==========================================

app = Flask(__name__)

FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"

@app.route("/assets/<path:filename>")
def frontend_assets(filename):
    return send_from_directory(FRONTEND_DIR / "assets", filename)




# ==========================================
# REGISTER API BLUEPRINTS
# ==========================================

app.register_blueprint(gis_bp)

app.register_blueprint(settlement_bp)
app.register_blueprint(flood_zone_bp)
app.register_blueprint(evacuation_centre_bp)
app.register_blueprint(nearest_centre_bp)
app.register_blueprint(accessibility_bp)
app.register_blueprint(centre_assessment_bp)
app.register_blueprint(dashboard_bp)


# ==========================================
# FRONTEND PAGES
# ==========================================

@app.route("/")
@app.route("/index.html")
def home():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/flood-map.html")
def flood_map():
    return send_from_directory(FRONTEND_DIR, "flood-map.html")


@app.route("/evacuation-centres.html")
def evacuation_centres():
    return send_from_directory(FRONTEND_DIR, "evacuation-centres.html")


@app.route("/evacuation-planning.html")
def evacuation_planning():
    return send_from_directory(FRONTEND_DIR, "evacuation-planning.html")


# ==========================================
# API INFORMATION
# ==========================================

@app.route("/api")
def api_info():
    return jsonify({
        "message": "Phalombe Flood Risk and Evacuation Support System API",
        "status": "Backend is running",
        "version": "1.0"
    })


# ==========================================
# HEALTH CHECK
# ==========================================

@app.route("/api/health")
def health():
    return jsonify({
        "status": "healthy",
        "application": "Phalombe Flood Risk System",
        "api_schema": "gis-susceptibility-v2"
    })


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PHALOMBE_PORT", "5000")), debug=False, use_reloader=False)
