from datetime import datetime, timezone

import httpx
import pandas as pd
import pytest

from collectors import common, cpcb_hourly, firms_daily, status
from pipeline import config

FETCHED = datetime(2026, 11, 19, 10, 42, tzinfo=timezone.utc)


def record(station, lat, lon, pollutant="PM2.5", avg="180", when="19-11-2026 16:00:00"):
    return {
        "country": "India",
        "state": "Delhi",
        "city": "Delhi",
        "station": station,
        "last_update": when,
        "latitude": lat,
        "longitude": lon,
        "pollutant_id": pollutant,
        "min_value": "120",
        "max_value": "240",
        "avg_value": avg,
    }


RECORDS = [
    record("Anand Vihar, Delhi - DPCC", "28.647622", "77.315809"),
    record("Anand Vihar, Delhi - DPCC", "28.647622", "77.315809", pollutant="CO", avg="NA"),
    record("Toll Gate, Tirumala - APPCB", "13.67", "79.35"),  # outside the bbox
    record("No coordinates", "NA", "NA"),
]


def paged_cpcb(records, page_cap):
    """Mock data.gov.in that returns at most `page_cap` rows per call."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params["offset"])
        calls.append(offset)
        page = records[offset : offset + page_cap]
        return httpx.Response(200, json={"total": len(records), "count": len(page), "records": page})

    return httpx.MockTransport(handler), calls


def test_cpcb_pages_until_total():
    transport, calls = paged_cpcb(RECORDS, page_cap=3)
    with common.make_client(transport) as client:
        out = cpcb_hourly.fetch_records(client, "key")
    assert out == RECORDS
    assert calls == [0, 3]


def test_cpcb_error_payload_raises():
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"error": "Invalid key"}))
    with common.make_client(transport) as client, pytest.raises(RuntimeError, match="Invalid key"):
        cpcb_hourly.fetch_records(client, "bad")


def test_cpcb_frame_clips_parses_and_converts_to_utc():
    df = cpcb_hourly.to_frame(RECORDS, FETCHED)
    assert list(df.columns) == cpcb_hourly.COLUMNS
    assert set(df["station"]) == {"Anand Vihar, Delhi - DPCC"}
    co = df[df["pollutant_id"] == "CO"].iloc[0]
    assert pd.isna(co["avg_value"])
    pm = df[df["pollutant_id"] == "PM2.5"].iloc[0]
    assert pm["avg_value"] == 180
    # 16:00 IST is 10:30 UTC.
    assert pm["last_update_utc"] == pd.Timestamp("2026-11-19 10:30", tz="UTC")


def test_cpcb_collect_writes_once_per_hour(tmp_path):
    transport, calls = paged_cpcb(RECORDS, page_cap=1000)
    with common.make_client(transport) as client:
        path, df = cpcb_hourly.collect(client, "key", FETCHED, out_dir=tmp_path)
        assert path == tmp_path / "2026" / "11" / "cpcb_20261119T10Z.csv"
        assert path.exists() and len(df) == 2
        again, skipped = cpcb_hourly.collect(client, "key", FETCHED, out_dir=tmp_path)
    assert again == path and skipped is None
    assert calls == [0]
    assert not list(tmp_path.rglob("*.part"))
    saved = pd.read_csv(path)
    assert len(saved) == 2


def test_cpcb_main_needs_key(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_GOV_IN_KEY", "")
    monkeypatch.setattr(common, "LOG_DIR", tmp_path)
    assert cpcb_hourly.main([]) == 2


FIRMS_CSV = (
    "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,confidence,version,bright_ti5,frp,daynight\n"
    "30.21,75.12,340.1,0.4,0.4,2026-11-18,0754,N20,nominal,2.0NRT,295.0,6.2,D\n"
    "29.80,76.40,350.2,0.4,0.4,2026-11-18,2012,N20,high,2.0NRT,290.0,12.5,N\n"
    "23.60,80.32,331.2,0.5,0.5,2026-11-18,0724,N20,low,2.0NRT,301.5,4.3,D\n"
)
FIRMS_HEADER = FIRMS_CSV.splitlines()[0] + "\n"


def test_firms_clip_keeps_bbox_and_leading_zeros():
    df = firms_daily.clip(firms_daily.parse_firms_csv(FIRMS_CSV))
    assert len(df) == 2
    assert df["acq_time"].tolist() == ["0754", "2012"]


def test_firms_rejects_unexpected_file():
    with pytest.raises(ValueError, match="missing columns"):
        firms_daily.parse_firms_csv("<html>maintenance</html>\n")


def test_firms_collect_source(tmp_path):
    transport = httpx.MockTransport(lambda r: httpx.Response(200, text=FIRMS_CSV))
    with common.make_client(transport) as client:
        path, df, n_raw = firms_daily.collect_source(client, "noaa20", FETCHED, out_dir=tmp_path)
        assert path == tmp_path / "noaa20" / "firms_noaa20_20261119.csv"
        assert (len(df), n_raw) == (2, 3)
        _, skipped, _ = firms_daily.collect_source(client, "noaa20", FETCHED, out_dir=tmp_path)
    assert skipped is None
    saved = pd.read_csv(path, dtype={"acq_time": str})
    assert saved["acq_time"].tolist() == ["0754", "2012"]


def test_firms_header_only_file_saves_empty_snapshot(tmp_path):
    transport = httpx.MockTransport(lambda r: httpx.Response(200, text=FIRMS_HEADER))
    with common.make_client(transport) as client:
        path, df, n_raw = firms_daily.collect_source(client, "modis", FETCHED, out_dir=tmp_path)
    assert n_raw == 0 and df.empty and path.exists()


def test_retry_recovers_from_server_error():
    responses = iter([httpx.Response(503), httpx.Response(429), httpx.Response(200, text="ok")])
    transport = httpx.MockTransport(lambda r: next(responses))
    with common.make_client(transport) as client:
        assert common.get_with_retries(client, "https://example.test", backoff_s=0).text == "ok"


def test_retry_gives_up_and_does_not_retry_client_errors():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(403)

    with common.make_client(httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            common.get_with_retries(client, "https://example.test", backoff_s=0)
    assert len(calls) == 1


def test_status_counts_snapshots(tmp_path):
    for hour in (9, 10):
        p = cpcb_hourly.snapshot_path(FETCHED.replace(hour=hour), tmp_path / "cpcb")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x\n")
    assert status.cpcb_hours_per_day(tmp_path / "cpcb") == {"20261119": 2}
    assert status.latest_cpcb(tmp_path / "cpcb") == FETCHED.replace(minute=0)
    p = firms_daily.snapshot_path("noaa21", FETCHED, tmp_path / "firms")
    p.parent.mkdir(parents=True)
    p.write_text("x\n")
    days = status.firms_days(tmp_path / "firms")
    assert days["noaa21"] == {"20261119"} and days["noaa20"] == set()
