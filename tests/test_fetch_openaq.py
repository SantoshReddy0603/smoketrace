import gzip
from datetime import date

import httpx
import pandas as pd

from pipeline.fetch import http, openaq

TODAY = date(2026, 11, 24)


def client_for(handler):
    return http.make_client(httpx.MockTransport(handler))


def archive_day(day: date) -> bytes:
    lines = ['"location_id","sensors_id","location","datetime","lat","lon","parameter","units","value"']
    for hour in range(24):
        stamp = f"{day:%Y-%m-%d}T{hour:02d}:00:00+05:30"
        lines.append(f'8118,23534,"New Delhi-8118","{stamp}","28.63576","77.22445","pm25","µg/m³","{100 + hour}.0"')
    return gzip.compress("\n".join(lines).encode())


def test_season_days_include_margin_and_stop_today():
    days = openaq.season_days(2024, TODAY)
    assert days[0] == date(2024, 9, 28) and days[-1] == date(2024, 12, 3)
    assert openaq.season_days(2026, TODAY)[-1] == TODAY


def test_parse_day_converts_ist_to_utc():
    df = openaq.parse_day(archive_day(date(2025, 10, 15)))
    assert df["datetime_utc"].iloc[0] == pd.Timestamp("2025-10-14 18:30", tz="UTC")
    assert df["value"].iloc[0] == 100.0


def test_fetch_season_skips_unpublished_days(tmp_path):
    published = {date(2026, 11, 22), date(2026, 11, 23)}

    def handler(request):
        name = request.url.path.rsplit("-", 1)[1][:8]
        day = date(int(name[:4]), int(name[4:6]), int(name[6:]))
        return httpx.Response(200, content=archive_day(day)) if day in published else httpx.Response(404)

    with client_for(handler) as client:
        path, found, asked = openaq.fetch_season(client, 2026, TODAY, out_dir=tmp_path)
    assert (found, asked) == (2, 58)
    df = pd.read_parquet(path)
    assert len(df) == 48 and df["datetime_utc"].is_monotonic_increasing
    assert len(list((tmp_path / "archive" / "8118").iterdir())) == 2


def test_probe_v3_sends_key_and_flattens_sensors(tmp_path):
    payload = {
        "results": [
            {
                "id": 8118,
                "name": "New Delhi",
                "provider": {"name": "AirNow"},
                "coordinates": {"latitude": 28.63, "longitude": 77.22},
                "datetimeFirst": {"utc": "2016-01-01T00:00:00Z"},
                "datetimeLast": {"utc": "2026-11-23T00:00:00Z"},
                "sensors": [{"id": 23534, "parameter": {"name": "pm25"}}, {"id": 1, "parameter": {"name": "pm10"}}],
            }
        ]
    }

    def handler(request):
        assert request.headers["X-API-Key"] == "KEY"
        assert request.url.params["bbox"] == "76.8,28.4,77.4,28.9"
        return httpx.Response(200, json=payload)

    with client_for(handler) as client:
        path, df = openaq.probe_v3(client, "KEY", out_dir=tmp_path)
    assert path.exists()
    assert df["parameter"].tolist() == ["pm25", "pm10"]
    assert df["location_id"].unique().tolist() == [8118]
