import numpy as np
import pandas as pd
from pyproj import Geod

from pipeline import config
from pipeline.analysis import trajectories as tr

T0 = pd.Timestamp("2024-10-01", tz="UTC")


def uniform_field(u: float, v: float, hours: int = 120, lats=None, lons=None) -> tr.WindField:
    lats = np.arange(20.0, 40.01, 0.5) if lats is None else lats
    lons = np.arange(65.0, 85.01, 0.5) if lons is None else lons
    shape = (hours, len(lats), len(lons))
    return tr.WindField(T0, lats, lons, np.full(shape, u), np.full(shape, v))


def test_uniform_10_kmh_wind_moves_480_km_in_48_h():
    speed = 10 / 3.6
    geod = Geod(ellps="WGS84")
    for u, v in ((speed, 0.0), (0.0, speed), (speed / np.sqrt(2), speed / np.sqrt(2))):
        lon, lat = tr.advect(uniform_field(u, v), np.array([75.0]), np.array([30.0]), np.array([0.0]))
        _, _, dist = geod.inv(75.0, 30.0, lon[-1, 0], lat[-1, 0])
        assert abs(dist / 1000 - 480) / 480 < 0.01, (u, v, dist)


def test_backward_retraces_forward_in_steady_wind():
    field = uniform_field(4.0, -2.0)
    lon, lat = tr.advect(field, np.array([75.0]), np.array([30.0]), np.array([10.0]), hours=24)
    blon, blat = tr.advect(field, lon[-1:, 0], lat[-1:, 0], np.array([34.0]), hours=24, backward=True)
    # RK2 is not exactly time-reversible; within 1 km after a 370 km round trip
    assert abs(blon[-1, 0] - 75.0) < 0.01 and abs(blat[-1, 0] - 30.0) < 0.01


def test_rk2_follows_rotating_wind_better_than_euler():
    # solid-body rotation about (75E, 30N): an exact trajectory is a circle
    lats, lons = np.arange(25.0, 35.01, 0.1), np.arange(70.0, 80.01, 0.1)
    gy, gx = np.meshgrid((lats - 30) * tr.M_PER_DEG, (lons - 75) * tr.M_PER_DEG * np.cos(np.deg2rad(30)), indexing="ij")
    omega = 2 * np.pi / (48 * 3600)
    u, v = -omega * gy, omega * gx
    field = tr.WindField(T0, lats, lons, np.repeat(u[None], 60, 0), np.repeat(v[None], 60, 0))
    lon, lat = tr.advect(field, np.array([76.0]), np.array([30.0]), np.array([0.0]), hours=12)
    r0 = 1.0 * tr.M_PER_DEG * np.cos(np.deg2rad(30))
    r_end = np.hypot((lon[-1, 0] - 75) * tr.M_PER_DEG * np.cos(np.deg2rad(30)), (lat[-1, 0] - 30) * tr.M_PER_DEG)
    assert abs(r_end - r0) / r0 < 0.03


def test_trajectory_stops_outside_grid():
    field = uniform_field(20.0, 0.0, lats=np.arange(27.0, 33.01, 0.5), lons=np.arange(72.0, 78.01, 0.5))
    lon, _ = tr.advect(field, np.array([77.5]), np.array([30.0]), np.array([0.0]))
    assert np.isnan(lon[-1, 0]) and not np.isnan(lon[0, 0])


def test_hit_arrival_and_ufi():
    # 200 km west of Delhi, wind east at 10 m/s: 150 km to the 50 km buffer, about 4.2 h
    lon0 = config.DELHI_LON - 200 / (tr.M_PER_DEG / 1000 * np.cos(np.deg2rad(config.DELHI_LAT)))
    seeds = pd.DataFrame(
        {
            "seed_id": ["a", "b"],
            "release_utc": [T0 + pd.Timedelta(hours=8)] * 2,
            "lon": [lon0, lon0],
            "lat": [config.DELHI_LAT, config.DELHI_LAT + 3],
            "frp_sum": [12.0, 30.0],
            "n_fires": [3, 4],
        }
    )
    out, _, _ = tr.forward(seeds, uniform_field(10.0, 0.0))
    assert out["hit"].tolist() == [True, False]
    assert out["hours_to_delhi"].iloc[0] == 5
    ufi = tr.ufi_hourly(out, 2024)
    assert ufi["ufi"].sum() == 12.0
    assert ufi.loc[ufi["ufi"] > 0, "hour_utc"].iloc[0] == T0 + pd.Timedelta(hours=13)
    assert len(ufi) == (61 * 24 + config.TRAJ_HOURS)


def test_wind_field_from_meteo_table():
    times = pd.date_range(T0, periods=3, freq="h")
    rows = [
        {"time": t, "lat": la, "lon": lo, "u100": 1.0 + i, "v100": -1.0, "point": "grid"}
        for i, t in enumerate(times) for la in (27.0, 27.5) for lo in (72.0, 72.5, 73.0)
    ]
    field = tr.WindField.from_meteo(pd.DataFrame(rows))
    assert field.u.shape == (3, 2, 3)
    u, v = field.sample(np.array([72.25]), np.array([27.25]), np.array([1.5]))
    assert np.isclose(u[0], 2.5) and np.isclose(v[0], -1.0)
