"""Feature builder for the 24 h and 48 h PM2.5 forecasts at Delhi (station 8118).

Issue time t is every UTC hour of the season. Targets:
  y_24  mean PM2.5 over (t, t+24]      (day 1)
  y_48  mean PM2.5 over (t+24, t+48]   (day 2)

Features known at t (only values at or before t, except the met forecast):
  PM2.5 now, lags 1-48 h, 24 h mean and 24 h change
  met now at Delhi: u/v 100 m, 10 m wind speed, BLH, T 2 m, RH; 24 h mean BLH
  met forecast: means over the target window and the window's minimum BLH.
    Historically these are the reanalysis values (a perfect forecast); live,
    the API fills them from the Open-Meteo forecast.
  calendar: hour of day (sin/cos), day of year
  fire (the met+fire model only):
    UFI arrived in the last 24/48 h
    UFI expected in the target window: FRP of seeds released at or before t
      whose 48 h trajectories reach Delhi inside the target window
    FRP in each Delhi distance ring and in the whole study area over the last 24 h
Fire values are log(1 + FRP).

The leakage test (tests/test_model.py) changes every PM2.5, fire and seed value
after a cut time and checks that no feature issued before the cut changes.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.analysis import buffers

HORIZONS = (24, 48)
PM_LAGS = (1, 2, 3, 6, 12, 24, 48)
MARGIN_DAYS = 3
MET_COLS = {"u100": "u100", "v100": "v100", "wind_speed_10m": "ws10", "boundary_layer_height": "blh",
            "temperature_2m": "t2m", "relative_humidity_2m": "rh"}


def hour_index(season: int) -> pd.DatetimeIndex:
    start, end = config.season_bounds(season)
    first = pd.Timestamp(start, tz="UTC") - pd.Timedelta(days=MARGIN_DAYS)
    last = pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=MARGIN_DAYS, hours=23)
    return pd.date_range(first, last, freq="h")


def issue_times(season: int) -> pd.DatetimeIndex:
    start, end = config.season_bounds(season)
    return pd.date_range(pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC") + pd.Timedelta(hours=23), freq="h")


def on_hours(s: pd.Series, idx: pd.DatetimeIndex, fill: float | None = None) -> pd.Series:
    """Hourly means (fill None) or hourly sums with gaps set to fill; stamps floored to the hour."""
    s = s.copy()
    s.index = pd.DatetimeIndex(s.index).tz_convert("UTC").floor("h")
    s = s.groupby(level=0).mean() if fill is None else s.groupby(level=0).sum()
    return s.reindex(idx) if fill is None else s.reindex(idx, fill_value=fill).fillna(fill)


def window_mean(s: pd.Series, h: int, how: str = "mean") -> pd.Series:
    """Statistic over (t + h - 24, t + h], placed at t."""
    roll = s.rolling(24, min_periods=18)
    return getattr(roll, how)().shift(-h)


def expected_ufi(hits: pd.DataFrame, idx: pd.DatetimeIndex, h: int) -> pd.Series:
    """For each issue hour t: FRP of seeds released <= t arriving in (t + h - 24, t + h]."""
    acc = np.zeros(len(idx) + 1)
    hit = hits[hits["hit"]]
    t0 = idx[0]
    rel = ((hit["release_utc"] - t0) / pd.Timedelta(hours=1)).to_numpy()
    arr = ((hit["arrival_utc"] - t0) / pd.Timedelta(hours=1)).to_numpy()
    lo = np.maximum(np.ceil(rel), arr - h).astype(int)
    hi = (arr - h + 24).astype(int)
    for a, b, frp in zip(lo, hi, hit["frp_sum"].to_numpy()):
        a, b = max(a, 0), min(b, len(idx))
        if a < b:
            acc[a] += frp
            acc[b] -= frp
    return pd.Series(np.cumsum(acc)[:-1], index=idx)


def hourly_features(idx: pd.DatetimeIndex, pm: pd.Series, met: pd.DataFrame, hits: pd.DataFrame,
                    fires: pd.DataFrame) -> pd.DataFrame:
    """Features, targets and persistence for every hour of idx (UTC, hourly).
    The season tables use this, and so does the live API with the last days plus
    the met forecast, so live features are built exactly as in training."""
    p = on_hours(pm, idx)
    f = pd.DataFrame(index=idx)
    f["pm_now"] = p
    for k in PM_LAGS:
        f[f"pm_lag{k}"] = p.shift(k)
    f["pm_mean24"] = p.rolling(24, min_periods=18).mean()
    f["pm_change24"] = f["pm_mean24"] - f["pm_mean24"].shift(24)

    m = met.set_index("time")
    for src, name in MET_COLS.items():
        f[name] = on_hours(m[src], idx)
    f["blh_mean24"] = f["blh"].rolling(24, min_periods=18).mean()
    for h in HORIZONS:
        for name in ("u100", "v100", "ws10", "blh", "t2m", "rh"):
            f[f"{name}_fc{h}"] = window_mean(f[name], h)
        f[f"blh_min_fc{h}"] = window_mean(f["blh"], h, "min")
    f["hour_sin"] = np.sin(2 * np.pi * idx.hour / 24)
    f["hour_cos"] = np.cos(2 * np.pi * idx.hour / 24)
    f["doy"] = idx.day_of_year

    arrivals = on_hours(hits.loc[hits["hit"]].set_index("arrival_utc")["frp_sum"], idx, fill=0.0)
    f["ufi_past24"] = np.log1p(arrivals.rolling(24, min_periods=1).sum())
    f["ufi_past48"] = np.log1p(arrivals.rolling(48, min_periods=1).sum())
    for h in HORIZONS:
        f[f"ufi_next{h}"] = np.log1p(expected_ufi(hits, idx, h))
    dist = buffers.distance_to_delhi_km(fires["x_utm"], fires["y_utm"])
    ring = buffers.ring_of(dist)
    frp = fires.set_index("acq_datetime")["frp"]
    f["frp_all_24"] = np.log1p(on_hours(frp, idx, fill=0.0).rolling(24, min_periods=1).sum())
    for km in config.DELHI_RINGS_KM:
        sel = frp[(ring == km).to_numpy()]
        f[f"frp_ring{km}_24"] = np.log1p(on_hours(sel, idx, fill=0.0).rolling(24, min_periods=1).sum())

    for h in HORIZONS:
        f[f"y_{h}"] = window_mean(p, h)
    f["persistence"] = f["pm_mean24"]
    return f


def season_features(season: int, pm: pd.Series, met: pd.DataFrame, hits: pd.DataFrame, fires: pd.DataFrame,
                    all_hours: bool = False) -> pd.DataFrame:
    """One row per issue hour: features, targets and the persistence forecast.
    all_hours keeps the margin days around the season too (the LSTM needs the history)."""
    f = hourly_features(hour_index(season), pm, met, hits, fires)
    if not all_hours:
        f = f.loc[issue_times(season)]
    f.insert(0, "season", season)
    return f.rename_axis("issue_utc").reset_index()


def met_features(h: int) -> list[str]:
    base = ["pm_now", *[f"pm_lag{k}" for k in PM_LAGS], "pm_mean24", "pm_change24",
            "u100", "v100", "ws10", "blh", "t2m", "rh", "blh_mean24",
            *[f"{n}_fc{h}" for n in ("u100", "v100", "ws10", "blh", "t2m", "rh")], f"blh_min_fc{h}",
            "hour_sin", "hour_cos", "doy"]
    return base


def fire_features(h: int) -> list[str]:
    return ["ufi_past24", "ufi_past48", f"ufi_next{h}", "frp_all_24", *[f"frp_ring{km}_24" for km in config.DELHI_RINGS_KM]]


FEATURE_SETS = {"met": met_features, "met_fire": lambda h: met_features(h) + fire_features(h)}


def build(years: tuple[int, ...], pm: pd.DataFrame, met: pd.DataFrame, hits: pd.DataFrame, fires: pd.DataFrame,
          all_hours: bool = False) -> pd.DataFrame:
    """Features for all seasons. pm: season, hour_end, pm25; met: Delhi rows of the meteo table."""
    frames = []
    for s in years:
        frames.append(season_features(
            s,
            pm.loc[pm["season"] == s].set_index("hour_end")["pm25"],
            met[met["season"] == s],
            hits[hits["season"] == s],
            fires[fires["season"] == s],
            all_hours,
        ))
    return pd.concat(frames, ignore_index=True)
