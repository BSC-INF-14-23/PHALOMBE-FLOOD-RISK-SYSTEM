
from pathlib import Path

import geopandas as gpd
import pandas as pd


# ===================================
# 1. PROJECT PATHS AND SETTINGS
# ===================================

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
    / "sample_accessibility_results.gpkg"
)

RESULTS_DIR = (
    PROJECT_DIR
    / "analysis"
    / "member4_evacuation"
    / "results"
)

RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# Illustrative screening threshold, not an official standard
ROAD_ACCESS_THRESHOLD_METRES = 500


# ===================================
# 2. LOAD GIS DATA
# ===================================

print("Loading settlements, centres, roads and flood zones...")

settlements = gpd.read_file(
    SAMPLE_FILE,
    layer="sample_settlements"
)

centres = gpd.read_file(
    SAMPLE_FILE,
    layer="sample_evacuation_centres"
)

roads = gpd.read_file(
    SAMPLE_FILE,
    layer="sample_roads"
)

flood_zones = gpd.read_file(
    SAMPLE_FILE,
    layer="sample_flood_zones"
)


# ===================================
# 3. CHECK CRS
# ===================================

if not settlements.crs.is_projected:
    raise ValueError("A projected CRS is required.")

centres = centres.to_crs(settlements.crs)
roads = roads.to_crs(settlements.crs)
flood_zones = flood_zones.to_crs(settlements.crs)

print(f"Analysis CRS: {settlements.crs}")


# ===================================
# 4. CHECK DATA AVAILABILITY
# ===================================

if roads.empty:
    raise ValueError("No road features were found.")

if not roads.geometry.is_valid.all():
    raise ValueError("Invalid road geometries detected.")

if roads.geometry.is_empty.any():
    raise ValueError("Empty road geometries detected.")


# ===================================
# 5. SETTLEMENT-TO-ROAD PROXIMITY
# ===================================

print("\nCalculating settlement-to-road distances...")

settlement_results = []

for _, settlement in settlements.iterrows():

    distances = roads.geometry.distance(
        settlement.geometry
    )

    nearest_index = distances.idxmin()

    nearest_road = roads.loc[nearest_index]

    distance_metres = distances.loc[nearest_index]

    settlement_results.append({

        "feature_id": settlement["sample_id"],

        "feature_name": settlement["settlement_name"],

        "nearest_road_id": nearest_road["sample_id"],

        "nearest_road_name": nearest_road["road_name"],

        "distance_to_road_m": round(distance_metres, 2),

        "access_screening": (
            "Within illustrative 500m threshold"
            if distance_metres <= ROAD_ACCESS_THRESHOLD_METRES
            else "Beyond illustrative 500m threshold"
        ),

        "feature_type": "Settlement",

        "data_status": "SYNTHETIC"

    })


# ===================================
# 6. CENTRE-TO-ROAD PROXIMITY
# ===================================

print("Calculating evacuation-centre-to-road distances...")

centre_results = []

for _, centre in centres.iterrows():

    distances = roads.geometry.distance(
        centre.geometry
    )

    nearest_index = distances.idxmin()

    nearest_road = roads.loc[nearest_index]

    distance_metres = distances.loc[nearest_index]

    centre_results.append({

        "feature_id": centre["sample_id"],

        "feature_name": centre["centre_name"],

        "nearest_road_id": nearest_road["sample_id"],

        "nearest_road_name": nearest_road["road_name"],

        "distance_to_road_m": round(distance_metres, 2),

        "access_screening": (
            "Within illustrative 500m threshold"
            if distance_metres <= ROAD_ACCESS_THRESHOLD_METRES
            else "Beyond illustrative 500m threshold"
        ),

        "feature_type": "Evacuation Centre",

        "data_status": "SYNTHETIC"

    })


# ===================================
# 7. ROAD-FLOOD ZONE INTERSECTION
# ===================================

print("Checking road intersections with flood zones...")

road_exposure = gpd.sjoin(
    roads,
    flood_zones[
        ["sample_id", "zone_name", "risk_level", "geometry"]
    ].rename(
        columns={
            "sample_id": "flood_zone_id",
            "risk_level": "flood_risk_level"
        }
    ),
    how="left",
    predicate="intersects"
)

road_exposure = road_exposure.drop(
    columns=["index_right"],
    errors="ignore"
)

road_exposure["flood_exposure_status"] = (
    road_exposure["flood_zone_id"]
    .notna()
    .map({
        True: "Intersects mapped sample flood zone",
        False: "No intersection with mapped sample flood zones"
    })
)

road_exposure["data_status"] = "SYNTHETIC"


# ===================================
# 8. COMBINE PROXIMITY RESULTS
# ===================================

proximity_results = pd.DataFrame(
    settlement_results + centre_results
)


# ===================================
# 9. SAVE RESULTS
# ===================================

csv_file = RESULTS_DIR / "sample_accessibility_results.csv"

proximity_results.to_csv(
    csv_file,
    index=False
)

road_csv = RESULTS_DIR / "sample_road_exposure_results.csv"

road_exposure.drop(
    columns="geometry"
).to_csv(
    road_csv,
    index=False
)

if OUTPUT_FILE.exists():
    OUTPUT_FILE.unlink()

proximity_gdf = gpd.GeoDataFrame(
    proximity_results.merge(
        pd.concat([
            settlements.assign(
                feature_id=settlements["sample_id"]
            )[["feature_id", "geometry"]],

            centres.assign(
                feature_id=centres["sample_id"]
            )[["feature_id", "geometry"]]
        ]),
        on="feature_id",
        how="left"
    ),
    geometry="geometry",
    crs=settlements.crs
)

proximity_gdf.to_file(
    OUTPUT_FILE,
    layer="feature_road_proximity",
    driver="GPKG",
    engine="pyogrio"
)

road_exposure.to_file(
    OUTPUT_FILE,
    layer="road_flood_exposure",
    driver="GPKG",
    engine="pyogrio",
    mode="a"
)


# ===================================
# 10. DISPLAY RESULTS
# ===================================

print("\n===================================")
print("ROAD ACCESSIBILITY SCREENING")
print("===================================")

for _, row in proximity_results.iterrows():

    print(f"\n{row['feature_type']}: {row['feature_name']}")

    print(f"Nearest road: {row['nearest_road_name']}")

    print(f"Distance to road: {row['distance_to_road_m']} metres")

    print(f"Screening: {row['access_screening']}")


print("\n===================================")
print("ROAD FLOOD EXPOSURE")
print("===================================")

for _, row in road_exposure.iterrows():

    print(f"\nRoad: {row['road_name']}")

    print(f"Exposure: {row['flood_exposure_status']}")

    print(f"Flood zone: {row['zone_name']}")


print("\n===================================")
print("ANALYSIS COMPLETED")
print("===================================")

print(f"Features screened: {len(proximity_results)}")

print(f"Road segments assessed: {len(road_exposure)}")

print(f"GeoPackage: {OUTPUT_FILE}")

print(f"Proximity CSV: {csv_file}")

print(f"Road exposure CSV: {road_csv}")

print("All results are SYNTHETIC.")
