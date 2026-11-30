from datetime import date

import httpx
import pandas as pd
import pytest

from pipeline import config
from pipeline.fetch import firms, http

TODAY = date(2026, 11, 24)

VIIRS_HEADER = "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight,type\n"
YEARLY_CSV = VIIRS_HEADER + (
    "30.21,75.12,340.1,0.4,0.4,2024-10-15,0754,N,VIIRS,n,2,295.0,6.2,D,0\n"
    "29.80,76.40,350.2,0.4,0.4,2024-11-30,2012,N,VIIRS,h,2,290.0,12.5,N,0\n"
    "29.80,76.40,350.2,0.4,0.4,2024-12-01,0800,N,VIIRS,h,2,290.0,12.5,D,0\n"  # after the season
    "23.60,80.32,331.2,0.5,0.5,2024-10-15,0724,N,VIIRS,n,2,301.5,4.3,D,0\n"  # outside the bbox
)


def client_for(handler):
    return http.make_client(httpx.MockTransport(handler))


def test_yearly_url():
    assert firms.yearly_url("noaa20", 2024).endswith("/viirs-jpss1/2024/viirs-jpss1_2024_India.csv")


def test_clip_season_keeps_bbox_and_season_only():
    df = firms.clip_season(firms.read_csv_text(YEARLY_CSV), 2024)
    assert df["acq_date"].tolist() == ["2024-10-15", "2024-11-30"]


def test_finish_fills_instrument_and_confidence_letters_of_7d_rows():
    archive = firms.read_csv_text(YEARLY_CSV)
    live = archive.drop(columns="instrument").assign(confidence=["nominal", "high", "low", "nominal"])
    df = firms.finish(pd.concat([archive, live], ignore_index=True), "noaa20")
    assert set(df["instrument"]) == {"VIIRS"}
    assert set(df["confidence"]) <= {"l", "n", "h"}
    assert len(df) == len(archive)  # the same detections, so the merge removes the repeats


def test_finish_adds_utc_time_and_keeps_leading_zero():
    df = firms.finish(firms.read_csv_text(YEARLY_CSV.replace(",0754,", ",754,")), "snpp")
    row = df[df["latitude"] == 30.21].iloc[0]
    assert row["acq_time"] == "0754"
    assert row["acq_datetime"] == pd.Timestamp("2024-10-15 07:54", tz="UTC")
    assert set(df["source"]) == {"snpp"}


def test_fetch_yearly_writes_parquet_and_removes_csv(tmp_path):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, text=YEARLY_CSV)

    with client_for(handler) as client:
        path = firms.fetch_yearly(client, "snpp", 2024, out_dir=tmp_path)
        again = firms.fetch_yearly(client, "snpp", 2024, out_dir=tmp_path)
    assert path == again == tmp_path / "firms_snpp_2024.parquet"
    assert len(calls) == 1
    assert len(pd.read_parquet(path)) == 2
    assert not list(tmp_path.rglob("*.csv")) and not list(tmp_path.rglob("*.part"))


def test_area_chunks_cover_season_without_gaps():
    start, end = config.season_bounds(2026)
    chunks = firms.area_chunks(start, end)
    assert chunks[0] == (date(2026, 10, 1), 5)
    assert chunks[-1] == (date(2026, 11, 30), 1)
    assert sum(n for _, n in chunks) == 61
    assert all(1 <= n <= config.FIRMS_AREA_MAX_DAYS for _, n in chunks)


def test_area_url_shape():
    url = firms.area_url("KEY", "noaa20", date(2026, 10, 1), 5)
    assert url.endswith("/KEY/VIIRS_NOAA20_NRT/72,27,78,33/5/2026-10-01")


NRT_HEADER = "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,confidence,version,bright_ti5,frp,daynight\n"


def nrt_row(day, hhmm, lat="30.10000", lon="75.50000"):
    return f"{lat},{lon},340.0,0.4,0.4,{day},{hhmm},N20,nominal,2.0NRT,295.0,8.0,D\n"


def test_live_season_merges_and_dedupes(tmp_path):
    area = NRT_HEADER + nrt_row("2026-10-02", "0800") + nrt_row("2026-11-20", "0812")
    live = NRT_HEADER + nrt_row("2026-11-20", "0812") + nrt_row("2026-11-23", "0745")
    snap_dir = tmp_path / "snap"
    (snap_dir / "noaa20").mkdir(parents=True)
    (snap_dir / "noaa20" / "firms_noaa20_20261121.csv").write_text(
        NRT_HEADER + nrt_row("2026-11-20", "0812") + nrt_row("2026-11-21", "0730"), encoding="utf-8"
    )
    seen = []

    def handler(request):
        seen.append(request.url.path)
        if "/api/area/" in request.url.path:
            return httpx.Response(200, text=area if "2026-10-01" in request.url.path else NRT_HEADER)
        return httpx.Response(200, text=live)

    with client_for(handler) as client:
        path, inputs = firms.build_live_season(
            client, "noaa20", 2026, "KEY", TODAY, out_dir=tmp_path, snap_dir=snap_dir
        )
    df = pd.read_parquet(path)
    assert df["acq_date"].tolist() == ["2026-10-02", "2026-11-20", "2026-11-21", "2026-11-23"]
    assert inputs == {"area_api": 2, "snapshots": 2, "live_7d": 2}
    # 1 Oct to 24 Nov is 55 days, 11 chunks; only chunks finished two days ago are cached.
    assert sum("/api/area/" in p for p in seen) == 11
    cached = sorted(p.name for p in (tmp_path / "area" / "noaa20").iterdir())
    assert len(cached) == 10 and cached[-1] == "20261115_5d.csv"


def test_live_season_without_key_uses_snapshots_and_7d(tmp_path):
    live = NRT_HEADER + nrt_row("2026-11-23", "0745")

    def handler(request):
        assert "/api/area/" not in request.url.path
        return httpx.Response(200, text=live)

    with client_for(handler) as client:
        path, inputs = firms.build_live_season(client, "noaa20", 2026, "", TODAY, out_dir=tmp_path, snap_dir=tmp_path)
    assert inputs == {"snapshots": 0, "live_7d": 1}
    assert len(pd.read_parquet(path)) == 1


def test_area_api_error_text_raises(tmp_path):
    with client_for(lambda r: httpx.Response(200, text="Invalid MAP_KEY.")) as client:
        with pytest.raises(RuntimeError, match="Invalid MAP_KEY"):
            firms.fetch_area(client, "bad", "noaa20", date(2026, 10, 1), date(2026, 10, 3), TODAY, tmp_path)
