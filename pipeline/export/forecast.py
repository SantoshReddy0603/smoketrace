"""Static files for the Forecast view: test-season predictions, scores and SHAP.

Reads the model stage outputs in data/processed/model/ and writes
web/public/data/forecast/. Predictions are kept for the test season only, as
compact columns + rows with one row per issue hour (hours from 1 Oct 00:00 UTC).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.export.web import write_json

SRC = config.PROCESSED_DIR / "model"
SHAP_TOP = 12

# Prediction columns shown on the chart, per horizon.
SERIES = {
    24: ["y_24", "persistence", "xgb_met_24", "xgb_met_fire_24", "lstm_24", "cams_corrected_24"],
    48: ["y_48", "persistence", "xgb_met_48", "xgb_met_fire_48", "lstm_48", "cams_corrected_48"],
}


def predictions(pred: pd.DataFrame, season: int) -> dict:
    p = pred[pred["season"] == season].sort_values("issue_utc")
    t0 = pd.Timestamp(f"{season}-10-01", tz="UTC")
    hours = ((p["issue_utc"] - t0) / pd.Timedelta(hours=1)).round().astype(int)
    cols = sorted({c for cs in SERIES.values() for c in cs}, key=lambda c: (c[0] != "y", c))
    values = p[cols].round(1).astype(object).where(p[cols].notna(), None)
    rows = [[int(h), *vals] for h, vals in zip(hours, values.itertuples(index=False, name=None))]
    return {"season": season, "t0": t0.isoformat(), "columns": ["hour", *cols], "rows": rows}


def shap_top(shap: pd.DataFrame, n: int = SHAP_TOP) -> dict:
    out = {}
    for h, g in shap.groupby("horizon_h"):
        g = g.sort_values("mean_abs_shap", ascending=False).head(n)
        out[str(int(h))] = [{"feature": f, "mean_abs_shap": round(float(v), 4)} for f, v in zip(g["feature"], g["mean_abs_shap"])]
    return out


def export(out_dir: Path = config.WEB_DATA_DIR, src: Path = SRC) -> list[Path]:
    if not (src / "summary.json").exists():
        return []
    dest = out_dir / "forecast"
    summary = json.loads((src / "summary.json").read_text())
    metrics = pd.read_csv(src / "metrics.csv")
    pred = pd.read_parquet(src / "predictions.parquet")
    shap = pd.read_csv(src / "shap_importance.csv")
    season = int(summary["test_season"])
    metrics = metrics.replace({np.nan: None})
    scores = {
        "train_seasons": summary["train_seasons"],
        "test_season": season,
        "metrics": metrics.to_dict("records"),
        "skill_gain": summary.get("skill_gain", []),
    }
    return [
        write_json(scores, dest / "metrics.json"),
        write_json(predictions(pred, season), dest / f"predictions_{season}.json"),
        write_json(shap_top(shap), dest / "shap.json"),
    ]
