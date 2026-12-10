from datetime import datetime, timezone

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import live, upstream
from api.cache import RETRY_S, TTLCache
from api.main import create_app
from api.service import Service
from pipeline import config
from pipeline.fetch import http
from pipeline.fetch.openmeteo import study_points

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
ORIGINAL_NCR_STATIONS = upstream.ncr_stations
NOW_TS = pd.Timestamp(NOW)


# ---------------------------------------------------------------------------
# Synthetic feeds
# ---------------------------------------------------------------------------
def fake_met(u: float = 3.0, v: float = -3.0) -> pd.DataFrame:
    """Steady north-westerly (blowing towards the south-east) over the window."""
    times = pd.date_range(NOW_TS.floor("D") - pd.Timedelta(days=5), NOW_TS.floor("D") + pd.Timedelta(days=3), freq="h")
    pts = study_points()
    df = pts.loc[pts.index.repeat(len(times))].reset_index(drop=True)
    df["time"] = np.tile(times, len(pts))
    df["u100"], df["v100"] = u, v
    df["wind_speed_10m"], df["boundary_layer_height"] = 2.0, 400.0
    df["temperature_2m"], df["relative_humidity_2m"] = 20.0, 60.0
    return df


def fake_fires() -> pd.DataFrame:
    """Two primary fires in one 0.1 degree cell in Punjab, upwind of Delhi, and one NOAA-21 fire."""
    t = NOW_TS - pd.Timedelta(hours=10)
    df = pd.DataFrame({
        "source": ["noaa20", "noaa20", "noaa21"],
        "acq_datetime": [t, t + pd.Timedelta(minutes=1), t],
        "lon": [75.21, 75.23, 75.22],
        "lat": [30.62, 30.64, 30.63],
        "frp": [10.0, 30.0, 5.0],
        "daynight": ["D", "D", "D"],
    })
    df = upstream.add_utm(df)
    df["primary"] = df["source"].eq("noaa20")
    return df


def fake_pm() -> pd.Series:
    idx = pd.date_range(NOW_TS - pd.Timedelta(hours=95), NOW_TS - pd.Timedelta(hours=1), freq="h", name="hour_end")
    return pd.Series(150 + 20 * np.sin(np.arange(len(idx)) / 4), index=idx, name="pm25").round(1)


def fake_stations() -> pd.DataFrame:
    rng = np.random.default_rng(1)
    n = 12
    return pd.DataFrame({
        "station": [f"S{i}" for i in range(n)],
        "city": "Delhi",
        "lat": rng.uniform(28.45, 28.85, n),
        "lon": rng.uniform(76.85, 77.35, n),
        "pm25": rng.uniform(150, 300, n).round(0),
        "last_update_utc": NOW_TS - pd.Timedelta(hours=1),
    })


def fake_cams() -> pd.DataFrame:
    m = fake_met()
    times = m.loc[m["point"] == "delhi", "time"]
    return pd.DataFrame({"time": times.to_numpy(), "pm2_5": 120.0})


@pytest.fixture
def service(monkeypatch):
    def no_network(request):
        raise AssertionError(f"unexpected request to {request.url}")

    monkeypatch.setattr(upstream, "fires", lambda client, mask: fake_fires())
    monkeypatch.setattr(upstream, "met", lambda client, now: fake_met())
    monkeypatch.setattr(upstream, "cams", lambda client, now: fake_cams())
    monkeypatch.setattr(upstream, "delhi_pm", lambda client, now: fake_pm())
    monkeypatch.setattr(upstream, "ncr_stations", lambda client, now: fake_stations())
    return Service(client=http.make_client(httpx.MockTransport(no_network)), clock=lambda: NOW)


@pytest.fixture
def api(service):
    with TestClient(create_app(service, warm=False)) as client:
        yield client


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
def test_cache_refreshes_after_ttl_and_serves_stale_on_error():
    clock = [0.0]
    cache = TTLCache(clock=lambda: clock[0])
    calls = []

    def fetch():
        calls.append(clock[0])
        if len(calls) == 2:
            raise httpx.ConnectError("down")
        return len(calls)

    assert cache.get("k", 10, fetch).value == 1
    clock[0] = 5
    assert cache.get("k", 10, fetch).value == 1 and len(calls) == 1  # still fresh
    clock[0] = 11
    entry = cache.get("k", 10, fetch)
    assert entry.value == 1 and "ConnectError" in entry.error  # failed refresh, old value kept
    clock[0] = 11 + RETRY_S / 2
    cache.get("k", 10, fetch)
    assert len(calls) == 2  # no retry storm while the upstream is down
    clock[0] = 11 + RETRY_S + 1
    assert cache.get("k", 10, fetch).value == 3
    assert "last_error" not in cache.status()["k"]


def test_cache_raises_when_there_was_never_a_value():
    cache = TTLCache()
    with pytest.raises(httpx.ConnectError):
        cache.get("k", 10, lambda: (_ for _ in ()).throw(httpx.ConnectError("down")))


def test_cache_does_not_refetch_a_failing_feed_before_retry():
    clock = [0.0]
    cache = TTLCache(clock=lambda: clock[0])
    calls = []

    def fetch():
        calls.append(clock[0])
        if len(calls) == 1:
            raise httpx.ConnectError("429")
        return 7

    for t in (0, 10, RETRY_S - 1):
        clock[0] = t
        with pytest.raises(httpx.ConnectError):
            cache.get("k", 10, fetch)
    assert len(calls) == 1
    assert cache.status()["k"]["age_s"] is None and "429" in cache.status()["k"]["last_error"]
    clock[0] = RETRY_S + 1
    assert cache.get("k", 10, fetch).value == 7
    assert len(calls) == 2


def test_met_falls_back_to_mirror_on_429(monkeypatch):
    monkeypatch.setattr("collectors.common.time.sleep", lambda s: None)
    monkeypatch.setattr(upstream, "FORECAST_URLS", [config.OPEN_METEO_FORECAST, *config.OPEN_METEO_FORECAST_MIRRORS])
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        if request.url.host == "api.open-meteo.com":
            return httpx.Response(429, json={"error": True, "reason": "limit"})
        lats = request.url.params["latitude"].split(",")
        lons = request.url.params["longitude"].split(",")
        times = [f"2026-12-10T{h:02d}:00" for h in range(3)]
        hourly = {"time": times, **{v: [1.0] * 3 for v in config.METEO_VARS}}
        return httpx.Response(200, json=[{"latitude": float(a), "longitude": float(o), "hourly": hourly}
                                         for a, o in zip(lats, lons)])

    client = http.make_client(httpx.MockTransport(handler))
    df = upstream.met(client, NOW)
    assert len(df) == 3 * len(upstream.study_points())
    assert "previous-runs-api.open-meteo.com" in hosts
    assert upstream.FORECAST_URLS[0] == config.OPEN_METEO_FORECAST_MIRRORS[0]
    hosts.clear()
    upstream.met(client, NOW)
    assert "api.open-meteo.com" not in hosts


# ---------------------------------------------------------------------------
# Live fire filter
# ---------------------------------------------------------------------------
def raw_7d(rows):
    cols = ["latitude", "longitude", "bright_ti4", "acq_date", "acq_time", "confidence", "frp", "daynight"]
    return pd.DataFrame(rows, columns=cols)


def test_live_fires_use_build_stage_rules():
    mask = upstream.FireMask()
    rows = [
        [30.50, 75.50, 330, "2026-11-20", "0812", "nominal", 8.0, "D"],   # kept
        [30.50001, 75.50001, 331, "2026-11-20", "0812", "high", 12.0, "D"],  # same 375 m cell and overpass
        [30.60, 75.60, 330, "2026-11-20", "0812", "low", 9.0, "D"],       # low confidence
        [31.60, 74.00, 330, "2026-11-20", "0812", "high", 9.0, "D"],      # Pakistan, outside the states
    ]
    kept_by_mask = mask.keep(np.array([75.50]), np.array([30.50]))[0]
    out = upstream.clean_live_fires({"noaa20": raw_7d(rows)}, mask)
    assert len(out) == int(kept_by_mask)
    if kept_by_mask:
        assert out["frp"].iloc[0] == 12.0 and out["primary"].iloc[0]
        assert out["x_utm"].between(100_000, 900_000).all()


def test_fire_mask_matches_cropland_and_states():
    mask = upstream.FireMask()
    assert mask.mask.shape == (1200, 1200)
    lon, lat = np.array([74.0, 77.21, 71.0]), np.array([31.6, 28.63, 30.0])  # Lahore, central Delhi, outside the box
    assert not mask.keep(lon, lat).any()
    assert 0.1 < mask.mask.mean() < 0.4


def test_ncr_pm_keeps_current_pm25_rows_in_the_box():
    t = NOW_TS
    df = pd.DataFrame({
        "station": ["A", "A", "B", "C", "D"],
        "city": "Delhi",
        "latitude": [28.6, 28.6, 28.7, 30.7, 28.5],
        "longitude": [77.2, 77.2, 77.1, 76.8, 77.0],
        "pollutant_id": ["PM2.5", "PM10", "PM2.5", "PM2.5", "PM2.5"],
        "avg_value": [200.0, 300.0, 180.0, 90.0, 150.0],
        "last_update_utc": [t, t, t, t, t - pd.Timedelta(days=3)],
    })
    out = upstream.ncr_pm(df)
    assert out["station"].tolist() == ["A", "B"]  # C outside NCR, D stopped reporting


# ---------------------------------------------------------------------------
# Seeds, smoke and forecast
# ---------------------------------------------------------------------------
def test_live_seeds_group_by_cell_and_hour_at_frp_weighted_centre():
    seeds = live.live_seeds(fake_fires().query("primary"))
    assert len(seeds) == 1
    s = seeds.iloc[0]
    assert s["n_fires"] == 2 and s["frp_sum"] == 40.0
    assert s["lon"] == pytest.approx((75.21 * 10 + 75.23 * 30) / 40, abs=1e-5)


def test_smoke_from_upwind_fire_reaches_delhi_with_north_westerly():
    seeds, lon, lat = live.smoke(fake_fires().query("primary"), fake_met())
    assert seeds["hit"].all()
    assert 0 < seeds["hours_to_delhi"].iloc[0] < config.TRAJ_HOURS
    calm, _, _ = live.smoke(fake_fires().query("primary"), fake_met(u=-3.0, v=3.0))
    assert not calm["hit"].any()


def test_forecast_decodes_log_ratio_around_persistence(service):
    out = service.forecast()
    assert [h["hours"] for h in out["horizons"]] == [24, 48]
    assert not out["stale"]
    for h in out["horizons"]:
        assert h["persistence"] == pytest.approx(fake_pm().iloc[-24:].mean(), abs=0.1)
        assert 0.3 * h["persistence"] < h["met_fire"] < 3 * h["persistence"]
        assert h["met"] is not None and h["cams"] == 120.0
    assert out["horizons"][0]["ufi_expected"] > 0  # the fire's smoke arrives within the day-1 window


def test_forecast_is_stale_when_pm_stops(monkeypatch, service):
    monkeypatch.setattr(upstream, "delhi_pm", lambda client, now: fake_pm()[:-20])
    out = service.forecast()
    assert out["stale"] and out["issue_utc"] == fake_pm().index[-21].isoformat()


def test_live_features_equal_training_features():
    """At a historical issue hour, the live 72 h window gives the training row."""
    feats_path = config.PROCESSED_DIR / "model" / "features.parquet"
    hits_path = config.ANALYSIS_DIR / "seed_hits.parquet"
    if not feats_path.exists() or not hits_path.exists():
        pytest.skip("pipeline outputs not built")
    pytest.importorskip("geopandas", reason="needs the full pipeline install")
    from pipeline.analysis import common

    feats = pd.read_parquet(feats_path)
    row = feats[feats["season"] == 2024].iloc[500]
    pm = common.read_table("SELECT hour_end, pm25 FROM pm25_delhi WHERE season = 2024").set_index("hour_end")["pm25"]
    met = common.read_table("SELECT * EXCLUDE (geom) FROM meteo WHERE point = 'delhi' AND season = 2024")
    hits = pd.read_parquet(hits_path).query("season == 2024")
    fires = common.load_fires((2024,))
    got = live.feature_row(row["issue_utc"], pm, met, hits, fires).iloc[0]
    cols = [c for c in feats.columns if c not in ("season", "issue_utc")]
    pd.testing.assert_series_equal(got[cols].astype(float), row[cols].astype(float), check_names=False, atol=1e-9)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
def test_warm_fills_every_cache(service):
    service.warm()
    assert {"fires", "met", "delhi_pm", "cams", "smoke", "stations"} <= set(service.cache.status())


def test_health_lists_models_and_cache(api):
    api.get("/live/fires")
    body = api.get("/health").json()
    assert body["status"] == "ok"
    assert {"xgb_met_fire_24h", "xgb_met_fire_48h"} <= set(body["models"])
    assert "fires" in body["cache"]


def test_cors_allows_local_and_deployed_origins(service, monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://smoketrace.onrender.com/, ")
    with TestClient(create_app(service, warm=False)) as client:
        def allowed(origin):
            r = client.get("/health", headers={"Origin": origin})
            return r.headers.get("access-control-allow-origin") == origin

        assert allowed("https://smoketrace.onrender.com")
        assert allowed("http://localhost:5173")
        assert not allowed("https://example.com")


def test_live_fires_endpoint(api):
    body = api.get("/live/fires").json()
    assert body["columns"][:3] == ["lon", "lat", "frp"]
    assert len(body["rows"]) == 3
    assert body["count_24h"] == {"noaa20": 2, "noaa21": 1}
    assert body["frp_24h"] == 40.0


def test_forecast_endpoint(api):
    body = api.get("/forecast").json()
    assert len(body["horizons"]) == 2 and body["horizons"][1]["met_fire"] > 0


def test_forecast_without_openaq_key_is_503(monkeypatch, api):
    def missing(client, now):
        raise upstream.MissingKey("OPENAQ_API_KEY is not set")

    monkeypatch.setattr(upstream, "delhi_pm", missing)
    r = api.get("/forecast")
    assert r.status_code == 503 and "OPENAQ_API_KEY" in r.json()["detail"]


def test_wind_smoke_summary_and_stations(api):
    wind = api.get("/live/wind").json()
    assert len(wind["lats"]) == 13 and len(wind["frames"]) == 17
    assert wind["frames"][0]["u"][0][0] == 3.0
    smoke = api.get("/live/smoke").json()
    assert smoke["paths"] and smoke["paths"][0]["hit"]
    summary = api.get("/live/summary").json()
    assert summary["smoke_toward_delhi"] and summary["fires_24h"] == 2
    assert len(api.get("/live/stations").json()["stations"]) == 12


@pytest.mark.parametrize("method", ["kriging", "idw"])
def test_interp_endpoint(api, method):
    body = api.get("/interp", params={"method": method}).json()
    rows, cols = body["shape"]
    assert len(body["values"]) == rows and len(body["values"][0]) == cols
    assert body["method"].startswith("ok_" if method == "kriging" else "idw")
    values = np.array(body["values"])
    assert 140 < values.min() and values.max() < 310
    assert ("sd" in body) == (method == "kriging")


def test_openaq_station_rows_keep_newest_recent_reading():
    t = NOW_TS
    df = pd.DataFrame({
        "station": ["A", "A", "B", "C"], "city": "Delhi", "location_id": [1, 1, 2, 3],
        "lat": 28.6, "lon": 77.2, "avg_value": [100.0, 120.0, -1.0, 90.0],
        "last_update_utc": [t - pd.Timedelta(hours=2), t - pd.Timedelta(hours=1), t, t - pd.Timedelta(hours=9)],
    })
    out = upstream.openaq_rows_to_pm(df, t - pd.Timedelta(hours=3))
    assert out[["station", "pm25"]].values.tolist() == [["A", 120.0]]


def test_stations_without_any_key_is_503(monkeypatch, api):
    monkeypatch.setattr(upstream, "ncr_stations", lambda client, now: ORIGINAL_NCR_STATIONS(client, now, key="", openaq_key=""))
    assert api.get("/live/stations").status_code == 503


def test_interp_needs_enough_stations(monkeypatch, api):
    monkeypatch.setattr(upstream, "ncr_stations", lambda client, now: fake_stations().head(3))
    assert api.get("/interp").status_code == 409
