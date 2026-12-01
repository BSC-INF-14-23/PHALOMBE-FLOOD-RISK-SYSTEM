# Phalombe GIS source inventory

Inventory checked 2026-11-30. This records the files present in the repository; dates below are source metadata where available, not verified download dates.

| Layer | Features | CRS | Provenance available in layer | Current use and limitation |
|---|---:|---|---|---|
| `geojson/phalombe_boundary.geojson` | 1 | EPSG:4326 | geoBoundaries Malawi ADM2; Phalombe, version v02, validity metadata 2023-04-05 | District outline. Not a high precision survey boundary. |
| `geojson/administrative_areas.geojson` | 7 | EPSG:4326 | geoBoundaries Malawi ADM3, v02 | Administrative context / TA area selection. Verify against current official Department of Surveys boundaries. |
| `geojson/flood_risk_areas.geojson` | 7 | EPSG:4326 | DCCMS Phalombe Climate Risk Map, 2022 (properties say “Traditional Authority level”) | Administrative reference only. Not observed inundation or a local susceptibility surface. |
| `geojson/settlements.geojson` | 126 | EPSG:4326 | Existing processed point layer; contains OSM-like `osm_id` and risk join fields | Named points for map display. Population and join lineage need separate source validation. |
| `geojson/roads.geojson` | 12,136 | EPSG:4326 | Existing processed OSM extract | Incomplete/possibly stale; no network graph or routing validation. |
| `geojson/waterways.geojson` | 333 | EPSG:4326 | Existing processed OSM extract | Incomplete hydrography; not a hydrologic model. |
| `geojson/water_bodies.geojson` | 61 | EPSG:4326 | Existing processed OSM extract | OSM waterbody coverage only. |

All seven original layers have valid geometries and no duplicates by their available identifiers. Metric work uses EPSG:32736; Leaflet delivery uses EPSG:4326. The existing settlement point file has 126 distinct points. Population values are retained only where recorded in that source; no census/population raster was used.

## Newly acquired and derived outputs (run 2026-11-30 local time)

| Dataset | Resolution / features | Source and processing | Status |
|---|---:|---|---|
| Copernicus DEM GLO-30 DSM | 30 m; two source tiles (S16/S17, E035), mosaic and 1,928 × 2,402 EPSG:32736 analysis grid | AWS Open Data; downloaded 2026-11-30; clipped/resampled to 30 m grid with 10 km upstream buffer | Acquired and processed; surface model with canopy/building artefacts possible. |
| ESA WorldCover 2021 v200 | 10 m native; categorical mode resampling to 30 m | ESA WorldCover; CC BY 4.0 | Acquired/processed; used as land-cover runoff proxy. |
| JRC Global Surface Water v1.4 | 30 m; occurrence 1984–2021 | JRC; used to exclude permanent water and as an independent seasonal-water sanity check | Acquired/processed; not an event footprint. |
| Derived terrain factors | 30 m | Slope, D8 flow accumulation, D-infinity TWI, HAND, DEM-derived channels, channel distance and depression depth from WhiteboxTools | Processed. |
| Susceptibility score and five-class raster | 30 m | Weighted overlay with Jenks classification | Complete. Score and class GeoTIFFs are in `research/flood_susceptibility_pipeline/phalombe_flood_outputs/products/rasters/`. |
| Three-class web zones | 16,333 valid polygons | Five Jenks classes collapsed to Low (Very Low + Low), Medium (Moderate), High (High + Very High); 4-connected polygonization | Complete, valid GeoJSON in EPSG:4326; original five classes retained. |
| Settlement model join | 126 point features | Existing settlement source points sampled against model score/class raster and joined to supplied ADM3 polygons | Complete. No names or population counts were invented. |
| Sensitivity | 30 Monte Carlo runs; sigma 0.25 | Perturbed weights; 99.95% of High/Very High cells remained High-or-higher in ≥80% of runs | Computed stability only; not predictive accuracy. |

Rainfall (CHIRPS) and soil (SoilGrids) were intentionally not requested in this run; those weights (0.06 and 0.07) were left out without redistribution. Overpass requests returned HTTP 406 for waterways, water polygons, places, roads and facilities, so the model's drainage distance uses DEM-derived channels alone. The existing processed roads/waterways/waterbodies were added to the final GeoPackage and map context, but not treated as newly acquired model inputs. No event footprints were available for independent validation. No sourced school/public facility points exist in the processed project; candidate evacuation-facility output is therefore empty.

## Acquisition targets already implemented in the research pipeline

The script `research/flood_susceptibility_pipeline/phalombe_flood_susceptibility.py` has acquisition code for Copernicus DEM GLO-30, CHIRPS, ESA WorldCover, SoilGrids, OSM and optional HydroRIVERS/WorldPop. Its raw-data directory currently contains only geoBoundaries ADM2 and ADM3. No external raster/vector acquisition succeeded in this run. Sources and access notes: [Copernicus DEM AWS Registry](https://registry.opendata.aws/copernicus-dem/), [CHIRPS Climate Hazards Center](https://chc.ucsb.edu/data/chirps/), [ESA WorldCover data access](https://esa-worldcover.org/en/data-access). These sources make products available; they do not imply those products are present in this repository.

Historical flood evidence must be obtained from DoDMA/UNOSAT/Copernicus EMS or another documented event source before validation. No observed event layer was found. School/public-facility candidates must be sourced from a current OSM/humanitarian/government facility export and kept as unverified candidates until site review. No such layer was found.
