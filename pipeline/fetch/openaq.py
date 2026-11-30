"""Hourly PM2.5 at OpenAQ location 8118 (New Delhi), plus a probe of other Delhi stations.

Archive: the public OpenAQ S3 bucket holds one gzipped CSV per station and local
(IST) day. Each season is fetched with a few days of margin either side. Day files
are cached as downloaded, since they never change once published; a day that is
not published yet (404) is skipped and tried again on the next run.

Output: data/raw/openaq/openaq_8118_<year>.parquet with columns
  datetime_utc, parameter, units, value, sensors_id, location_id, lat, lon
OpenAQ stamps each reading with the end of its averaging hour.

Probe (needs OPENAQ_API_KEY): lists the OpenAQ v3 locations in the Delhi-NCR box
with their sensors and date coverage, saved to openaq_v3_locations.csv. It shows
which other stations could add history beyond 8118.
"""

from __future__ import annotations

import gzip
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import httpx
import pandas as pd

from pipeline import config
from pipeline.fetch.http import get_with_retries

OUT_DIR = config.RAW_DIR / "openaq"
WORKERS = 8
COLUMNS = ["datetime_utc", "parameter", "units", "value", "sensors_id", "location_id", "lat", "lon"]


def day_url(location_id: int, day: date) -> str:
    return (
        f"{config.OPENAQ_ARCHIVE}/locationid={location_id}/year={day:%Y}/month={day:%m}/"
        f"location-{location_id}-{day:%Y%m%d}.csv.gz"
    )


def season_days(year: int, today: date, margin: int = config.SEASON_MARGIN_DAYS) -> list[date]:
    start, end = config.season_bounds(year)
    first = start - timedelta(days=margin)
    last = min(end + timedelta(days=margin), today)
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def parse_day(raw: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(gzip.decompress(raw)))
    df["datetime_utc"] = pd.to_datetime(df["datetime"], utc=True)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df[COLUMNS]


def fetch_day(client: httpx.Client, location_id: int, day: date, cache_dir: Path) -> bytes | None:
    cached = cache_dir / f"{day:%Y%m%d}.csv.gz"
    if cached.exists():
        return cached.read_bytes()
    try:
        raw = get_with_retries(client, day_url(location_id, day)).content
    except httpx.HTTPStatusError as err:
        if err.response.status_code in (403, 404):  # S3 answers 403 for a missing key without list rights
            return None
        raise
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(raw)
    return raw


def fetch_season(
    client: httpx.Client,
    year: int,
    today: date,
    location_id: int = config.OPENAQ_LOCATION_ID,
    out_dir: Path = OUT_DIR,
) -> tuple[Path, int, int]:
    """Returns (parquet path, days found, days requested)."""
    days = season_days(year, today)
    cache_dir = out_dir / "archive" / str(location_id)
    with ThreadPoolExecutor(WORKERS) as pool:
        raws = list(pool.map(lambda d: fetch_day(client, location_id, d, cache_dir), days))
    frames = [parse_day(r) for r in raws if r]
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    df = df.drop_duplicates(["datetime_utc", "parameter", "sensors_id"]).sort_values(["parameter", "datetime_utc"])
    path = out_dir / f"openaq_{location_id}_{year}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    df.reset_index(drop=True).to_parquet(path, index=False)
    return path, len(frames), len(days)


# ---------------------------------------------------------------------------
# OpenAQ v3 probe
# ---------------------------------------------------------------------------
def locations_to_frame(results: list[dict]) -> pd.DataFrame:
    rows = []
    for loc in results:
        coords = loc.get("coordinates") or {}
        first = (loc.get("datetimeFirst") or {}).get("utc")
        last = (loc.get("datetimeLast") or {}).get("utc")
        for sensor in loc.get("sensors") or []:
            rows.append(
                {
                    "location_id": loc["id"],
                    "name": loc.get("name"),
                    "provider": (loc.get("provider") or {}).get("name"),
                    "lat": coords.get("latitude"),
                    "lon": coords.get("longitude"),
                    "sensor_id": sensor["id"],
                    "parameter": (sensor.get("parameter") or {}).get("name"),
                    "first_utc": first,
                    "last_utc": last,
                }
            )
    return pd.DataFrame(rows)


def probe_v3(client: httpx.Client, key: str, out_dir: Path = OUT_DIR) -> tuple[Path, pd.DataFrame]:
    params = {"bbox": ",".join(f"{v:g}" for v in config.OPENAQ_PROBE_BBOX), "limit": 1000}
    response = get_with_retries(client, f"{config.OPENAQ_API}/locations", params=params, headers={"X-API-Key": key})
    df = locations_to_frame(response.json().get("results", []))
    path = out_dir / "openaq_v3_locations.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return path, df


def run(client: httpx.Client, years: tuple[int, ...], today: date) -> list[dict]:
    rows = []
    for year in years:
        path, found, asked = fetch_season(client, year, today)
        df = pd.read_parquet(path)
        pm = df[df["parameter"] == "pm25"]
        first, last = (pm["datetime_utc"].min(), pm["datetime_utc"].max()) if len(pm) else ("-", "-")
        rows.append(
            {
                "dataset": f"openaq {config.OPENAQ_LOCATION_ID} pm25",
                "season": year,
                "rows": len(pm),
                "first": str(first)[:16],
                "last": str(last)[:16],
                "note": f"{found}/{asked} day files",
                "file": path.name,
            }
        )
    if config.OPENAQ_API_KEY:
        path, df = probe_v3(client, config.OPENAQ_API_KEY)
        n_pm = int((df["parameter"] == "pm25").sum()) if len(df) else 0
        rows.append(
            {
                "dataset": "openaq v3 locations",
                "rows": df["location_id"].nunique() if len(df) else 0,
                "note": f"{n_pm} PM2.5 sensors in Delhi-NCR box",
                "file": path.name,
            }
        )
    else:
        print("[fetch] OPENAQ_API_KEY not set: skipping the OpenAQ v3 station probe")
    return rows
