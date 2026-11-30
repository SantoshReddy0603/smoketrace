"""Turn analysis GeoTIFFs into transparent PNG overlays for the web map.

Each raster is warped to Web Mercator (EPSG:3857, the map's CRS) so that the
image lines up when placed by its corner coordinates, coloured with a fixed
colour ramp and written as RGBA. Near-zero cells are transparent. The legend
stops and lon/lat bounds go into rasters.json beside the images.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import rasterio
from matplotlib import colors as mcolors
from PIL import Image
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform_bounds

from pipeline import config

SEQUENTIAL = "inferno_r"  # colour-blind safe, light at low density
DIVERGING = "RdBu_r"


def warp_to_web(path: Path) -> tuple[np.ndarray, tuple[float, float, float, float]]:
    with rasterio.open(path) as src:
        transform, width, height = calculate_default_transform(src.crs, config.CRS_WEB, src.width, src.height, *src.bounds)
        out = np.zeros((height, width), dtype=np.float32)
        reproject(
            rasterio.band(src, 1), out, src_transform=src.transform, src_crs=src.crs,
            dst_transform=transform, dst_crs=config.CRS_WEB, resampling=Resampling.bilinear,
        )
        left, top = transform * (0, 0)
        right, bottom = transform * (width, height)
        bounds = transform_bounds(config.CRS_WEB, config.CRS_STORAGE, left, bottom, right, top)
    return out, tuple(round(b, 5) for b in bounds)


def colourise(data: np.ndarray, vmax: float, diverging: bool = False, alpha_floor: float = 0.02) -> np.ndarray:
    if diverging:
        norm = mcolors.Normalize(-vmax, vmax)
        cmap = matplotlib.colormaps[DIVERGING]
        strength = np.abs(data) / vmax
    else:
        norm = mcolors.Normalize(0, vmax)
        cmap = matplotlib.colormaps[SEQUENTIAL]
        strength = data / vmax
    rgba = cmap(norm(np.clip(data, -vmax if diverging else 0, vmax)))
    rgba[..., 3] = np.where(strength < alpha_floor, 0, np.clip(0.35 + strength, 0, 0.9))
    return (rgba * 255).astype(np.uint8)


def legend_stops(vmax: float, diverging: bool, n: int = 5) -> list[dict]:
    cmap = matplotlib.colormaps[DIVERGING if diverging else SEQUENTIAL]
    values = np.linspace(-vmax if diverging else 0, vmax, n)
    norm = mcolors.Normalize(values[0], values[-1])
    return [{"value": round(float(v), 3), "color": mcolors.to_hex(cmap(norm(v)))} for v in values]


def robust_max(arrays: list[np.ndarray], q: float = 99.5, absolute: bool = False) -> float:
    vals = np.concatenate([(np.abs(a) if absolute else a).ravel() for a in arrays])
    vals = vals[vals > 0]
    return float(np.percentile(vals, q)) if len(vals) else 1.0


def export_pngs(sources: dict[str, Path], out_dir: Path, diverging: bool, unit: str) -> dict[str, dict]:
    """Write one PNG per source on a shared colour scale; return their rasters.json entries."""
    warped = {name: warp_to_web(path) for name, path in sources.items()}
    vmax = robust_max([d for d, _ in warped.values()], absolute=diverging)
    entries = {}
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, (data, bounds) in warped.items():
        png = out_dir / f"{name}.png"
        Image.fromarray(colourise(data, vmax, diverging), "RGBA").save(png, optimize=True)
        entries[name] = {
            "file": png.name,
            "bounds": list(bounds),
            "unit": unit,
            "vmax": round(vmax, 3),
            "legend": legend_stops(vmax, diverging),
        }
    return entries
