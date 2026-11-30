"""The 0.1 degree analysis grid and fire aggregates on it.

Cells are indexed from the south-west corner of BBOX: col = floor((lon - 72) / 0.1),
row = floor((lat - 27) / 0.1), giving 60 x 60 cells. `cell_id` = row * 60 + col.
Aggregates use the primary fire series only, so seasons stay comparable.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pipeline import config


def grid_shape(step: float = config.FIRE_GRID_DEG) -> tuple[int, int]:
    min_lon, min_lat, max_lon, max_lat = config.BBOX
    return round((max_lat - min_lat) / step), round((max_lon - min_lon) / step)


def cell_index(lat: pd.Series, lon: pd.Series, step: float = config.FIRE_GRID_DEG) -> pd.Series:
    min_lon, min_lat, _, _ = config.BBOX
    n_rows, n_cols = grid_shape(step)
    # The small epsilon keeps points that sit exactly on a cell edge in the upper cell.
    row = np.clip(np.floor((lat - min_lat) / step + 1e-9).astype(int), 0, n_rows - 1)
    col = np.clip(np.floor((lon - min_lon) / step + 1e-9).astype(int), 0, n_cols - 1)
    return pd.Series(row * n_cols + col, index=lat.index, name="cell_id")


def grid_cells(step: float = config.FIRE_GRID_DEG):
    # geopandas only here, so the API can use cell_index without it.
    import geopandas as gpd
    from shapely.geometry import box

    min_lon, min_lat, _, _ = config.BBOX
    n_rows, n_cols = grid_shape(step)
    rows, cols = np.divmod(np.arange(n_rows * n_cols), n_cols)
    west = np.round(min_lon + cols * step, 6)
    south = np.round(min_lat + rows * step, 6)
    return gpd.GeoDataFrame(
        {
            "cell_id": rows * n_cols + cols,
            "row": rows,
            "col": cols,
            "lon_c": np.round(west + step / 2, 6),
            "lat_c": np.round(south + step / 2, 6),
        },
        geometry=[box(w, s, w + step, s + step) for w, s in zip(west, south)],
        crs=config.CRS_STORAGE,
    )


def aggregate(fires: pd.DataFrame, freq: str) -> pd.DataFrame:
    """Count and sum FRP of primary fires per cell and period ('D' daily, 'h' hourly)."""
    df = fires[fires["primary"]].copy()
    df["cell_id"] = cell_index(df["lat"], df["lon"])
    df["period"] = df["acq_datetime"].dt.floor(freq)
    out = df.groupby(["season", "period", "cell_id"], as_index=False).agg(
        fires=("fire_id", "size"), frp_sum=("frp", "sum")
    )
    out["frp_sum"] = out["frp_sum"].round(2)
    return out
