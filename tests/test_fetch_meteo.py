from datetime import date
from urllib.parse import parse_qs, urlparse

import httpx
import numpy as np
import pandas as pd
import pytest

from pipeline import config
from pipeline.fetch import cams, http, meteo, openmeteo

TODAY = date(2026, 11, 24)


def client_for(handler):
    return http.make_client(httpx.MockTransport(handler))


def fake_open_meteo(calls):
    """Answer every requested point with two hours of constant values."""

    def handler(request: httpx.Request) -> httpx.Response:
        q = parse_qs(urlparse(str(request.url)).query)
        calls.append(q)
        lats = q["latitude"][0].split(",")
        lons = q["longitude"][0].split(",")
        variables = q["hourly"][0].split(",")
        answers = []
        for lat, lon in zip(lats, lons):
            hourly = {"time": ["2024-10-01T00:00", "2024-10-01T01:00"]}
            for var in variables:
                hourly[var] = [270.0, 270.0] if "direction" in var else [5.0, 5.0]
            answers.append({"latitude": float(lat) + 0.01, "longitude": float(lon) - 0.01, "hourly": hourly})
        return httpx.Response(200, json=answers if len(answers) > 1 else answers[0])

    return handler


def test_study_points_are_grid_plus_delhi():
    points = openmeteo.study_points()
    assert len(points) == 170
    assert (points["point"] == "grid").sum() == 169
    delhi = points[points["point"] == "delhi"].iloc[0]
    assert (delhi["lat"], delhi["lon"]) == (config.DELHI_LAT, config.DELHI_LON)


def test_season_window_has_margin_and_stops_today():
    assert openmeteo.season_window(2024, TODAY) == (date(2024, 9, 28), date(2024, 12, 3))
    assert openmeteo.season_window(2026, TODAY)[1] == TODAY


def test_wind_components_follow_meteorological_convention():
    speed = pd.Series([10.0, 10.0, 10.0])
    direction = pd.Series([270.0, 0.0, 315.0])  # from west, from north, from north-west
    u, v = meteo.wind_components(speed, direction)
    assert u[0] == pytest.approx(10) and v[0] == pytest.approx(0, abs=1e-9)
    assert u[1] == pytest.approx(0, abs=1e-9) and v[1] == pytest.approx(-10)
    assert u[2] == pytest.approx(10 / np.sqrt(2)) and v[2] == pytest.approx(-10 / np.sqrt(2))


def test_fetch_points_batches_and_keeps_node_coordinates():
    calls = []
    points = openmeteo.study_points()
    with client_for(fake_open_meteo(calls)) as client:
        df = openmeteo.fetch_points(client, "https://x/archive", points, date(2024, 10, 1), date(2024, 10, 1), ("a", "b"), batch=50)
    assert len(calls) == 4  # 170 points in batches of 50
    assert len(df) == 170 * 2
    assert df["time"].dt.tz is not None
    merged = df.drop_duplicates(["lat", "lon"]).merge(points, on=["lat", "lon", "point"])
    assert len(merged) == 170
    assert (df["model_lat"] - df["lat"]).round(2).eq(0.01).all()


def test_to_frame_rejects_missing_points():
    points = openmeteo.study_points().iloc[:2]
    with pytest.raises(ValueError):
        openmeteo.to_frame([{"latitude": 1, "longitude": 1, "hourly": {"time": []}}], points, ("a",))


def test_meteo_season_writes_components(tmp_path):
    calls = []
    with client_for(fake_open_meteo(calls)) as client:
        path = meteo.fetch_season(client, 2024, TODAY, out_dir=tmp_path)
    df = pd.read_parquet(path)
    assert {"u10", "v10", "u100", "v100", "boundary_layer_height"} <= set(df.columns)
    assert df["u100"].round(3).eq(5.0).all() and df["v100"].abs().max() < 1e-3
    assert calls[0]["wind_speed_unit"] == ["ms"] and calls[0]["timezone"] == ["GMT"]
    assert calls[0]["start_date"] == ["2024-09-28"] and calls[0]["end_date"] == ["2024-12-03"]


def test_past_season_is_cached_but_live_season_refreshes(tmp_path):
    calls = []
    with client_for(fake_open_meteo(calls)) as client:
        cams.fetch_season(client, 2024, TODAY, out_dir=tmp_path)
        n = len(calls)
        cams.fetch_season(client, 2024, TODAY, out_dir=tmp_path)
        assert len(calls) == n
        cams.fetch_season(client, config.LIVE_YEAR, TODAY, out_dir=tmp_path)
        cams.fetch_season(client, config.LIVE_YEAR, TODAY, out_dir=tmp_path)
        assert len(calls) == 3 * n
    df = pd.read_parquet(tmp_path / "cams_2024.parquet")
    assert set(config.CAMS_VARS) <= set(df.columns)


def test_open_meteo_error_is_raised():
    def handler(request):
        return httpx.Response(200, json={"error": True, "reason": "bad date"})

    with client_for(handler) as client, pytest.raises(RuntimeError, match="bad date"):
        openmeteo.fetch_points(client, "https://x", openmeteo.study_points().iloc[:1], TODAY, TODAY, ("a",))
