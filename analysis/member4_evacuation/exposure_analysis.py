
from pathlib import Path

import geopandas as gpd


# Locate project folders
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
    / "sample_settlement_exposure.gpkg"
)

RESULTS_DIR = (
    PROJECT_DIR
    / "analysis"
    / "member4_evacuation"
    / "results"
)

RESULTS_DIR.mkdir(parents=True, exist_ok=True)

print("Loading sample GIS layers...")

# Load settlement and flood-zone layers
settlements = gpd.read_file(
    SAMPLE_FILE,
    layer="sample_settlements"
)

flood_zones = gpd.read_file(
    SAMPLE_FILE,
    layer="sample_flood_zones"
)

# Check coordinate reference systems
if settlements.crs != flood_zones.crs:
    flood_zones = flood_zones.to_crs(settlements.crs)


# Rename fields to match our analysis structure
settlements = settlements.rename(
    columns={
        "risk_level": "sample_settlement_risk_label"
    }
)

flood_zones = flood_zones.rename(
    columns={
        "sample_id": "flood_zone_id",
        "risk_level": "flood_zone_risk_level"
    }
)


print("Performing spatial intersection analysis...")

# Find settlements that intersect flood-zone polygons
exposure = gpd.sjoin(
    settlements,
    flood_zones[
        ["flood_zone_id", "zone_name",
         "flood_zone_risk_level", "geometry"]
    ],
    how="left",
    predicate="intersects"
)

# Remove the automatically generated join index
exposure = exposure.drop(
    columns=["index_right"],
    errors="ignore"
)

# Classify intersection results
exposure["exposure_status"] = exposure[
    "flood_zone_id"
].notna().map({
    True: "Intersects mapped sample flood zone",
    False: "No intersection with mapped sample flood zones"
})

# Mark all results as synthetic
exposure["data_status"] = "SYNTHETIC"

# Save results as a new GeoPackage
if OUTPUT_FILE.exists():
    OUTPUT_FILE.unlink()

exposure.to_file(
    OUTPUT_FILE,
    layer="settlement_exposure",
    driver="GPKG",
    engine="pyogrio"
)

# Also save a CSV report
csv_file = RESULTS_DIR / "sample_exposure_results.csv"

exposure.drop(
    columns="geometry"
).to_csv(csv_file, index=False)

# Display results
print("\n===================================")
print("SAMPLE FLOOD EXPOSURE ANALYSIS")
print("===================================")

for _, row in exposure.iterrows():
    print(f"\nSettlement: {row['settlement_name']}")
    print(f"Exposure: {row['exposure_status']}")
    print(f"Flood zone: {row['zone_name']}")
    print(f"Flood risk level: {row['flood_zone_risk_level']}")

print("\n===================================")
print("ANALYSIS COMPLETED")
print("===================================")
print(f"Total result records: {len(exposure)}")
print(f"GeoPackage: {OUTPUT_FILE}")
print(f"CSV report: {csv_file}")
print("All results are SYNTHETIC.")
