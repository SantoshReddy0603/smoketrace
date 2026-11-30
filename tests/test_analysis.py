import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from pipeline import config
from pipeline.analysis import centrography, clusters, density, hotspots


def square_grid(n: int) -> gpd.GeoDataFrame:
    cells = [box(c, -r - 1, c + 1, -r) for r in range(n) for c in range(n)]
    rows, cols = np.divmod(np.arange(n * n), n)
    return gpd.GeoDataFrame({"cell_id": range(n * n), "row": rows, "col": cols}, geometry=cells, crs=config.CRS_ANALYSIS)


def test_gi_star_flags_planted_cluster():
    n = 20
    cells = square_grid(n)
    rng = np.random.default_rng(1)
    values = rng.poisson(1.0, n * n).astype(float)
    planted = [r * n + c for r in range(8, 12) for c in range(8, 12)]
    values[planted] += 25
    w = hotspots.queen_weights(cells)
    result = hotspots.gi_star(values, w)
    assert (result.loc[planted, "gi_class"] == 3).all()
    far_corner = [0, 1, n, n + 1]
    assert (result.loc[far_corner, "gi_class"] <= 0).all()


def test_gi_star_on_random_field_flags_little():
    n = 20
    values = np.random.default_rng(2).poisson(3.0, n * n).astype(float)
    result = hotspots.gi_star(values, hotspots.queen_weights(square_grid(n)))
    assert (result["gi_class"] != 0).mean() < 0.05


def test_morans_i_positive_for_clustered_field():
    n = 20
    values = np.zeros(n * n)
    values[: n * n // 2] = 10  # top half high, bottom half low
    stats = hotspots.morans_i(values, hotspots.queen_weights(square_grid(n)))
    assert stats["moran_i"] > 0.8 and stats["p_sim"] <= 0.01


def test_queen_weights_have_eight_neighbours_inside():
    w = hotspots.queen_weights(square_grid(5))
    assert w.cardinalities[12] == 8 and w.cardinalities[0] == 3


def test_study_grid_weights_are_connected():
    from pipeline.analysis import common
    from pipeline.fetch import boundaries
    from pipeline.process import grid

    if not (boundaries.OUT_DIR / boundaries.STATES_FILE).exists():
        pytest.skip("boundaries not fetched")
    cells = hotspots.study_cells(grid.grid_cells(), common.study_states())
    w = hotspots.queen_weights(cells)
    assert w.n_components == 1 and len(cells) > 500


def test_kde_integrates_to_number_of_points():
    rng = np.random.default_rng(3)
    x = rng.normal(500_000, 20_000, 400)
    y = rng.normal(3_300_000, 20_000, 400)
    r = density.kde_raster(x, y, bandwidth_m=5_000)
    cell_km2 = (config.KDE_CELL_M / 1000) ** 2
    assert abs(r.data.sum() * cell_km2 - 400) < 1
    col, row = ~r.transform @ (x.mean(), y.mean())
    rows, cols = np.indices(r.data.shape)
    weights = r.data / r.data.sum()
    assert abs((rows * weights).sum() + 0.5 - row) < 1 and abs((cols * weights).sum() + 0.5 - col) < 1


def test_silverman_bandwidth_shrinks_with_n():
    rng = np.random.default_rng(4)
    small = density.silverman_bandwidth_m(rng.normal(0, 1000, 100), rng.normal(0, 1000, 100))
    large = density.silverman_bandwidth_m(rng.normal(0, 1000, 10_000), rng.normal(0, 1000, 10_000))
    assert large < small
    # standard distance of a 2-D normal with sd 1000 is about 1414 m; median distance about 1177 m
    assert abs(small - 0.9 * min(1414, 1.2011 * 1177) * 100 ** (-0.2)) < 150


def test_dbscan_separates_two_burning_areas_and_noise():
    rng = np.random.default_rng(5)
    a = rng.normal([500_000, 3_300_000], 300, (10, 2))
    b = rng.normal([520_000, 3_300_000], 300, (8, 2))
    lone = np.array([[600_000, 3_400_000], [620_000, 3_420_000]])
    xy = np.vstack([a, b, lone])
    labels = clusters.label_day(xy)
    assert len(set(labels[:10])) == 1 and len(set(labels[10:18])) == 1
    assert labels[0] != labels[10]
    assert (labels[18:] == -1).all()


def test_cluster_summary_frp_weighted_centroid():
    fires = pd.DataFrame(
        {
            "season": 2024,
            "acq_date": pd.Timestamp("2024-11-01").date(),
            "acq_datetime": pd.to_datetime(["2024-11-01 08:00"] * 5, utc=True),
            "x_utm": [500_000, 500_100, 500_200, 500_300, 500_400],
            "y_utm": [3_300_000] * 5,
            "frp": [1, 1, 1, 1, 96],
        }
    )
    labels = clusters.label_fires(fires)
    summary = clusters.summarise(fires, labels)
    assert len(summary) == 1
    assert summary["x_utm"].iloc[0] > 500_380
    assert summary["frp_sum"].iloc[0] == 100


def test_ellipse_axes_and_rotation():
    rng = np.random.default_rng(6)
    along = rng.normal(0, 10_000, 5000)
    across = rng.normal(0, 2_000, 5000)
    angle = np.deg2rad(45)  # major axis towards north-east
    x = 500_000 + along * np.sin(angle) + across * np.cos(angle)
    y = 3_300_000 + along * np.cos(angle) - across * np.sin(angle)
    p = centrography.ellipse_params(x, y)
    assert abs(p["sd_major"] - 10_000) < 400 and abs(p["sd_minor"] - 2_000) < 100
    assert abs(p["rotation_deg"] - 45) < 2
    poly = centrography.ellipse_polygon(p)
    assert abs(poly.area - np.pi * p["sd_major"] * p["sd_minor"]) / poly.area < 0.01
    ne_tip = (p["mean_x"] + 9_000 * np.sin(angle), p["mean_y"] + 9_000 * np.cos(angle))
    assert poly.contains(gpd.points_from_xy([ne_tip[0]], [ne_tip[1]])[0])


def test_shift_bearing_east_is_90():
    assert centrography.bearing_deg(0, 0, 1000, 0) == 90
    assert centrography.bearing_deg(0, 0, 0, -1000) == 180


def test_trajectory_seeds_keep_all_frp():
    rng = np.random.default_rng(7)
    cluster = rng.normal([500_000, 3_300_000], 200, (6, 2))
    scattered = np.array([[560_000, 3_350_000], [600_000, 3_380_000]])
    xy = np.vstack([cluster, scattered])
    from pyproj import Transformer

    lon, lat = Transformer.from_crs(config.CRS_ANALYSIS, config.CRS_STORAGE, always_xy=True).transform(xy[:, 0], xy[:, 1])
    fires = pd.DataFrame(
        {
            "season": 2024, "acq_date": pd.Timestamp("2024-11-01").date(),
            "acq_datetime": pd.to_datetime(["2024-11-01 08:10"] * 8, utc=True),
            "x_utm": xy[:, 0], "y_utm": xy[:, 1], "lon": lon, "lat": lat, "frp": np.arange(1.0, 9.0),
        }
    )
    labels = clusters.label_fires(fires)
    seeds = clusters.trajectory_seeds(fires, labels, clusters.summarise(fires, labels))
    assert seeds["kind"].value_counts().to_dict() == {"cell": 2, "cluster": 1}
    assert abs(seeds["frp_sum"].sum() - fires["frp"].sum()) < 1e-6
    assert (seeds["release_utc"] == pd.Timestamp("2024-11-01 08:00", tz="UTC")).all()


from pipeline.analysis import interpolate, zonal  # noqa: E402


def test_idw_is_exact_at_stations_and_bounded():
    rng = np.random.default_rng(8)
    xy = rng.uniform(0, 50, (20, 2))
    z = rng.uniform(50, 300, 20)
    assert np.allclose(interpolate.idw(xy, z, xy), z)
    query = rng.uniform(0, 50, (200, 2))
    out = interpolate.idw(xy, z, query)
    assert out.min() >= z.min() - 1e-9 and out.max() <= z.max() + 1e-9


def test_kriging_recovers_smooth_field_better_than_mean():
    rng = np.random.default_rng(9)
    xy = rng.uniform(0, 50, (40, 2))
    z = 100 + 2 * xy[:, 0] + rng.normal(0, 2, 40)
    pred = interpolate.loocv(xy, z, "ok_exponential")
    assert interpolate.scores(z, pred)["rmse"] < 0.5 * z.std()


def test_jenks_classes_zero_is_class_zero():
    values = pd.Series([0, 0, 1, 2, 3, 50, 60, 70, 300, 320, 900, 1000])
    classes, breaks = zonal.jenks_classes(values, k=3)
    assert classes.iloc[0] == 0 and classes.iloc[-1] == 3 and len(breaks) == 3
    assert classes.is_monotonic_increasing


def test_ring_counts_on_synthetic_points():
    from pipeline.analysis import buffers

    dist_km = np.array([10, 49.9, 50.1, 150, 250, 299, 400])
    fires = pd.DataFrame(
        {
            "season": 2024, "acq_date": pd.Timestamp("2024-11-01").date(), "primary": True,
            "x_utm": buffers.DELHI_X + dist_km * 1000, "y_utm": np.full(len(dist_km), buffers.DELHI_Y),
        }
    )
    out = buffers.daily_ring_counts(fires).iloc[0]
    assert (out["ring_50"], out["ring_100"], out["ring_200"], out["ring_300"]) == (2, 1, 1, 2)
