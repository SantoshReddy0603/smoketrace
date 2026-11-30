"""SHAP values for the met+fire XGBoost models on the 2025 test season.

TreeExplainer gives each feature's contribution to each forecast. The models
predict log(y / persistence), so a SHAP value of 0.1 scales the forecast by
exp(0.1), about +10%.
Saved: mean |SHAP| per feature, a summary (beeswarm) plot and dependence plots
for the expected-UFI feature, which shows how the forecast responds to upwind fire.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import shap  # noqa: E402

from pipeline import config  # noqa: E402


def explain(model, X: pd.DataFrame) -> np.ndarray:
    return shap.TreeExplainer(model).shap_values(X)


def importance(values: np.ndarray, cols: list[str]) -> pd.DataFrame:
    imp = pd.DataFrame({"feature": cols, "mean_abs_shap": np.abs(values).mean(axis=0)})
    return imp.sort_values("mean_abs_shap", ascending=False).round(3).reset_index(drop=True)


def plots(values: np.ndarray, X: pd.DataFrame, h: int, out_dir: Path = config.FIGURES_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    shap.summary_plot(values, X, max_display=15, show=False)
    plt.title(f"SHAP, met+fire XGBoost, {h} h forecast (2025)")
    paths.append(out_dir / f"shap_summary_{h}h.png")
    plt.savefig(paths[-1], dpi=150, bbox_inches="tight")
    plt.close("all")
    feature = f"ufi_next{h}"
    shap.dependence_plot(feature, values, X, interaction_index="blh_fc" + str(h), show=False)
    plt.title(f"Expected UFI vs its SHAP value ({h} h), coloured by forecast BLH")
    plt.xlabel(f"{feature} = log(1 + FRP MW of seeds reaching Delhi in the window)")
    paths.append(out_dir / f"shap_dependence_{feature}.png")
    plt.savefig(paths[-1], dpi=150, bbox_inches="tight")
    plt.close("all")
    return paths
