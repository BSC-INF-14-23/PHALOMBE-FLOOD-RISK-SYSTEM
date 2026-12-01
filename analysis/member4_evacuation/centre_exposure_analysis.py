
from pathlib import Path

import geopandas as gpd


# -----------------------------------
# 1. PROJECT PATHS
# -----------------------------------

PROJECT_DIR = Path(__file__).resolve().parents[2]

SAMPLE_FILE = (
    PROJECT_DIR
    / "data"
    / "processed"
    / "phalombe_sample_data.gpkg"
)

OUTPUT_FILE = (
    PROJECT_DIR
    / "data"
    / "processed"
    / "sample_centre_exposure.gpkg"
)

RESULTS_DIR = (
    PROJECT_DIR
    / "analysis"
    / "member4_evacuation"
    / "results"
)

RESULTS_DIR.mkdir(parents=True, exist_ok=True)


# -----------------------------------
# 2. LOAD GIS DATA
# -----------------------------------

print("Loading sample evacuation centres and flood zones...")

centres = gpd.read_file(
    SAMPLE_FILE,
    layer="sample_evacuation_centres"
)

flood_zones = gpd.read_file(
    SAMPLE_FILE,
    layer="sample_flood_zones"
)


# -----------------------------------
# 3. CHECK CRS
# -----------------------------------

if centres.crs != flood_zones.crs:
    flood_zones = flood_zones.to_crs(centres.crs)


# -----------------------------------
# 4. PREPARE ATTRIBUTE FIELDS
# -----------------------------------

centres = centres.rename(
    columns={
        "sample_id": "centre_id"
    }
)

flood_zones = flood_zones.rename(
    columns={
        "sample_id": "flood_zone_id",
        "risk_level": "flood_zone_risk_level"
    }
)


# -----------------------------------
# 5. PERFORM SPATIAL ANALYSIS
# -----------------------------------

print("Checking evacuation-centre exposure...")

exposure = gpd.sjoin(
    centres,
    flood_zones[
        [
            "flood_zone_id",
            "zone_name",
            "flood_zone_risk_level",
            "geometry"
        ]
    ],
    how="left",
    predicate="intersects"
)

exposure = exposure.drop(
    columns=["index_right"],
    errors="ignore"
)


# -----------------------------------
# 6. CLASSIFY EXPOSURE
# -----------------------------------

exposure["flood_exposure_status"] = exposure[
    "flood_zone_id"
].notna().map({
    True: "Intersects mapped sample flood zone",
    False: "No intersection with mapped sample flood zones"
})

# Centres remain unverified regardless of exposure result
exposure["verification_status"] = "Requires verification"

exposure["data_status"] = "SYNTHETIC"


# -----------------------------------
# 7. SAVE RESULTS
# -----------------------------------

if OUTPUT_FILE.exists():
    OUTPUT_FILE.unlink()

exposure.to_file(
    OUTPUT_FILE,
    layer="centre_exposure",
    driver="GPKG",
    engine="pyogrio"
)

csv_file = RESULTS_DIR / "sample_centre_exposure_results.csv"

exposure.drop(
    columns="geometry"
).to_csv(csv_file, index=False)


# -----------------------------------
# 8. DISPLAY RESULTS
# -----------------------------------

print("\n===================================")
print("SAMPLE EVACUATION CENTRE EXPOSURE")
print("===================================")

for _, row in exposure.iterrows():

    print(f"\nCentre: {row['centre_name']}")
    print(f"Type: {row['centre_type']}")
    print(f"Exposure: {row['flood_exposure_status']}")
    print(f"Flood zone: {row['zone_name']}")
    print(f"Flood risk level: {row['flood_zone_risk_level']}")
    print(f"Verification: {row['verification_status']}")

print("\n===================================")
print("ANALYSIS COMPLETED")
print("===================================")
print(f"Total result records: {len(exposure)}")
print(f"GeoPackage: {OUTPUT_FILE}")
print(f"CSV report: {csv_file}")
print("All results are SYNTHETIC.")
