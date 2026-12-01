
from pathlib import Path

import geopandas as gpd
import pandas as pd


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
    / "sample_nearest_centres.gpkg"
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

print("Loading sample settlements and evacuation centres...")

settlements = gpd.read_file(
    SAMPLE_FILE,
    layer="sample_settlements"
)

centres = gpd.read_file(
    SAMPLE_FILE,
    layer="sample_evacuation_centres"
)


# -----------------------------------
# 3. CHECK COORDINATE SYSTEMS
# -----------------------------------

if settlements.crs != centres.crs:
    centres = centres.to_crs(settlements.crs)

if not settlements.crs.is_projected:
    raise ValueError(
        "A projected CRS is required for distance calculations."
    )

print(f"Analysis CRS: {settlements.crs}")


# -----------------------------------
# 4. CALCULATE DISTANCES
# -----------------------------------

print("Calculating distances between settlements and centres...")

results = []

for _, settlement in settlements.iterrows():

    distances = centres.geometry.distance(
        settlement.geometry
    )

    nearest_index = distances.idxmin()

    nearest_centre = centres.loc[nearest_index]

    distance_metres = distances.loc[nearest_index]

    distance_km = distance_metres / 1000

    results.append({

        "settlement_id": settlement["sample_id"],

        "settlement_name": settlement["settlement_name"],

        "centre_id": nearest_centre["sample_id"],

        "centre_name": nearest_centre["centre_name"],

        "centre_type": nearest_centre["centre_type"],

        "distance_metres": round(distance_metres, 2),

        "distance_km": round(distance_km, 3),

        "analysis_method": "Straight-line distance",

        "data_status": "SYNTHETIC"

    })


# -----------------------------------
# 5. CREATE RESULTS TABLE
# -----------------------------------

results_df = pd.DataFrame(results)


# -----------------------------------
# 6. ATTACH SETTLEMENT GEOMETRIES
# -----------------------------------

results_gdf = settlements.merge(
    results_df,
    left_on="sample_id",
    right_on="settlement_id"
)

results_gdf = gpd.GeoDataFrame(
    results_gdf,
    geometry="geometry",
    crs=settlements.crs
)


# -----------------------------------
# 7. SAVE RESULTS
# -----------------------------------

if OUTPUT_FILE.exists():
    OUTPUT_FILE.unlink()

results_gdf.to_file(
    OUTPUT_FILE,
    layer="nearest_centre_results",
    driver="GPKG",
    engine="pyogrio"
)

csv_file = RESULTS_DIR / "sample_nearest_centre_results.csv"

results_df.to_csv(
    csv_file,
    index=False
)


# -----------------------------------
# 8. DISPLAY RESULTS
# -----------------------------------

print("\n===================================")
print("NEAREST EVACUATION CENTRE ANALYSIS")
print("===================================")

for _, row in results_df.iterrows():

    print(f"\nSettlement: {row['settlement_name']}")

    print(f"Nearest centre: {row['centre_name']}")

    print(f"Centre type: {row['centre_type']}")

    print(f"Distance: {row['distance_km']} km")

    print(f"Method: {row['analysis_method']}")


print("\n===================================")
print("ANALYSIS COMPLETED")
print("===================================")

print(f"Total settlements analysed: {len(results_df)}")

print(f"GeoPackage: {OUTPUT_FILE}")

print(f"CSV report: {csv_file}")

print("All results are SYNTHETIC.")
