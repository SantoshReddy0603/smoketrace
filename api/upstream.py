"""Live upstream feeds, each returned as a tidy table.

  fires        FIRMS 7-day files (NOAA-20, NOAA-21, MODIS), filtered by the build-stage
               rules: confidence, the fire mask (study states and cropland), then
               same-overpass duplicates
  meteo        Open-Meteo forecast for the 13 x 13 wind grid and Delhi, from 5 days
               back to 2 days ahead (the past days drive the trajectories of fires
               already burning, the future ones the forecast)
  cams         CAMS PM2.5 forecast at Delhi (Open-Meteo air quality)
  delhi_pm     hourly PM2.5 at station 8118 from the OpenAQ v3 API (needs OPENAQ_API_KEY)
  stations     latest PM2.5 at each Delhi-NCR station: the CPCB real-time feed via
               data.gov.in when DATA_GOV_IN_KEY is set, otherwise the same network
               through OpenAQ v3 (one /latest call for each of the 50 most recently
               updated stations)

The parsing is shared with the pipeline and the collectors, so live values are
read exactly like the historical ones.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

from collectors import cpcb_hourly
from pipeline import config
from pipeline.fetch import firms, meteo, stations
from pipeline.fetch.http import get_with_retries
from pipeline.fetch.openmeteo import fetch_points, study_points
from pipeline.process.fire_rules import add_utm, confidence_ok, drop_overpass_duplicates

MASK_PATH = Path(__file__).resolve().parent / "data" / "fire_mask.npz"
LIVE_SOURCES = ("noaa20", "noaa21", "modis")
PRIMARY_SOURCE = "noaa20"  # the 2026 series the model features use
PAST_DAYS = 5
AHEAD_DAYS = 2
PM_HISTORY_H = 96
STATION_MAX_AGE_H = 6  # OpenAQ receives the CPCB hours about 3 h late
MAX_OPENAQ_STATIONS = 50  # one call each; stays inside the 60 requests a minute budget


class MissingKey(RuntimeError):
    """An upstream needs a key that is not set in the environment."""


class FireMask:
    """The 0.005 degree study-area and cropland raster written by pipeline.export.live_mask."""

    def __init__(self, path: Path = MASK_PATH):
        z = np.load(path)
        rows, cols = (int(v) for v in z["shape"])
        self.mask = np.unpackbits(z["bits"])[: rows * cols].reshape(rows, cols).astype(bool)
        self.west, self.north, self.step = float(z["west"]), float(z["north"]), float(z["step"])

    def keep(self, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
        r = np.floor((self.north - lat) / self.step).astype(int)
        c = np.floor((lon - self.west) / self.step).astype(int)
        inside = (r >= 0) & (r < self.mask.shape[0]) & (c >= 0) & (c < self.mask.shape[1])
        out = np.zeros(len(lon), dtype=bool)
        out[inside] = self.mask[r[inside], c[inside]]
        return out


def clean_live_fires(raw: dict[str, pd.DataFrame], mask: FireMask) -> pd.DataFrame:
    frames = [firms.finish(df, source) for source, df in raw.items() if not df.empty]
    if not frames:
        return pd.DataFrame(columns=["source", "acq_datetime", "lon", "lat", "frp", "x_utm", "y_utm", "primary"])
    df = pd.concat(frames, ignore_index=True)
    df = df.rename(columns={"latitude": "lat", "longitude": "lon"})
    df = df[confidence_ok(df)]
    df = df[mask.keep(df["lon"].to_numpy(), df["lat"].to_numpy())]
    df = add_utm(df)
    df["frp"] = pd.to_numeric(df["frp"], errors="coerce").fillna(0.0)
    df = drop_overpass_duplicates(df)
    df["primary"] = df["source"].eq(PRIMARY_SOURCE)
    cols = ["source", "acq_datetime", "lon", "lat", "frp", "daynight", "x_utm", "y_utm", "primary"]
    return df[cols].sort_values("acq_datetime").reset_index(drop=True)


def fires(client: httpx.Client, mask: FireMask) -> pd.DataFrame:
    return clean_live_fires({s: firms.fetch_live_7d(client, s) for s in LIVE_SOURCES}, mask)


def window(now: datetime) -> tuple:
    today = now.astimezone(timezone.utc).date()
    return today - timedelta(days=PAST_DAYS), today + timedelta(days=AHEAD_DAYS)


FORECAST_URLS = [config.OPEN_METEO_FORECAST, *config.OPEN_METEO_FORECAST_MIRRORS]


def met(client: httpx.Client, now: datetime) -> pd.DataFrame:
    """Wind grid forecast; on a 429 the same request goes to the next Open-Meteo host,
    and the host that answered is tried first next time."""
    start, end = window(now)
    for url in list(FORECAST_URLS):
        try:
            df = fetch_points(client, url, study_points(), start, end, config.METEO_VARS,
                              extra={"wind_speed_unit": "ms"})
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 429 or url == FORECAST_URLS[-1]:
                raise
            continue
        FORECAST_URLS.remove(url)
        FORECAST_URLS.insert(0, url)
        return meteo.add_components(df)
    raise RuntimeError("unreachable")


def cams(client: httpx.Client, now: datetime) -> pd.DataFrame:
    start, end = window(now)
    delhi = study_points().query("point == 'delhi'")
    return fetch_points(client, config.OPEN_METEO_AIR, delhi, start, end, ("pm2_5",))[["time", "pm2_5"]]


def delhi_pm(client: httpx.Client, now: datetime, key: str = config.OPENAQ_API_KEY) -> pd.Series:
    """Hourly PM2.5 at 8118, stamped with the UTC hour each reading closes (as in the build stage)."""
    if not key:
        raise MissingKey("OPENAQ_API_KEY is not set")
    end = now.astimezone(timezone.utc)
    raw = stations.fetch_sensor_hours(client, key, config.OPENAQ_DELHI_SENSOR_ID, end - timedelta(hours=PM_HISTORY_H), end)
    raw = raw[(raw["value"] > 0) & (raw["value"] < 1000)]
    hour = raw["datetime_utc"].dt.ceil("h")
    return raw.groupby(hour)["value"].mean().round(1).rename("pm25").rename_axis("hour_end")


def ncr_stations(client: httpx.Client, now: datetime, key: str = config.DATA_GOV_IN_KEY,
                 openaq_key: str = config.OPENAQ_API_KEY) -> pd.DataFrame:
    """Latest PM2.5 at each station in the Delhi-NCR box."""
    if key:
        return ncr_pm(cpcb_hourly.to_frame(cpcb_hourly.fetch_records(client, key), now))
    if openaq_key:
        return openaq_ncr_pm(client, openaq_key, now)
    raise MissingKey("neither DATA_GOV_IN_KEY nor OPENAQ_API_KEY is set")


def openaq_ncr_pm(client: httpx.Client, key: str, now: datetime, max_age_h: int = STATION_MAX_AGE_H) -> pd.DataFrame:
    headers = {"X-API-Key": key}
    params = {"bbox": ",".join(str(v) for v in config.OPENAQ_PROBE_BBOX), "parameters_id": 2, "limit": 1000}
    locations = get_with_retries(client, f"{config.OPENAQ_API}/locations", params=params, headers=headers).json()["results"]
    cutoff = pd.Timestamp(now).tz_convert("UTC") - pd.Timedelta(hours=max_age_h)
    recent = [loc for loc in locations if (loc.get("datetimeLast") or {}).get("utc")
              and pd.Timestamp(loc["datetimeLast"]["utc"]) >= cutoff]
    recent.sort(key=lambda loc: loc["datetimeLast"]["utc"], reverse=True)
    rows = []
    for loc in recent[:MAX_OPENAQ_STATIONS]:
        pm_sensors = {s["id"] for s in loc.get("sensors", []) if s["parameter"]["name"] == "pm25"}
        response = get_with_retries(client, f"{config.OPENAQ_API}/locations/{loc['id']}/latest", headers=headers)
        stations.respect_rate_limit(response)
        for r in response.json().get("results", []):
            if r["sensorsId"] in pm_sensors:
                rows.append({
                    "station": loc["name"], "city": loc.get("locality") or "", "location_id": loc["id"],
                    "lat": r["coordinates"]["latitude"], "lon": r["coordinates"]["longitude"],
                    "avg_value": r["value"], "last_update_utc": pd.Timestamp(r["datetime"]["utc"]),
                })
    return openaq_rows_to_pm(pd.DataFrame(rows), cutoff)


def openaq_rows_to_pm(df: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    """One value per location: its newest PM2.5 reading, if recent and valid."""
    cols = ["station", "city", "lat", "lon", "pm25", "last_update_utc"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    df = df[(df["last_update_utc"] >= cutoff) & (df["avg_value"] > 0) & (df["avg_value"] < 1000)]
    df = df.sort_values("last_update_utc").groupby("location_id").tail(1)
    out = df.rename(columns={"avg_value": "pm25"})
    return out[cols].sort_values("station").reset_index(drop=True)


def ncr_pm(df: pd.DataFrame, max_age_h: int = cpcb_hourly.STALE_AFTER_H) -> pd.DataFrame:
    min_lon, min_lat, max_lon, max_lat = config.OPENAQ_PROBE_BBOX
    df = df[(df["pollutant_id"] == "PM2.5") & df["avg_value"].notna()]
    df = df[df["longitude"].between(min_lon, max_lon) & df["latitude"].between(min_lat, max_lat)]
    if df.empty:
        return df
    # stations that stopped reporting keep their last value in the feed; drop them
    df = df[df["last_update_utc"] >= df["last_update_utc"].max() - pd.Timedelta(hours=max_age_h)]
    out = df.rename(columns={"latitude": "lat", "longitude": "lon", "avg_value": "pm25"})
    return out[["station", "city", "lat", "lon", "pm25", "last_update_utc"]].reset_index(drop=True)
