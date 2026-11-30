"""FIRMS active-fire detections for each burning season, clipped to the study bbox.

Historical seasons (2023-2025) come from the yearly India archives. Each file is
about 50 MB, so it is streamed to disk, filtered to the bbox and season in chunks,
saved as parquet, and the CSV is deleted.

The live season has no yearly archive yet. It is assembled from three sources,
then de-duplicated:
  1. the FIRMS area API from 1 Oct in 5-day chunks (needs FIRMS_MAP_KEY),
  2. the daily 7-day snapshots saved by `collectors.firms_daily`,
  3. the current 7-day file.
Without a key, (2) and (3) still give whatever the collectors have recorded.

The 7-day files have no `instrument` column and spell VIIRS confidence as
words (low/nominal/high) where the archives and the area API use letters, so
`finish` fills the instrument from the source and maps the words to letters.

Output: data/raw/firms/firms_<source>_<year>.parquet, with the original FIRMS
columns plus `source` and `acq_datetime` (UTC).
"""

from __future__ import annotations

import io
from datetime import date, timedelta
from pathlib import Path

import httpx
import pandas as pd

from pipeline import config
from pipeline.fetch.http import download, get_with_retries

OUT_DIR = config.RAW_DIR / "firms"
REQUIRED = {"latitude", "longitude", "acq_date", "acq_time", "frp", "confidence"}
DTYPES = {"acq_time": str, "version": str, "confidence": str}
DEDUPE_KEY = ["latitude", "longitude", "acq_date", "acq_time"]
CHUNK_ROWS = 250_000
SOURCE_INSTRUMENT = {"snpp": "VIIRS", "noaa20": "VIIRS", "noaa21": "VIIRS", "modis": "MODIS"}
CONFIDENCE_LETTERS = {"low": "l", "nominal": "n", "high": "h"}


def yearly_url(source: str, year: int) -> str:
    product = config.FIRMS_YEARLY_PRODUCTS[source]
    return f"{config.FIRMS_COUNTRY}/{product}/{year}/{product}_{year}_India.csv"


def out_path(source: str, year: int, out_dir: Path = OUT_DIR) -> Path:
    return out_dir / f"firms_{source}_{year}.parquet"


def check_columns(df: pd.DataFrame) -> None:
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"FIRMS file is missing columns: {sorted(missing)}")


def read_csv_text(text: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(text), dtype=DTYPES)
    check_columns(df)
    return df


def clip_season(df: pd.DataFrame, year: int) -> pd.DataFrame:
    """Keep detections inside the bbox whose UTC acquisition date falls in the season."""
    min_lon, min_lat, max_lon, max_lat = config.BBOX
    start, end = config.season_bounds(year)
    day = pd.to_datetime(df["acq_date"]).dt.date
    keep = (
        df["latitude"].between(min_lat, max_lat)
        & df["longitude"].between(min_lon, max_lon)
        & (day >= start)
        & (day <= end)
    )
    return df[keep].reset_index(drop=True)


def finish(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """Add `source` and a UTC timestamp, drop exact repeats and sort by time."""
    df = df.copy()
    df["acq_time"] = df["acq_time"].astype(str).str.zfill(4)
    df["acq_date"] = pd.to_datetime(df["acq_date"]).dt.strftime("%Y-%m-%d")
    df["latitude"] = df["latitude"].round(5)
    df["longitude"] = df["longitude"].round(5)
    df["confidence"] = df["confidence"].astype(str).str.lower().replace(CONFIDENCE_LETTERS)
    df["instrument"] = df["instrument"].fillna(SOURCE_INSTRUMENT[source]) if "instrument" in df else SOURCE_INSTRUMENT[source]
    df["source"] = source
    df["acq_datetime"] = pd.to_datetime(df["acq_date"] + df["acq_time"], format="%Y-%m-%d%H%M", utc=True)
    df = df.drop_duplicates(subset=DEDUPE_KEY, keep="last")
    return df.sort_values(["acq_datetime", "latitude", "longitude"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Historical seasons
# ---------------------------------------------------------------------------
def filter_yearly_csv(csv_path: Path, year: int) -> pd.DataFrame:
    parts = []
    for chunk in pd.read_csv(csv_path, dtype=DTYPES, chunksize=CHUNK_ROWS):
        check_columns(chunk)
        parts.append(clip_season(chunk, year))
    return pd.concat(parts, ignore_index=True)


def fetch_yearly(
    client: httpx.Client, source: str, year: int, out_dir: Path = OUT_DIR, force: bool = False
) -> Path:
    path = out_path(source, year, out_dir)
    if path.exists() and not force:
        return path
    csv_path = out_dir / "_download" / f"{source}_{year}_India.csv"
    download(client, yearly_url(source, year), csv_path)
    try:
        df = finish(filter_yearly_csv(csv_path, year), source)
    finally:
        csv_path.unlink(missing_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path


# ---------------------------------------------------------------------------
# Live season
# ---------------------------------------------------------------------------
def area_chunks(start: date, end: date, max_days: int = config.FIRMS_AREA_MAX_DAYS) -> list[tuple[date, int]]:
    """Split [start, end] into (first day, day count) requests of at most `max_days`."""
    chunks = []
    day = start
    while day <= end:
        n = min(max_days, (end - day).days + 1)
        chunks.append((day, n))
        day += timedelta(days=n)
    return chunks


def area_url(key: str, source: str, first: date, n_days: int) -> str:
    min_lon, min_lat, max_lon, max_lat = config.BBOX
    area = f"{min_lon:g},{min_lat:g},{max_lon:g},{max_lat:g}"
    return f"{config.FIRMS_AREA_API}/{key}/{config.FIRMS_AREA_PRODUCTS[source]}/{area}/{n_days}/{first:%Y-%m-%d}"


def fetch_area(
    client: httpx.Client,
    key: str,
    source: str,
    start: date,
    end: date,
    today: date,
    cache_dir: Path,
) -> pd.DataFrame:
    """Backfill [start, end] from the area API. Chunks that ended over two days ago are
    final, so they are cached and not requested again."""
    parts = []
    for first, n in area_chunks(start, end):
        cached = cache_dir / source / f"{first:%Y%m%d}_{n}d.csv"
        if cached.exists():
            text = cached.read_text(encoding="utf-8")
        else:
            text = get_with_retries(client, area_url(key, source, first, n)).text
            if not text.startswith("latitude"):
                raise RuntimeError(f"FIRMS area API: {text.strip()[:200]}")
            if first + timedelta(days=n + 1) < today:
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_text(text, encoding="utf-8")
        parts.append(read_csv_text(text))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def load_snapshots(source: str, snap_dir: Path = config.FIRMS_COLLECTED_DIR) -> pd.DataFrame:
    files = sorted((snap_dir / source).glob(f"firms_{source}_*.csv"))
    parts = [pd.read_csv(f, dtype=DTYPES) for f in files]
    parts = [p for p in parts if not p.empty]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def fetch_live_7d(client: httpx.Client, source: str) -> pd.DataFrame:
    return read_csv_text(get_with_retries(client, config.FIRMS_LIVE_7D_URLS[source]).text)


def build_live_season(
    client: httpx.Client,
    source: str,
    year: int,
    key: str,
    today: date,
    out_dir: Path = OUT_DIR,
    snap_dir: Path = config.FIRMS_COLLECTED_DIR,
) -> tuple[Path, dict[str, int]]:
    """Merge area-API backfill, saved snapshots and the current 7-day file for one source.

    Returns the parquet path and the row count each input contributed before merging.
    """
    start, end = config.season_bounds(year)
    end = min(end, today)
    parts: dict[str, pd.DataFrame] = {}
    if key:
        parts["area_api"] = fetch_area(client, key, source, start, end, today, out_dir / "area")
    parts["snapshots"] = load_snapshots(source, snap_dir)
    parts["live_7d"] = fetch_live_7d(client, source)

    frames = [clip_season(df, year) for df in parts.values() if not df.empty]
    merged = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=sorted(REQUIRED))
    df = finish(merged, source)
    path = out_path(source, year, out_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path, {name: len(frame) for name, frame in parts.items()}


def run(client: httpx.Client, years: tuple[int, ...], today: date, force: bool = False) -> list[dict]:
    """Fetch every requested season. Returns one summary row per output file."""
    rows = []
    for year in years:
        if year in config.HIST_YEARS:
            for source in config.FIRMS_YEARLY_PRODUCTS:
                path = fetch_yearly(client, source, year, force=force)
                rows.append(summary_row(path, source, year, "yearly archive"))
        elif year == config.LIVE_YEAR:
            if not config.FIRMS_MAP_KEY:
                print("[fetch] FIRMS_MAP_KEY not set: live season uses collector snapshots and the 7-day file only")
            for source in config.FIRMS_AREA_PRODUCTS:
                path, inputs = build_live_season(client, source, year, config.FIRMS_MAP_KEY, today)
                note = ", ".join(f"{k} {v}" for k, v in inputs.items())
                rows.append(summary_row(path, source, year, note))
        else:
            print(f"[fetch] FIRMS: no source configured for {year}, skipping")
    return rows


def summary_row(path: Path, source: str, year: int, note: str) -> dict:
    df = pd.read_parquet(path, columns=["acq_date"])
    first, last = (df["acq_date"].min(), df["acq_date"].max()) if len(df) else ("-", "-")
    return {
        "dataset": f"firms {source}",
        "season": year,
        "rows": len(df),
        "first": first,
        "last": last,
        "note": note,
        "file": path.name,
    }
