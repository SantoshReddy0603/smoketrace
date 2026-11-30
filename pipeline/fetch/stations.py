"""Hourly PM2.5 history for the Delhi-NCR monitoring stations from the OpenAQ v3 API.

The v3 probe (`openaq.probe_v3`) lists every PM2.5 sensor in the Delhi-NCR box.
OpenAQ holds hourly history for the CPCB/DPCC network only from early 2025, so
multi-station surfaces (IDW and kriging) are built for 2025 and 2026; earlier
seasons rely on station 8118 and CAMS.

For each sensor and season, /v3/sensors/{id}/hours is paged through. Past
seasons are cached per sensor (an empty answer too, so dead sensors are not asked
again); the live season is refreshed on every run. The API allows 60 requests a
minute, so the loop waits when the rate-limit headers say the budget is spent.

Output: data/raw/openaq/stations_<year>.parquet with columns
  location_id, sensor_id, name, provider, lat, lon, datetime_utc, value, coverage_pct
`datetime_utc` is the end of the averaging hour, as in the S3 archive.
"""

from __future__ import annotations

import time
from datetime import date, datetime, time as dtime, timezone
from pathlib import Path

import httpx
import pandas as pd

from pipeline import config
from pipeline.fetch.http import get_with_retries
from pipeline.fetch.openmeteo import season_window

OUT_DIR = config.RAW_DIR / "openaq"
PAGE_LIMIT = 1000
FIRST_YEAR = 2025
COLUMNS = ["location_id", "sensor_id", "name", "provider", "lat", "lon", "datetime_utc", "value", "coverage_pct"]


def pm25_sensors(locations: pd.DataFrame) -> pd.DataFrame:
    cols = ["location_id", "sensor_id", "name", "provider", "lat", "lon"]
    return locations[locations["parameter"] == "pm25"][cols].drop_duplicates("sensor_id").reset_index(drop=True)


def respect_rate_limit(response: httpx.Response, sleep=time.sleep) -> None:
    remaining = int(response.headers.get("x-ratelimit-remaining", "10"))
    if remaining <= 1:
        sleep(int(response.headers.get("x-ratelimit-reset", "60")) + 1)


def hours_to_frame(results: list[dict]) -> pd.DataFrame:
    rows = [
        {
            "datetime_utc": r["period"]["datetimeTo"]["utc"],
            "value": r.get("value"),
            "coverage_pct": (r.get("coverage") or {}).get("percentCoverage"),
        }
        for r in results
    ]
    df = pd.DataFrame(rows, columns=["datetime_utc", "value", "coverage_pct"])
    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], utc=True)
    return df


def fetch_sensor_hours(
    client: httpx.Client, key: str, sensor_id: int, start: datetime, end: datetime, sleep=time.sleep
) -> pd.DataFrame:
    frames, page = [], 1
    while True:
        params = {
            "datetime_from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "datetime_to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "limit": PAGE_LIMIT,
            "page": page,
        }
        response = get_with_retries(
            client, f"{config.OPENAQ_API}/sensors/{sensor_id}/hours", params=params, headers={"X-API-Key": key}
        )
        respect_rate_limit(response, sleep)
        results = response.json().get("results", [])
        frames.append(hours_to_frame(results))
        if len(results) < PAGE_LIMIT:
            break
        page += 1
    return pd.concat(frames, ignore_index=True)


def fetch_season(
    client: httpx.Client,
    key: str,
    sensors: pd.DataFrame,
    year: int,
    today: date,
    out_dir: Path = OUT_DIR,
    sleep=time.sleep,
) -> Path:
    first, last = season_window(year, today)
    start = datetime.combine(first, dtime(0), tzinfo=timezone.utc)
    end = datetime.combine(last, dtime(23, 59), tzinfo=timezone.utc)
    cache_dir = out_dir / "stations" / str(year)
    frames = []
    for sensor in sensors.itertuples(index=False):
        cached = cache_dir / f"{sensor.sensor_id}.parquet"
        if cached.exists() and year != config.LIVE_YEAR:
            df = pd.read_parquet(cached)
        else:
            df = fetch_sensor_hours(client, key, sensor.sensor_id, start, end, sleep)
            cached.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(cached, index=False)
        if df.empty:
            continue
        for col in ("location_id", "sensor_id", "name", "provider", "lat", "lon"):
            df[col] = getattr(sensor, col)
        frames.append(df[COLUMNS])
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    path = out_dir / f"stations_{year}.parquet"
    out.sort_values(["sensor_id", "datetime_utc"]).reset_index(drop=True).to_parquet(path, index=False)
    return path


def run(client: httpx.Client, years: tuple[int, ...], today: date) -> list[dict]:
    locations_csv = OUT_DIR / "openaq_v3_locations.csv"
    if not config.OPENAQ_API_KEY or not locations_csv.exists():
        print("[fetch] OPENAQ_API_KEY not set: skipping station history")
        return []
    sensors = pm25_sensors(pd.read_csv(locations_csv))
    rows = []
    for year in (y for y in years if y >= FIRST_YEAR):
        path = fetch_season(client, config.OPENAQ_API_KEY, sensors, year, today)
        df = pd.read_parquet(path)
        rows.append(
            {
                "dataset": "openaq v3 stations pm25",
                "season": year,
                "rows": len(df),
                "first": str(df["datetime_utc"].min())[:16] if len(df) else "-",
                "last": str(df["datetime_utc"].max())[:16] if len(df) else "-",
                "note": f"{df['location_id'].nunique()} stations with data, of {len(sensors)} sensors asked",
                "file": path.name,
            }
        )
    return rows
