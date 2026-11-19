"""Daily snapshot of the FIRMS 7-day near-real-time fire files (NOAA-20, NOAA-21, MODIS).

FIRMS offers no free archive of NRT detections until the yearly files are
published months later, so the 7-day files are saved once a day and clipped to
the study bbox. Consecutive snapshots overlap by six days; duplicates are removed
during cleaning, and a missed day or two loses nothing.

    data/collected/firms/<source>/firms_<source>_YYYYMMDD.csv   (fetch date, UTC)

    python -m collectors.firms_daily [--force] [--sources noaa20 modis]
"""

from __future__ import annotations

import argparse
import io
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

REQUIRED = {"latitude", "longitude", "acq_date", "acq_time", "frp", "confidence"}


def parse_firms_csv(text: str) -> pd.DataFrame:
    # acq_time is HHMM; read it as text so 0724 keeps its leading zero.
    df = pd.read_csv(io.StringIO(text), dtype={"acq_time": str, "version": str})
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"FIRMS file is missing columns: {sorted(missing)}")
    return df


def clip(df: pd.DataFrame) -> pd.DataFrame:
    return df[in_bbox(df)].reset_index(drop=True)


def snapshot_path(source: str, fetched: datetime, out_dir: Path = config.FIRMS_COLLECTED_DIR) -> Path:
    return out_dir / source / f"firms_{source}_{fetched:%Y%m%d}.csv"


def collect_source(
    client: httpx.Client,
    source: str,
    fetched: datetime,
    out_dir: Path = config.FIRMS_COLLECTED_DIR,
    force: bool = False,
) -> tuple[Path, pd.DataFrame | None, int]:
    """Fetch, clip and save one source. Returns (path, clipped frame or None if skipped, rows before clip)."""
    path = snapshot_path(source, fetched, out_dir)
    if path.exists() and not force:
        return path, None, 0
    raw = parse_firms_csv(get_with_retries(client, config.FIRMS_LIVE_7D_URLS[source]).text)
    df = clip(raw)
    atomic_write_csv(df, path)
    return path, df, len(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="collectors.firms_daily", description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="overwrite today's snapshots")
    parser.add_argument(
        "--sources",
        nargs="+",
        choices=list(config.FIRMS_LIVE_7D_URLS),
        default=list(config.FIRMS_LIVE_7D_URLS),
    )
    args = parser.parse_args(argv)
    log = setup_logging("firms_daily")

    fetched = utc_now()
    failed = []
    with make_client() as client:
        for source in args.sources:
            try:
                path, df, n_raw = collect_source(client, source, fetched, force=args.force)
            except Exception:
                log.exception("%s snapshot failed", source)
                failed.append(source)
                continue
            if df is None:
                log.info("%s: today's snapshot already saved: %s", source, path)
                continue
            dates = f"{df['acq_date'].min()} to {df['acq_date'].max()}" if len(df) else "no fires"
            log.info("%s: %d of %d detections inside bbox (%s) -> %s", source, len(df), n_raw, dates, path.name)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
