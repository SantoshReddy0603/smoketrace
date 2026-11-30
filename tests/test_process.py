import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from pipeline import config
from pipeline.process import clean, db, grid, qa


def fires_frame(**overrides):
    base = {
        "lat": [30.0, 30.0001, 30.5, 28.0],
        "lon": [75.0, 75.0001, 75.5, 77.0],
        "source": ["snpp", "snpp", "modis", "snpp"],
        "instrument": ["VIIRS", "VIIRS", "MODIS", "VIIRS"],
        "confidence": ["n", "h", "45", "l"],
        "type": [0, 0, 0, 0],
        "frp": [5.0, 9.0, 20.0, 3.0],
        "acq_datetime": pd.to_datetime(["2024-10-20 08:00"] * 4, utc=True),
    }
    base.update(overrides)
    return pd.DataFrame(base)


def test_confidence_filter_rules():
    df = fires_frame(confidence=["n", "l", "29", "h"], instrument=["VIIRS", "VIIRS", "MODIS", "VIIRS"], type=[0, 0, 0, 2])
    assert clean.confidence_ok(df).tolist() == [True, False, False, False]


def test_overpass_duplicates_keep_highest_frp():
    df = clean.add_utm(fires_frame())
    out = clean.drop_overpass_duplicates(df)
    assert len(out) == 3
    assert 9.0 in out["frp"].tolist() and 5.0 not in out["frp"].tolist()


def test_same_cell_on_different_overpass_is_kept():
    df = fires_frame(acq_datetime=pd.to_datetime(["2024-10-20 08:00", "2024-10-20 09:40", "2024-10-20 08:00", "2024-10-20 08:00"], utc=True))
    assert len(clean.drop_overpass_duplicates(clean.add_utm(df))) == 4


def test_utm_coordinates_are_metres_in_zone_43():
    df = clean.add_utm(fires_frame())
    assert df["x_utm"].between(100_000, 900_000).all()
    assert df["y_utm"].between(3_000_000, 3_700_000).all()


def test_attach_admin_drops_points_outside_states():
    states = gpd.GeoDataFrame({"state_iso": ["IN-PB"], "state": ["Punjab"]}, geometry=[box(74, 29, 76, 31)], crs=4326)
    districts = gpd.GeoDataFrame({"district": ["D1"]}, geometry=[box(74, 29, 75.2, 31)], crs=4326)
    out = clean.attach_admin(fires_frame(), states, districts)
    assert len(out) == 3
    assert out["district"].isna().sum() == 1
    assert set(out["state"]) == {"Punjab"}


@pytest.fixture
def tile(tmp_path):
    """0.01 degree raster over 74-76E, 29-31N: cropland west of 75E, built-up east of it."""
    res = 0.001
    width = height = 2000
    data = np.full((height, width), 50, dtype=np.uint8)
    data[:, :1000] = config.WORLDCOVER_CROPLAND
    data[:10, :] = 0
    path = tmp_path / "wc.tif"
    with rasterio.open(
        path, "w", driver="GTiff", height=height, width=width, count=1, dtype="uint8",
        crs="EPSG:4326", transform=from_origin(74, 31, res, res), nodata=0,
    ) as dst:
        dst.write(data, 1)
    return path


def test_cropland_fraction_from_raster(tile):
    df = pd.DataFrame({"lat": [30.0, 30.0, 30.0, 32.0], "lon": [74.5, 75.5, 75.0005, 74.5]})
    out = clean.cropland_fraction(df, [tile], radius_m=375)
    assert out["landcover"].tolist()[:2] == [config.WORLDCOVER_CROPLAND, 50]
    assert out["cropland_frac"].iloc[0] == 1.0
    assert out["cropland_frac"].iloc[1] == 0.0
    assert 0.3 < out["cropland_frac"].iloc[2] < 0.7  # on the boundary
    assert np.isnan(out["cropland_frac"].iloc[3])  # outside every tile


def test_clean_pm_drops_fill_values_and_rounds_up_to_hour():
    raw = pd.DataFrame(
        {
            "location_id": [8118] * 4,
            "datetime_utc": pd.to_datetime(["2023-10-01 00:30", "2023-10-01 01:00", "2023-10-01 02:00", "2023-10-01 03:00"], utc=True),
            "value": [100.0, 120.0, -999.0, 1500.0],
        }
    )
    out = clean.clean_pm(raw, "datetime_utc", ["location_id"])
    assert len(out) == 1
    assert out["hour_end"].iloc[0] == pd.Timestamp("2023-10-01 01:00", tz="UTC")
    assert out["pm25"].iloc[0] == 110.0 and out["n"].iloc[0] == 2


def test_grid_has_3600_cells_and_index_matches_geometry():
    cells = grid.grid_cells()
    assert len(cells) == 3600
    lat = pd.Series([27.05, 32.99, 30.0])
    lon = pd.Series([72.05, 77.99, 75.0])
    ids = grid.cell_index(lat, lon)
    for i, cell_id in enumerate(ids):
        geom = cells.set_index("cell_id").loc[cell_id, "geometry"]
        assert geom.covers(gpd.points_from_xy([lon[i]], [lat[i]])[0])


def test_aggregate_uses_primary_series_only():
    fires = pd.DataFrame(
        {
            "season": [2024] * 3,
            "fire_id": ["a", "b", "c"],
            "lat": [30.01, 30.02, 30.03],
            "lon": [75.01, 75.02, 75.03],
            "frp": [1.0, 2.0, 10.0],
            "primary": [True, True, False],
            "acq_datetime": pd.to_datetime(["2024-10-20 08:10", "2024-10-20 08:20", "2024-10-20 08:30"], utc=True),
        }
    )
    daily = grid.aggregate(fires, "D")
    assert daily[["fires", "frp_sum"]].values.tolist() == [[2, 3.0]]


def test_duckdb_spatial_join_matches_geopandas(tmp_path):
    states = gpd.GeoDataFrame(
        {"state_iso": ["IN-PB", "IN-HR"], "state": ["Punjab", "Haryana"]},
        geometry=[box(74, 29, 75, 31), box(75, 29, 77, 31)],
        crs=4326,
    )
    rng = np.random.default_rng(0)
    fires = pd.DataFrame(
        {
            "fire_id": [str(i) for i in range(200)],
            "season": 2024,
            "primary": rng.random(200) > 0.3,
            "lat": rng.uniform(29.01, 30.99, 200),
            "lon": rng.uniform(74.01, 76.99, 200),
        }
    )
    con = db.connect(tmp_path / "t.duckdb")
    db.write_polygons(con, "states", states)
    db.write_table(con, "fires", fires)
    sql = db.state_counts_sql(con, 2024)
    con.close()
    expected = qa.geopandas_state_counts(fires, states, 2024)
    assert sql["fires"].tolist() == expected["fires"].tolist()
    assert sql["fires"].sum() == fires["primary"].sum()


def test_season_cell_totals_wide():
    daily = pd.DataFrame({"cell_id": [1, 1, 2], "season": [2023, 2024, 2024], "fires": [2, 3, 4], "frp_sum": [1.0, 2.0, 3.0]})
    wide = db.season_cell_totals(daily)
    assert set(wide.columns) == {"cell_id", "fires_2023", "fires_2024", "frp_2023", "frp_2024"}
    assert wide.set_index("cell_id").loc[2, "fires_2023"] == 0
