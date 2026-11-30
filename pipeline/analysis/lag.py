"""Lagged relationship between upwind fires and Delhi PM2.5.

Series (hourly, UTC, per season 1 Oct - 30 Nov):
  ufi_arrival   UFI: FRP of seeds whose trajectories reach Delhi, at arrival hour
  frp_bound     the same seeds' FRP at the hour they burned (release hour)
  frp_all       FRP of all primary-series fires at the hour they burned (no transport)
  pm25          station 8118; CAMS PM2.5 at Delhi is the gridded check

Fire series are log(1 + FRP) because FRP is heavy-tailed and mostly zero.
Each series has its diurnal cycle removed (the season's mean for each hour of
the day is subtracted). A robustness variant also removes a 15-day centred
running mean, so the slow rise of both fires and PM2.5 through the season
cannot drive the correlation on its own.

Cross-correlation r(k) = corr(fire(t), PM2.5(t + k)) for k = 0..96 h, pooling
pairs from all seasons without crossing season boundaries. Uncertainty: moving
block bootstrap over hours (48 h blocks, within seasons, 500 resamples), giving
a 95% interval for r(k) and for the lag of the peak.
Stratified versions split the pairs by terciles of wind speed (100 m) and of
boundary layer height at Delhi at time t.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pipeline import config

BLOCK_H = 48
N_BOOT = 500
TREND_DAYS = 15


def season_hours(season: int) -> pd.DatetimeIndex:
    start, end = config.season_bounds(season)
    return pd.date_range(pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC") + pd.Timedelta(hours=23), freq="h")


def hourly(values: pd.Series, season: int) -> pd.Series:
    """Values indexed by UTC hour, reindexed to the season (gaps NaN)."""
    s = values.copy()
    s.index = pd.DatetimeIndex(s.index).tz_convert("UTC")
    return s.groupby(level=0).mean().reindex(season_hours(season))


def anomalies(s: pd.Series, detrend: bool = False) -> pd.Series:
    out = s - s.groupby(s.index.hour).transform("mean")
    if detrend:
        out = out - out.rolling(TREND_DAYS * 24, center=True, min_periods=24 * 3).mean()
    return out


def lagged_matrix(x_by_season: list[np.ndarray], y_by_season: list[np.ndarray], max_lag: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Stack seasons: x (N,), Y (N, max_lag + 1) with Y[i, k] = y[i + k] in the same season, and season ids."""
    xs, ys, ids = [], [], []
    for sid, (x, y) in enumerate(zip(x_by_season, y_by_season)):
        n = len(x)
        Y = np.full((n, max_lag + 1), np.nan)
        for k in range(max_lag + 1):
            Y[: n - k, k] = y[k:]
        xs.append(x)
        ys.append(Y)
        ids.append(np.full(n, sid))
    return np.concatenate(xs), np.vstack(ys), np.concatenate(ids)


def corr_columns(x: np.ndarray, Y: np.ndarray) -> np.ndarray:
    """Pearson r between x and each column of Y over rows where both are present."""
    X = np.broadcast_to(x[:, None], Y.shape)
    ok = ~np.isnan(X) & ~np.isnan(Y)
    n = ok.sum(axis=0)
    xm = np.where(ok, X, 0).sum(axis=0) / n
    ym = np.where(ok, Y, 0).sum(axis=0) / n
    dx = np.where(ok, X - xm, 0)
    dy = np.where(ok, Y - ym, 0)
    return (dx * dy).sum(axis=0) / np.sqrt((dx**2).sum(axis=0) * (dy**2).sum(axis=0))


def block_indices(season_ids: np.ndarray, rng: np.random.Generator, block: int = BLOCK_H) -> np.ndarray:
    """Moving-block bootstrap row indices, resampled within each season."""
    out = []
    for sid in np.unique(season_ids):
        rows = np.flatnonzero(season_ids == sid)
        n = len(rows)
        starts = rng.integers(0, n - block + 1, size=int(np.ceil(n / block)))
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n]
        out.append(rows[idx])
    return np.concatenate(out)


def ccf_with_ci(x: np.ndarray, Y: np.ndarray, season_ids: np.ndarray, n_boot: int = N_BOOT, seed: int = config.RANDOM_SEED) -> dict:
    r = corr_columns(x, Y)
    rng = np.random.default_rng(seed)
    boot = np.empty((n_boot, Y.shape[1]))
    for b in range(n_boot):
        idx = block_indices(season_ids, rng)
        boot[b] = corr_columns(x[idx], Y[idx])
    peaks = np.nanargmax(boot, axis=1)
    return {
        "r": r,
        "lo": np.nanpercentile(boot, 2.5, axis=0),
        "hi": np.nanpercentile(boot, 97.5, axis=0),
        "peak_lag": int(np.nanargmax(r)),
        "peak_r": float(np.nanmax(r)),
        "peak_lag_ci": (int(np.percentile(peaks, 2.5)), int(np.percentile(peaks, 97.5))),
        "n_pairs": int((~np.isnan(x) & ~np.isnan(Y[:, 0])).sum()),
    }


def terciles(values: np.ndarray) -> np.ndarray:
    """0, 1, 2 for low, middle, high thirds; -1 where missing."""
    q = np.nanpercentile(values, [100 / 3, 200 / 3])
    out = np.digitize(values, q)
    return np.where(np.isnan(values), -1, out)


def season_series(season: int, ufi: pd.DataFrame, hits: pd.DataFrame, fires: pd.DataFrame,
                  pm: pd.DataFrame, cams: pd.DataFrame, met: pd.DataFrame) -> pd.DataFrame:
    """Hourly UTC frame for one season with the fire, PM2.5 and met series."""
    u = ufi[ufi["season"] == season].set_index("hour_utc")["ufi"]
    h = hits[(hits["season"] == season) & hits["hit"]]
    bound = h.groupby(h["release_utc"].dt.floor("h"))["frp_sum"].sum()
    f = fires[fires["season"] == season]
    allf = f.groupby(f["acq_datetime"].dt.floor("h"))["frp"].sum()
    idx = season_hours(season)
    out = pd.DataFrame(index=idx)
    for name, s in (("ufi_arrival", u), ("frp_bound", bound), ("frp_all", allf)):
        s.index = pd.DatetimeIndex(s.index).tz_convert("UTC")
        out[name] = np.log1p(s.reindex(idx, fill_value=0.0).fillna(0.0))
    p = pm[pm["season"] == season].set_index("hour_end")["pm25"]
    out["pm25"] = hourly(p, season)
    c = cams[cams["season"] == season].set_index("time")["pm2_5"]
    out["cams_pm25"] = hourly(c, season)
    m = met[met["season"] == season].set_index("time")
    out["wind_speed"] = hourly(np.hypot(m["u100"], m["v100"]), season)
    out["blh"] = hourly(m["boundary_layer_height"], season)
    return out


FIRE_SERIES = ("ufi_arrival", "frp_bound", "frp_all")
PM_SERIES = ("pm25", "cams_pm25")


def lag_tables(frames: dict[int, pd.DataFrame], max_lag: int = config.LAG_MAX_H, n_boot: int = N_BOOT) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Cross-correlation curves (long table) and a summary row per variant."""
    curves, summary = [], []
    variants = []
    for detrend in (False, True):
        for fire in FIRE_SERIES:
            for target in PM_SERIES:
                variants.append((fire, target, detrend, "all"))
        for strat in ("wind_speed", "blh"):
            variants.append(("ufi_arrival", "pm25", detrend, strat))
    for fire, target, detrend, strat in variants:
        xs = [anomalies(f[fire], detrend).to_numpy() for f in frames.values()]
        ys = [anomalies(f[target], detrend).to_numpy() for f in frames.values()]
        x, Y, sid = lagged_matrix(xs, ys, max_lag)
        groups = {"all": np.ones(len(x), bool)}
        if strat != "all":
            t = terciles(np.concatenate([f[strat].to_numpy() for f in frames.values()]))
            groups = {name: t == k for k, name in enumerate(("low", "mid", "high"))}
        for gname, mask in groups.items():
            res = ccf_with_ci(np.where(mask, x, np.nan), Y, sid, n_boot=n_boot)
            key = {"fire": fire, "target": target, "detrended": detrend, "stratum": strat, "group": gname}
            curves.append(pd.DataFrame({**key, "lag_h": np.arange(max_lag + 1), "r": res["r"], "lo": res["lo"], "hi": res["hi"]}))
            summary.append({**key, "peak_lag_h": res["peak_lag"], "peak_r": round(res["peak_r"], 3),
                            "peak_lag_lo": res["peak_lag_ci"][0], "peak_lag_hi": res["peak_lag_ci"][1],
                            "r_lag0": round(float(res["r"][0]), 3), "n_pairs": res["n_pairs"]})
    curves = pd.concat(curves, ignore_index=True)
    curves[["r", "lo", "hi"]] = curves[["r", "lo", "hi"]].round(4)
    return curves, pd.DataFrame(summary)
