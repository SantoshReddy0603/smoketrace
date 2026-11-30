"""Quality report for the build stage, written to docs/qa_report.md.

Checks: fires kept after each cleaning step and the cropland share kept, no
nulls in key columns, coordinates inside the study box, UTM coordinates that
round-trip, the DuckDB spatial join agreeing with geopandas, and PM2.5 coverage.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer

from pipeline import config

REPORT_PATH = config.PROJECT_ROOT / "docs" / "qa_report.md"
KEY_COLUMNS = {
    "fires": ["fire_id", "acq_datetime", "lat", "lon", "x_utm", "y_utm", "frp", "state_iso"],
    "meteo": ["time", "lat", "lon", "u100", "v100", "boundary_layer_height"],
    "cams": ["time", "lat", "lon", "pm2_5"],
    "pm25_delhi": ["hour_end", "pm25"],
}


def null_counts(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = []
    for name, cols in KEY_COLUMNS.items():
        df = tables[name]
        rows.append({"table": name, "rows": len(df), "nulls_in_key_columns": int(df[cols].isna().sum().sum())})
    return pd.DataFrame(rows)


def utm_round_trip_m(fires: pd.DataFrame) -> float:
    back = Transformer.from_crs(config.CRS_ANALYSIS, config.CRS_STORAGE, always_xy=True)
    lon, lat = back.transform(fires["x_utm"].to_numpy(), fires["y_utm"].to_numpy())
    err_deg = np.hypot(lon - fires["lon"].to_numpy(), lat - fires["lat"].to_numpy())
    return float(err_deg.max() * 111_320) if len(fires) else 0.0


def in_bbox(df: pd.DataFrame) -> bool:
    min_lon, min_lat, max_lon, max_lat = config.BBOX
    return bool(df["lon"].between(min_lon, max_lon).all() and df["lat"].between(min_lat, max_lat).all())


def geopandas_state_counts(fires: pd.DataFrame, states: gpd.GeoDataFrame, season: int) -> pd.DataFrame:
    sub = fires[(fires["season"] == season) & fires["primary"]]
    pts = gpd.GeoDataFrame(sub, geometry=gpd.points_from_xy(sub["lon"], sub["lat"]), crs=config.CRS_STORAGE)
    joined = gpd.sjoin(pts, states[["state_iso", "geometry"]].rename(columns={"state_iso": "iso_check"}), predicate="within")
    return joined.groupby("iso_check").size().rename("fires").rename_axis("state_iso").reset_index()


def pm_coverage(pm: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for season, df in pm.groupby("season"):
        start, end = config.season_bounds(season)
        in_season = df[(df["hour_end"].dt.date >= start) & (df["hour_end"].dt.date <= end)]
        expected = ((end - start).days + 1) * 24
        rows.append(
            {
                "season": season,
                "hours_with_pm25": len(in_season),
                "season_hours": expected,
                "coverage": f"{len(in_season) / expected:.0%}",
                "mean_pm25": round(in_season["pm25"].mean(), 1),
            }
        )
    return pd.DataFrame(rows)


def markdown(df: pd.DataFrame) -> str:
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(str(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def write_report(
    counts: pd.DataFrame,
    tables: dict[str, pd.DataFrame],
    sql_vs_gpd: pd.DataFrame,
    stations: pd.DataFrame,
    path: Path = REPORT_PATH,
) -> tuple[Path, list[str]]:
    fires = tables["fires"]
    counts = counts.copy()
    counts["kept_by_cropland"] = (counts["cropland"] / counts["deduplicated"].where(counts["deduplicated"] > 0)).map(
        lambda v: "-" if pd.isna(v) else f"{v:.0%}"
    )
    nulls = null_counts(tables)
    utm_err = utm_round_trip_m(fires)
    problems = []
    if nulls["nulls_in_key_columns"].sum():
        problems.append("nulls in key columns")
    if not in_bbox(fires):
        problems.append("fires outside the study box")
    if utm_err > 0.5:
        problems.append(f"UTM round trip error {utm_err:.2f} m")
    if not sql_vs_gpd["match"].all():
        problems.append("DuckDB and geopandas state counts differ")

    primary = fires[fires["primary"]].groupby(["season", "source"]).agg(
        fires=("fire_id", "size"), frp_sum=("frp", "sum"), median_cropland=("cropland_frac", "median")
    )
    primary = primary.round(2).reset_index()
    station_summary = (
        stations.groupby("season").agg(stations=("location_id", "nunique"), station_hours=("pm25", "size")).reset_index()
        if len(stations)
        else pd.DataFrame({"season": [], "stations": [], "station_hours": []})
    )
    text = f"""# Build QA report

Written by `python -m pipeline.run build`. Status: **{"PASS" if not problems else "FAIL: " + ", ".join(problems)}**

## Fires kept after each cleaning step

Confidence (VIIRS n/h, MODIS >= {config.MODIS_MIN_CONFIDENCE}), study states, same-overpass
duplicates, then cropland (>= {config.CROPLAND_MIN_FRACTION:.0%} of WorldCover pixels within
{config.CROPLAND_RADIUS_M} m are class {config.WORLDCOVER_CROPLAND}).

{markdown(counts)}

## Primary series (SNPP 2023-25, NOAA-20 2026)

{markdown(primary)}

## Key columns

{markdown(nulls)}

- All fires inside the study box: {in_bbox(fires)}
- Largest EPSG:32643 to EPSG:4326 round-trip error: {utm_err:.3f} m

## DuckDB spatial join vs geopandas (primary fires per state)

{markdown(sql_vs_gpd)}

## PM2.5 at station 8118

{markdown(pm_coverage(tables["pm25_delhi"]))}

## Delhi-NCR station network (OpenAQ v3, hours with >= 75% coverage)

{markdown(station_summary)}
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path, problems
