"""CAMS global PM2.5, aerosol optical depth and dust on the wind grid and at Delhi.

Source: Open-Meteo air-quality API (Copernicus CAMS global, about 0.4 degrees).
CAMS is the gridded check on the station data and the external forecast
reference in the model comparison.

Output: data/raw/cams/cams_<year>.parquet, one row per point and UTC hour.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import pandas as pd

from pipeline import config
from pipeline.fetch.openmeteo import fetch_points, season_window, study_points

OUT_DIR = config.RAW_DIR / "cams"


def fetch_season(
    client: httpx.Client, year: int, today: date, out_dir: Path = OUT_DIR, force: bool = False
) -> Path:
    path = out_dir / f"cams_{year}.parquet"
    if path.exists() and not force and year != config.LIVE_YEAR:
        return path
    start, end = season_window(year, today)
    df = fetch_points(client, config.OPEN_METEO_AIR, study_points(), start, end, config.CAMS_VARS)
    df = df.sort_values(["point", "lat", "lon", "time"]).reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path


def run(client: httpx.Client, years: tuple[int, ...], today: date) -> list[dict]:
    rows = []
    for year in years:
        path = fetch_season(client, year, today)
        df = pd.read_parquet(path)
        delhi = df[df["point"] == "delhi"]
        rows.append(
            {
                "dataset": "cams grid + delhi",
                "season": year,
                "rows": len(df),
                "first": str(df["time"].min())[:16],
                "last": str(df["time"].max())[:16],
                "note": f"Delhi PM2.5 mean {delhi['pm2_5'].mean():.0f} ug/m3, "
                f"{df['pm2_5'].isna().mean():.1%} missing",
                "file": path.name,
            }
        )
    return rows
