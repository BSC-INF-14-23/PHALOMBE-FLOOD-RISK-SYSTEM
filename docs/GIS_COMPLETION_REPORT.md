# GIS and application completion report

Run completed 2026-11-30 (local time). This is a research/prototype decision-support product, not an operationally validated emergency dispatch system.

## GIS data and provenance

The original processed layers remain preserved: 1 Phalombe ADM2 outline, 7 ADM3/TA polygons, 7 DCCMS (2022) TA-level reference classes, 126 mapped settlement points, 12,136 road features, 333 waterways and 61 waterbodies. Original layers are EPSG:4326, have valid geometries and no duplicate identifiers in the available fields. Source lineage and limits are in [DATA_INVENTORY.md](../data/processed/real_gis/DATA_INVENTORY.md).

Newly acquired inputs: Copernicus DEM GLO-30 DSM (two S16/S17, E035 tiles), ESA WorldCover 2021 v200 (10 m native, mode resampled to 30 m) and JRC Global Surface Water v1.4 (30 m occurrence, 1984–2021). Terrain factors were computed on a 30 m EPSG:32736 grid with a 10 km DEM buffer. Data are available through the [Copernicus DEM AWS Registry](https://registry.opendata.aws/copernicus-dem/), [ESA WorldCover](https://esa-worldcover.org/en/data-access) and [JRC Global Surface Water](https://global-surface-water.appspot.com/download). The source GeoTIFFs and run metadata are preserved below the research pipeline output directory.

## Susceptibility model

The 30 m model uses HAND (0.20), river/channel distance (0.14), upstream flow area (0.12), TWI (0.12), slope (0.10), elevation (0.08), land cover (0.07) and depression depth (0.04). Weights are expert judgement, not empirically fitted. CHIRPS rainfall and SoilGrids were omitted in this run, so the active weights sum to 0.87 and the model score range is reduced; missing weights were not redistributed. Overpass returned HTTP 406 for all five OSM queries; distance-to-drainage therefore uses DEM-derived channels only. Existing road/hydrography layers remain available for map context, not model calibration.

The source raster is classified into five Jenks classes, then the Leaflet output collapses Very Low + Low into Low, Moderate into Medium, and High + Very High into High. The corresponding 3-class coverage is:

| Relative class | Area (ha) | Share |
|---|---:|---:|
| Low | 28,931.4 | 23.61% |
| Medium | 29,135.8 | 23.78% |
| High | 64,452.5 | 52.61% |

The modelled mask contains 1,361,330 cells; 246 permanent-water cells were excluded. NoData outside the modelled land mask is unclassified. Jenks thresholds, original five-class areas, per-TA breakdown, factor scores and run provenance are in `research/flood_susceptibility_pipeline/phalombe_flood_outputs/products/`.

High and Very High area in the original five-class output is greatest in TA Jenala (22,723.5 ha), followed by TA Mkhumba (14,808.6 ha) and TA Kaduya (9,025.8 ha). These TA summaries do not imply that every point in a TA has equal susceptibility; the raster and 16,333 polygons identify local modelled variation.

Five automated terrain/wetland sanity checks passed. Thirty Monte Carlo weight perturbations (sigma 0.25) found 99.95% of High/Very High pixels remained High-or-higher in at least 80% of runs. These checks do not substitute for validation against observed flood events. No credible historic event footprint was found or used. This output is relative susceptibility only: it is not observed inundation, a flood boundary, flood depth, probability, return period, forecast or real-time warning.

## Settlements and evacuation facilities

The existing 126 settlements were sampled against the 30 m raster and exported with TA, modelled susceptibility, score and stability. No named settlement or population estimate was invented. This layer is not a complete population/settlement census.

There are **zero sourced candidate evacuation facilities** in the available data. Overpass facility queries failed, and historic sample DB rows are excluded from the public API. The centres page therefore displays none. No facility is marked suitable, unsuitable or verified.

## Evacuation planning

Users can select one of the 126 settlement points as origin and one of the seven TA centroids as a destination preview. The backend samples local modelled susceptibility at both endpoints and along the straight-line preview, reports High/Medium/Low shares and highlights High/Medium preview segments. It also reports any intersected DCCMS TA-level reference classifications. This is not network routing: it does not follow roads, assess bridges/waterway crossings, model current conditions or establish destination safety. TA centroids are not shelters.

## Application and validation

All four primary pages remain in `frontend/`: Dashboard, Flood Risk Map, Evacuation Centres and Evacuation Planning. They use Flask GIS APIs; the dashboard's embedded illustrative records were removed. The dashboard, flood, centre and planning maps display the three-class susceptibility layer. Candidate facilities return an empty sourced dataset instead of synthetic DB records. Six redundant HTML backups were moved to `docs/archive/frontend/`.

Added APIs include `/api/gis/metadata`, `/api/gis/susceptibility-zones`, `/api/gis/settlements-susceptibility`, `/api/gis/destinations` and POST `/api/gis/evacuation-plan`. The launcher uses the project `venv`, starts Flask without the debug reloader and selects a current API port. Python compilation, inline JavaScript syntax checks, API test-client requests, GeoJSON validity/CRS checks and the full GIS generation run completed. The updated API suite passes 16 tests.

The full five-class raster, continuous score, sensitivity raster, three-class raster, GeoPackage, GeoJSON, CSV tables and A3 PNG/PDF map are under `research/flood_susceptibility_pipeline/phalombe_flood_outputs/products/`. `research/flood_susceptibility_pipeline/export_web_layers.py` reproducibly generates the web layers, settlement joins, summaries and map exports from those products.

## Remaining limitations

- Rainfall and soil factors remain unavailable; add CHIRPS and SoilGrids and rerun for the wider factor set. CHIRPS data are provided by the [Climate Hazards Center](https://chc.ucsb.edu/data/chirps/).
- OSM/Overpass failed (HTTP 406) during acquisition. The model lacks the live stream, road and facility queries; existing processed road/waterway layers are context only.
- Obtain current official TA boundaries and DoDMA/UNOSAT/Copernicus EMS event extents for external validation and boundary review.
- Obtain a sourced school/public-facility dataset, screen access and terrain around each site, then field verify before assigning any suitability status.
- No population raster was processed; mapped settlement exposure is point-based only.
- Copernicus GLO-30 is a surface model. Hydraulics, rainfall-runoff, culverts, channel capacity, lake levels, landslides, flood depth and duration are not modelled.
- The launcher was exercised with a stale service on port 5000; it selected the current app on port 5001 and opened it in Microsoft Edge without terminating the older service.
- The launcher selects from ports 5000–5003; if all are occupied by stale services, it reports a startup error rather than terminating another process.
