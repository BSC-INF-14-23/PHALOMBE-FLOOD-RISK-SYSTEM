
from pathlib import Path
import geopandas as gpd
import pandas as pd
import pyogrio

BASE_DIR = Path(__file__).resolve().parents[2]

GPKG_DIR = BASE_DIR / "data" / "processed"
CSV_DIR = BASE_DIR / "analysis" / "member4_evacuation" / "results"


def inspect_geopackages():
    print("\n====================================")
    print("GEOPACKAGE INSPECTION")
    print("====================================")

    files = list(GPKG_DIR.glob("*.gpkg"))

    for file in files:
        print(f"\nFILE: {file.name}")

        layers = pyogrio.list_layers(file)

        for layer_info in layers:
            layer_name = layer_info[0]

            gdf = gpd.read_file(file, layer=layer_name)

            print(f"\nLAYER: {layer_name}")
            print(f"RECORDS: {len(gdf)}")
            print(f"CRS: {gdf.crs}")
            print(f"COLUMNS: {list(gdf.columns)}")


def inspect_csv_files():
    print("\n====================================")
    print("CSV RESULTS INSPECTION")
    print("====================================")

    files = list(CSV_DIR.glob("*.csv"))

    for file in files:
        print(f"\nFILE: {file.name}")

        df = pd.read_csv(file)

        print(f"RECORDS: {len(df)}")
        print(f"COLUMNS: {list(df.columns)}")

        print("SAMPLE RECORDS:")
        print(df.head(3).to_string(index=False))


if __name__ == "__main__":
    inspect_geopackages()
    inspect_csv_files()

    print("\n====================================")
    print("INSPECTION COMPLETED")
    print("====================================")
