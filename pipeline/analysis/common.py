"""Shared inputs for the analysis modules: cleaned fires, study area and the UTM frame."""

from __future__ import annotations

import math

import geopandas as gpd
import pandas as pd

from pipeline import config
from pipeline.fetch import boundaries


def load_fires(years: tuple[int, ...], primary_only: bool = True) -> pd.DataFrame:
    frames = [pd.read_parquet(config.PROCESSED_DIR / f"fires_{y}.parquet") for y in years]
    df = pd.concat(frames, ignore_index=True)
    return df[df["primary"]].reset_index(drop=True) if primary_only else df


def study_states() -> gpd.GeoDataFrame:
    return boundaries.read(boundaries.OUT_DIR / boundaries.STATES_FILE)


def study_districts() -> gpd.GeoDataFrame:
    return boundaries.read(boundaries.OUT_DIR / boundaries.DISTRICTS_FILE)


def utm_bounds(step_m: float) -> tuple[float, float, float, float]:
    """The study box in UTM 43N, snapped outwards to whole cells."""
    min_lon, min_lat, max_lon, max_lat = config.BBOX
    corners = gpd.GeoSeries.from_xy(
        [min_lon, max_lon, min_lon, max_lon], [min_lat, min_lat, max_lat, max_lat], crs=config.CRS_STORAGE
    ).to_crs(config.CRS_ANALYSIS)
    return (
        math.floor(corners.x.min() / step_m) * step_m,
        math.floor(corners.y.min() / step_m) * step_m,
        math.ceil(corners.x.max() / step_m) * step_m,
        math.ceil(corners.y.max() / step_m) * step_m,
    )


def read_table(sql: str) -> pd.DataFrame:
    """Run a read-only query against the geodatabase built by the build stage."""
    import duckdb

    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    try:
        return con.execute(sql).df()
    finally:
        con.close()
