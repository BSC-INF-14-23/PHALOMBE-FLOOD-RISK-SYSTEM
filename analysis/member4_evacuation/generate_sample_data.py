
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point, LineString, Polygon


# --------------------------------------------------
# 1. PROJECT PATHS AND SETTINGS
# --------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parents[2]

OUTPUT_DIR = PROJECT_DIR / "data" / "processed"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT_DIR / "phalombe_sample_data.gpkg"

# Projected coordinate system.
# All coordinates below are synthetic demonstration coordinates.
CRS = "EPSG:32736"

SAMPLE_SOURCE = "SYNTHETIC DEMONSTRATION DATA - NOT REAL PHALOMBE DATA"


# --------------------------------------------------
# 2. SAMPLE SETTLEMENTS
# --------------------------------------------------

settlements = gpd.GeoDataFrame(
    [
        {
            "sample_id": "S001",
            "settlement_name": "Sample Settlement A",
            "risk_level": "High",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Point(780000, 8250000),
        },
        {
            "sample_id": "S002",
            "settlement_name": "Sample Settlement B",
            "risk_level": "Medium",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Point(782000, 8251500),
        },
        {
            "sample_id": "S003",
            "settlement_name": "Sample Settlement C",
            "risk_level": "Low",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Point(784000, 8249500),
        },
        {
            "sample_id": "S004",
            "settlement_name": "Sample Settlement D",
            "risk_level": "Unknown",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Point(785000, 8252500),
        },
    ],
    crs=CRS,
)


# --------------------------------------------------
# 3. SAMPLE FLOOD-RISK ZONES
# --------------------------------------------------

flood_zones = gpd.GeoDataFrame(
    [
        {
            "sample_id": "F001",
            "zone_name": "Sample High Risk Zone",
            "risk_level": "High",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Polygon([
                (779000, 8249000),
                (781500, 8249000),
                (781500, 8251000),
                (779000, 8251000),
            ]),
        },
        {
            "sample_id": "F002",
            "zone_name": "Sample Medium Risk Zone",
            "risk_level": "Medium",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Polygon([
                (781500, 8251000),
                (783500, 8251000),
                (783500, 8253000),
                (781500, 8253000),
            ]),
        },
        {
            "sample_id": "F003",
            "zone_name": "Sample Low Risk Zone",
            "risk_level": "Low",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Polygon([
                (783500, 8248500),
                (785500, 8248500),
                (785500, 8250000),
                (783500, 8250000),
            ]),
        },
    ],
    crs=CRS,
)


# --------------------------------------------------
# 4. SAMPLE ROADS
# --------------------------------------------------

roads = gpd.GeoDataFrame(
    [
        {
            "sample_id": "R001",
            "road_name": "Sample Main Road",
            "road_type": "Primary",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": LineString([
                (778500, 8249500),
                (781000, 8250500),
                (783000, 8251500),
                (785500, 8252000),
            ]),
        },
        {
            "sample_id": "R002",
            "road_name": "Sample Access Road A",
            "road_type": "Secondary",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": LineString([
                (780000, 8250000),
                (780500, 8252000),
                (782000, 8253000),
            ]),
        },
        {
            "sample_id": "R003",
            "road_name": "Sample Access Road B",
            "road_type": "Secondary",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": LineString([
                (783000, 8251500),
                (784000, 8249500),
                (785000, 8248500),
            ]),
        },
    ],
    crs=CRS,
)


# --------------------------------------------------
# 5. SAMPLE RIVERS
# --------------------------------------------------

rivers = gpd.GeoDataFrame(
    [
        {
            "sample_id": "W001",
            "river_name": "Sample River A",
            "waterway_type": "River",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": LineString([
                (779000, 8253000),
                (780000, 8252000),
                (781000, 8250500),
                (782500, 8249000),
                (784000, 8248000),
            ]),
        },
        {
            "sample_id": "W002",
            "river_name": "Sample Stream B",
            "waterway_type": "Stream",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": LineString([
                (783000, 8253500),
                (783500, 8252000),
                (784000, 8250500),
            ]),
        },
    ],
    crs=CRS,
)


# --------------------------------------------------
# 6. SAMPLE ADMINISTRATIVE BOUNDARY
# --------------------------------------------------

boundaries = gpd.GeoDataFrame(
    [
        {
            "sample_id": "B001",
            "boundary_name": "Sample Demonstration Area",
            "boundary_type": "Illustrative boundary",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Polygon([
                (778000, 8247500),
                (786000, 8247500),
                (786000, 8254000),
                (778000, 8254000),
                (778000, 8247500),
            ]),
        }
    ],
    crs=CRS,
)


# --------------------------------------------------
# 7. SAMPLE POTENTIAL EVACUATION CENTRES
# --------------------------------------------------

centres = gpd.GeoDataFrame(
    [
        {
            "sample_id": "C001",
            "centre_name": "Sample Centre A",
            "centre_type": "School",
            "verification_status": "Requires verification",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Point(782000, 8250000),
        },
        {
            "sample_id": "C002",
            "centre_name": "Sample Centre B",
            "centre_type": "Community building",
            "verification_status": "Requires verification",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Point(784500, 8251500),
        },
        {
            "sample_id": "C003",
            "centre_name": "Sample Centre C",
            "centre_type": "School",
            "verification_status": "Requires verification",
            "data_status": "SYNTHETIC",
            "source": SAMPLE_SOURCE,
            "geometry": Point(779500, 8252500),
        },
    ],
    crs=CRS,
)


# --------------------------------------------------
# 8. WRITE ALL SIX LAYERS TO ONE GEOPACKAGE
# --------------------------------------------------

if OUTPUT_FILE.exists():
    OUTPUT_FILE.unlink()

layers = {
    "sample_settlements": settlements,
    "sample_flood_zones": flood_zones,
    "sample_roads": roads,
    "sample_rivers": rivers,
    "sample_boundaries": boundaries,
    "sample_evacuation_centres": centres,
}

for layer_name, geodataframe in layers.items():

    geodataframe.to_file(
        OUTPUT_FILE,
        layer=layer_name,
        driver="GPKG",
        engine="pyogrio",
    )

    print(f"Created layer: {layer_name} ({len(geodataframe)} features)")


# --------------------------------------------------
# 9. SAVE A DATA DISCLAIMER
# --------------------------------------------------

DISCLAIMER_FILE = OUTPUT_DIR / "SAMPLE_DATA_NOTICE.txt"

DISCLAIMER_FILE.write_text(
    """
PHALOMBE FLOOD RISK SYSTEM - SAMPLE DATA NOTICE

The GeoPackage in this folder contains synthetic demonstration data.

The coordinates and geometries were created for software development
and testing purposes only.

They are NOT verified geographic locations in Phalombe District.

The flood-risk classifications are illustrative and do not represent
official flood hazard assessments.

The evacuation centres are fictional demonstration features.
They are not real or verified evacuation facilities.

Do not use these data for real-world emergency planning or decision-making.

Replace these layers with properly sourced and validated geographic
datasets before reporting actual project findings.

University prototype, decision-support only, not for live emergency use.
""".strip(),
    encoding="utf-8",
)


# --------------------------------------------------
# 10. FINAL SUMMARY
# --------------------------------------------------

print("\n------------------------------------")
print("SAMPLE GEOPACKAGE CREATED!")
print("------------------------------------")
print(f"File: {OUTPUT_FILE}")
print(f"CRS: {CRS}")
print(f"Number of layers: {len(layers)}")
print(f"Total features: {sum(len(gdf) for gdf in layers.values())}")
print("All features are marked SYNTHETIC.")
print("------------------------------------")
