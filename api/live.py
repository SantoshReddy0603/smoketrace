"""Live smoke paths and the 24/48 h PM2.5 forecast, built from the cached feeds.

Seeds: the build stage releases smoke from DBSCAN clusters plus the remaining
fires grouped by 0.1 degree cell and overpass hour. DBSCAN needs scikit-learn,
which does not fit the API's memory budget, so live seeds group all fires by
cell and hour. Noise seeds are 85-96% of fires in the training seasons, so the
live Upwind Fire Index stays close to the one the model was trained on.

Forecast: features come from pipeline.model.features.hourly_features, the
same builder the training tables use, over the last 72 h and the next 48 h.
The met "forecast" features read the Open-Meteo forecast hours. The models
predict log(y / persistence), decoded as persistence * exp(prediction).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from pipeline import config
from pipeline.analysis import trajectories
from pipeline.model import features
from pipeline.process.grid import cell_index

MODELS_DIR = Path(__file__).resolve().parent / "models"
HISTORY_H = 72
STALE_PM_H = 12  # older last reading: the forecast is flagged stale


def live_seeds(fires: pd.DataFrame) -> pd.DataFrame:
    """One release point per 0.1 degree cell and overpass hour, at the FRP-weighted centre."""
    cols = ["seed_id", "release_utc", "n_fires", "frp_sum", "lon", "lat"]
    if fires.empty:
        return pd.DataFrame(columns=cols)
    df = fires.copy()
    df["cell_id"] = cell_index(df["lat"], df["lon"])
    df["release_utc"] = df["acq_datetime"].dt.floor("h")
    df["w"] = df["frp"].clip(lower=0.01)
    df["w_lon"], df["w_lat"] = df["lon"] * df["w"], df["lat"] * df["w"]
    g = df.groupby(["release_utc", "cell_id"]).agg(
        n_fires=("frp", "size"), frp_sum=("frp", "sum"), w=("w", "sum"), w_lon=("w_lon", "sum"), w_lat=("w_lat", "sum")
    ).reset_index()
    g["lon"], g["lat"] = (g["w_lon"] / g["w"]).round(5), (g["w_lat"] / g["w"]).round(5)
    g["frp_sum"] = g["frp_sum"].round(2)
    g["seed_id"] = [f"{t:%Y-%m-%dT%H}-c{c}" for t, c in zip(g["release_utc"], g["cell_id"])]
    return g[cols]


def smoke(fires: pd.DataFrame, met: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Forward 48 h trajectories of every live seed whose release hour the wind field covers."""
    field = trajectories.WindField.from_meteo(met)
    seeds = live_seeds(fires)
    if len(seeds):
        h = field.hours(seeds["release_utc"])
        seeds = seeds[(h >= 0) & (h <= field.u.shape[0] - 1)].reset_index(drop=True)
    if seeds.empty:
        empty = np.empty((config.TRAJ_HOURS + 1, 0))
        return seeds.assign(hit=False, hours_to_delhi=np.nan, arrival_utc=pd.NaT), empty, empty
    return trajectories.forward(seeds, field)


class Forecaster:
    """The saved XGBoost models (met and met+fire, 24 h and 48 h) and their feature lists."""

    def __init__(self, models_dir: Path = MODELS_DIR):
        meta = json.loads((models_dir / "models.json").read_text())
        self.meta = {}
        self.boosters = {}
        for name, info in meta.items():
            booster = xgb.Booster()
            booster.load_model(models_dir / f"{name}.json")
            self.boosters[name] = booster
            self.meta[name] = info

    def names(self) -> list[str]:
        return sorted(self.boosters)

    def predict(self, name: str, row: pd.DataFrame) -> float:
        info = self.meta[name]
        X = xgb.DMatrix(row[info["features"]].astype(float), feature_names=info["features"])
        pred = float(self.boosters[name].predict(X)[0])
        if info["params"].get("target_mode", "level") == "log_ratio":
            return float(row["persistence"].iloc[0] * np.exp(pred))
        return pred


def issue_time(now: pd.Timestamp, pm: pd.Series) -> pd.Timestamp:
    """The latest hour with both a PM2.5 reading and the current time behind it."""
    now_h = now.tz_convert("UTC").floor("h")
    return min(now_h, pm.index.max()) if len(pm) else now_h


def feature_row(issue: pd.Timestamp, pm: pd.Series, met: pd.DataFrame, hits: pd.DataFrame, fires: pd.DataFrame) -> pd.DataFrame:
    idx = pd.date_range(issue - pd.Timedelta(hours=HISTORY_H), issue + pd.Timedelta(hours=max(features.HORIZONS)), freq="h")
    delhi_met = met[met["point"] == "delhi"] if "point" in met else met
    f = features.hourly_features(idx, pm, delhi_met, hits, fires)
    return f.loc[[issue]]


def cams_window(cams: pd.DataFrame, issue: pd.Timestamp, h: int) -> float | None:
    """CAMS mean PM2.5 over the same target window (t + h - 24, t + h]."""
    s = cams.set_index("time")["pm2_5"]
    lo, hi = issue + pd.Timedelta(hours=h - 24), issue + pd.Timedelta(hours=h)
    w = s[(s.index > lo) & (s.index <= hi)]
    return round(float(w.mean()), 1) if len(w) >= 18 else None


def forecast(model: Forecaster, now: pd.Timestamp, pm: pd.Series, met: pd.DataFrame, hits: pd.DataFrame,
             fires: pd.DataFrame, cams: pd.DataFrame | None) -> dict:
    issue = issue_time(now, pm)
    row = feature_row(issue, pm, met, hits, fires)
    persistence = row["persistence"].iloc[0]
    age_h = (now.tz_convert("UTC") - pm.index.max()) / pd.Timedelta(hours=1) if len(pm) else None
    out = {
        "issue_utc": issue.isoformat(),
        "pm_now": None if pd.isna(row["pm_now"].iloc[0]) else round(float(row["pm_now"].iloc[0]), 1),
        "last_pm_utc": pm.index.max().isoformat() if len(pm) else None,
        "stale": age_h is None or age_h > STALE_PM_H,
        "horizons": [],
    }
    for h in features.HORIZONS:
        entry = {
            "hours": h,
            "window_utc": [(issue + pd.Timedelta(hours=h - 24)).isoformat(), (issue + pd.Timedelta(hours=h)).isoformat()],
            "persistence": None if pd.isna(persistence) else round(float(persistence), 1),
            "cams": cams_window(cams, issue, h) if cams is not None else None,
            "ufi_expected": round(float(np.expm1(row[f"ufi_next{h}"].iloc[0])), 1),
        }
        for kind in ("met", "met_fire"):
            name = f"xgb_{kind}_{h}h"
            ok = not pd.isna(persistence) and name in model.boosters
            entry[kind] = round(model.predict(name, row), 1) if ok else None
        out["horizons"].append(entry)
    return out
