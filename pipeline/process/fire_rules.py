"""Per-detection fire rules shared by the build stage and the live API.

Only numpy, pandas and pyproj, so the API can apply exactly the same filters
as the build stage without loading geopandas or rasterio.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pyproj import Transformer

from pipeline import config

DEDUPE_CELL_M = 375
TO_UTM = Transformer.from_crs(config.CRS_STORAGE, config.CRS_ANALYSIS, always_xy=True)


def confidence_ok(df: pd.DataFrame) -> pd.Series:
    """VIIRS nominal/high, MODIS >= MODIS_MIN_CONFIDENCE, and FIRMS type 0 (vegetation) when present."""
    viirs = df["instrument"].eq("VIIRS")
    viirs_ok = df["confidence"].astype(str).str.lower().isin(config.VIIRS_KEEP_CONFIDENCE)
    modis_ok = pd.to_numeric(df["confidence"], errors="coerce") >= config.MODIS_MIN_CONFIDENCE
    vegetation = df["type"].fillna(0).astype(int).eq(0) if "type" in df else True
    return pd.Series(np.where(viirs, viirs_ok, modis_ok) & vegetation, index=df.index)


def add_utm(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    x, y = TO_UTM.transform(df["lon"].to_numpy(), df["lat"].to_numpy())
    df["x_utm"], df["y_utm"] = np.round(x, 1), np.round(y, 1)
    return df


def drop_overpass_duplicates(df: pd.DataFrame, cell_m: float = DEDUPE_CELL_M) -> pd.DataFrame:
    """Within one source and overpass, keep the highest-FRP detection per 375 m UTM cell."""
    keys = pd.DataFrame(
        {
            "source": df["source"],
            "overpass": df["acq_datetime"],
            "cx": np.floor(df["x_utm"] / cell_m).astype(int),
            "cy": np.floor(df["y_utm"] / cell_m).astype(int),
        },
        index=df.index,
    )
    order = df["frp"].fillna(-1).sort_values(ascending=False).index
    keep = ~keys.loc[order].duplicated()
    return df.loc[keep[keep].index].sort_index()
