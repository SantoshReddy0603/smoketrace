"""Fire mask for the live API: cropland inside the study states on a 0.005 degree grid.

The build stage keeps a fire when it lies in Punjab, Haryana, Delhi or Chandigarh
and at least half of the WorldCover pixels within 375 m are cropland. The API
cannot carry the 400 MB of WorldCover tiles or geopandas, so this step folds both
tests into one small raster: a 0.005 degree cell (about 550 x 490 m, close to
the 750 m disc) is True when its cropland share is at least CROPLAND_MIN_FRACTION
and its centre is inside a study state. The API looks each live fire up in it.

Output: api/data/fire_mask.npz (bit-packed, about 30 kB) with the grid origin
and step. It changes only when the tiles or boundaries change, so an existing
file is kept unless force is set.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from rasterio import features
from rasterio.transform import from_origin

from pipeline import config
from pipeline.fetch import boundaries, worldcover

MASK_STEP_DEG = 0.005
MASK_PATH = config.PROJECT_ROOT / "api" / "data" / "fire_mask.npz"
STRIP_ROWS = 600  # WorldCover rows read at a time (a multiple of the block size)


def mask_shape(step: float = MASK_STEP_DEG) -> tuple[int, int]:
    min_lon, min_lat, max_lon, max_lat = config.BBOX
    return round((max_lat - min_lat) / step), round((max_lon - min_lon) / step)


def block_share(block: np.ndarray, size: int) -> tuple[np.ndarray, np.ndarray]:
    """Cropland pixels and valid pixels in each size x size block of a strip."""
    h, w = block.shape
    b = block[: h - h % size, : w - w % size].reshape(h // size, size, w // size, size)
    crop = (b == config.WORLDCOVER_CROPLAND).sum(axis=(1, 3))
    valid = (b != 0).sum(axis=(1, 3))
    return crop, valid


def cropland_share(tiles: list[Path], step: float = MASK_STEP_DEG) -> np.ndarray:
    """Cropland share of valid pixels per mask cell, rows from north to south; NaN without data."""
    min_lon, _, _, max_lat = config.BBOX
    n_rows, n_cols = mask_shape(step)
    crop = np.zeros((n_rows, n_cols))
    valid = np.zeros((n_rows, n_cols))
    for tile in tiles:
        with rasterio.open(tile) as src:
            size = round(step / src.res[0])
            r0 = round((max_lat - src.bounds.top) / step)
            c0 = round((src.bounds.left - min_lon) / step)
            for top in range(0, src.height, STRIP_ROWS):
                rows = min(STRIP_ROWS, src.height - top)
                block = src.read(1, window=((top, top + rows), (0, src.width)))
                c, v = block_share(block, size)
                r = r0 + top // size
                crop[r : r + c.shape[0], c0 : c0 + c.shape[1]] += c
                valid[r : r + v.shape[0], c0 : c0 + v.shape[1]] += v
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(valid > 0, crop / valid, np.nan)


def state_mask(step: float = MASK_STEP_DEG) -> np.ndarray:
    """True where the cell centre is inside a study state."""
    min_lon, _, _, max_lat = config.BBOX
    states = boundaries.read(boundaries.OUT_DIR / boundaries.STATES_FILE)
    return features.rasterize(
        ((g, 1) for g in states.geometry), out_shape=mask_shape(step),
        transform=from_origin(min_lon, max_lat, step, step), fill=0, dtype="uint8",
    ).astype(bool)


def build(path: Path = MASK_PATH, force: bool = False) -> Path:
    if path.exists() and not force:
        return path
    tiles = [worldcover.tile_path(t) for t in config.WORLDCOVER_TILES]
    share = cropland_share(tiles)
    mask = (np.nan_to_num(share) >= config.CROPLAND_MIN_FRACTION) & state_mask()
    min_lon, _, _, max_lat = config.BBOX
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path, bits=np.packbits(mask), shape=np.array(mask.shape),
        west=min_lon, north=max_lat, step=MASK_STEP_DEG,
    )
    print(f"[export] fire mask {mask.shape}, {mask.mean():.1%} of cells kept, {path}")
    return path
