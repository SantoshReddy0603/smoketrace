"""Hourly snapshot of CPCB real-time station readings (data.gov.in).

The feed only holds the latest reading per station and pollutant, so it has to be
saved every hour to build a 2026 history. Each run keeps the stations inside the
study bbox and writes one CSV:

    data/collected/cpcb/YYYY/MM/cpcb_YYYYMMDDTHHZ.csv   (fetch hour, UTC)

    python -m collectors.cpcb_hourly [--force]
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import httpx
import pandas as pd

from collectors.common import (
    atomic_write_csv,
    get_with_retries,
    in_bbox,
    make_client,
    setup_logging,
    utc_now,
)
from pipeline import config

PAGE_SIZE = 1000
MAX_PAGES = 50
STALE_AFTER_H = 3

FIELDS = [
    "state",
    "city",
    "station",
    "last_update",
    "latitude",
    "longitude",
    "pollutant_id",
    "min_value",
    "max_value",
    "avg_value",
]
NUMERIC = ["latitude", "longitude", "min_value", "max_value", "avg_value"]
COLUMNS = [
    "last_update_utc",
    "state",
    "city",
    "station",
    "latitude",
    "longitude",
    "pollutant_id",
    "avg_value",
    "min_value",
    "max_value",
    "fetched_utc",
]


def fetch_records(client: httpx.Client, api_key: str, page_size: int = PAGE_SIZE) -> list[dict]:
    """All records of the resource, following offset pages until `total` is reached.

    The server may return fewer rows than asked for (the public sample key is
    capped at 10), so the offset advances by the rows actually received.
    """
    records: list[dict] = []
    offset = 0
    for _ in range(MAX_PAGES):
        params = {"api-key": api_key, "format": "json", "limit": page_size, "offset": offset}
        payload = get_with_retries(client, config.CPCB_RESOURCE_URL, params=params).json()
        if "records" not in payload:
            reason = payload.get("error") or payload.get("message") or "no records field"
            raise RuntimeError(f"data.gov.in: {reason}")
        page = payload["records"]
        records.extend(page)
        offset += len(page)
        if not page or offset >= int(payload.get("total", 0)):
            return records
    raise RuntimeError(f"data.gov.in: still paging after {MAX_PAGES} pages")


def to_frame(records: list[dict], fetched: datetime) -> pd.DataFrame:
    """Tidy table of study-area readings: numbers parsed, 'NA' as missing, times in UTC."""
    df = pd.DataFrame(records).reindex(columns=FIELDS)
    for col in NUMERIC:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["last_update_utc"] = (
        pd.to_datetime(df["last_update"], format="%d-%m-%Y %H:%M:%S", errors="coerce")
        .dt.tz_localize(config.LOCAL_TZ)
        .dt.tz_convert("UTC")
    )
    df = df.dropna(subset=["latitude", "longitude"])
    df = df[in_bbox(df)].copy()
    df["fetched_utc"] = pd.Timestamp(fetched).tz_convert("UTC")
    df = df[COLUMNS].drop_duplicates()
    return df.sort_values(["station", "pollutant_id"], ignore_index=True)


def snapshot_path(fetched: datetime, out_dir: Path = config.CPCB_COLLECTED_DIR) -> Path:
    return out_dir / f"{fetched:%Y}" / f"{fetched:%m}" / f"cpcb_{fetched:%Y%m%dT%H}Z.csv"


def collect(
    client: httpx.Client,
    api_key: str,
    fetched: datetime,
    out_dir: Path = config.CPCB_COLLECTED_DIR,
    force: bool = False,
) -> tuple[Path, pd.DataFrame | None]:
    """Fetch and save one snapshot. Returns (path, frame); frame is None if the hour was already saved."""
    path = snapshot_path(fetched, out_dir)
    if path.exists() and not force:
        return path, None
    df = to_frame(fetch_records(client, api_key), fetched)
    atomic_write_csv(df, path)
    return path, df


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="collectors.cpcb_hourly", description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="overwrite this hour's snapshot")
    args = parser.parse_args(argv)
    log = setup_logging("cpcb_hourly")

    if not config.DATA_GOV_IN_KEY:
        log.error("DATA_GOV_IN_KEY is not set in .env")
        return 2

    fetched = utc_now()
    try:
        with make_client() as client:
            path, df = collect(client, config.DATA_GOV_IN_KEY, fetched, force=args.force)
    except Exception:
        log.exception("CPCB snapshot failed")
        return 1

    if df is None:
        log.info("snapshot for this hour already saved: %s", path)
        return 0
    pm25 = df[(df["pollutant_id"] == "PM2.5") & df["avg_value"].notna()]
    latest = df["last_update_utc"].max()
    log.info(
        "saved %s: %d rows, %d stations, %d with PM2.5, latest reading %s",
        path.relative_to(config.PROJECT_ROOT) if config.PROJECT_ROOT in path.parents else path,
        len(df),
        df["station"].nunique(),
        pm25["station"].nunique(),
        latest,
    )
    if pd.notna(latest) and pd.Timestamp(fetched) - latest > pd.Timedelta(hours=STALE_AFTER_H):
        log.warning("feed looks stale: newest reading is older than %d h", STALE_AFTER_H)
    return 0


if __name__ == "__main__":
    sys.exit(main())
