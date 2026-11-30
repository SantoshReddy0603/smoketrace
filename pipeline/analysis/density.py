"""Gaussian kernel density of fires on a 1 km UTM raster, per season.

Fires are binned onto the 1 km grid in UTM 43N and the bin counts are smoothed
with a Gaussian of standard deviation h (the bandwidth). This is the standard
binned approximation of a Gaussian KDE and is exact up to the 1 km binning.

Bandwidth: the spatial form of Silverman's rule of thumb (as in ArcGIS Pro),
h = 0.9 * min(SD, sqrt(1 / ln 2) * Dm) * n^(-0.2), where SD is the standard
distance of the fires from their mean centre and Dm the median of those
distances. Using the median keeps a few far-off fires from widening the kernel.
One bandwidth (the mean over seasons) is used for every season so maps compare.

Density is in fires per km2 per season: the raster sums to the number of fires.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import from_origin
from scipy.ndimage import gaussian_filter

from pipeline import config
from pipeline.analysis.common import utm_bounds


@dataclass
class Raster:
    data: np.ndarray  # row 0 is the northern edge
    transform: rasterio.Affine
    crs: str = config.CRS_ANALYSIS


def silverman_bandwidth_m(x: np.ndarray, y: np.ndarray) -> float:
    n = len(x)
    if n < 2:
        raise ValueError("need at least two points for a bandwidth")
    dist = np.hypot(x - np.mean(x), y - np.mean(y))
    standard_distance = np.sqrt(np.mean(dist**2))
    spread = min(standard_distance, np.sqrt(1 / np.log(2)) * np.median(dist))
    return float(0.9 * spread * n ** (-0.2))


def kde_raster(
    x: np.ndarray, y: np.ndarray, bandwidth_m: float, cell_m: float = config.KDE_CELL_M, weights: np.ndarray | None = None
) -> Raster:
    x0, y0, x1, y1 = utm_bounds(cell_m)
    n_cols, n_rows = int((x1 - x0) / cell_m), int((y1 - y0) / cell_m)
    counts, _, _ = np.histogram2d(
        y1 - np.asarray(y), np.asarray(x) - x0, bins=[n_rows, n_cols], range=[[0, n_rows * cell_m], [0, n_cols * cell_m]], weights=weights
    )
    smooth = gaussian_filter(counts, sigma=bandwidth_m / cell_m, mode="constant")
    density = smooth / (cell_m / 1000) ** 2
    return Raster(density.astype(np.float32), from_origin(x0, y1, cell_m, cell_m))


def write_geotiff(raster: Raster, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        path, "w", driver="GTiff", height=raster.data.shape[0], width=raster.data.shape[1], count=1,
        dtype="float32", crs=raster.crs, transform=raster.transform, compress="deflate",
    ) as dst:
        dst.write(raster.data, 1)
    return path


def season_kdes(fires: pd.DataFrame) -> tuple[dict[int, Raster], float]:
    seasons = sorted(fires["season"].unique())
    bandwidths = [silverman_bandwidth_m(g["x_utm"].to_numpy(), g["y_utm"].to_numpy()) for _, g in fires.groupby("season")]
    h = float(np.mean(bandwidths))
    out = {}
    for season in seasons:
        g = fires[fires["season"] == season]
        out[int(season)] = kde_raster(g["x_utm"].to_numpy(), g["y_utm"].to_numpy(), h)
    return out, h


def difference(a: Raster, b: Raster) -> Raster:
    """b - a on the same grid (e.g. 2025 minus 2023)."""
    if a.data.shape != b.data.shape or a.transform != b.transform:
        raise ValueError("rasters are on different grids")
    return Raster(b.data - a.data, a.transform)
