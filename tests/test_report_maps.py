import pandas as pd

from pipeline.export import report_maps as rm


def test_nice_length_is_one_two_five():
    for width_m in (15_000, 80_000, 450_000, 1_200_000):
        km = rm.nice_length_km(width_m)
        mant = km / 10 ** (len(str(km)) - 1)
        assert mant in (1, 2, 5)
        assert km * 1000 <= width_m


def test_chart_renders_to_png(tmp_path, monkeypatch):
    models = ["persistence", "xgb_met", "xgb_met_fire", "lstm", "cams_raw", "cams_corrected"]
    rows = [(m, h, 40.0 + i * 5, 30.0, 0.5, 0.0, 1000) for h in (24, 48) for i, m in enumerate(models)]
    (tmp_path / "model").mkdir()
    pd.DataFrame(rows, columns=["model", "horizon_h", "rmse", "mae", "r2", "bias", "n"]).to_csv(
        tmp_path / "model" / "metrics.csv", index=False)
    monkeypatch.setattr(rm.config, "PROCESSED_DIR", tmp_path)
    monkeypatch.setattr(rm, "OUT_DIR", tmp_path)
    path = rm.forecast_skill()
    assert path.parent == tmp_path
    assert path.stat().st_size > 10_000


def test_confusion_chart_renders_to_png(tmp_path, monkeypatch):
    from pipeline.model import evaluate

    (tmp_path / "model").mkdir()
    rows = [(m, h, 0.6, 0.95, 0.8, 0.2, 0.7, 100) for h in (24, 48) for m in ("persistence", "xgb_met_fire")]
    pd.DataFrame(rows, columns=["model", "horizon_h", "accuracy", "within_one", "pod", "far", "csi", "n"]).to_csv(
        tmp_path / "model" / "categories.csv", index=False)
    for h in (24, 48):
        y = [20.0, 50, 80, 110, 200, 300] * 5
        pd.DataFrame(evaluate.confusion(pd.Series(y).to_numpy(), pd.Series(y[1:] + y[:1]).to_numpy()),
                     index=evaluate.AQI_NAMES, columns=evaluate.AQI_NAMES).to_csv(tmp_path / "model" / f"confusion_{h}.csv")
    monkeypatch.setattr(rm.config, "PROCESSED_DIR", tmp_path)
    monkeypatch.setattr(rm, "OUT_DIR", tmp_path)
    path = rm.confusion_matrix()
    assert path.stat().st_size > 10_000
