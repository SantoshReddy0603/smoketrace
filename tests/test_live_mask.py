import numpy as np
import rasterio
from rasterio.transform import from_origin

from pipeline import config
from pipeline.export import live_mask


def test_mask_grid_covers_bbox():
    assert live_mask.mask_shape() == (1200, 1200)


def test_block_share_counts_cropland_and_valid_pixels():
    block = np.full((4, 6), config.WORLDCOVER_CROPLAND, dtype=np.uint8)
    block[:2, 3:] = 50  # built-up
    block[3, 0] = 0  # no data
    crop, valid = live_mask.block_share(block, 2)
    assert crop.tolist() == [[4, 2, 0], [3, 4, 4]]
    assert valid.tolist() == [[4, 4, 4], [3, 4, 4]]


def test_cropland_share_places_tile_in_mask_grid(tmp_path):
    # 0.001 degree tile over 75-75.02E, 30-30.02N: cropland in the west half
    data = np.full((20, 20), 50, dtype=np.uint8)
    data[:, :10] = config.WORLDCOVER_CROPLAND
    path = tmp_path / "wc.tif"
    with rasterio.open(path, "w", driver="GTiff", height=20, width=20, count=1, dtype="uint8",
                       crs="EPSG:4326", transform=from_origin(75, 30.02, 0.001, 0.001), nodata=0) as dst:
        dst.write(data, 1)
    share = live_mask.cropland_share([path])
    min_lon, _, _, max_lat = config.BBOX
    r0, c0 = round((max_lat - 30.02) / 0.005), round((75 - min_lon) / 0.005)
    assert share[r0 : r0 + 4, c0 : c0 + 4].tolist() == [[1.0, 1.0, 0.0, 0.0]] * 4
    assert np.isnan(share[0, 0])
