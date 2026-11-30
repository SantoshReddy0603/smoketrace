"""ESA WorldCover 2021 (10 m land cover) tiles covering the study box.

Four 3x3 degree tiles cover 72-78E, 27-33N. Each is a cloud-optimised GeoTIFF of
about 100 MB; they are downloaded once to data/raw/worldcover/ and point-sampled
locally with windowed reads in `process/clean.py` (class 40 = cropland).
"""

from __future__ import annotations

from pathlib import Path

import httpx

from pipeline import config
from pipeline.fetch.http import download

OUT_DIR = config.RAW_DIR / "worldcover"


def tile_path(tile: str, out_dir: Path = OUT_DIR) -> Path:
    return out_dir / f"worldcover_2021_{tile}.tif"


def fetch_tiles(client: httpx.Client, out_dir: Path = OUT_DIR) -> list[Path]:
    paths = []
    for tile in config.WORLDCOVER_TILES:
        path = tile_path(tile, out_dir)
        if not path.exists():
            download(client, config.WORLDCOVER_URL.format(tile=tile), path)
        paths.append(path)
    return paths


def run(client: httpx.Client) -> list[dict]:
    paths = fetch_tiles(client)
    size_mb = sum(p.stat().st_size for p in paths) / 1e6
    return [
        {
            "dataset": "esa worldcover 2021",
            "rows": len(paths),
            "note": f"{len(paths)} tiles, {size_mb:.0f} MB",
            "file": OUT_DIR.name + "/",
        }
    ]
