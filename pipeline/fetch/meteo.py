"""Hourly meteorology on the 0.5 degree wind grid and at Delhi, per season.

Source: Open-Meteo historical weather API (ERA5/ERA5T reanalysis, filled with
the operational forecast for the last few days). Wind speed is requested in m/s.

Wind is reported as speed and the direction it blows FROM (meteorological
convention), so the eastward (u) and northward (v) components are
    u = -speed * sin(direction),  v = -speed * cos(direction)
A westerly (from 270 degrees) gives u > 0: air moving east, towards Delhi from Punjab.

Output: data/raw/meteo/meteo_<year>.parquet, one row per point and UTC hour,
with the raw variables plus u10, v10, u100, v100 (m/s).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

from pipeline import config
from pipeline.fetch.openmeteo import fetch_points, season_window, study_points

OUT_DIR = config.RAW_DIR / "meteo"


def wind_components(speed: pd.Series, direction_deg: pd.Series) -> tuple[pd.Series, pd.Series]:
    rad = np.deg2rad(direction_deg)
    return -speed * np.sin(rad), -speed * np.cos(rad)


def add_components(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for level in ("10m", "100m"):
        u, v = wind_components(df[f"wind_speed_{level}"], df[f"wind_direction_{level}"])
        df[f"u{level[:-1]}"], df[f"v{level[:-1]}"] = u.round(3), v.round(3)
    return df


def fetch_season(
    client: httpx.Client, year: int, today: date, out_dir: Path = OUT_DIR, force: bool = False
) -> Path:
    path = out_dir / f"meteo_{year}.parquet"
    if path.exists() and not force and year != config.LIVE_YEAR:
        return path
    start, end = season_window(year, today)
    df = fetch_points(
        client,
        config.OPEN_METEO_ARCHIVE,
        study_points(),
        start,
        end,
        config.METEO_VARS,
        extra={"wind_speed_unit": "ms"},
    )
    df = add_components(df).sort_values(["point", "lat", "lon", "time"]).reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path


def run(client: httpx.Client, years: tuple[int, ...], today: date) -> list[dict]:
    rows = []
    for year in years:
        path = fetch_season(client, year, today)
        df = pd.read_parquet(path, columns=["time", "point", "boundary_layer_height"])
        rows.append(
            {
                "dataset": "meteo grid + delhi",
                "season": year,
                "rows": len(df),
                "first": str(df["time"].min())[:16],
                "last": str(df["time"].max())[:16],
                "note": f"{df.groupby('point').size().to_dict()} rows/point type, "
                f"{df['boundary_layer_height'].isna().mean():.1%} BLH missing",
                "file": path.name,
            }
        )
    return rows
