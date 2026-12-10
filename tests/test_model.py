import numpy as np
import pandas as pd
import pytest

from pipeline import config
from pipeline.model import evaluate, features, train

SEASON = 2024


def synthetic_inputs(seed: int = 0):
    rng = np.random.default_rng(seed)
    idx = features.hour_index(SEASON)
    pm = pd.DataFrame({"season": SEASON, "hour_end": idx, "pm25": 100 + 50 * rng.random(len(idx))})
    met = pd.DataFrame({"season": SEASON, "time": idx, "point": "delhi"})
    for col in features.MET_COLS:
        met[col] = rng.normal(size=len(idx))
    release = idx[rng.integers(0, len(idx) - 60, 400)]
    steps = rng.integers(1, 48, 400)
    hits = pd.DataFrame({"season": SEASON, "seed_id": np.arange(400).astype(str), "release_utc": release,
                         "hit": rng.random(400) > 0.5, "frp_sum": 50 * rng.random(400), "n_fires": 1})
    hits["arrival_utc"] = hits["release_utc"] + pd.to_timedelta(np.where(hits["hit"], steps, np.nan), unit="h")
    when = idx[rng.integers(0, len(idx), 800)] + pd.to_timedelta(rng.integers(0, 59, 800), unit="min")
    fires = pd.DataFrame({"season": SEASON, "acq_datetime": when, "frp": 20 * rng.random(800),
                          "x_utm": rng.uniform(300_000, 750_000, 800), "y_utm": rng.uniform(3_100_000, 3_500_000, 800)})
    return pm, met, hits, fires


def test_no_feature_uses_values_after_issue_time():
    pm, met, hits, fires = synthetic_inputs()
    before = features.build((SEASON,), pm, met, hits, fires)
    cut = pd.Timestamp("2024-10-25 12:00", tz="UTC")
    # change everything observed after the cut: PM2.5, fires, and seeds released after it
    pm2, hits2, fires2 = pm.copy(), hits.copy(), fires.copy()
    pm2.loc[pm2["hour_end"] > cut, "pm25"] *= 3
    late = hits2["release_utc"] > cut
    hits2.loc[late, "frp_sum"] *= 10
    hits2.loc[late, "hit"] = True
    hits2.loc[late, "arrival_utc"] = hits2.loc[late, "release_utc"] + pd.Timedelta(hours=1)
    fires2.loc[fires2["acq_datetime"] > cut, "frp"] *= 5
    extra = pd.DataFrame({"season": SEASON, "seed_id": ["new"], "release_utc": [cut + pd.Timedelta(hours=1)], "hit": [True],
                          "frp_sum": [1e4], "n_fires": [9], "arrival_utc": [cut + pd.Timedelta(hours=2)]})
    after = features.build((SEASON,), pm2, met, pd.concat([hits2, extra], ignore_index=True), fires2)

    issued = before["issue_utc"] <= cut
    cols = features.FEATURE_SETS["met_fire"](24) + features.FEATURE_SETS["met_fire"](48) + ["persistence"]
    pd.testing.assert_frame_equal(before.loc[issued, cols], after.loc[issued, cols])
    # targets do look ahead, so they must change just before the cut
    near = before["issue_utc"] == cut - pd.Timedelta(hours=1)
    assert not np.isclose(before.loc[near, "y_24"].iloc[0], after.loc[near, "y_24"].iloc[0])


def test_targets_are_future_window_means():
    pm, met, hits, fires = synthetic_inputs()
    f = features.build((SEASON,), pm, met, hits, fires).set_index("issue_utc")
    s = pm.set_index("hour_end")["pm25"]
    t = pd.Timestamp("2024-10-10 06:00", tz="UTC")
    assert np.isclose(f.loc[t, "y_24"], s[t + pd.Timedelta(hours=1): t + pd.Timedelta(hours=24)].mean())
    assert np.isclose(f.loc[t, "y_48"], s[t + pd.Timedelta(hours=25): t + pd.Timedelta(hours=48)].mean())
    assert np.isclose(f.loc[t, "persistence"], s[t - pd.Timedelta(hours=23): t].mean())


def test_expected_ufi_counts_seeds_arriving_in_window():
    idx = features.hour_index(SEASON)
    t = idx[100]
    hits = pd.DataFrame({"hit": [True, True, True], "frp_sum": [5.0, 7.0, 11.0],
                         "release_utc": [t - pd.Timedelta(hours=3), t - pd.Timedelta(hours=3), t + pd.Timedelta(hours=1)],
                         "arrival_utc": [t + pd.Timedelta(hours=10), t + pd.Timedelta(hours=30), t + pd.Timedelta(hours=5)]})
    e24, e48 = features.expected_ufi(hits, idx, 24), features.expected_ufi(hits, idx, 48)
    assert e24[t] == 5.0 and e48[t] == 7.0  # the third seed is released after t
    assert e24[t + pd.Timedelta(hours=1)] == 16.0


def test_time_folds_are_ordered_with_gap():
    times = pd.Series(pd.date_range("2023-10-01", periods=500, freq="h", tz="UTC"))
    for tr, va in train.time_folds(times):
        assert times.iloc[tr].max() <= times.iloc[va].min() - pd.Timedelta(hours=train.GAP_H)


def test_log_ratio_round_trip():
    rows = pd.DataFrame({"y_24": [120.0, 80.0], "persistence": [100.0, 100.0]})
    z = train.encode(rows, "y_24", "log_ratio")
    assert np.allclose(train.decode(z.to_numpy(), rows, "log_ratio"), rows["y_24"])


def test_metrics_and_skill_gain():
    y = np.array([1.0, 2.0, 3.0, 4.0] * 50)
    m = evaluate.metrics(y, y + 1)
    assert m["rmse"] == 1.0 and m["bias"] == 1.0
    g = evaluate.skill_gain(y, y + 2, y + 1, n_boot=50)
    assert g["gain_pct"] == pytest.approx(50.0)


def test_train_and_test_seasons_do_not_overlap():
    assert config.TEST_YEAR not in config.TRAIN_YEARS and max(config.TRAIN_YEARS) < config.TEST_YEAR


def test_aqi_bands_and_category_scores():
    # band edges belong to the lower band: 30 is Good, 30.1 is Satisfactory, 251 is Severe
    assert evaluate.aqi_class(np.array([0, 30, 30.1, 60, 90, 120, 121, 250, 251])).tolist() == [0, 0, 1, 1, 2, 3, 4, 4, 5]
    y = np.array([20.0, 50, 200, 300, 150, 100])
    p = np.array([25.0, 70, 210, 200, 100, 130])
    m = evaluate.confusion(y, p)
    assert m.sum() == 6 and np.trace(m) == 2
    s = evaluate.category_scores(y, p)
    assert s["accuracy"] == 0.333
    # observed alerts: 200, 300, 150; forecast alerts: 210, 200, 130 -> 2 hits, 1 miss, 1 false alarm
    assert (s["pod"], s["far"], s["csi"]) == (0.667, 0.333, 0.5)
