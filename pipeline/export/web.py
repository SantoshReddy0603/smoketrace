"""Write the static layers the web app reads from web/public/data/.

Each writer returns the files it produced; `manifest.json` lists them so the
front end can show only the layers that exist. Geometry is EPSG:4326 with
coordinates rounded to 5 decimals (about 1 m) to keep files small.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd
import shapely

from pipeline import config
from pipeline.analysis import buffers, centrography
from pipeline.export import rasters
from pipeline.fetch import boundaries

COORD_PRECISION = 5


def write_geojson(gdf: gpd.GeoDataFrame, path: Path, simplify_m: float | None = None) -> Path:
    gdf = gdf.to_crs(config.CRS_STORAGE)
    if simplify_m:
        gdf = gdf.copy()
        gdf["geometry"] = gdf.to_crs(config.CRS_ANALYSIS).simplify(simplify_m).to_crs(config.CRS_STORAGE)
    gdf = gdf.copy()
    gdf["geometry"] = shapely.set_precision(gdf.geometry.values, 10**-COORD_PRECISION)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(gdf.to_json(drop_id=True), encoding="utf-8")
    return path


def export_base(out_dir: Path = config.WEB_DATA_DIR) -> list[Path]:
    states = boundaries.read(boundaries.OUT_DIR / boundaries.STATES_FILE)
    districts = boundaries.read(boundaries.OUT_DIR / boundaries.DISTRICTS_FILE)
    return [
        write_geojson(states[["state_iso", "state", "geometry"]], out_dir / "base" / "states.geojson", simplify_m=200),
        write_geojson(
            districts[["district", "state_iso", "state", "area_km2", "geometry"]].round({"area_km2": 1}),
            out_dir / "base" / "districts.geojson",
            simplify_m=200,
        ),
        write_geojson(buffers.delhi_rings(), out_dir / "base" / "delhi_rings.geojson"),
    ]


def write_manifest(files: list[Path], out_dir: Path = config.WEB_DATA_DIR) -> Path:
    manifest_path = out_dir / "manifest.json"
    existing = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"files": []}
    names = sorted({*existing["files"], *(p.relative_to(out_dir).as_posix() for p in files)})
    manifest = {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "seasons": [*config.HIST_YEARS, config.LIVE_YEAR],
        "delhi": [config.DELHI_LON, config.DELHI_LAT],
        "bbox": list(config.BBOX),
        "files": names,
    }
    manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest_path


def export_analysis(out_dir: Path = config.WEB_DATA_DIR, src: Path = config.ANALYSIS_DIR) -> list[Path]:
    """KDE overlays, Gi* cells, cluster hulls, ellipses and the summary numbers."""
    if not (src / "summary.json").exists():
        return []
    dest = out_dir / "analysis"
    files: list[Path] = []

    kde = {p.stem.replace("kde_", ""): p for p in sorted(src.glob("kde_[0-9]*.tif"))}
    diff = {p.stem.replace("kde_", ""): p for p in sorted(src.glob("kde_diff_*.tif"))}
    entries = rasters.export_pngs({f"kde_{k}": v for k, v in kde.items()}, dest, diverging=False, unit="fires per km2")
    entries |= rasters.export_pngs({f"kde_{k}": v for k, v in diff.items()}, dest, diverging=True, unit="change in fires per km2")
    files += [dest / e["file"] for e in entries.values()]
    files.append(write_json(entries, dest / "rasters.json"))

    hot = gpd.read_parquet(src / "hotspots.parquet")
    clusters = gpd.read_parquet(src / "clusters.parquet")
    for season in sorted(hot["season"].unique()):
        cells = hot[hot["season"] == season].drop(columns="season")
        files.append(write_geojson(cells, dest / f"hotspots_{season}.geojson"))
        hulls = clusters[clusters["season"] == season].drop(columns=["season", "x_utm", "y_utm"]).copy()
        hulls["date"] = hulls["date"].astype(str)
        hulls["release_utc"] = pd.to_datetime(hulls["release_utc"]).dt.strftime("%Y-%m-%dT%H:%MZ")
        files.append(write_geojson(hulls, dest / f"clusters_{season}.geojson", simplify_m=50))

    ellipses = gpd.read_parquet(src / "ellipses.parquet")
    keep = ["season", "fires", "major_km", "minor_km", "rotation_deg", "area_km2", "shift_km", "shift_bearing_deg", "geometry"]
    files.append(write_geojson(ellipses[keep].round(1), dest / "ellipses.geojson"))
    centres = gpd.read_parquet(src / "centres.parquet")
    files.append(write_geojson(centres, dest / "centres.geojson"))
    files.append(write_geojson(centrography.centre_path(centres.to_crs(config.CRS_ANALYSIS)), dest / "centre_path.geojson"))
    files += export_zonal(dest, src)
    files += export_interpolation(dest, src)
    summary = json.loads((src / "summary.json").read_text())
    summary.update(fire_breakdown())
    files.append(write_json(summary, dest / "summary.json"))
    return files


def fire_breakdown() -> dict:
    """Per-state counts of the kept primary-series fires and the raw-to-kept funnel per season."""
    by_state, funnel = {}, {}
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    for year in (*config.HIST_YEARS, config.LIVE_YEAR):
        fires = pd.read_parquet(config.PROCESSED_DIR / f"fires_{year}.parquet", columns=["primary", "source", "state"])
        fires = fires[fires["primary"]]
        by_state[str(year)] = {k: int(v) for k, v in fires["state"].value_counts().items()}
        raw = con.execute("select raw from clean_counts where season = ? and source = ?", [year, fires["source"].iloc[0]]).fetchone()[0]
        funnel[str(year)] = {"raw": int(raw), "kept": len(fires)}
    con.close()
    return {"fires_by_state": by_state, "fire_funnel": funnel}


def export_zonal(dest: Path, src: Path) -> list[Path]:
    """District choropleth (one feature per district, a column set per season), change and rings."""
    stats = pd.read_parquet(src / "districts.parquet")
    wide = stats.pivot_table(
        index=["district", "state_iso"], columns="season",
        values=["fires", "frp_sum", "fires_per_1000km2_crop", "jenks_class"],
    )
    wide.columns = [f"{measure}_{season}" for measure, season in wide.columns]
    change = pd.read_csv(src / "district_change.csv")[["district", "state_iso", "fires_change", "fires_change_pct", "density_change"]]
    districts = boundaries.read(boundaries.OUT_DIR / boundaries.DISTRICTS_FILE)[["district", "state_iso", "state", "geometry"]]
    layer = districts.merge(wide.reset_index(), on=["district", "state_iso"]).merge(change, on=["district", "state_iso"])
    crop = stats.drop_duplicates(["district", "state_iso"])[["district", "state_iso", "cropland_km2"]]
    layer = layer.merge(crop, on=["district", "state_iso"])
    for col in layer.columns:
        if col.startswith(("fires_", "jenks_class_")) and not col.startswith(("fires_per", "fires_change")):
            layer[col] = layer[col].astype(int)
    files = [write_geojson(layer, dest / "districts_fires.geojson", simplify_m=200)]
    rings = pd.read_csv(src / "ring_daily.csv")
    rings_json = {str(season): g.drop(columns="season").to_dict("records") for season, g in rings.groupby("season")}
    files.append(write_json(rings_json, dest / "ring_daily.json"))
    return files


def export_interpolation(dest: Path, src: Path) -> list[Path]:
    if not (src / "interp_cv.csv").exists():
        return []
    files: list[Path] = []
    rasters_path = dest / "rasters.json"
    entries = json.loads(rasters_path.read_text()) if rasters_path.exists() else {}
    for label in ("season", "peak"):
        values = {p.stem: p for p in sorted(src.glob(f"pm_*_{label}_idw.tif")) + sorted(src.glob(f"pm_*_{label}_kriging.tif"))}
        if values:
            entries |= rasters.export_pngs(values, dest, diverging=False, unit="PM2.5 ug/m3")
        sd = {p.stem: p for p in sorted(src.glob(f"pm_*_{label}_kriging_sd.tif"))}
        if sd:
            entries |= rasters.export_pngs(sd, dest, diverging=False, unit="kriging standard error ug/m3")
    files += [dest / e["file"] for k, e in entries.items() if k.startswith("pm_")]
    files.append(write_json(entries, rasters_path))
    stations = pd.read_csv(src / "pm_stations.csv")
    stations["pm25"] = stations["pm25"].round(1)
    pts = gpd.GeoDataFrame(stations, geometry=gpd.points_from_xy(stations["lon"], stations["lat"]), crs=config.CRS_STORAGE)
    files.append(write_geojson(pts.drop(columns=["lat", "lon"]), dest / "pm_stations.geojson"))
    cv = pd.read_csv(src / "interp_cv.csv")
    files.append(write_json(cv.to_dict("records"), dest / "interp_cv.json"))
    return files


def write_json(obj, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, separators=(",", ":"), default=str), encoding="utf-8")
    return path
