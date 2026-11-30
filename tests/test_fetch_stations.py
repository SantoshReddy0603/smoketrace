from datetime import date, datetime, timezone

import httpx
import pandas as pd

from pipeline import config
from pipeline.fetch import http, stations

TODAY = date(2026, 11, 24)


def client_for(handler):
    return http.make_client(httpx.MockTransport(handler))


def hour(end_utc: str, value: float) -> dict:
    return {
        "value": value,
        "period": {"datetimeTo": {"utc": end_utc}},
        "coverage": {"percentCoverage": 100.0},
    }


def locations():
    return pd.DataFrame(
        {
            "location_id": [1, 1, 2],
            "sensor_id": [11, 12, 21],
            "name": ["A", "A", "B"],
            "provider": ["CPCB", "CPCB", "DPCC"],
            "lat": [28.6, 28.6, 28.7],
            "lon": [77.2, 77.2, 77.1],
            "parameter": ["pm25", "pm10", "pm25"],
        }
    )


def test_pm25_sensors_keeps_only_pm25():
    sensors = stations.pm25_sensors(locations())
    assert sensors["sensor_id"].tolist() == [11, 21]


def test_rate_limit_waits_when_budget_spent():
    waits = []
    stations.respect_rate_limit(httpx.Response(200, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "7"}), waits.append)
    stations.respect_rate_limit(httpx.Response(200, headers={"x-ratelimit-remaining": "30"}), waits.append)
    assert waits == [8]


def test_sensor_hours_pages_until_short_page(monkeypatch):
    monkeypatch.setattr(stations, "PAGE_LIMIT", 2)
    pages = []

    def handler(request):
        assert request.headers["X-API-Key"] == "k"
        page = int(request.url.params["page"])
        pages.append(page)
        results = [hour("2025-10-01T01:00:00Z", 50), hour("2025-10-01T02:00:00Z", 60)] if page == 1 else [hour("2025-10-01T03:00:00Z", 70)]
        return httpx.Response(200, json={"results": results})

    start = datetime(2025, 10, 1, tzinfo=timezone.utc)
    with client_for(handler) as client:
        df = stations.fetch_sensor_hours(client, "k", 11, start, start, sleep=lambda s: None)
    assert pages == [1, 2]
    assert df["value"].tolist() == [50, 60, 70]
    assert str(df["datetime_utc"].dt.tz) == "UTC"


def test_season_caches_past_sensors_including_empty(tmp_path):
    asked = []

    def handler(request):
        sensor = int(request.url.path.split("/")[-2])
        asked.append(sensor)
        results = [hour("2025-10-01T01:00:00Z", 80)] if sensor == 11 else []
        return httpx.Response(200, json={"results": results})

    sensors = stations.pm25_sensors(locations())
    with client_for(handler) as client:
        path = stations.fetch_season(client, "k", sensors, 2025, TODAY, out_dir=tmp_path, sleep=lambda s: None)
        stations.fetch_season(client, "k", sensors, 2025, TODAY, out_dir=tmp_path, sleep=lambda s: None)
    assert asked == [11, 21]
    df = pd.read_parquet(path)
    assert df.columns.tolist() == stations.COLUMNS
    assert df["location_id"].tolist() == [1] and df["name"].tolist() == ["A"]


def test_live_season_is_refetched(tmp_path):
    asked = []

    def handler(request):
        asked.append(request.url.params["datetime_to"])
        return httpx.Response(200, json={"results": []})

    sensors = stations.pm25_sensors(locations()).iloc[:1]
    with client_for(handler) as client:
        for _ in range(2):
            stations.fetch_season(client, "k", sensors, config.LIVE_YEAR, TODAY, out_dir=tmp_path, sleep=lambda s: None)
    assert asked == ["2026-11-24T23:59:00Z"] * 2
