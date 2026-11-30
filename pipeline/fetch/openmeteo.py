"""Multi-point hourly requests to Open-Meteo (weather archive and air quality).

Open-Meteo accepts comma-separated latitude/longitude lists and answers with one
JSON object per point. The points are sent in batches and the answers flattened
into one long table: one row per point and UTC hour. Rows keep the requested
node coordinates (`lat`, `lon`) so they join cleanly with our grid; the model
cell actually used is kept as `model_lat`, `model_lon`.
"""

from __future__ import annotations

from datetime import date, timedelta

import httpx
import pandas as pd

from pipeline import config
from pipeline.fetch.http import get_with_retries


def study_points() -> pd.DataFrame:
    """The 13x13 wind grid plus the Delhi reference point."""
    grid = pd.DataFrame(config.wind_grid_points(), columns=["lat", "lon"])
    grid["point"] = "grid"
    delhi = pd.DataFrame({"lat": [config.DELHI_LAT], "lon": [config.DELHI_LON], "point": ["delhi"]})
    return pd.concat([grid, delhi], ignore_index=True)


def season_window(year: int, today: date, margin: int = config.SEASON_MARGIN_DAYS) -> tuple[date, date]:
    start, end = config.season_bounds(year)
    return start - timedelta(days=margin), min(end + timedelta(days=margin), today)


def to_frame(payload: list[dict] | dict, points: pd.DataFrame, variables: tuple[str, ...]) -> pd.DataFrame:
    answers = payload if isinstance(payload, list) else [payload]
    if len(answers) != len(points):
        raise ValueError(f"Open-Meteo answered {len(answers)} points for {len(points)} requested")
    frames = []
    for answer, (_, node) in zip(answers, points.iterrows()):
        hourly = answer["hourly"]
        df = pd.DataFrame({var: hourly.get(var) for var in variables})
        df.insert(0, "time", pd.to_datetime(hourly["time"], utc=True))
        df["lat"], df["lon"], df["point"] = node["lat"], node["lon"], node["point"]
        df["model_lat"], df["model_lon"] = answer["latitude"], answer["longitude"]
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def fetch_points(
    client: httpx.Client,
    url: str,
    points: pd.DataFrame,
    start: date,
    end: date,
    variables: tuple[str, ...],
    extra: dict | None = None,
    batch: int = config.OPEN_METEO_BATCH,
) -> pd.DataFrame:
    frames = []
    for i in range(0, len(points), batch):
        chunk = points.iloc[i : i + batch]
        params = {
            "latitude": ",".join(f"{v:g}" for v in chunk["lat"]),
            "longitude": ",".join(f"{v:g}" for v in chunk["lon"]),
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "hourly": ",".join(variables),
            "timezone": "GMT",
            **(extra or {}),
        }
        payload = get_with_retries(client, url, params=params).json()
        if isinstance(payload, dict) and payload.get("error"):
            raise RuntimeError(f"Open-Meteo: {payload.get('reason')}")
        frames.append(to_frame(payload, chunk, variables))
    return pd.concat(frames, ignore_index=True)
