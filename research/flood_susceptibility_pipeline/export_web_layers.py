#!/usr/bin/env python3
"""Export the completed susceptibility run as Leaflet layers and report tables.

The source five-class raster is retained. Web classes collapse Very Low + Low,
Moderate, and High + Very High to Low, Medium, and High, respectively.
"""
from pathlib import Path
import json

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import shapes
from shapely.geometry import shape
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch


ROOT = Path(__file__).resolve().parents[2]
PRODUCTS = ROOT / "research" / "flood_susceptibility_pipeline" / "phalombe_flood_outputs" / "products"
SOURCE_RASTER = PRODUCTS / "rasters" / "hazard_class_30m_utm36s.tif"
SOURCE_SCORE = PRODUCTS / "rasters" / "susceptibility_score_30m_utm36s.tif"
SOURCE_STABILITY = PRODUCTS / "rasters" / "classification_stability_mc.tif"
SOURCE_SETTLEMENTS = ROOT / "data" / "processed" / "real_gis" / "geojson" / "settlements.geojson"
SOURCE_ADMIN = ROOT / "data" / "processed" / "real_gis" / "geojson" / "administrative_areas.geojson"
WEB_DIR = ROOT / "data" / "processed" / "real_gis" / "geojson"
TABLE_DIR = PRODUCTS / "tables"
GPKG = PRODUCTS / "vectors" / "phalombe_flood_hazard.gpkg"

CLASS_NAMES = {1: "Low", 2: "Medium", 3: "High"}
FIVE_TO_THREE = {1: 1, 2: 1, 3: 2, 4: 3, 5: 3}


def main():
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    with rasterio.open(SOURCE_RASTER) as src:
        original = src.read(1)
        profile = src.profile.copy()
        nodata = src.nodata or 0
        valid = (original >= 1) & (original <= 5)
        three = np.zeros(original.shape, dtype="uint8")
        for old, new in FIVE_TO_THREE.items():
            three[original == old] = new
        class_profile = src.profile.copy()
        class_profile.update(dtype="uint8", nodata=0, compress="deflate", predictor=2)
        with rasterio.open(PRODUCTS / "rasters" / "susceptibility_class_3level_30m_utm36s.tif", "w", **class_profile) as out:
            out.write(three, 1)
        records, geometries = [], []
        # Four-connectivity avoids self-touching rings where same-class cells
        # meet only at a corner; those are invalid GeoJSON polygon boundaries.
        for geom, value in shapes(three, mask=valid, transform=src.transform, connectivity=4):
            code = int(value)
            geometries.append(shape(geom))
            records.append({"zone_id": f"PHB-{CLASS_NAMES[code].upper()}-{len(records)+1:06d}",
                            "susceptibility": CLASS_NAMES[code], "class_code": code,
                            "product_type": "Modelled relative flood susceptibility",
                            "model_version": "PHB-FSM-v1.0"})
        zones = gpd.GeoDataFrame(records, geometry=geometries, crs=src.crs).to_crs(4326)
        zones["geometry"] = zones.geometry.make_valid()
        zones = zones.to_crs(32736)
        zones["area_ha"] = (zones.geometry.area / 10000).round(3)
        zones = zones.to_crs(4326)
        zones.to_file(WEB_DIR / "flood_susceptibility.geojson", driver="GeoJSON")
        zones.to_file(GPKG, layer="susceptibility_zones_3class", driver="GPKG")

        # Summaries are based on the class raster, so mapping-unit polygonization
        # does not change reported class coverage.
        areas = []
        for old_codes, label in [([1, 2], "Low"), ([3], "Medium"), ([4, 5], "High")]:
            cells = int(np.isin(original, old_codes).sum())
            area_ha = cells * abs(src.transform.a * src.transform.e) / 10000
            areas.append({"susceptibility": label, "area_ha": round(area_ha, 1),
                          "share_of_modelled_area_pct": round(100 * cells / int(valid.sum()), 2),
                          "raster_cells": cells})
    pd.DataFrame(areas).to_csv(TABLE_DIR / "class_summary_3class.csv", index=False)

    meta = json.loads((PRODUCTS / "model_metadata.json").read_text(encoding="utf-8"))
    sanity = pd.read_csv(TABLE_DIR / "sanity_checks.csv")
    sanity["check"] = sanity["check"].replace(
        "Enrichment of High/VH within 100 m of mapped rivers",
        "Enrichment of High/VH within 100 m of modelled drainage network")
    sanity.to_csv(TABLE_DIR / "sanity_checks.csv", index=False)
    meta["sanity_checks"] = sanity.to_dict(orient="records")
    meta["data_provenance"]["osm"] = {
        "source": "OpenStreetMap contributors via Overpass API (queried; no layer returned)",
        "retrieval_status": "failed_http_406",
        "failed_layers": ["waterways", "water", "places", "roads", "facilities"],
        "used_in_model": False,
        "effect": "River distance uses DEM-derived channels only; no roads, waterways or facility candidates were available from this run."
    }
    meta["web_classification"] = {
        "method": "Collapse five Jenks classes: Very Low + Low => Low; Moderate => Medium; High + Very High => High",
        "thresholds_score": {"low_max": meta["classification"]["thresholds"][1],
                              "medium_max": meta["classification"]["thresholds"][2],
                              "high_min": meta["classification"]["thresholds"][2]},
        "area_summary_csv": "tables/class_summary_3class.csv"
    }
    meta["data_gaps"] = [
        "CHIRPS rainfall skipped for this run; rainfall factor omitted at its original 0.06 weight.",
        "SoilGrids skipped for this run; soil factor omitted at its original 0.07 weight.",
        "Overpass returned HTTP 406 for all five requests; no OSM facilities, roads, waterways, settlements, or water polygons were used in this run.",
        "No event-based flood validation data was available.",
        "No population raster was processed."
    ]
    meta["data_provenance"]["rainfall"] = {"retrieval_status": "not_requested", "effect": "Factor omitted; weight not redistributed."}
    meta["data_provenance"]["soil"] = {"retrieval_status": "not_requested", "effect": "Factor omitted; weight not redistributed."}
    (PRODUCTS / "model_metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    pd.DataFrame([{"factor": k, "weight": v, "status": "used"} for k, v in meta["weights"].items()] +
                 [{"factor": k, "weight": None, "status": "missing; original weights not redistributed"}
                  for k in meta.get("factors_missing", [])]).to_csv(TABLE_DIR / "factor_weights_and_gaps.csv", index=False)

    limitations = [
        ("interpretation", "Relative terrain susceptibility only; not observed flood extent, inundation, depth, probability, return period, or real-time conditions."),
        ("classification", "Five Jenks classes collapsed to Low (Very Low + Low), Medium (Moderate), and High (High + Very High). Thresholds and weights are in model_metadata.json."),
        ("missing_factors", "Rainfall and soil were unavailable and omitted at their original weights; score range is reduced and weights were not renormalised."),
        ("hydrography", "Overpass returned HTTP 406 for all queried layers. Drainage proximity relies on DEM-derived channels; roads, waterways and facility candidates were not acquired in this run."),
        ("validation", "No credible event footprint was available. Sanity checks and weight sensitivity are not event validation."),
        ("dem", "Copernicus GLO-30 is a DSM and can include canopy/buildings; vertical errors matter on very flat terrain."),
        ("boundaries", "geoBoundaries ADM3 supplied administrative areas; not confirmed against current official TA survey data."),
        ("settlements", "Existing 126 mapped settlement points are not a census or a complete settlement inventory; no population raster was processed."),
        ("evacuation", "No sourced public-facility point layer was available. Do not infer candidate or safe evacuation sites from this model."),
        ("uncertainty", "30 Monte Carlo weight perturbations were run (sigma 0.25); stability does not establish real-world accuracy."),
    ]
    pd.DataFrame(limitations, columns=["topic", "limitation"]).to_csv(TABLE_DIR / "model_limitations.csv", index=False)

    # Sample modeled class and score at each existing settlement point. Retain
    # every source feature and never invent population values or names.
    settlements = gpd.read_file(SOURCE_SETTLEMENTS).to_crs(32736)
    admins = gpd.read_file(SOURCE_ADMIN).to_crs(32736)[["adm3_name", "geometry"]]
    joined = gpd.sjoin(settlements, admins, how="left", predicate="within").drop(columns=["index_right"], errors="ignore")
    with rasterio.open(SOURCE_RASTER) as cls_src, rasterio.open(SOURCE_SCORE) as score_src, rasterio.open(SOURCE_STABILITY) as stability_src:
        xy = [(p.x, p.y) for p in joined.geometry]
        class_vals = [int(v[0]) for v in cls_src.sample(xy)]
        score_vals = [float(v[0]) for v in score_src.sample(xy)]
        stability_vals = [float(v[0]) for v in stability_src.sample(xy)]
    reverse = {v: k for k, v in CLASS_NAMES.items()}
    joined["susceptibility_3class"] = [CLASS_NAMES.get(FIVE_TO_THREE.get(v), "Unclassified") if v else "Unclassified" for v in class_vals]
    joined["susceptibility_score"] = [None if not np.isfinite(v) else round(v, 5) for v in score_vals]
    joined["classification_stability"] = [None if not np.isfinite(v) else round(v, 3) for v in stability_vals]
    joined["population_estimate"] = None
    joined["susceptibility_source"] = "PHB-FSM-v1.0 terrain model; relative, not observed flooding"
    joined.to_crs(4326).to_file(WEB_DIR / "settlements_susceptibility.geojson", driver="GeoJSON")
    joined.to_file(GPKG, layer="settlements_susceptibility", driver="GPKG")
    joined.drop(columns="geometry").to_csv(TABLE_DIR / "settlements_susceptibility.csv", index=False)

    # Add existing processed geographic context to the GeoPackage. These layers
    # are not treated as newly acquired model inputs.
    source_counts = {}
    for layer_name, filename in {"roads_existing":"roads.geojson", "waterways_existing":"waterways.geojson",
                                 "waterbodies_existing":"water_bodies.geojson"}.items():
        path = WEB_DIR / filename
        if path.exists():
            source = gpd.read_file(path).to_crs(32736)
            source.to_file(GPKG, layer=layer_name, driver="GPKG")
            source_counts[layer_name] = len(source)

    # Print-ready map combines the complete raster surface with existing GIS context.
    boundary = gpd.read_file(WEB_DIR / "phalombe_boundary.geojson").to_crs(32736)
    admin = gpd.read_file(SOURCE_ADMIN).to_crs(32736)
    roads = gpd.read_file(WEB_DIR / "roads.geojson").to_crs(32736)
    waterways = gpd.read_file(WEB_DIR / "waterways.geojson").to_crs(32736)
    waterbodies = gpd.read_file(WEB_DIR / "water_bodies.geojson").to_crs(32736)
    with rasterio.open(SOURCE_RASTER) as src:
        arr = np.zeros(src.shape, dtype="uint8")
        five_class = src.read(1)
        for old, new in FIVE_TO_THREE.items(): arr[five_class == old] = new
        b = src.bounds
        extent = (b.left, b.right, b.bottom, b.top)
    fig, ax = plt.subplots(figsize=(11.7, 16.5), constrained_layout=True)
    ax.imshow(np.ma.masked_equal(arr, 0), extent=extent, origin="upper",
              cmap=ListedColormap(["#fee08b", "#fc8d59", "#d73027"]), vmin=1, vmax=3,
              interpolation="nearest", alpha=.78, zorder=1)
    waterbodies.plot(ax=ax, color="#71b7da", edgecolor="#287ca8", linewidth=.25, alpha=.6, zorder=2)
    waterways.plot(ax=ax, color="#247ba0", linewidth=.35, alpha=.75, zorder=3)
    roads.plot(ax=ax, color="#4b5563", linewidth=.16, alpha=.5, zorder=4)
    admin.boundary.plot(ax=ax, color="#303846", linewidth=.55, zorder=5)
    boundary.boundary.plot(ax=ax, color="#101827", linewidth=1.25, zorder=6)
    settlements.plot(ax=ax, color="#163d72", markersize=3.5, edgecolor="white", linewidth=.2, zorder=7)
    ax.set_title("Phalombe District | Relative Flood Susceptibility", fontsize=16, weight="bold", pad=16)
    ax.text(.5,1.005,"30 m terrain model • Classes are relative, not observed flood boundaries",transform=ax.transAxes,
            ha="center",va="bottom",fontsize=9)
    ax.set_axis_off()
    legend=[Patch(facecolor=c,edgecolor="white",label=f"{label} susceptibility") for c,label in
            [("#d73027","High"),("#fc8d59","Medium"),("#fee08b","Low")]]
    legend += [Patch(facecolor="none",edgecolor="#303846",label="Traditional Authority boundary"),
               Patch(facecolor="#163d72",edgecolor="white",label="Mapped settlement point")]
    ax.legend(handles=legend,loc="lower left",frameon=True,framealpha=.95,fontsize=8)
    ax.annotate("N",xy=(.95,.91),xytext=(.95,.84),xycoords="axes fraction",textcoords="axes fraction",
                ha="center",va="center",fontsize=12,weight="bold",arrowprops={"arrowstyle":"-|>","lw":1.2})
    ax.text(.98,.012,"Sources: Copernicus DEM GLO-30; ESA WorldCover 2021; JRC Global Surface Water 1984–2021; existing processed GIS features.\n"
            "Rainfall and soil factors unavailable; no event-based validation. Not for emergency dispatch. See model_metadata.json.",
            transform=ax.transAxes,fontsize=7,va="bottom",ha="right",
            bbox={"facecolor":"white","alpha":.9,"edgecolor":"#cbd5e1","boxstyle":"round,pad=.4"})
    fig.savefig(PRODUCTS/"maps"/"phalombe_susceptibility_map_A3.png",dpi=220,bbox_inches="tight")
    fig.savefig(PRODUCTS/"maps"/"phalombe_susceptibility_map_A3.pdf",bbox_inches="tight")
    plt.close(fig)

    meta["web_integration"] = {"three_class_zones":len(zones),"settlement_features":len(joined),
                               "existing_context_layers_added_to_gpkg":source_counts,
                               "map_exports":["maps/phalombe_susceptibility_map_A3.png","maps/phalombe_susceptibility_map_A3.pdf"]}
    (PRODUCTS/"model_metadata.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")

    print(f"3-class zones: {len(zones)}; settlement samples: {len(joined)}")
    print(pd.DataFrame(areas).to_string(index=False))


if __name__ == "__main__":
    main()
