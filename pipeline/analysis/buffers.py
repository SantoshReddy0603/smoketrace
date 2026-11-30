"""Distance rings around Delhi and daily fire counts per ring.

Rings are buffered in UTM 43N (metres) around the Delhi reference point, so a
50 km ring is a true 50 km, then reprojected to EPSG:4326 for storage and the web.
Each ring is an annulus (50-100 km, 100-200 km, ...) so per-ring counts add up.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pyproj import Transformer

from pipeline import config

# Delhi in UTM 43N metres. Plain pyproj here so the forecast API can use the
# distance helpers without geopandas; only delhi_rings needs the full stack.
DELHI_X, DELHI_Y = Transformer.from_crs(config.CRS_STORAGE, config.CRS_ANALYSIS, always_xy=True).transform(
    config.DELHI_LON, config.DELHI_LAT
)


def delhi_rings(radii_km: tuple[int, ...] = config.DELHI_RINGS_KM):
    import geopandas as gpd
    from shapely.geometry import Point

    centre = Point(DELHI_X, DELHI_Y)
    rows, inner_km, inner = [], 0, None
    for km in radii_km:
        disc = centre.buffer(km * 1000, resolution=64)
        ring = disc if inner is None else disc.difference(inner)
        rows.append({"ring_km": km, "inner_km": inner_km, "label": f"{inner_km}-{km} km", "geometry": ring})
        inner_km, inner = km, disc
    return gpd.GeoDataFrame(rows, crs=config.CRS_ANALYSIS).to_crs(config.CRS_STORAGE)


def distance_to_delhi_km(x_utm: pd.Series, y_utm: pd.Series) -> pd.Series:
    return np.hypot(x_utm - DELHI_X, y_utm - DELHI_Y) / 1000


def ring_of(distance_km: pd.Series, radii_km: tuple[int, ...] = config.DELHI_RINGS_KM) -> pd.Series:
    """Outer radius of the ring each distance falls in; NaN beyond the last ring."""
    edges = [0, *radii_km]
    return pd.cut(distance_km, bins=edges, labels=list(radii_km), right=False).astype(float)


def daily_ring_counts(fires: pd.DataFrame) -> pd.DataFrame:
    df = fires[fires["primary"]].copy()
    df["ring_km"] = ring_of(distance_to_delhi_km(df["x_utm"], df["y_utm"]))
    df = df.dropna(subset=["ring_km"])
    out = df.groupby(["season", "acq_date", "ring_km"]).size().unstack("ring_km", fill_value=0)
    out = out.reindex(columns=[float(r) for r in config.DELHI_RINGS_KM], fill_value=0)
    out.columns = [f"ring_{int(c)}" for c in out.columns]
    return out.reset_index()
