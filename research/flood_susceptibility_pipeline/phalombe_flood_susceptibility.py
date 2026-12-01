#!/usr/bin/env python3
"""
Phalombe District (Malawi) - multi-factor flood SUSCEPTIBILITY pipeline  (v1.0)

STANDALONE: reads nothing from, and writes nothing to, any existing application.
All outputs go to a NEW directory (--out).

What it does
  1. Acquires open data: boundaries, Copernicus GLO-30 DEM, OSM hydrography/places/roads/facilities,
     HydroRIVERS (optional), CHIRPS rainfall, ESA WorldCover, SoilGrids, JRC Global Surface Water,
     WorldPop (optional).
  2. Derives terrain/hydrology (WhiteboxTools): slope, flow direction/accumulation, streams,
     HAND, TWI, depressions, distance to rivers.
  3. Standardises 10 factors to 0-1, runs a documented weighted overlay.
  4. Classifies into 5 classes, applies a minimum mapping unit, polygonises with attributes,
     splits at TA boundaries.
  5. Validates (sanity checks, optional historical flood extents, weight sensitivity).
  6. Computes exposure (settlements, facilities, roads, population).
  7. Exports GeoTIFFs, GeoPackage, GeoJSON, CSVs, metadata JSON, A3 map (PNG+PDF), web overlay PNG.

IMPORTANT: output is a terrain-based SUSCEPTIBILITY model. It is NOT an inundation map: no depth,
return period or probability is implied. Observed / modelled / official layers are kept separate.

Usage
  pip install -r requirements.txt
  python phalombe_flood_susceptibility.py --out ./phalombe_flood_outputs
  # optional: official TA boundaries, historical flood extents
  python phalombe_flood_susceptibility.py --out ./phalombe_flood_outputs \
      --ta-file ./official_TA.shp --ta-name-field TA_NAME \
      --flood-extent Freddy2023=./unosat_freddy.gpkg --flood-extent Idai2019=./idai_extent.tif
"""
import argparse
import gzip
import json
import logging
import math
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import requests
import shapely
from affine import Affine
from pyproj import Transformer
from rasterio import features
from rasterio.enums import Resampling
from rasterio.merge import merge
from rasterio.transform import array_bounds, from_origin
from rasterio.warp import calculate_default_transform, reproject
from rasterio.windows import from_bounds
from scipy import ndimage as ndi
from scipy.stats import rankdata
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import linemerge, polygonize, unary_union

MODEL_VERSION = "PHB-FSM-v1.0"
ANALYSIS_CRS = "EPSG:32736"  # WGS84 / UTM zone 36S (covers 30E-36E)
CLASS_NAMES = {1: "Very Low", 2: "Low", 3: "Moderate", 4: "High", 5: "Very High"}
CLASS_CODES = {1: "VL", 2: "L", 3: "M", 4: "H", 5: "VH"}
NODATA_F = -9999.0

log = logging.getLogger("phb")

# --------------------------------------------------------------------------------------
# Factor definitions: weight + rationale (documented in the methodology document)
# --------------------------------------------------------------------------------------
FACTORS = {
    "hand": dict(label="Height Above Nearest Drainage (m)", weight=0.20,
                 why="Best single terrain proxy for flood exposure: vertical position above the drainage line."),
    "river": dict(label="Proximity to rivers/streams (m)", weight=0.14,
                  why="Overbank flooding is distance-limited; uses mapped (OSM, HydroRIVERS) + DEM-derived channels."),
    "flowacc": dict(label="Upstream contributing area (km2, log)", weight=0.12,
                    why="Larger upstream area = larger discharge potential and runoff convergence."),
    "twi": dict(label="Topographic Wetness Index", weight=0.12,
                why="Identifies terrain that tends to accumulate water/saturation."),
    "slope": dict(label="Slope (deg)", weight=0.10,
                  why="Flat terrain drains slowly and ponds; steep terrain sheds water quickly."),
    "elev": dict(label="Elevation (m a.s.l.)", weight=0.08,
                 why="Lower terrain (Lake Chilwa plain) is generally more exposed; down-weighted because HAND captures local position."),
    "rain": dict(label="Rainfall (CHIRPS mean annual + Dec-Mar)", weight=0.06,
                 why="Drives flood potential but CHIRPS is ~5 km, so it discriminates little within one district."),
    "landcover": dict(label="Land cover runoff propensity (WorldCover)", weight=0.07,
                      why="Built-up/bare/cropland/wetland raise runoff or retention of water; tree cover lowers it."),
    "soil": dict(label="Soil runoff propensity (SoilGrids clay/sand)", weight=0.07,
                 why="Fine, clay-rich soils infiltrate poorly; sandy soils infiltrate well. 250 m, coarse."),
    "depress": dict(label="Depression depth (m)", weight=0.04,
                    why="Closed depressions pond water; DSM noise limits confidence so weight is small."),
}

# ESA WorldCover class -> runoff/water-accumulation propensity (0-1). Expert-assigned, documented, tunable.
LANDCOVER_SCORE = {10: 0.15, 20: 0.35, 30: 0.50, 40: 0.60, 50: 0.90, 60: 0.70,
                   70: 0.0, 80: np.nan, 90: 0.95, 95: 0.50, 100: 0.30}


@dataclass
class Grid:
    transform: Affine
    crs: str
    width: int
    height: int

    @property
    def shape(self):
        return (self.height, self.width)

    @property
    def bounds(self):  # west, south, east, north
        return array_bounds(self.height, self.width, self.transform)


# --------------------------------------------------------------------------------------
# Generic helpers
# --------------------------------------------------------------------------------------
def download(url, dest, retries=3, chunk=1 << 20):
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    for i in range(retries):
        try:
            with requests.get(url, stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for b in r.iter_content(chunk):
                        f.write(b)
            tmp.rename(dest)
            return dest
        except Exception as e:
            log.warning("download failed (%s) try %d/%d: %s", url, i + 1, retries, e)
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"Could not download {url}")


def make_grid(bounds, res, crs):
    minx, miny, maxx, maxy = bounds
    minx, miny = math.floor(minx / res) * res, math.floor(miny / res) * res
    maxx, maxy = math.ceil(maxx / res) * res, math.ceil(maxy / res) * res
    return Grid(from_origin(minx, maxy, res, res), crs, int((maxx - minx) / res), int((maxy - miny) / res))


def write_raster(path, arr, grid, dtype, nodata):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    a = np.where(np.isfinite(arr), arr, nodata).astype(dtype) if np.issubdtype(arr.dtype, np.floating) else arr.astype(dtype)
    with rasterio.open(path, "w", driver="GTiff", height=grid.height, width=grid.width, count=1, dtype=dtype,
                       crs=grid.crs, transform=grid.transform, nodata=nodata, compress="deflate",
                       tiled=True, blockxsize=256, blockysize=256) as dst:
        dst.write(a, 1)
    return path


def read_raster(path):
    with rasterio.open(path) as src:
        a = src.read(1).astype("float32")
        if src.nodata is not None:
            a[a == src.nodata] = np.nan
        return a


def warp_to_grid(src_path, grid, resampling=Resampling.bilinear, dtype="float32", nodata=np.nan, band=1):
    with rasterio.open(src_path) as src:
        dst = np.full(grid.shape, nodata, dtype=dtype)
        reproject(source=rasterio.band(src, band), destination=dst, dst_transform=grid.transform,
                  dst_crs=grid.crs, resampling=resampling, src_nodata=src.nodata, dst_nodata=nodata)
    return dst


def ramp_up(x, a, b):
    return np.clip((x - a) / (b - a), 0, 1).astype("float32")


def ramp_down(x, a, b):
    return (1 - ramp_up(x, a, b)).astype("float32")


def ramp_down_sqrt(x, a, b):
    return (1 - np.clip((np.sqrt(x) - np.sqrt(a)) / (np.sqrt(b) - np.sqrt(a)), 0, 1)).astype("float32")


def to_gdf(geoms, crs="EPSG:4326", **cols):
    return gpd.GeoDataFrame(cols, geometry=geoms, crs=crs)


# --------------------------------------------------------------------------------------
# Boundaries
# --------------------------------------------------------------------------------------
def geoboundaries(level, raw, prov):
    meta = requests.get(f"https://www.geoboundaries.org/api/current/gbOpen/MWI/{level}/", timeout=60).json()
    if isinstance(meta, list):
        meta = meta[0]
    dest = download(meta["gjDownloadURL"], raw / f"geoBoundaries_MWI_{level}.geojson")
    prov[f"geoBoundaries_{level}"] = {k: meta.get(k) for k in
                                      ("boundarySource", "boundaryYearRepresented", "boundaryLicense", "gjDownloadURL")}
    return gpd.read_file(dest).to_crs(4326)


def load_boundaries(args, raw, prov):
    if args.ta_file:
        ta = gpd.read_file(args.ta_file).to_crs(4326)
        ta = ta.rename(columns={args.ta_name_field: "ta_name"})[["ta_name", "geometry"]]
        prov["ta_boundaries"] = {"source": f"user-supplied: {args.ta_file}"}
        dist = gpd.GeoDataFrame(geometry=[unary_union(ta.geometry)], crs=4326)
    else:
        log.info("Fetching geoBoundaries ADM2/ADM3 (replace with official NSO/DoS TAs via --ta-file if available)")
        adm2 = geoboundaries("ADM2", raw, prov)
        adm3 = geoboundaries("ADM3", raw, prov)
        name2 = "shapeName"
        dist = adm2[adm2[name2].str.contains("Phalombe", case=False, na=False)]
        if dist.empty:
            raise RuntimeError("Phalombe not found in geoBoundaries ADM2; supply --ta-file")
        dist = gpd.GeoDataFrame(geometry=[unary_union(dist.geometry)], crs=4326)
        pts = adm3.copy()
        pts["geometry"] = adm3.representative_point()
        inside = gpd.sjoin(pts, dist, predicate="within").index
        ta = adm3.loc[inside, ["shapeName", "geometry"]].rename(columns={"shapeName": "ta_name"})
        if ta.empty:
            raise RuntimeError("No ADM3 units inside Phalombe; supply --ta-file")
    ta = ta.to_crs(ANALYSIS_CRS)
    dist = dist.to_crs(ANALYSIS_CRS)
    ta["geometry"] = ta.geometry.apply(shapely.make_valid)
    ta = gpd.clip(ta, dist).reset_index(drop=True)
    return dist, ta


# --------------------------------------------------------------------------------------
# OpenStreetMap via Overpass
# --------------------------------------------------------------------------------------
OVERPASS = "https://overpass-api.de/api/interpreter"


def overpass(query, cache):
    cache = Path(cache)
    if cache.exists():
        return json.loads(cache.read_text())
    for i in range(3):
        try:
            r = requests.post(OVERPASS, data={"data": query}, timeout=400)
            r.raise_for_status()
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(r.text)
            return r.json()
        except Exception as e:
            log.warning("Overpass retry %d: %s", i + 1, e)
            time.sleep(15 * (i + 1))
    raise RuntimeError("Overpass failed")


def els_to_gdf(els, kind):
    rows, geoms = [], []
    for el in els:
        tags = el.get("tags", {})
        g = None
        if kind == "point":
            c = el if el["type"] == "node" else el.get("center")
            if c:
                g = Point(c["lon"], c["lat"])
        elif el["type"] == "way" and "geometry" in el:
            xy = [(p["lon"], p["lat"]) for p in el["geometry"]]
            if kind == "line" and len(xy) >= 2:
                g = LineString(xy)
            elif kind == "poly" and len(xy) >= 4 and xy[0] == xy[-1]:
                g = Polygon(xy)
        elif el["type"] == "relation" and kind == "poly":
            lines = [LineString([(p["lon"], p["lat"]) for p in m["geometry"]]) for m in el.get("members", [])
                     if m.get("type") == "way" and m.get("role") in ("outer", "") and len(m.get("geometry", [])) >= 2]
            polys = list(polygonize(linemerge(lines))) if lines else []
            g = unary_union(polys) if polys else None  # NB: inner rings (islands) ignored
        if g is not None and not g.is_empty:
            geoms.append(g)
            rows.append(tags)
    return gpd.GeoDataFrame(rows, geometry=geoms, crs=4326) if geoms else gpd.GeoDataFrame(geometry=[], crs=4326)


def fetch_osm(bbox4326, raw, prov):
    w, s, e, n = bbox4326
    bb = f"{s},{w},{n},{e}"
    head = "[out:json][timeout:350];"
    q = {
        "waterways": (f'{head}way["waterway"~"river|stream|canal|drain|ditch"]({bb});out geom;', "line"),
        "water": (f'{head}(way["natural"~"water|wetland"]({bb});relation["natural"~"water|wetland"]({bb});'
                  f'way["landuse"="reservoir"]({bb}););out geom;', "poly"),
        "places": (f'{head}node["place"~"city|town|village|hamlet|suburb|locality"]({bb});out;', "point"),
        "roads": (f'{head}way["highway"]({bb});out geom;', "line"),
        "facilities": (f'{head}nwr["amenity"~"school|college|hospital|clinic|doctors|health_post"]({bb});'
                       f'nwr["healthcare"]({bb});out center;', "point"),
    }
    out = {}
    for k, (query, kind) in q.items():
        try:
            data = overpass(query, raw / "osm" / f"{k}.json")
            out[k] = els_to_gdf(data.get("elements", []), kind)
            log.info("OSM %-10s %d features", k, len(out[k]))
        except Exception as e:
            log.warning("OSM %s unavailable: %s", k, e)
            out[k] = gpd.GeoDataFrame(geometry=[], crs=4326)
    prov["osm"] = {"source": "OpenStreetMap contributors (ODbL) via Overpass API", "retrieved_utc": now()}
    return out


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------------------
# Raster data acquisition
# --------------------------------------------------------------------------------------
def acquire_dem(bbox4326, raw, grid, prov):
    w, s, e, n = bbox4326
    paths = []
    for lat in range(math.floor(s), math.floor(n) + 1):
        for lon in range(math.floor(w), math.floor(e) + 1):
            name = (f"Copernicus_DSM_COG_10_{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00_"
                    f"{'E' if lon >= 0 else 'W'}{abs(lon):03d}_00_DEM")
            url = f"https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif"
            try:
                paths.append(download(url, raw / "dem" / f"{name}.tif"))
            except Exception as ex:
                log.warning("DEM tile unavailable: %s (%s)", name, ex)
    if not paths:
        raise RuntimeError("No DEM tiles downloaded")
    srcs = [rasterio.open(p) for p in paths]
    mosaic, tr = merge(srcs)
    meta = srcs[0].meta.copy()
    for sd in srcs:
        sd.close()
    meta.update(height=mosaic.shape[1], width=mosaic.shape[2], transform=tr, nodata=-9999, compress="deflate")
    mpath = raw / "dem" / "dem_mosaic_wgs84.tif"
    with rasterio.open(mpath, "w", **meta) as dst:
        dst.write(mosaic)
    dem = warp_to_grid(mpath, grid, Resampling.bilinear, "float32", np.nan)
    prov["dem"] = {"source": "Copernicus DEM GLO-30 (DSM, ESA/Airbus) via AWS Open Data", "resolution_m": 30,
                   "tiles": [p.name for p in paths], "retrieved_utc": now(),
                   "note": "Digital SURFACE model: includes canopy/buildings; vertical error ~ few metres."}
    return dem


def acquire_landcover(bbox4326, grid, prov):
    w, s, e, n = bbox4326
    out = np.zeros(grid.shape, dtype="uint8")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
                      GDAL_HTTP_MAX_RETRY=5, GDAL_HTTP_RETRY_DELAY=2):
        for la in range(math.floor(s / 3) * 3, math.floor(n / 3) * 3 + 1, 3):
            for lo in range(math.floor(w / 3) * 3, math.floor(e / 3) * 3 + 1, 3):
                tile = f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}"
                url = ("/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
                       f"ESA_WorldCover_10m_2021_v200_{tile}_Map.tif")
                try:
                    a = warp_to_grid(url, grid, Resampling.mode, "uint8", 0)
                    out = np.where(out == 0, a, out)
                except Exception as ex:
                    log.warning("WorldCover tile %s failed: %s", tile, ex)
    if not out.any():
        raise RuntimeError("WorldCover unavailable")
    prov["landcover"] = {"source": "ESA WorldCover 10 m v200 (2021), CC-BY 4.0", "native_res_m": 10,
                         "resampling": "mode to 30 m", "retrieved_utc": now()}
    return out


def acquire_soil(grid, prov):
    base = "/vsicurl/https://files.isric.org/soilgrids/latest/data"
    res = {}
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.vrt",
                      GDAL_HTTP_MAX_RETRY=5, GDAL_HTTP_RETRY_DELAY=2):
        for v in ("clay", "sand"):
            res[v] = warp_to_grid(f"{base}/{v}/{v}_5-15cm_mean.vrt", grid, Resampling.bilinear, "float32", np.nan)
    prov["soil"] = {"source": "ISRIC SoilGrids 2.0 clay & sand 5-15 cm (CC-BY 4.0)", "native_res_m": 250,
                    "units": "g/kg", "retrieved_utc": now()}
    return res["clay"], res["sand"]


def acquire_jrc(bbox4326, grid, prov):
    w, s, e, n = bbox4326
    lo = math.floor(((w + e) / 2) / 10) * 10
    la = math.ceil(((s + n) / 2) / 10) * 10  # tile named by upper-left latitude
    tag = f"{abs(lo)}{'E' if lo >= 0 else 'W'}_{abs(la)}{'N' if la >= 0 else 'S'}"
    url = f"/vsicurl/https://storage.googleapis.com/global-surface-water/downloads2021/occurrence/occurrence_{tag}v1_4_2021.tif"
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif"):
        occ = warp_to_grid(url, grid, Resampling.nearest, "uint8", 255)
    prov["jrc_gsw"] = {"source": "JRC Global Surface Water v1.4 occurrence 1984-2021", "native_res_m": 30,
                       "tile": tag, "retrieved_utc": now(),
                       "note": "OBSERVED water occurrence, not a flood-event extent."}
    return occ


def acquire_chirps(bbox4326, raw, grid, y0, y1, prov):
    w, s, e, n = bbox4326
    m = 0.25
    tot = None
    cnt = 0
    wet = None
    tr = None
    for y in range(y0, y1 + 1):
        ann = None
        wetsum = None
        for mth in range(1, 13):
            fn = f"chirps-v2.0.{y}.{mth:02d}.tif"
            gz = download(f"https://data.chc.ucsb.edu/products/CHIRPS-2.0/africa_monthly/tifs/{fn}.gz",
                          raw / "chirps" / f"{fn}.gz")
            tif = raw / "chirps" / fn
            if not tif.exists():
                with gzip.open(gz, "rb") as fi, open(tif, "wb") as fo:
                    shutil.copyfileobj(fi, fo)
            with rasterio.open(tif) as src:
                win = from_bounds(w - m, s - m, e + m, n + m, src.transform)
                a = src.read(1, window=win).astype("float32")
                tr = src.window_transform(win)
                a[a < 0] = np.nan
            ann = a if ann is None else ann + a
            if mth in (12, 1, 2, 3):
                wetsum = a if wetsum is None else wetsum + a
        tot = ann if tot is None else tot + ann
        wet = wetsum if wet is None else wet + wetsum
        cnt += 1
    mean_ann, mean_wet = tot / cnt, wet / cnt
    out = {}
    for k, a in (("map", mean_ann), ("wet", mean_wet)):
        p = raw / "chirps" / f"chirps_{k}_{y0}_{y1}.tif"
        with rasterio.open(p, "w", driver="GTiff", height=a.shape[0], width=a.shape[1], count=1, dtype="float32",
                           crs="EPSG:4326", transform=tr, nodata=-9999) as dst:
            dst.write(np.where(np.isfinite(a), a, -9999).astype("float32"), 1)
        out[k] = warp_to_grid(p, grid, Resampling.bilinear, "float32", np.nan)
    prov["rainfall"] = {"source": "CHIRPS v2.0 monthly (UCSB CHC)", "native_res_m": 5500, "years": [y0, y1],
                        "derived": ["mean annual total", "mean Dec-Mar total"], "retrieved_utc": now()}
    return out["map"], out["wet"]


def acquire_hydrorivers(bbox4326, raw, prov):
    p = download("https://data.hydrosheds.org/file/HydroRIVERS/HydroRIVERS_v10_af_shp.zip",
                 raw / "hydrosheds" / "HydroRIVERS_v10_af_shp.zip")
    g = gpd.read_file(f"zip://{p}", bbox=tuple(bbox4326))
    prov["hydrorivers"] = {"source": "HydroSHEDS HydroRIVERS v1.0 (Africa)", "retrieved_utc": now(),
                           "note": "Derived from 15 arc-sec DEM; coarse for small streams."}
    return g.to_crs(ANALYSIS_CRS)


def acquire_worldpop(raw, prov):
    url = "https://data.worldpop.org/GIS/Population/Global_2000_2020/2020/MWI/mwi_ppp_2020.tif"
    p = download(url, raw / "worldpop" / "mwi_ppp_2020.tif")
    prov["population"] = {"source": "WorldPop 2020 100 m (modelled, unconstrained)", "url": url, "retrieved_utc": now(),
                          "note": "Modelled estimate, not a census count."}
    return p


# --------------------------------------------------------------------------------------
# Terrain & hydrology (WhiteboxTools)
# --------------------------------------------------------------------------------------
def terrain(dem, grid, work, stream_km2, res):
    from whitebox import WhiteboxTools
    wbt = WhiteboxTools()
    wbt.set_verbose_mode(False)
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    f = lambda n: str(work / f"{n}.tif")
    write_raster(f("dem"), dem, grid, "float32", NODATA_F)
    wbt.breach_depressions_least_cost(f("dem"), f("dem_breached"), dist=100, fill=True)
    wbt.fill_depressions(f("dem"), f("dem_filled"))
    wbt.slope(f("dem"), f("slope"), units="degrees")
    wbt.d8_flow_accumulation(f("dem_breached"), f("fa_cells"), out_type="cells")
    wbt.d_inf_flow_accumulation(f("dem_breached"), f("sca"), out_type="Specific Contributing Area")
    fa_cells = read_raster(f("fa_cells"))
    thr = max(1, int(stream_km2 * 1e6 / (res * res)))
    wbt.extract_streams(f("fa_cells"), f("streams"), threshold=thr, zero_background=True)
    wbt.elevation_above_stream(f("dem_breached"), f("streams"), f("hand"))
    slope = read_raster(f("slope"))
    sca = read_raster(f("sca"))
    hand = read_raster(f("hand"))
    filled = read_raster(f("dem_filled"))
    streams = read_raster(f("streams"))
    fa_km2 = fa_cells * (res * res) / 1e6
    tan_b = np.tan(np.radians(np.maximum(slope, 0.5)))  # minimum 0.5 deg avoids inflated TWI on flats
    twi = np.log(np.maximum(sca, 1e-3) / tan_b)
    depth = np.maximum(filled - dem, 0)
    ok = np.isfinite(dem)
    for a in (slope, twi, hand, fa_km2, depth):
        a[~ok] = np.nan
    hand = np.maximum(hand, 0)
    return dict(slope=slope, twi=twi, hand=hand, fa_km2=fa_km2, depth=depth, streams=(streams > 0) & ok)


def dem_stream_lines(stream_mask, grid, min_km2, fa_km2):
    """Vectorise major DEM-derived channels (>= min_km2) for display and proximity."""
    m = (stream_mask & (fa_km2 >= min_km2)).astype("uint8")
    polys = [shapely.geometry.shape(g) for g, v in features.shapes(m, mask=m > 0, transform=grid.transform, connectivity=8)]
    return polys


# --------------------------------------------------------------------------------------
# Hazard computation
# --------------------------------------------------------------------------------------
def build_factors(raw_layers, valid, args):
    std = {}
    r = raw_layers
    std["hand"] = ramp_down(r["hand"], 1, 25)
    std["flowacc"] = ramp_up(np.log10(np.maximum(r["fa_km2"], 1e-3)), -1.0, 2.0)
    std["twi"] = ramp_up(r["twi"], 6, 16)
    std["river"] = ramp_down_sqrt(r["dist_river"], 50, 1500)
    std["slope"] = ramp_down(r["slope"], 1, 15)
    p2, p90 = np.nanpercentile(r["dem"][valid], [2, 90])  # data-driven breakpoints
    std["elev"] = ramp_down(r["dem"], p2, p90)
    std["depress"] = ramp_up(r["depth"], 0.1, 2.0)
    breaks = {"hand": (1, 25), "river": (50, 1500), "flowacc_log10km2": (-1, 2), "twi": (6, 16), "slope": (1, 15),
              "elev": (float(p2), float(p90)), "depress": (0.1, 2.0)}
    if r.get("rain_map") is not None:
        def mm(a):
            lo, hi = np.nanpercentile(a[valid], [2, 98])
            return ramp_up(a, lo, hi) if hi > lo else np.full_like(a, 0.5)
        std["rain"] = (0.5 * mm(r["rain_map"]) + 0.5 * mm(r["rain_wet"])).astype("float32")
    if r.get("landcover") is not None:
        lut = np.full(256, np.nan, dtype="float32")
        for k, v in LANDCOVER_SCORE.items():
            lut[k] = v
        std["landcover"] = lut[r["landcover"]]
    if r.get("clay") is not None:
        std["soil"] = (0.5 * ramp_up(r["clay"], 150, 450) + 0.5 * ramp_down(r["sand"], 300, 700)).astype("float32")
    if r.get("flood_factor") is not None:
        std["flood_obs"] = r["flood_factor"].astype("float32")
    return std, breaks


def active_weights(std, flood_w):
    # Never silently change the meaning of the score when core terrain inputs are absent.
    # Only the documented optional factors can be omitted; missing core factors stop the run.
    critical = {"hand", "flowacc", "twi", "river", "slope", "elev", "depress"}
    missing_critical = sorted(critical.difference(std))
    if missing_critical:
        raise RuntimeError(
            "Cannot generate a susceptibility score: required terrain factors are missing: "
            + ", ".join(missing_critical)
            + ". Obtain valid DEM/hydrology inputs before modelling."
        )
    w = {k: FACTORS[k]["weight"] for k in FACTORS if k in std}
    if "flood_obs" in std and flood_w > 0:
        w["flood_obs"] = flood_w
    # Preserve the specified weights. Optional omissions are explicitly left as missing
    # weight rather than reweighted into stronger influences.
    return w


def classify(score, valid, method):
    s = score[valid]
    if method == "jenks":
        try:
            import mapclassify
            rng = np.random.default_rng(42)
            sample = s if s.size <= 200000 else rng.choice(s, 200000, replace=False)
            thr = list(mapclassify.NaturalBreaks(sample, k=5).bins[:4])
        except Exception as e:
            log.warning("mapclassify unavailable (%s) -> quantile fallback", e)
            method = "quantile"
    if method == "quantile":
        thr = list(np.quantile(s, [0.2, 0.4, 0.6, 0.8]))
    if method == "fixed":
        thr = [0.2, 0.4, 0.6, 0.8]
    thr = [float(t) for t in thr]
    cls = np.zeros(score.shape, dtype="uint8")
    cls[valid] = (np.digitize(score[valid], thr) + 1).astype("uint8")
    return cls, thr, method


def zonal_mean(lab, arr, n):
    ok = (lab > 0) & np.isfinite(arr)
    s = np.bincount(lab[ok], weights=arr[ok], minlength=n + 1)
    c = np.bincount(lab[ok], minlength=n + 1)
    return s / np.maximum(c, 1)


def make_zones(cls, score, std, w, raw_layers, grid, ta, min_px, version):
    cls = features.sieve(cls, size=min_px, connectivity=8, mask=cls > 0)
    lab = np.zeros(cls.shape, dtype="int32")
    zclass = {}
    n = 0
    for c in range(1, 6):
        l, k = ndi.label(cls == c, structure=np.ones((3, 3)))
        l = np.where(l > 0, l + n, 0)
        lab += l.astype("int32")
        for i in range(n + 1, n + k + 1):
            zclass[i] = c
        n += k
    log.info("Hazard zones after minimum-mapping-unit: %d", n)
    contrib = {k: zonal_mean(lab, w[k] * std[k], n) for k in w}
    smean = zonal_mean(lab, score, n)
    smax = np.zeros(n + 1)
    ok = lab > 0
    np.maximum.at(smax, lab[ok], np.nan_to_num(score[ok]))
    attrs = {"mean_hand_m": zonal_mean(lab, raw_layers["hand"], n), "mean_slope_deg": zonal_mean(lab, raw_layers["slope"], n),
             "mean_elev_m": zonal_mean(lab, raw_layers["dem"], n), "mean_twi": zonal_mean(lab, raw_layers["twi"], n),
             "mean_dist_river_m": zonal_mean(lab, raw_layers["dist_river"], n)}
    rows = []
    for geom, v in features.shapes(lab, mask=lab > 0, transform=grid.transform, connectivity=8):
        i = int(v)
        order = sorted(w, key=lambda k: contrib[k][i], reverse=True)
        c = zclass[i]
        rows.append(dict(geometry=shapely.geometry.shape(geom), zid=i, class_code=c, hazard_class=CLASS_NAMES[c],
                         zone_id=f"PHB-{CLASS_CODES[c]}-{i:05d}", score_mean=round(float(smean[i]), 4),
                         score_max=round(float(smax[i]), 4),
                         top_factor_1=order[0], top_factor_2=order[1] if len(order) > 1 else None,
                         **{k: round(float(a[i]), 2) for k, a in attrs.items()},
                         **{f"c_{k}": round(float(contrib[k][i]), 4) for k in w}))
    z = gpd.GeoDataFrame(rows, crs=grid.crs)
    z["geometry"] = z.geometry.apply(shapely.make_valid)
    z = gpd.overlay(z, ta[["ta_name", "geometry"]], how="intersection", keep_geom_type=True)
    z["area_ha"] = (z.geometry.area / 1e4).round(3)
    z["model_version"] = version
    z["product_type"] = "MODELLED flood susceptibility (not inundation extent)"
    z = z.reset_index(drop=True)
    return z, cls, lab


def sensitivity(F, w, thr, base_cls, n_runs, sigma, seed=7):
    rng = np.random.default_rng(seed)
    same = np.zeros(F.shape[0], dtype="uint16")
    ge4 = np.zeros(F.shape[0], dtype="uint16")
    for _ in range(n_runs):
        wp = w * np.exp(rng.normal(0, sigma, size=w.size))
        wp = (wp / wp.sum()).astype("float32")
        c = np.digitize(F @ wp, thr) + 1
        same += (c == base_cls)
        ge4 += (c >= 4)
    stab = same / n_runs
    hi = base_cls >= 4
    robust_hi = float(np.mean(ge4[hi] / n_runs >= 0.8)) if hi.any() else float("nan")
    return stab.astype("float32"), robust_hi


# --------------------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------------------
def auc(pos, neg):
    r = rankdata(np.concatenate([pos, neg]))
    n1, n0 = len(pos), len(neg)
    return float((r[:n1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def sanity_checks(cls, score, raw_layers, landcover, occ, valid):
    hi = (cls >= 4) & valid
    out = []

    def add(name, expectation, value, ok, note=""):
        out.append(dict(check=name, expectation=expectation, value=None if value is None else round(float(value), 3),
                        status="PASS" if ok else "REVIEW", note=note))

    # 1 wetlands (basemap shows wetland fringe around Lake Chilwa / Lake Mpoto lagoon)
    if landcover is not None:
        wet = (landcover == 90) & valid
        if wet.sum() > 50:
            v = hi[wet].mean()
            add("WorldCover herbaceous wetland in High/Very High", ">= 0.50 of wetland pixels", v, v >= 0.5)
    # 2 steep terrain
    steep = (raw_layers["slope"] > 15) & valid
    if steep.sum() > 50:
        v = hi[steep].mean()
        add("Slopes > 15 deg in High/Very High", "<= 0.05", v, v <= 0.05)
    # 3 river enrichment
    near = (raw_layers["dist_river"] <= 100) & valid
    if near.sum() > 50 and hi.sum() > 0:
        v = hi[near].mean() / max(hi[valid].mean(), 1e-9)
        add("Enrichment of High/VH within 100 m of modelled drainage network", "ratio > 1.5", v, v > 1.5)
    # 4 monotonic elevation / HAND by class
    med_h = [np.nanmedian(raw_layers["hand"][(cls == c) & valid]) for c in range(1, 6) if ((cls == c) & valid).any()]
    add("Median HAND decreases with hazard class", "monotonic decrease", None, all(np.diff(med_h) <= 0),
        "median HAND (VL..VH): " + ", ".join(f"{m:.1f}" for m in med_h))
    # 5 JRC seasonal-water fringe (observed 1984-2021, independent of model inputs)
    if occ is not None:
        sea = (occ >= 10) & (occ <= 80) & valid
        if sea.sum() > 50 and hi.sum() > 0:
            v = hi[sea].mean() / max(hi[valid].mean(), 1e-9)
            add("Enrichment of High/VH on JRC seasonally-inundated fringe", "ratio > 1.5", v, v > 1.5,
                "Observed surface-water fringe; not a flood-event extent.")
    return out


def validate_events(events, score, cls, valid, rng):
    rows = []
    for name, m in events.items():
        m = m & valid
        if m.sum() < 50:
            rows.append(dict(event=name, note="too few flooded pixels inside district"))
            continue
        pos = score[m]
        neg_idx = np.flatnonzero((~m) & valid)
        neg = score.ravel()[rng.choice(neg_idx, min(len(neg_idx), 200000), replace=False)]
        pos = pos if len(pos) <= 200000 else rng.choice(pos, 200000, replace=False)
        row = dict(event=name, flooded_pixels=int(m.sum()), AUC=round(auc(pos, neg), 3))
        for c in range(1, 6):
            cm = (cls == c) & valid
            row[f"flooded_share_{CLASS_CODES[c]}"] = round(float(m[cm].mean()), 4) if cm.any() else None
        rows.append(row)
    return rows


# --------------------------------------------------------------------------------------
# Exposure
# --------------------------------------------------------------------------------------
def sample(arr, grid, gdf):
    xs, ys = gdf.geometry.x.values, gdf.geometry.y.values
    rows, cols = rasterio.transform.rowcol(grid.transform, xs, ys)
    rows, cols = np.asarray(rows), np.asarray(cols)
    ok = (rows >= 0) & (rows < grid.height) & (cols >= 0) & (cols < grid.width)
    out = np.full(len(gdf), np.nan)
    out[ok] = arr[rows[ok], cols[ok]]
    return out


def point_exposure(gdf, cls, grid, res):
    if gdf.empty:
        return gdf
    near = ndi.maximum_filter(cls, size=2 * int(round(250 / res)) + 1)
    dist_hi = ndi.distance_transform_edt(~(cls >= 4), sampling=res)
    gdf = gdf.copy()
    c0 = sample(cls.astype("float32"), grid, gdf)
    c1 = sample(near.astype("float32"), grid, gdf)
    gdf["haz_at_point"] = [CLASS_NAMES.get(int(v), "Outside/water") if np.isfinite(v) else "Outside" for v in c0]
    gdf["haz_max_250m"] = [CLASS_NAMES.get(int(v), "Outside/water") if np.isfinite(v) else "Outside" for v in c1]
    gdf["dist_to_high_m"] = np.round(sample(dist_hi.astype("float32"), grid, gdf), 0)
    gdf["near_high_250m"] = gdf["haz_max_250m"].isin(["High", "Very High"])
    return gdf


def population_exposure(pop_path, grid, cls, ta, dist):
    ta_id = features.rasterize([(g, i + 1) for i, g in enumerate(ta.geometry)], out_shape=grid.shape,
                               transform=grid.transform, fill=0, dtype="int32")
    with rasterio.open(pop_path) as src:
        tf = Transformer.from_crs(grid.crs, src.crs, always_xy=True)
        w, s, e, n = grid.bounds
        x0, y0 = tf.transform(w, s)
        x1, y1 = tf.transform(e, n)
        win = from_bounds(x0, y0, x1, y1, src.transform)
        data = src.read(1, window=win, masked=True)
        tr = src.window_transform(win)
        r, c = np.indices(data.shape)
        xs, ys = rasterio.transform.xy(tr, r.ravel(), c.ravel(), offset="center")
        X, Y = Transformer.from_crs(src.crs, grid.crs, always_xy=True).transform(np.asarray(xs), np.asarray(ys))
    rr, cc = rasterio.transform.rowcol(grid.transform, X, Y)
    rr, cc = np.asarray(rr), np.asarray(cc)
    ok = (rr >= 0) & (rr < grid.height) & (cc >= 0) & (cc < grid.width) & (~np.ma.getmaskarray(data).ravel())
    df = pd.DataFrame({"pop": data.filled(0).ravel()[ok], "cls": cls[rr[ok], cc[ok]], "ta_id": ta_id[rr[ok], cc[ok]]})
    df = df[(df.ta_id > 0) & (df.cls > 0)]
    df["ta_name"] = df.ta_id.map(lambda i: ta.ta_name.iloc[i - 1])
    df["hazard_class"] = df.cls.map(CLASS_NAMES)
    t = df.groupby(["ta_name", "hazard_class"])["pop"].sum().round(0).reset_index()
    return t


# --------------------------------------------------------------------------------------
# Flood-extent (observed) inputs
# --------------------------------------------------------------------------------------
def load_events(specs, grid):
    ev = {}
    for s in specs or []:
        name, path = s.split("=", 1)
        p = Path(path)
        try:
            if p.suffix.lower() in (".tif", ".tiff"):
                a = warp_to_grid(p, grid, Resampling.nearest, "float32", 0)
                ev[name] = np.nan_to_num(a) > 0
            else:
                g = gpd.read_file(p).to_crs(grid.crs)
                ev[name] = features.rasterize([(x, 1) for x in g.geometry if x is not None], out_shape=grid.shape,
                                              transform=grid.transform, fill=0, dtype="uint8") > 0
            log.info("Loaded observed flood extent '%s' (%d px)", name, ev[name].sum())
        except Exception as e:
            log.warning("Could not load flood extent %s: %s", s, e)
    return ev


# --------------------------------------------------------------------------------------
# Cartography
# --------------------------------------------------------------------------------------
def make_map(out_png, out_pdf, grid, dem, score, cls, zones, ta, dist, layers, summary_df, expo_txt, thr, method):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LightSource
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    minx, miny, maxx, maxy = dist.total_bounds
    pad = 1500
    ext = (minx - pad, maxx + pad, miny - pad, maxy + pad)
    w, s, e, n = grid.bounds
    cols = slice(max(0, int((ext[0] - w) / grid.transform.a)), min(grid.width, int((ext[1] - w) / grid.transform.a)))
    rws = slice(max(0, int((n - ext[3]) / grid.transform.a)), min(grid.height, int((n - ext[2]) / grid.transform.a)))
    gext = (w + cols.start * grid.transform.a, w + cols.stop * grid.transform.a,
            n - rws.stop * grid.transform.a, n - rws.start * grid.transform.a)
    d = np.nan_to_num(dem[rws, cols], nan=float(np.nanmin(dem)))
    hs = LightSource(azdeg=315, altdeg=40).hillshade(d, vert_exag=2, dx=grid.transform.a, dy=grid.transform.a)
    sc = np.ma.masked_invalid(np.where(cls[rws, cols] > 0, score[rws, cols], np.nan))

    fig = plt.figure(figsize=(11.69, 16.54))
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([0.05, 0.28, 0.90, 0.64])
    ax.imshow(hs, cmap="gray", extent=gext, origin="upper", vmin=0.2, vmax=1.0, zorder=1)
    im = ax.imshow(sc, cmap="YlOrRd", extent=gext, origin="upper", alpha=0.78, vmin=float(np.nanmin(sc)),
                   vmax=float(np.nanmax(sc)), zorder=2)
    if layers.get("water") is not None and not layers["water"].empty:
        layers["water"].plot(ax=ax, facecolor="#9ecae1", edgecolor="#3182bd", linewidth=0.3, alpha=0.9, zorder=3)
    if layers.get("rivers") is not None and not layers["rivers"].empty:
        layers["rivers"].plot(ax=ax, color="#08519c", linewidth=0.5, zorder=4)
    if layers.get("hydro") is not None and not layers["hydro"].empty:
        layers["hydro"].plot(ax=ax, color="#2171b5", linewidth=0.6, zorder=4)
    zh = zones[zones.class_code == 4]
    zv = zones[zones.class_code == 5]
    if len(zh):
        zh.boundary.plot(ax=ax, color="#e6550d", linewidth=0.5, zorder=5)
    if len(zv):
        zv.boundary.plot(ax=ax, color="#67000d", linewidth=0.9, zorder=6)
    if layers.get("roads") is not None and not layers["roads"].empty:
        r = layers["roads"]
        r[r.highway.isin(["trunk", "primary", "secondary", "tertiary"])].plot(ax=ax, color="#4d4d4d", linewidth=0.6, zorder=6)
    ta.boundary.plot(ax=ax, color="#252525", linewidth=0.8, linestyle="--", zorder=7)
    dist.boundary.plot(ax=ax, color="black", linewidth=2.0, zorder=8)
    st = layers.get("settlements")
    if st is not None and not st.empty:
        st.plot(ax=ax, color="black", markersize=2, zorder=9)
        for _, rw in st[st.get("place", pd.Series(dtype=str)).isin(["town", "city"])].iterrows():
            ax.annotate(rw.get("name", ""), (rw.geometry.x, rw.geometry.y), fontsize=7, weight="bold", zorder=11,
                        xytext=(3, 3), textcoords="offset points",
                        bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.6))
    fac = layers.get("facilities")
    if fac is not None and not fac.empty:
        h = fac[fac.get("amenity", pd.Series(dtype=str)).isin(["hospital", "clinic"])]
        h.plot(ax=ax, marker="P", color="#cb181d", markersize=22, edgecolor="white", linewidth=0.4, zorder=10)
    for _, rw in ta.iterrows():
        p = rw.geometry.representative_point()
        ax.annotate(rw.ta_name.upper(), (p.x, p.y), fontsize=8, weight="bold", color="#1a1a1a", ha="center", zorder=12,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.55))
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    mx, my = (minx + maxx) / 2, (miny + maxy) / 2
    to_utm = Transformer.from_crs(4326, grid.crs, always_xy=True)
    to_ll = Transformer.from_crs(grid.crs, 4326, always_xy=True)
    lo0, la0 = to_ll.transform(ext[0], ext[2])
    lo1, la1 = to_ll.transform(ext[1], ext[3])
    lons = np.arange(math.ceil(lo0 * 10) / 10, lo1, 0.1)
    lats = np.arange(math.ceil(la0 * 10) / 10, la1, 0.1)
    ax.set_xticks([to_utm.transform(l, (la0 + la1) / 2)[0] for l in lons])
    ax.set_xticklabels([f"{l:.1f}°E" for l in lons], fontsize=8)
    ax.set_yticks([to_utm.transform((lo0 + lo1) / 2, l)[1] for l in lats])
    ax.set_yticklabels([f"{abs(l):.1f}°S" for l in lats], fontsize=8)
    ax.grid(True, color="white", alpha=0.35, linewidth=0.4)
    ax.tick_params(length=3)
    # scale bar + north arrow
    x0, y0 = ext[0] + 3000, ext[2] + 3000
    ax.plot([x0, x0 + 10000], [y0, y0], color="black", linewidth=4, zorder=20)
    ax.plot([x0, x0 + 5000], [y0, y0], color="white", linewidth=2, zorder=21)
    ax.text(x0, y0 + 800, "0          5          10 km", fontsize=8, zorder=21)
    ax.annotate("N", xy=(ext[1] - 4000, ext[3] - 3000), xytext=(ext[1] - 4000, ext[3] - 12000), fontsize=14,
                weight="bold", ha="center", arrowprops=dict(arrowstyle="-|>", color="black", lw=2), zorder=22)

    fig.text(0.05, 0.955, "Phalombe District, Malawi — Flood Hazard (Susceptibility) Map", fontsize=20, weight="bold")
    fig.text(0.05, 0.935, f"Multi-factor terrain/hydrology susceptibility model {MODEL_VERSION}  |  "
             f"Projection: WGS 84 / UTM 36S  |  30 m  |  classes by {method} breaks", fontsize=9, color="#444444")

    # legend panel
    cax = fig.add_axes([0.05, 0.215, 0.28, 0.012])
    cb = fig.colorbar(im, cax=cax, orientation="horizontal")
    cb.set_label("Modelled susceptibility score (0 = lowest, 1 = highest)", fontsize=8)
    cb.ax.tick_params(labelsize=7)
    cmap = plt.get_cmap("YlOrRd")
    lo, hi = float(np.nanmin(sc)), float(np.nanmax(sc))
    edges = [lo] + list(thr) + [hi]
    patches = [Patch(facecolor=cmap((np.mean(edges[i:i + 2]) - lo) / (hi - lo)), edgecolor="grey",
                     label=f"{CLASS_NAMES[i + 1]} ({edges[i]:.2f}–{edges[i + 1]:.2f})") for i in range(5)][::-1]
    handles = patches + [Line2D([0], [0], color="#67000d", lw=1.5, label="Very High zone outline"),
                         Line2D([0], [0], color="#e6550d", lw=1.0, label="High zone outline"),
                         Line2D([0], [0], color="#2171b5", lw=1, label="Rivers / streams (OSM, HydroRIVERS)"),
                         Patch(facecolor="#9ecae1", edgecolor="#3182bd", label="Water bodies / wetlands (OSM)"),
                         Line2D([0], [0], color="#4d4d4d", lw=1, label="Main roads (OSM)"),
                         Line2D([0], [0], color="#252525", lw=1, ls="--", label="Traditional Authority boundary"),
                         Line2D([0], [0], color="black", lw=2, label="District boundary"),
                         Line2D([0], [0], marker="P", color="w", markerfacecolor="#cb181d", markersize=8, label="Hospital / clinic")]
    leg = fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.05, 0.200), fontsize=7.5, frameon=True,
                     title="Legend", title_fontsize=9, ncol=1)
    leg._legend_box.align = "left"

    # summary table
    tbl = fig.add_axes([0.37, 0.065, 0.58, 0.135])
    tbl.axis("off")
    t = tbl.table(cellText=summary_df.values, colLabels=list(summary_df.columns), loc="upper center", cellLoc="center")
    t.auto_set_font_size(False)
    t.set_fontsize(8)
    t.scale(1, 1.25)
    fig.text(0.37, 0.205, "Area by hazard class (district, excluding permanent open water)", fontsize=9, weight="bold")

    disc = ("DISCLAIMER: This is a MODELLED terrain-based flood SUSCEPTIBILITY map. It is not an inundation extent and implies no flood "
            "depth, probability or return period. Classes are relative (natural breaks of the district's own score distribution). "
            "DEM is a surface model (Copernicus GLO-30). Validate locally before planning decisions.\n" + expo_txt)
    import textwrap
    fig.text(0.05, 0.012, "\n".join(textwrap.wrap(disc, 190)), fontsize=6.5, color="#333333", va="bottom")
    fig.text(0.05, 0.0, "Sources: Copernicus DEM GLO-30; OpenStreetMap; HydroSHEDS; CHIRPS; ESA WorldCover 2021; SoilGrids; "
             "JRC GSW; WorldPop; geoBoundaries/NSO-DoS. Analysis: this pipeline.", fontsize=6, color="#555555")
    fig.savefig(out_png, dpi=200)
    fig.savefig(out_pdf)
    plt.close(fig)


def web_overlay(score, cls, grid, out_png, out_json):
    import matplotlib.pyplot as plt
    dst_tr, w, h = calculate_default_transform(grid.crs, "EPSG:4326", grid.width, grid.height, *grid.bounds)
    dst = np.full((h, w), np.nan, dtype="float32")
    reproject(np.where(cls > 0, score, np.nan).astype("float32"), dst, src_transform=grid.transform, src_crs=grid.crs,
              dst_transform=dst_tr, dst_crs="EPSG:4326", resampling=Resampling.nearest, src_nodata=np.nan, dst_nodata=np.nan)
    v = dst[np.isfinite(dst)]
    rgba = plt.get_cmap("YlOrRd")((dst - v.min()) / (v.max() - v.min()))
    rgba[..., 3] = np.where(np.isfinite(dst), 0.8, 0)
    plt.imsave(out_png, rgba)
    b = array_bounds(h, w, dst_tr)
    Path(out_json).write_text(json.dumps({"bounds_wgs84_west_south_east_north": b, "image": Path(out_png).name,
                                          "leaflet_bounds": [[b[1], b[0]], [b[3], b[2]]]}, indent=2))


# --------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="./phalombe_flood_outputs")
    ap.add_argument("--res", type=float, default=30.0, help="analysis resolution (m)")
    ap.add_argument("--dem-buffer-km", type=float, default=10.0)
    ap.add_argument("--stream-threshold-km2", type=float, default=0.5)
    ap.add_argument("--min-zone-ha", type=float, default=0.5, help="minimum mapping unit")
    ap.add_argument("--classify", choices=["jenks", "quantile", "fixed"], default="jenks")
    ap.add_argument("--chirps-years", nargs=2, type=int, default=[1991, 2023])
    ap.add_argument("--ta-file"), ap.add_argument("--ta-name-field", default="TA_NAME")
    ap.add_argument("--flood-extent", action="append", help="NAME=path (vector or raster of OBSERVED flood extent)")
    ap.add_argument("--flood-factor-weight", type=float, default=0.0,
                    help="if >0, observed extents also enter the overlay (default 0 = validation only, avoids circularity)")
    ap.add_argument("--mc-runs", type=int, default=100)
    ap.add_argument("--mc-sigma", type=float, default=0.25)
    for k in ("chirps", "soil", "hydrorivers", "population", "landcover", "jrc"):
        ap.add_argument(f"--no-{k}", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    out = Path(args.out)
    raw, work, prod = out / "data_raw", out / "work", out / "products"
    for p in (raw, work, prod / "rasters", prod / "vectors", prod / "tables", prod / "maps"):
        p.mkdir(parents=True, exist_ok=True)
    prov, missing = {}, []
    res = args.res

    # 1. boundaries, grid
    dist, ta = load_boundaries(args, raw, prov)
    buf = dist.buffer(args.dem_buffer_km * 1000)
    grid = make_grid(buf.total_bounds, res, ANALYSIS_CRS)
    bbox4326 = tuple(gpd.GeoSeries([box(*buf.total_bounds)], crs=ANALYSIS_CRS).to_crs(4326).total_bounds)
    in_dist = features.rasterize(dist.geometry, out_shape=grid.shape, transform=grid.transform, fill=0, dtype="uint8") > 0
    log.info("Grid %dx%d @ %.0f m, district area %.0f km2", grid.width, grid.height, res, dist.area.sum() / 1e6)

    # 2. data
    dem = acquire_dem(bbox4326, raw, grid, prov)
    osm = fetch_osm(bbox4326, raw, prov)
    landcover = occ = None
    if not args.no_landcover:
        try:
            landcover = acquire_landcover(bbox4326, grid, prov)
        except Exception as e:
            log.warning("land cover failed: %s", e)
    if landcover is None:
        missing.append("landcover")
    if not args.no_jrc:
        try:
            occ = acquire_jrc(bbox4326, grid, prov)
        except Exception as e:
            log.warning("JRC GSW failed: %s", e)
    clay = sand = rain_map = rain_wet = None
    if not args.no_soil:
        try:
            clay, sand = acquire_soil(grid, prov)
        except Exception as e:
            log.warning("SoilGrids failed: %s", e)
    if clay is None:
        missing.append("soil")
    if not args.no_chirps:
        try:
            rain_map, rain_wet = acquire_chirps(bbox4326, raw, grid, *args.chirps_years, prov)
        except Exception as e:
            log.warning("CHIRPS failed: %s", e)
    if rain_map is None:
        missing.append("rain")
    hydro = None
    if not args.no_hydrorivers:
        try:
            hydro = acquire_hydrorivers(bbox4326, raw, prov)
        except Exception as e:
            log.warning("HydroRIVERS failed: %s", e)

    # 3. terrain
    T = terrain(dem, grid, work, args.stream_threshold_km2, res)
    dem_major = dem_stream_lines(T["streams"], grid, 5.0, T["fa_km2"])
    lines = list(dem_major)
    osm_w = osm["waterways"].to_crs(ANALYSIS_CRS) if not osm["waterways"].empty else osm["waterways"]
    if not osm_w.empty:
        lines += list(osm_w.geometry)
    if hydro is not None and not hydro.empty:
        lines += list(hydro.geometry)
    net = features.rasterize([(g, 1) for g in lines], out_shape=grid.shape, transform=grid.transform, fill=0,
                             dtype="uint8", all_touched=True) > 0
    dist_river = ndi.distance_transform_edt(~net, sampling=res).astype("float32")

    # permanent water mask
    water = np.zeros(grid.shape, bool)
    if landcover is not None:
        water |= landcover == 80
    if occ is not None:
        water |= (occ >= 80) & (occ <= 100)
    valid = in_dist & np.isfinite(dem) & ~water
    log.info("Valid modelled pixels: %d (permanent water excluded: %d px in district)", valid.sum(), (in_dist & water).sum())

    events = load_events(args.flood_extent, grid)
    flood_factor = None
    if events and args.flood_factor_weight > 0:
        flood_factor = ndi.gaussian_filter(np.mean([m.astype("float32") for m in events.values()], axis=0), 3)
        flood_factor = np.clip(flood_factor / max(flood_factor.max(), 1e-6), 0, 1)

    raw_layers = dict(hand=T["hand"], fa_km2=T["fa_km2"], twi=T["twi"], slope=T["slope"], dem=dem, depth=T["depth"],
                      dist_river=dist_river, rain_map=rain_map, rain_wet=rain_wet, landcover=landcover, clay=clay,
                      sand=sand, flood_factor=flood_factor)

    # 4. overlay
    std, breaks = build_factors(raw_layers, valid, args)
    w = active_weights(std, args.flood_factor_weight)
    for k in FACTORS:
        if k not in std and k not in missing:
            missing.append(k)
    log.info("Weights used (original documented weights; optional omitted factors are not renormalised): %s", {k: round(v, 3) for k, v in w.items()})
    score = np.full(grid.shape, np.nan, dtype="float32")
    acc = np.zeros(grid.shape, dtype="float32")
    for k, wk in w.items():
        acc += wk * np.nan_to_num(std[k], nan=0.0)
    score[valid] = acc[valid]
    cls0, thr, method = classify(score, valid, args.classify)
    log.info("Class thresholds (%s): %s", method, [round(t, 4) for t in thr])

    # 5. polygons
    min_px = max(1, int(round(args.min_zone_ha * 1e4 / (res * res))))
    zones, cls, lab = make_zones(cls0, score, std, w, raw_layers, grid, ta, min_px, MODEL_VERSION)
    cls_final = cls.copy()

    # 6. validation
    rng = np.random.default_rng(1)
    checks = sanity_checks(cls_final, score, raw_layers, landcover, occ, valid)
    ev_val = validate_events(events, score, cls_final, valid, rng) if events else []
    keys = list(w)
    F = np.stack([np.nan_to_num(std[k][valid], nan=0.0) for k in keys], axis=1).astype("float32")
    wv = np.array([w[k] for k in keys], dtype="float32")
    base_valid_cls = cls_final[valid].astype(int)
    stab, robust_hi = sensitivity(F, wv, thr, base_valid_cls, args.mc_runs, args.mc_sigma)
    stab_r = np.full(grid.shape, np.nan, dtype="float32")
    stab_r[valid] = stab

    # 7. exposure
    P = lambda g: g.to_crs(ANALYSIS_CRS) if not g.empty else g
    settle = point_exposure(P(osm["places"]), cls_final, grid, res)
    facil = point_exposure(P(osm["facilities"]), cls_final, grid, res)
    roads = P(osm["roads"])
    road_tbl = pd.DataFrame()
    if not roads.empty:
        roads = roads[["highway", "geometry"]]
        rc = gpd.overlay(roads, zones[["hazard_class", "ta_name", "geometry"]], how="intersection", keep_geom_type=True)
        rc["km"] = rc.geometry.length / 1000
        road_tbl = rc.groupby(["ta_name", "hazard_class"])["km"].sum().round(2).reset_index()
    pop_tbl = pd.DataFrame()
    if not args.no_population:
        try:
            pop_tbl = population_exposure(acquire_worldpop(raw, prov), grid, cls_final, ta, dist)
        except Exception as e:
            log.warning("Population exposure skipped: %s", e)
            missing.append("population")

    # 8. exports
    R = prod / "rasters"
    write_raster(R / "susceptibility_score_30m_utm36s.tif", score, grid, "float32", NODATA_F)
    write_raster(R / "hazard_class_30m_utm36s.tif", cls_final, grid, "uint8", 0)
    write_raster(R / "classification_stability_mc.tif", stab_r, grid, "float32", NODATA_F)
    for k, a in std.items():
        write_raster(R / f"factor_std_{k}.tif", np.where(in_dist, a, np.nan), grid, "float32", NODATA_F)
    for k, a in (("hand_m", T["hand"]), ("slope_deg", T["slope"]), ("twi", T["twi"]), ("flowacc_km2", T["fa_km2"]),
                 ("depression_depth_m", T["depth"]), ("dist_river_m", dist_river), ("dem_m", dem)):
        write_raster(R / f"terrain_{k}.tif", np.where(in_dist, a, np.nan), grid, "float32", NODATA_F)

    gp = prod / "vectors" / "phalombe_flood_hazard.gpkg"
    zones.drop(columns=["zid"]).to_file(gp, layer="hazard_zones", driver="GPKG")
    ta.to_file(gp, layer="ta_boundaries", driver="GPKG")
    dist.to_file(gp, layer="district_boundary", driver="GPKG")
    if not osm_w.empty:
        osm_w.to_file(gp, layer="waterways_osm", driver="GPKG")
    if hydro is not None and not hydro.empty:
        hydro[["geometry"]].to_file(gp, layer="hydrorivers", driver="GPKG")
    ds = gpd.GeoDataFrame(geometry=dem_major, crs=ANALYSIS_CRS)
    if len(ds):
        ds.to_file(gp, layer="dem_derived_channels_ge5km2", driver="GPKG")
    wb = P(osm["water"])
    if not wb.empty:
        wb[["natural", "geometry"]].reindex(columns=["natural", "geometry"]).to_file(gp, layer="waterbodies_wetlands_osm", driver="GPKG")
    if not settle.empty:
        settle.to_file(gp, layer="settlements_exposure", driver="GPKG")
    if not facil.empty:
        facil.to_file(gp, layer="facilities_exposure", driver="GPKG")
    if not roads.empty:
        roads.to_file(gp, layer="roads_osm", driver="GPKG")
    if occ is not None:
        sea = ((occ >= 10) & (occ <= 80) & in_dist).astype("uint8")
        sea = features.sieve(sea, size=11, connectivity=8)
        sg = [shapely.geometry.shape(g) for g, v in features.shapes(sea, mask=sea > 0, transform=grid.transform)]
        if sg:
            gpd.GeoDataFrame(geometry=sg, crs=ANALYSIS_CRS).assign(
                note="OBSERVED JRC GSW seasonal water fringe (10-80% occurrence 1984-2021); not a flood event"
            ).to_file(gp, layer="OBSERVED_jrc_seasonal_water_fringe", driver="GPKG")
    for name, m in events.items():
        sm = features.sieve(m.astype("uint8"), size=4, connectivity=8)
        sg = [shapely.geometry.shape(g) for g, v in features.shapes(sm, mask=sm > 0, transform=grid.transform)]
        if sg:
            gpd.GeoDataFrame(geometry=sg, crs=ANALYSIS_CRS).assign(event=name).to_file(gp, layer=f"OBSERVED_flood_{name}", driver="GPKG")
    zones.drop(columns=["zid"]).to_crs(4326).to_file(prod / "vectors" / "hazard_zones_wgs84.geojson", driver="GeoJSON")

    T_ = prod / "tables"
    cls_area = (pd.DataFrame({"c": cls_final[valid]}).groupby("c").size() * res * res / 1e4).reindex(range(1, 6), fill_value=0)
    summ = pd.DataFrame({"Hazard class": [CLASS_NAMES[c] for c in range(5, 0, -1)],
                         "Area (ha)": [f"{cls_area[c]:,.0f}" for c in range(5, 0, -1)],
                         "Share (%)": [f"{100 * cls_area[c] / cls_area.sum():.1f}" for c in range(5, 0, -1)],
                         "Zones (n)": [int((zones.drop_duplicates('zone_id').class_code == c).sum()) for c in range(5, 0, -1)]})
    summ.to_csv(T_ / "class_summary.csv", index=False)
    zones.drop(columns=["geometry", "zid"]).groupby(["ta_name", "hazard_class"])["area_ha"].sum().round(1).reset_index() \
        .to_csv(T_ / "area_by_ta_and_class.csv", index=False)
    if not road_tbl.empty:
        road_tbl.to_csv(T_ / "roads_km_by_ta_and_class.csv", index=False)
    if not pop_tbl.empty:
        pop_tbl.to_csv(T_ / "population_by_ta_and_class.csv", index=False)
    for nm, g in (("settlements", settle), ("facilities", facil)):
        if not g.empty:
            g.drop(columns="geometry").to_csv(T_ / f"{nm}_exposure.csv", index=False)
    pd.DataFrame(checks).to_csv(T_ / "sanity_checks.csv", index=False)
    if ev_val:
        pd.DataFrame(ev_val).to_csv(T_ / "validation_vs_observed_floods.csv", index=False)

    expo = ""
    if not pop_tbl.empty:
        hi_pop = pop_tbl[pop_tbl.hazard_class.isin(["High", "Very High"])]["pop"].sum()
        expo += f"Modelled population in High/Very High zones (WorldPop 2020, approximate): {hi_pop:,.0f}. "
    if not settle.empty:
        expo += f"Mapped settlement points within 250 m of High/Very High: {int(settle.near_high_250m.sum())} of {len(settle)}."
    make_map(prod / "maps" / "phalombe_flood_hazard_map_A3.png", prod / "maps" / "phalombe_flood_hazard_map_A3.pdf", grid, dem,
             score, cls_final, zones, ta, dist,
             dict(water=wb, rivers=osm_w, hydro=hydro, roads=roads, settlements=settle, facilities=facil),
             summ, expo, thr, method)
    web_overlay(score, cls_final, grid, prod / "maps" / "susceptibility_overlay_wgs84.png",
                prod / "maps" / "susceptibility_overlay_wgs84.json")

    meta = dict(model_version=MODEL_VERSION, run_utc=now(), crs=ANALYSIS_CRS, resolution_m=res,
                product_definition="Modelled flood SUSCEPTIBILITY. Not an inundation extent; no depth/probability/return period.",
                weights=w, factor_info={k: dict(label=FACTORS[k]["label"], why=FACTORS[k]["why"]) for k in FACTORS},
                standardisation_breakpoints=breaks, landcover_scores={str(k): (None if np.isnan(v) else v) for k, v in LANDCOVER_SCORE.items()},
                classification=dict(method=method, thresholds=thr, classes=CLASS_NAMES, min_zone_ha=args.min_zone_ha,
                                    min_zone_pixels=min_px),
                factors_missing=sorted(set(missing)), sanity_checks=checks, event_validation=ev_val,
                sensitivity=dict(runs=args.mc_runs, sigma=args.mc_sigma,
                                 share_of_high_vhigh_pixels_staying_high_in_80pct_runs=robust_hi),
                observed_flood_inputs=list(events.keys()), flood_factor_weight=args.flood_factor_weight,
                data_provenance=prov)
    (prod / "model_metadata.json").write_text(json.dumps(meta, indent=2, default=str))
    log.info("DONE. Products in %s", prod)
    log.info("Sanity checks: %s", {c['check']: c['status'] for c in checks})


if __name__ == "__main__":
    sys.exit(main())
