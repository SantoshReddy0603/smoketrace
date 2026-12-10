"""Scores on the held-out 2025 season.

Every model is scored on the same issue hours (those where the target and every
model's forecast exist). Skill gain of fire information is
(RMSE_met - RMSE_met+fire) / RMSE_met, with a 95% interval from a moving-block
bootstrap of the paired errors (48 h blocks, 1000 resamples).

CAMS reference: the CAMS PM2.5 analysis at Delhi averaged over the target
window. It is an analysis, not an archived forecast, so it is an optimistic
reference. CAMS reads low at Delhi, so it is also shown after a linear bias
correction fitted on the training seasons.

Category scores: observed and forecast window means are put into the CPCB AQI
bands for 24 h PM2.5 (Good 0-30, Satisfactory 31-60, Moderate 61-90, Poor 91-120,
Very Poor 121-250, Severe above 250 ug/m3) and compared in a confusion matrix.
An alert is a forecast of Very Poor or worse (above 120); probability of
detection (POD), false alarm ratio (FAR) and critical success index (CSI) score it.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.analysis import lag

N_BOOT = 1000
AQI_EDGES = (30, 60, 90, 120, 250)
AQI_NAMES = ("Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe")
ALERT_CLASS = 4  # Very Poor or worse


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    err = p - y
    return {
        "rmse": round(float(np.sqrt(np.mean(err**2))), 2),
        "mae": round(float(np.mean(np.abs(err))), 2),
        "r2": round(float(1 - np.sum(err**2) / np.sum((y - y.mean()) ** 2)), 3),
        "bias": round(float(err.mean()), 2),
        "n": int(len(y)),
    }


def skill_gain(y: np.ndarray, base: np.ndarray, new: np.ndarray, n_boot: int = N_BOOT, seed: int = config.RANDOM_SEED) -> dict:
    e_base, e_new = (base - y) ** 2, (new - y) ** 2
    gain = 1 - np.sqrt(e_new.mean()) / np.sqrt(e_base.mean())
    rng = np.random.default_rng(seed)
    sid = np.zeros(len(y), dtype=int)
    boots = np.empty(n_boot)
    for b in range(n_boot):
        idx = lag.block_indices(sid, rng, block=48)
        boots[b] = 1 - np.sqrt(e_new[idx].mean()) / np.sqrt(e_base[idx].mean())
    return {"gain_pct": round(100 * gain, 1), "lo_pct": round(100 * float(np.percentile(boots, 2.5)), 1),
            "hi_pct": round(100 * float(np.percentile(boots, 97.5)), 1)}


def cams_reference(cams: pd.DataFrame, feats: pd.DataFrame, h: int) -> tuple[pd.Series, pd.Series]:
    """Raw and bias-corrected CAMS window means, aligned with the feature rows."""
    out_raw = pd.Series(np.nan, index=feats.index)
    for season, rows in feats.groupby("season"):
        c = cams[cams["season"] == season].set_index("time")["pm2_5"]
        c.index = pd.DatetimeIndex(c.index).tz_convert("UTC")
        c = c.groupby(level=0).mean().asfreq("h")
        w = c.rolling(24, min_periods=18).mean().shift(-h)
        out_raw.loc[rows.index] = w.reindex(pd.DatetimeIndex(rows["issue_utc"])).to_numpy()
    train = feats["season"].isin(config.TRAIN_YEARS) & out_raw.notna() & feats[f"y_{h}"].notna()
    slope, intercept = np.polyfit(out_raw[train], feats.loc[train, f"y_{h}"], 1)
    return out_raw, intercept + slope * out_raw


def score_table(test: pd.DataFrame, preds: dict[str, np.ndarray], h: int, smoky: np.ndarray | None = None) -> tuple[pd.DataFrame, dict]:
    """Scores on common hours; the skill gain also on `smoky` hours (expected UFI in its top third)."""
    y = test[f"y_{h}"].to_numpy()
    ok = ~np.isnan(y)
    for p in preds.values():
        ok &= ~np.isnan(p)
    rows = [{"model": name, "horizon_h": h, **metrics(y[ok], p[ok])} for name, p in preds.items()]
    gain = {"horizon_h": h, **skill_gain(y[ok], preds["xgb_met"][ok], preds["xgb_met_fire"][ok])}
    if smoky is not None:
        sel = ok & smoky
        g = skill_gain(y[sel], preds["xgb_met"][sel], preds["xgb_met_fire"][sel])
        gain.update({f"smoky_{k}": v for k, v in g.items()}, smoky_hours=int(sel.sum()))
    return pd.DataFrame(rows), gain


def aqi_class(x: np.ndarray) -> np.ndarray:
    """CPCB band index 0-5; a value on an upper edge stays in the lower band."""
    return np.digitize(x, AQI_EDGES, right=True)


def confusion(y: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Counts with observed band as rows and forecast band as columns."""
    m = np.zeros((len(AQI_NAMES), len(AQI_NAMES)), dtype=int)
    np.add.at(m, (aqi_class(y), aqi_class(p)), 1)
    return m


def category_scores(y: np.ndarray, p: np.ndarray) -> dict:
    m = confusion(y, p)
    obs, fc = aqi_class(y) >= ALERT_CLASS, aqi_class(p) >= ALERT_CLASS
    hits, misses, false = int((obs & fc).sum()), int((obs & ~fc).sum()), int((~obs & fc).sum())
    return {
        "accuracy": round(float(np.trace(m) / m.sum()), 3),
        "within_one": round(float(sum(m[i, j] for i in range(6) for j in range(6) if abs(i - j) <= 1) / m.sum()), 3),
        "pod": round(hits / max(hits + misses, 1), 3),
        "far": round(false / max(hits + false, 1), 3),
        "csi": round(hits / max(hits + misses + false, 1), 3),
        "n": int(m.sum()),
    }
