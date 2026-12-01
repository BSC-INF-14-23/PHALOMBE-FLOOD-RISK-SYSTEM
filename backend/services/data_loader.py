
import sqlite3
from pathlib import Path

import geopandas as gpd
import pandas as pd


# ==========================================
# PROJECT PATHS
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[2]

DATABASE_PATH = BASE_DIR / "data" / "phalombe_flood_system.db"

SAMPLE_GPKG = BASE_DIR / "data" / "processed" / "phalombe_sample_data.gpkg"

PROCESSED_DIR = BASE_DIR / "data" / "processed"

RESULTS_DIR = BASE_DIR / "analysis" / "member4_evacuation" / "results"

SAMPLE_SOURCE = "SYNTHETIC DEMONSTRATION DATA - NOT REAL PHALOMBE DATA"


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def read_layer(filename, layer):
    """Read a GeoPackage layer."""

    path = PROCESSED_DIR / filename

    if not path.exists():
        raise FileNotFoundError(f"Missing GeoPackage: {path}")

    return gpd.read_file(path, layer=layer)


def read_csv(filename):
    """Read a CSV analysis result."""

    path = RESULTS_DIR / filename

    if not path.exists():
        raise FileNotFoundError(f"Missing CSV: {path}")

    return pd.read_csv(path)


def get_coordinates(gdf):
    """Convert GIS geometries into latitude and longitude."""

    geographic = gdf.to_crs("EPSG:4326")

    return [
        (geometry.y, geometry.x)
        for geometry in geographic.geometry
    ]


def get_existing_id(connection, table, id_column, external_id):
    """Find an existing record using its external ID."""

    row = connection.execute(
        f"SELECT {id_column} FROM {table} WHERE external_id = ?",
        (external_id,)
    ).fetchone()

    return row[id_column] if row else None


# ==========================================
# LOAD SETTLEMENTS
# ==========================================

def load_settlements(connection):

    settlements = read_layer(
        "phalombe_sample_data.gpkg",
        "sample_settlements"
    )

    exposure = read_layer(
        "sample_settlement_exposure.gpkg",
        "settlement_exposure"
    )

    exposure_lookup = {
        row["sample_id"]: row
        for _, row in exposure.iterrows()
    }

    coordinates = get_coordinates(settlements)

    for index, row in settlements.iterrows():

        external_id = row["sample_id"]
        latitude, longitude = coordinates[index]

        exposure_row = exposure_lookup.get(external_id)

        risk_level = row["risk_level"]

        if exposure_row is not None:
            if pd.notna(exposure_row["flood_zone_risk_level"]):
                risk_level = exposure_row["flood_zone_risk_level"]

        existing_id = get_existing_id(
            connection,
            "settlements",
            "settlement_id",
            external_id
        )

        values = (
            row["settlement_name"],
            None,
            latitude,
            longitude,
            risk_level,
            SAMPLE_SOURCE
        )

        if existing_id:
            connection.execute(
                """
                UPDATE settlements
                SET settlement_name = ?,
                    traditional_authority = ?,
                    latitude = ?,
                    longitude = ?,
                    risk_level = ?,
                    source = ?
                WHERE settlement_id = ?
                """,
                (*values, existing_id)
            )
        else:
            connection.execute(
                """
                INSERT INTO settlements (
                    external_id,
                    settlement_name,
                    traditional_authority,
                    latitude,
                    longitude,
                    risk_level,
                    source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (external_id, *values)
            )

    print(f"Settlements loaded: {len(settlements)}")


# ==========================================
# LOAD FLOOD ZONES
# ==========================================

def load_flood_zones(connection):

    zones = read_layer(
        "phalombe_sample_data.gpkg",
        "sample_flood_zones"
    )

    for _, row in zones.iterrows():

        external_id = row["sample_id"]

        existing_id = get_existing_id(
            connection,
            "flood_zones",
            "flood_zone_id",
            external_id
        )

        values = (
            row["zone_name"],
            row["risk_level"],
            "Synthetic demonstration flood zone.",
            SAMPLE_SOURCE,
            "sample_flood_zones"
        )

        if existing_id:
            connection.execute(
                """
                UPDATE flood_zones
                SET zone_name = ?,
                    risk_level = ?,
                    description = ?,
                    source = ?,
                    source_layer = ?
                WHERE flood_zone_id = ?
                """,
                (*values, existing_id)
            )
        else:
            connection.execute(
                """
                INSERT INTO flood_zones (
                    external_id,
                    zone_name,
                    risk_level,
                    description,
                    source,
                    source_layer
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (external_id, *values)
            )

    print(f"Flood zones loaded: {len(zones)}")


# ==========================================
# LOAD EVACUATION CENTRES
# ==========================================

def load_centres(connection):

    centres = read_layer(
        "phalombe_sample_data.gpkg",
        "sample_evacuation_centres"
    )

    coordinates = get_coordinates(centres)

    for index, row in centres.iterrows():

        external_id = row["sample_id"]
        latitude, longitude = coordinates[index]

        existing_id = get_existing_id(
            connection,
            "evacuation_centres",
            "centre_id",
            external_id
        )

        values = (
            row["centre_name"],
            row["centre_type"],
            latitude,
            longitude,
            "Synthetic demonstration location",
            SAMPLE_SOURCE,
            "Requires verification"
        )

        if existing_id:
            connection.execute(
                """
                UPDATE evacuation_centres
                SET centre_name = ?,
                    centre_type = ?,
                    latitude = ?,
                    longitude = ?,
                    location_description = ?,
                    source = ?,
                    verification_status = ?
                WHERE centre_id = ?
                """,
                (*values, existing_id)
            )
        else:
            connection.execute(
                """
                INSERT INTO evacuation_centres (
                    external_id,
                    centre_name,
                    centre_type,
                    latitude,
                    longitude,
                    location_description,
                    source,
                    verification_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (external_id, *values)
            )

    print(f"Evacuation centres loaded: {len(centres)}")


# ==========================================
# LOAD CENTRE ASSESSMENTS
# ==========================================

def load_centre_assessments(connection):

    results = read_csv("sample_centre_exposure_results.csv")

    for _, row in results.iterrows():

        centre = connection.execute(
            """
            SELECT centre_id
            FROM evacuation_centres
            WHERE external_id = ?
            """,
            (row["centre_id"],)
        ).fetchone()

        if not centre:
            continue

        centre_id = centre["centre_id"]

        exposure_status = row["flood_exposure_status"]

        notes = (
            "SYNTHETIC ANALYSIS. "
            f"{exposure_status}. "
            "No intersection does not establish that a centre is safe. "
            "Physical suitability, capacity, access and permission "
            "remain unverified."
        )

        connection.execute(
            """
            DELETE FROM centre_assessments
            WHERE centre_id = ?
            """,
            (centre_id,)
        )

        connection.execute(
            """
            INSERT INTO centre_assessments (
                centre_id,
                flood_exposure_status,
                suitability_status,
                assessment_notes
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                centre_id,
                exposure_status,
                "Requires verification",
                notes
            )
        )

    print(f"Centre assessments loaded: {len(results)}")


# ==========================================
# LOAD NEAREST-CENTRE RESULTS
# ==========================================

def load_nearest_centres(connection):

    results = read_csv("sample_nearest_centre_results.csv")

    settlement_ids = set()

    for _, row in results.iterrows():

        settlement = connection.execute(
            """
            SELECT settlement_id
            FROM settlements
            WHERE external_id = ?
            """,
            (row["settlement_id"],)
        ).fetchone()

        centre = connection.execute(
            """
            SELECT centre_id
            FROM evacuation_centres
            WHERE external_id = ?
            """,
            (row["centre_id"],)
        ).fetchone()

        if not settlement or not centre:
            continue

        settlement_id = settlement["settlement_id"]
        centre_id = centre["centre_id"]

        settlement_ids.add(settlement_id)

        connection.execute(
            """
            DELETE FROM nearest_centre_results
            WHERE settlement_id = ?
            """,
            (settlement_id,)
        )

        connection.execute(
            """
            INSERT INTO nearest_centre_results (
                settlement_id,
                centre_id,
                distance_km,
                analysis_method
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                settlement_id,
                centre_id,
                float(row["distance_km"]),
                row["analysis_method"]
            )
        )

    print(f"Nearest-centre results loaded: {len(results)}")

    return settlement_ids


# ==========================================
# LOAD ACCESSIBILITY SCREENING
# ==========================================

def load_accessibility(connection):

    results = read_csv("sample_accessibility_results.csv")

    proximity_lookup = {
        row["feature_name"]: row
        for _, row in results.iterrows()
    }

    nearest_results = connection.execute(
        """
        SELECT
            settlement_id,
            centre_id,
            distance_km
        FROM nearest_centre_results
        """
    ).fetchall()

    for result in nearest_results:

        settlement = connection.execute(
            """
            SELECT settlement_name
            FROM settlements
            WHERE settlement_id = ?
            """,
            (result["settlement_id"],)
        ).fetchone()

        centre = connection.execute(
            """
            SELECT centre_name
            FROM evacuation_centres
            WHERE centre_id = ?
            """,
            (result["centre_id"],)
        ).fetchone()

        settlement_name = settlement["settlement_name"]
        centre_name = centre["centre_name"]

        settlement_proximity = proximity_lookup.get(settlement_name)
        centre_proximity = proximity_lookup.get(centre_name)

        settlement_note = "Unavailable"
        centre_note = "Unavailable"

        if settlement_proximity is not None:
            settlement_note = (
                f'{settlement_proximity["distance_to_road_m"]} metres; '
                f'{settlement_proximity["access_screening"]}'
            )

        if centre_proximity is not None:
            centre_note = (
                f'{centre_proximity["distance_to_road_m"]} metres; '
                f'{centre_proximity["access_screening"]}'
            )

        notes = (
            "SYNTHETIC DATA. "
            "Straight-line nearest-centre distance: "
            f'{result["distance_km"]} km. '
            f"Settlement nearest-road screening: {settlement_note}. "
            f"Centre nearest-road screening: {centre_note}. "
            "No connected road-network route was calculated. "
            "Route distance and route flood exposure are not assessed."
        )

        connection.execute(
            """
            DELETE FROM accessibility_results
            WHERE settlement_id = ? AND centre_id = ?
            """,
            (result["settlement_id"], result["centre_id"])
        )

        connection.execute(
            """
            INSERT INTO accessibility_results (
                settlement_id,
                centre_id,
                route_distance_km,
                accessibility_status,
                route_exposure_status,
                analysis_notes
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                result["settlement_id"],
                result["centre_id"],
                None,
                "Proximity screening only",
                "Not assessed",
                notes
            )
        )

    print(f"Accessibility screening records loaded: {len(nearest_results)}")


# ==========================================
# MAIN DATA LOADER
# ==========================================

def load_all_data():

    if not SAMPLE_GPKG.exists():
        raise FileNotFoundError(
            f"Synthetic source GeoPackage not found: {SAMPLE_GPKG}"
        )

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        print("\n===================================")
        print("PHALOMBE DATABASE DATA LOADER")
        print("===================================")

        load_settlements(connection)
        load_flood_zones(connection)
        load_centres(connection)
        load_centre_assessments(connection)
        load_nearest_centres(connection)
        load_accessibility(connection)

        connection.commit()

        print("\n===================================")
        print("DATABASE LOADING COMPLETED")
        print("===================================")

    except Exception as error:
        connection.rollback()
        print("\nDATABASE LOADING FAILED")
        print(f"Error: {error}")
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    load_all_data()
