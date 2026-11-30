"""Clean the raw fire detections and the PM2.5 series.

Fires, in order (each step is counted for the QA report):
  1. confidence: VIIRS nominal/high, MODIS >= 30; FIRMS `type` other than 0
     (static industrial sources, volcanoes, offshore) is dropped when present.
  2. study area: point in Punjab, Haryana, Delhi or Chandigarh (states and districts attached).
  3. same-overpass duplicates: within one source and overpass, detections whose
     375 m UTM cells coincide are merged, keeping the highest FRP.
  4. cropland: share of WorldCover 2021 pixels within 375 m that are class 40;
     a fire is kept when the share is at least CROPLAND_MIN_FRACTION.
Every fire also carries UTM 43N coordinates (x_utm, y_utm) for clustering and
distances, and a `primary` flag for the consistent series (SNPP 2023-25,
NOAA-20 for 2026).

PM2.5: OpenAQ stamps mark the end of the averaging period. Values outside
(0, 1000) ug/m3 (including the -999 fill) are dropped, stamps are rounded up to
the hour they close, and readings sharing an hour are averaged.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window

from pipeline import config
from pipeline.process.fire_rules import add_utm, confidence_ok, drop_overpass_duplicates  # noqa: F401

FIRE_COLUMNS = [
    "fire_id", "season", "source", "satellite", "instrument", "acq_datetime", "acq_date",
    "daynight", "lat", "lon", "x_utm", "y_utm", "frp", "confidence", "brightness",
    "scan", "track", "state_iso", "state", "district", "landcover", "cropland_frac", "primary",
]
PM_MIN, PM_MAX = 0.0, 1000.0


def primary_source(year: int) -> str:
    return "noaa20" if year == config.LIVE_YEAR else "snpp"


def load_raw_fires(year: int, raw_dir: Path = config.RAW_DIR / "firms") -> pd.DataFrame:
    frames = []
    for path in sorted(raw_dir.glob(f"firms_*_{year}.parquet")):
        df = pd.read_parquet(path)
        df = df.rename(columns={"latitude": "lat", "longitude": "lon", "bright_ti4": "brightness"})
        if "type" not in df:
            df["type"] = 0
        frames.append(df)
    if not frames:
        raise FileNotFoundError(f"no FIRMS parquet for {year} in {raw_dir}")
    df = pd.concat(frames, ignore_index=True)
    df["season"] = year
    df["acq_date"] = df["acq_datetime"].dt.date
    return df


def attach_admin(df: pd.DataFrame, states: gpd.GeoDataFrame, districts: gpd.GeoDataFrame) -> pd.DataFrame:
    """Keep points inside the study states and attach state and district names."""
    points = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs=config.CRS_STORAGE)
    inside = gpd.sjoin(points, states[["state_iso", "state", "geometry"]], predicate="within", how="inner")
    inside = inside.drop(columns="index_right")
    with_district = gpd.sjoin(inside, districts[["district", "geometry"]], predicate="within", how="left")
    with_district = with_district[~with_district.index.duplicated(keep="first")]
    return pd.DataFrame(with_district.drop(columns=["geometry", "index_right"]))


def cropland_fraction(
    df: pd.DataFrame, tiles: list[Path], radius_m: float = config.CROPLAND_RADIUS_M
) -> pd.DataFrame:
    """Landcover class at each fire and the cropland share of valid pixels within radius_m."""
    landcover = np.zeros(len(df), dtype=np.uint8)
    frac = np.full(len(df), np.nan)
    lat = df["lat"].to_numpy()
    lon = df["lon"].to_numpy()
    with rasterio.Env(GDAL_CACHEMAX=512):
        for tile in tiles:
            with rasterio.open(tile) as src:
                b = src.bounds
                idx = np.flatnonzero((lon >= b.left) & (lon < b.right) & (lat > b.bottom) & (lat <= b.top))
                if not len(idx):
                    continue
                px_deg = src.res[0]
                rows = np.floor((b.top - lat[idx]) / px_deg).astype(int)
                cols = np.floor((lon[idx] - b.left) / px_deg).astype(int)
                order = np.lexsort((cols, rows))
                for k in order:
                    i, r, c = idx[k], rows[k], cols[k]
                    ry = int(np.ceil(radius_m / (111_320 * px_deg)))
                    rx = int(np.ceil(radius_m / (111_320 * np.cos(np.deg2rad(lat[i])) * px_deg)))
                    r0, c0 = max(r - ry, 0), max(c - rx, 0)
                    r1, c1 = min(r + ry + 1, src.height), min(c + rx + 1, src.width)
                    block = src.read(1, window=Window(c0, r0, c1 - c0, r1 - r0))
                    yy, xx = np.ogrid[r0 - r : r1 - r, c0 - c : c1 - c]
                    disk = (yy / ry) ** 2 + (xx / rx) ** 2 <= 1
                    valid = disk & (block != 0)
                    landcover[i] = block[r - r0, c - c0]
                    if valid.any():
                        frac[i] = (block[valid] == config.WORLDCOVER_CROPLAND).mean()
    out = df.copy()
    out["landcover"] = landcover
    out["cropland_frac"] = np.round(frac, 3)
    return out


def clean_fires(
    year: int,
    states: gpd.GeoDataFrame,
    districts: gpd.GeoDataFrame,
    tiles: list[Path],
    raw: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return cleaned fires and a per-source table of counts after each step."""
    df = load_raw_fires(year) if raw is None else raw
    steps = {"raw": df}
    df = df[confidence_ok(df)]
    steps["confidence"] = df
    df = attach_admin(add_utm(df), states, districts)
    steps["study_area"] = df
    df = drop_overpass_duplicates(df)
    steps["deduplicated"] = df
    df = cropland_fraction(df, tiles)
    df = df[df["cropland_frac"] >= config.CROPLAND_MIN_FRACTION]
    steps["cropland"] = df

    counts = pd.DataFrame({name: frame.groupby("source").size() for name, frame in steps.items()})
    counts = counts.fillna(0).astype(int).reset_index(names="source")
    counts.insert(0, "season", year)

    df = df.sort_values(["acq_datetime", "source", "lat", "lon"]).reset_index(drop=True)
    df["primary"] = df["source"].eq(primary_source(year))
    df["fire_id"] = [f"{year}-{i:06d}" for i in range(len(df))]
    df["frp"] = df["frp"].astype(float)
    return df[FIRE_COLUMNS], counts


def clean_pm(df: pd.DataFrame, time_col: str, group_cols: list[str]) -> pd.DataFrame:
    """Hourly means of valid readings, stamped with the UTC hour they close."""
    df = df[(df["value"] > PM_MIN) & (df["value"] < PM_MAX)].copy()
    df["hour_end"] = df[time_col].dt.ceil("h")
    out = df.groupby([*group_cols, "hour_end"], as_index=False).agg(pm25=("value", "mean"), n=("value", "size"))
    out["pm25"] = out["pm25"].round(1)
    return out


def clean_delhi_pm(year: int, raw_dir: Path = config.RAW_DIR / "openaq") -> pd.DataFrame:
    raw = pd.read_parquet(raw_dir / f"openaq_{config.OPENAQ_LOCATION_ID}_{year}.parquet")
    raw = raw[raw["parameter"] == "pm25"]
    out = clean_pm(raw, "datetime_utc", ["location_id"])
    out.insert(0, "season", year)
    return out


def clean_station_pm(year: int, raw_dir: Path = config.RAW_DIR / "openaq", min_coverage: float = 75.0) -> pd.DataFrame:
    path = raw_dir / f"stations_{year}.parquet"
    if not path.exists():
        return pd.DataFrame()
    raw = pd.read_parquet(path)
    raw = raw[raw["coverage_pct"].fillna(0) >= min_coverage]
    out = clean_pm(raw, "datetime_utc", ["location_id", "sensor_id", "name", "provider", "lat", "lon"])
    out.insert(0, "season", year)
    return out
