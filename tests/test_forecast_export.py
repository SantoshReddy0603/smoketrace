import json

import numpy as np
import pandas as pd

from pipeline.export import forecast


def model_outputs(src):
    src.mkdir()
    issue = pd.date_range("2025-10-01", periods=3, freq="h", tz="UTC").append(pd.DatetimeIndex([pd.Timestamp("2024-10-05", tz="UTC")]))
    pred = pd.DataFrame({"season": [2025, 2025, 2025, 2024], "issue_utc": issue})
    for cols in forecast.SERIES.values():
        for c in cols:
            pred[c] = [100.04, np.nan, 120.0, 90.0]
    pred.to_parquet(src / "predictions.parquet")
    pd.DataFrame(
        {"model": ["persistence", "xgb_met_fire"], "horizon_h": [24, 24], "rmse": [42.16, 39.78], "mae": [30.4, 29.2],
         "r2": [0.71, 0.74], "bias": [-3.2, -5.1], "n": [1172, 1172]}
    ).to_csv(src / "metrics.csv", index=False)
    pd.DataFrame(
        {"feature": [f"f{i}" for i in range(20)], "mean_abs_shap": np.linspace(0.01, 0.2, 20), "horizon_h": 24}
    ).to_csv(src / "shap_importance.csv", index=False)
    (src / "summary.json").write_text(json.dumps({"train_seasons": [2023, 2024], "test_season": 2025, "skill_gain": [{"horizon_h": 24, "gain_pct": 3.7}]}))


def test_export_writes_test_season_only(tmp_path):
    model_outputs(tmp_path / "model")
    files = forecast.export(tmp_path / "web", tmp_path / "model")
    assert sorted(p.name for p in files) == ["metrics.json", "predictions_2025.json", "shap.json"]

    pred = json.loads((tmp_path / "web" / "forecast" / "predictions_2025.json").read_text())
    assert pred["columns"][:3] == ["hour", "y_24", "y_48"]
    assert [r[0] for r in pred["rows"]] == [0, 1, 2]
    assert pred["rows"][0][1] == 100.0
    assert pred["rows"][1][1] is None  # missing values stay null, not NaN

    shap = json.loads((tmp_path / "web" / "forecast" / "shap.json").read_text())
    assert len(shap["24"]) == forecast.SHAP_TOP
    assert shap["24"][0]["feature"] == "f19"

    scores = json.loads((tmp_path / "web" / "forecast" / "metrics.json").read_text())
    assert scores["test_season"] == 2025
    assert {m["model"] for m in scores["metrics"]} == {"persistence", "xgb_met_fire"}


def test_export_skips_without_model_outputs(tmp_path):
    assert forecast.export(tmp_path / "web", tmp_path / "missing") == []
