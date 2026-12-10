"""Model stage: PM2.5 forecasts at Delhi 24 h and 48 h ahead.

Train on the 2023 and 2024 seasons, test on 2025. Outputs in data/processed/model/:
  features.parquet        feature table for every season (2026 used live and in the app)
  predictions.parquet     every model's forecast for every issue hour
  metrics.csv             RMSE, MAE, R2 and bias on 2025, per model and horizon
  categories.csv          CPCB AQI band accuracy and Very Poor+ alert scores on 2025
  confusion_<h>.csv       AQI band confusion matrix of the met+fire model on 2025
  cv.csv                  time-ordered CV scores of the XGBoost grid
  shap_importance.csv     mean |SHAP| of the met+fire models on 2025
  summary.json            the numbers quoted in the report and app
Saved boosters go to api/models/ for the forecast API; SHAP figures to docs/figures/.
"""

from __future__ import annotations


def run(years: tuple[int, ...]) -> dict:
    # Imported here so the API can use single modules (trajectories, features)
    # without loading the whole stage and its dependencies.
    from pipeline.model.stage import run as run_stage

    return run_stage(years)
