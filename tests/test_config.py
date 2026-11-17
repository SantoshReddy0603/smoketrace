from datetime import date

import pytest
from pyproj import CRS, Transformer

from pipeline import config
from pipeline.run import STAGES, main


def test_delhi_inside_bbox():
    min_lon, min_lat, max_lon, max_lat = config.BBOX
    assert min_lon < config.DELHI_LON < max_lon
    assert min_lat < config.DELHI_LAT < max_lat


def test_season_bounds():
    start, end = config.season_bounds(2024)
    assert start == date(2024, 10, 1)
    assert end == date(2024, 11, 30)
    assert (end - start).days + 1 == 61


def test_wind_grid_is_13_by_13():
    points = config.wind_grid_points()
    assert len(points) == 169
    assert points[0] == (27.0, 72.0)
    assert points[-1] == (33.0, 78.0)
    assert len(set(points)) == 169


def test_analysis_crs_is_projected_metres():
    crs = CRS.from_user_input(config.CRS_ANALYSIS)
    assert crs.is_projected
    assert crs.axis_info[0].unit_name == "metre"
    assert crs.utm_zone == "43N"


def test_delhi_reprojects_into_utm43n():
    to_utm = Transformer.from_crs(config.CRS_STORAGE, config.CRS_ANALYSIS, always_xy=True)
    x, y = to_utm.transform(config.DELHI_LON, config.DELHI_LAT)
    # Delhi lies east of the 75E central meridian, so easting exceeds 500 km.
    assert 700_000 < x < 730_000
    assert 3_160_000 < y < 3_180_000


def test_train_and_test_years_do_not_overlap():
    assert config.TEST_YEAR not in config.TRAIN_YEARS
    assert max(config.TRAIN_YEARS) < config.TEST_YEAR
    assert set(config.TRAIN_YEARS) | {config.TEST_YEAR} == set(config.HIST_YEARS)


def test_paths_are_inside_project():
    for path in (config.DB_PATH, config.GPKG_PATH, config.WEB_DATA_DIR):
        assert config.PROJECT_ROOT in path.parents


def test_cli_rejects_unknown_stage():
    with pytest.raises(SystemExit):
        main(["unknown"])


def test_cli_lists_all_stages():
    assert list(STAGES) == ["fetch", "build", "analyse", "model", "export"]
