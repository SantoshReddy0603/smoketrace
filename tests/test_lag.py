import numpy as np
import pandas as pd

from pipeline.analysis import lag


def test_ccf_finds_planted_lag_with_ci():
    rng = np.random.default_rng(1)
    xs, ys = [], []
    for _ in range(3):
        x = rng.normal(size=1464)
        y = np.r_[rng.normal(size=10), x[:-10]] + rng.normal(scale=1.0, size=1464)
        xs.append(x)
        ys.append(y)
    x, Y, sid = lag.lagged_matrix(xs, ys, 48)
    res = lag.ccf_with_ci(x, Y, sid, n_boot=100)
    assert res["peak_lag"] == 10
    assert 0.6 < res["peak_r"] < 0.8
    assert res["peak_lag_ci"] == (10, 10)
    assert res["lo"][10] < res["r"][10] < res["hi"][10]
    assert abs(res["r"][30]) < 0.1


def test_lagged_matrix_does_not_cross_seasons():
    x, Y, sid = lag.lagged_matrix([np.arange(5.0), np.arange(5.0)], [np.arange(5.0), 10 + np.arange(5.0)], 2)
    assert np.isnan(Y[4, 1]) and np.isnan(Y[3, 2])
    assert Y[5, 2] == 12.0 and sid.tolist() == [0] * 5 + [1] * 5


def test_block_bootstrap_stays_within_season():
    sid = np.repeat([0, 1], [100, 150])
    idx = lag.block_indices(sid, np.random.default_rng(0), block=24)
    assert len(idx) == 250
    assert (sid[idx[:100]] == 0).all() and (sid[idx[100:]] == 1).all()


def test_anomalies_remove_diurnal_cycle():
    hours = lag.season_hours(2024)
    cycle = 50 * np.sin(2 * np.pi * hours.hour / 24)
    s = pd.Series(100 + cycle, index=hours)
    assert np.allclose(lag.anomalies(s), 0)


def test_terciles_split_evenly():
    t = lag.terciles(np.r_[np.arange(300.0), np.nan])
    assert np.bincount(t[:-1]).tolist() == [100, 100, 100] and t[-1] == -1
