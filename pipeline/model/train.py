"""XGBoost forecasts trained on 2023 + 2024, with time-ordered cross-validation.

Hyperparameters are chosen on the training seasons only: the training rows, in
time order, are cut into five blocks; fold k trains on blocks before k and is
scored on block k, with the 48 h before block k left out so no target window
overlaps the validation block. The grid point with the lowest mean RMSE is
refitted on all training rows.

Two target forms are compared in the same CV, both scored in ug/m3:
  level      the model predicts y directly
  log_ratio  the model predicts log(y / persistence), and the forecast is
             persistence * exp(prediction): it learns the change from the last
             24 h mean, which carries over between cleaner and dirtier seasons
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from pipeline import config
from pipeline.model import features

GRID = {"max_depth": (3, 5), "n_estimators": (200, 400, 800)}
TARGET_MODES = ("level", "log_ratio")
FIXED = {"learning_rate": 0.03, "subsample": 0.8, "colsample_bytree": 0.8, "min_child_weight": 5,
         "objective": "reg:squarederror", "n_jobs": 4, "random_state": config.RANDOM_SEED}
N_BLOCKS = 5
GAP_H = 48


def time_folds(times: pd.Series, n_blocks: int = N_BLOCKS, gap_h: int = GAP_H) -> list[tuple[np.ndarray, np.ndarray]]:
    order = np.argsort(times.to_numpy())
    blocks = np.array_split(order, n_blocks)
    folds = []
    for k in range(1, n_blocks):
        val = blocks[k]
        cut = times.iloc[val].min() - pd.Timedelta(hours=gap_h)
        train = np.concatenate(blocks[:k])
        train = train[(times.iloc[train] < cut).to_numpy()]
        folds.append((train, val))
    return folds


def rmse(y: np.ndarray, p: np.ndarray) -> float:
    return float(np.sqrt(np.mean((y - p) ** 2)))


def fit(X: pd.DataFrame, y: pd.Series, params: dict) -> xgb.XGBRegressor:
    model = xgb.XGBRegressor(**FIXED, **params)
    model.fit(X, y)
    return model


def encode(rows: pd.DataFrame, target: str, mode: str) -> pd.Series:
    y = rows[target]
    return y if mode == "level" else np.log(y) - np.log(rows["persistence"])


def decode(pred: np.ndarray, rows: pd.DataFrame, mode: str) -> np.ndarray:
    return pred if mode == "level" else rows["persistence"].to_numpy() * np.exp(pred)


def tune(train: pd.DataFrame, cols: list[str], target: str) -> tuple[dict, pd.DataFrame]:
    rows = []
    folds = time_folds(train["issue_utc"])
    for mode, depth, trees in itertools.product(TARGET_MODES, GRID["max_depth"], GRID["n_estimators"]):
        params = {"max_depth": depth, "n_estimators": trees}
        z = encode(train, target, mode)
        scores = []
        for tr, va in folds:
            model = fit(train[cols].iloc[tr], z.iloc[tr], params)
            pred = decode(model.predict(train[cols].iloc[va]), train.iloc[va], mode)
            scores.append(rmse(train[target].iloc[va].to_numpy(), pred))
        rows.append({"target_mode": mode, **params, "cv_rmse": round(float(np.mean(scores)), 2)})
    cv = pd.DataFrame(rows)
    top = cv.loc[cv["cv_rmse"].idxmin()]
    best = {"target_mode": top["target_mode"], **{k: int(top[k]) for k in GRID}}
    return best, cv


def predict(model: xgb.XGBRegressor, rows: pd.DataFrame, cols: list[str], mode: str) -> np.ndarray:
    return decode(model.predict(rows[cols]), rows, mode)


def train_all(feats: pd.DataFrame, out_dir: Path = config.MODELS_DIR) -> tuple[dict, pd.DataFrame]:
    """Fit met-only and met+fire models for both horizons; save boosters and feature lists."""
    train = feats[feats["season"].isin(config.TRAIN_YEARS)]
    models, cv_tables = {}, []
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = {}
    for h in features.HORIZONS:
        target = f"y_{h}"
        rows = train.dropna(subset=[target, "persistence"]).reset_index(drop=True)
        for name, cols_of in features.FEATURE_SETS.items():
            cols = cols_of(h)
            best, cv = tune(rows, cols, target)
            cv_tables.append(cv.assign(model=name, horizon=h))
            params = {k: best[k] for k in GRID}
            model = fit(rows[cols], encode(rows, target, best["target_mode"]), params)
            models[(name, h)] = (model, best["target_mode"])
            key = f"xgb_{name}_{h}h"
            model.save_model(out_dir / f"{key}.json")
            meta[key] = {"features": cols, "params": best, "train_rows": len(rows), "train_seasons": list(config.TRAIN_YEARS)}
            print(f"[model] {key}: {best['target_mode']}, depth {best['max_depth']}, {best['n_estimators']} trees, "
                  f"CV RMSE {cv['cv_rmse'].min()}")
    (out_dir / "models.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return models, pd.concat(cv_tables, ignore_index=True)
