import json

import numpy as np
import pandas as pd
import pytest

from pipeline import config
from pipeline.analysis.trajectories import WindField
from pipeline.export import replay


def test_wind_bytes_layout_and_scale():
    hours, nlat, nlon = 30, 2, 3
    u = np.arange(hours * nlat * nlon, dtype=float).reshape(hours, nlat, nlon) * 0.01
    v = -u
    t0 = pd.Timestamp("2024-09-30 22:00", tz="UTC")
    field = WindField(t0=t0, lats=np.array([27.0, 27.5]), lons=np.array([72.0, 72.5, 73.0]), u=u, v=v)
    raw = replay.wind_bytes(field, pd.Timestamp("2024-10-01", tz="UTC"), 24)
    arr = np.frombuffer(raw, dtype=np.int8).reshape(24, nlat, nlon, 2)
    # the season clock starts two hours into the field; values come back within half a scale step
    assert np.allclose(arr[..., 0] * replay.WIND_SCALE, u[2:26], atol=replay.WIND_SCALE / 2)
    assert np.allclose(arr[..., 1] * replay.WIND_SCALE, v[2:26], atol=replay.WIND_SCALE / 2)


def test_flat_paths_cut_at_last_step_and_drop_nan():
    lon = np.array([[75.0, 76.0], [75.1, 76.1], [75.2, np.nan], [75.3, np.nan]])
    lat = lon - 45
    paths = replay.flat_paths(lon, lat, np.array([1, 3]))
    assert paths[0] == [75.0, 30.0, 75.1, 30.1]
    assert paths[1] == [76.0, 31.0, 76.1, 31.1]


def test_season_clock_covers_october_and_november():
    t0, hours = replay.season_clock(2024)
    assert t0 == pd.Timestamp("2024-10-01", tz="UTC")
    assert hours == 61 * 24


def test_write_compact_rejects_nan(tmp_path):
    path = replay.write_compact({"a": [1, None]}, tmp_path / "x.json")
    assert json.loads(path.read_text()) == {"a": [1, None]}
    with pytest.raises(ValueError):
        replay.write_compact({"a": float("nan")}, tmp_path / "y.json")


def test_exported_seasons_are_consistent():
    meta_path = config.WEB_DATA_DIR / "replay" / "2024" / "meta.json"
    if not meta_path.exists():
        return
    meta = json.loads(meta_path.read_text())
    folder = meta_path.parent
    wind = (folder / "wind.bin").stat().st_size
    w = meta["wind"]
    assert wind == meta["hours"] * w["nlat"] * w["nlon"] * 2
    series = json.loads((folder / "series.json").read_text())
    assert all(len(v) == meta["hours"] for v in series.values())
