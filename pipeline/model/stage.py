"""Model stage steps; see the package docstring for the outputs."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.analysis import common
from pipeline.model import evaluate, features, lstm, shap_report, train

OUT = config.PROCESSED_DIR / "model"


def load_inputs(years: tuple[int, ...]) -> tuple:
    hits = pd.read_parquet(config.ANALYSIS_DIR / "seed_hits.parquet")
    fires = common.load_fires(years)
    pm = common.read_table("SELECT season, hour_end, pm25 FROM pm25_delhi")
    met = common.read_table("SELECT * EXCLUDE (geom) FROM meteo WHERE point = 'delhi'")
    cams = common.read_table("SELECT season, time, pm2_5 FROM cams WHERE point = 'delhi'")
    return pm, met, hits, fires, cams


def run(years: tuple[int, ...]) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    pm, met, hits, fires, cams = load_inputs(years)
    feats = features.build(years, pm, met, hits, fires)
    feats.to_parquet(OUT / "features.parquet", index=False)
    models, cv = train.train_all(feats)
    cv.to_csv(OUT / "cv.csv", index=False)

    preds = feats[["season", "issue_utc", "y_24", "y_48", "persistence"]].copy()
    for (name, h), (model, mode) in models.items():
        preds[f"xgb_{name}_{h}"] = train.predict(model, feats, features.FEATURE_SETS[name](h), mode)
    for h in features.HORIZONS:
        preds[f"cams_raw_{h}"], preds[f"cams_corrected_{h}"] = evaluate.cams_reference(cams, feats, h)
    if lstm.available():
        hours = features.build(years, pm, met, hits, fires, all_hours=True)
        preds = preds.merge(lstm.fit_predict(hours), on=["season", "issue_utc"], how="left")
    else:
        print("[model] torch not installed, LSTM skipped (pip install -r requirements-lstm.txt)")
    preds.to_parquet(OUT / "predictions.parquet", index=False)

    test = preds[preds["season"] == config.TEST_YEAR].reset_index(drop=True)
    tables, gains, shap_tables = [], [], []
    for h in features.HORIZONS:
        cols = {"persistence": "persistence", "xgb_met": f"xgb_met_{h}", "xgb_met_fire": f"xgb_met_fire_{h}",
                "lstm": f"lstm_{h}", "cams_raw": f"cams_raw_{h}", "cams_corrected": f"cams_corrected_{h}"}
        ufi_next = feats.loc[feats["season"] == config.TEST_YEAR, f"ufi_next{h}"].to_numpy()
        smoky = ufi_next > np.quantile(ufi_next, 2 / 3)
        table, gain = evaluate.score_table(test, {k: test[v].to_numpy() for k, v in cols.items() if v in test}, h, smoky)
        tables.append(table)
        gains.append(gain)
        X = feats.loc[feats["season"] == config.TEST_YEAR, features.FEATURE_SETS["met_fire"](h)]
        values = shap_report.explain(models[("met_fire", h)][0], X)
        shap_tables.append(shap_report.importance(values, list(X.columns)).assign(horizon_h=h))
        shap_report.plots(values, X, h)
    metrics = pd.concat(tables, ignore_index=True)
    metrics.to_csv(OUT / "metrics.csv", index=False)
    categories = write_categories(test)
    shap_imp = pd.concat(shap_tables, ignore_index=True)
    shap_imp.to_csv(OUT / "shap_importance.csv", index=False)
    for g in gains:
        print(f"[model] {g['horizon_h']} h: fire features cut RMSE by {g['gain_pct']}% (95% CI {g['lo_pct']} to {g['hi_pct']}%); "
              f"smoky hours {g['smoky_gain_pct']}% ({g['smoky_lo_pct']} to {g['smoky_hi_pct']}%)")
    print(metrics.to_string(index=False))
    summary = {
        "train_seasons": list(config.TRAIN_YEARS), "test_season": config.TEST_YEAR,
        "metrics": metrics.to_dict(orient="records"), "skill_gain": gains,
        "categories": categories.to_dict(orient="records"),
        "shap_top": shap_imp.groupby("horizon_h").head(10).to_dict(orient="records"),
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    return summary


def write_categories(test: pd.DataFrame) -> pd.DataFrame:
    """AQI-band scores per model (categories.csv) and confusion matrices (confusion_<h>.csv)."""
    rows = []
    for h in features.HORIZONS:
        cols = {"persistence": "persistence", "xgb_met": f"xgb_met_{h}", "xgb_met_fire": f"xgb_met_fire_{h}",
                "lstm": f"lstm_{h}", "cams_raw": f"cams_raw_{h}", "cams_corrected": f"cams_corrected_{h}"}
        cols = {k: v for k, v in cols.items() if v in test}
        ok = test[[f"y_{h}", *cols.values()]].notna().all(axis=1).to_numpy()
        y = test[f"y_{h}"].to_numpy()[ok]
        for name, col in cols.items():
            p = test[col].to_numpy()[ok]
            rows.append({"model": name, "horizon_h": h, **evaluate.category_scores(y, p)})
            if name == "xgb_met_fire":
                m = pd.DataFrame(evaluate.confusion(y, p), index=evaluate.AQI_NAMES, columns=evaluate.AQI_NAMES)
                m.rename_axis("observed").to_csv(OUT / f"confusion_{h}.csv")
    table = pd.DataFrame(rows)
    table.to_csv(OUT / "categories.csv", index=False)
    return table


if __name__ == "__main__":
    # Rescore saved predictions without retraining:  python -m pipeline.model.stage
    preds = pd.read_parquet(OUT / "predictions.parquet")
    print(write_categories(preds[preds["season"] == config.TEST_YEAR].reset_index(drop=True)).to_string(index=False))
