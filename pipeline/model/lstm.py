"""LSTM forecast (met + fire), offline only; needs requirements-lstm.txt (torch CPU).

Input for issue hour t: the previous 48 hours of
  PM2.5 (with a missing flag), u/v 100 m, 10 m wind speed, BLH, T, RH,
  hour of day (sin/cos), UFI arrived in the last 24 h, study-area FRP in the last 24 h,
plus the issue-time vector of met forecast means and expected UFI for both horizons.
One LSTM layer (32 units) reads the sequence; its last state joined with the
issue-time vector goes through a small dense layer to both targets at once.

Like the XGBoost log_ratio form it predicts log(y / persistence) for each
horizon. Training uses 2023 + 2024; the last 20% of training hours (time order) is held
out for early stopping. Inputs and targets are standardised with training means.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.model import features

SEQ_H = 48
SEQ_COLS = ["pm_now", "pm_missing", "u100", "v100", "ws10", "blh", "t2m", "rh", "hour_sin", "hour_cos", "ufi_past24", "frp_all_24"]
STATIC_COLS = [f"{n}_fc{h}" for h in features.HORIZONS for n in ("u100", "v100", "ws10", "blh", "t2m", "rh")] + [
    f"ufi_next{h}" for h in features.HORIZONS]
TARGETS = [f"y_{h}" for h in features.HORIZONS]
HIDDEN = 32
EPOCHS = 80
PATIENCE = 10
BATCH = 64


def available() -> bool:
    try:
        import torch  # noqa: F401
    except ImportError:
        return False
    return True


def sequences(hours: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray, pd.DataFrame]:
    """Arrays for every issue hour of every season in `hours` (built with all_hours=True).
    Targets are log(y / persistence); keys carry the persistence value to undo it."""
    seqs, stats, ys, keys, pers = [], [], [], [], []
    for season, df in hours.groupby("season"):
        df = df.set_index("issue_utc").sort_index()
        df["pm_missing"] = df["pm_now"].isna().astype(float)
        df["pm_now"] = df["pm_now"].ffill()
        seq = df[SEQ_COLS].to_numpy(float)
        issues = features.issue_times(season)
        pos = df.index.get_indexer(issues)
        for t, i in zip(issues, pos):
            seqs.append(seq[i - SEQ_H + 1 : i + 1])
            stats.append(df[STATIC_COLS].iloc[i].to_numpy(float))
            ys.append(np.log(df[TARGETS].iloc[i].to_numpy(float)) - np.log(df["persistence"].iloc[i]))
            keys.append((season, t))
            pers.append(df["persistence"].iloc[i])
    keys = pd.DataFrame(keys, columns=["season", "issue_utc"]).assign(persistence=pers)
    return np.stack(seqs), np.stack(stats), np.stack(ys), keys


def standardise(train: np.ndarray, *others: np.ndarray) -> list[np.ndarray]:
    axes = tuple(range(train.ndim - 1))
    mu, sd = np.nanmean(train, axis=axes), np.nanstd(train, axis=axes)
    sd = np.where(sd > 0, sd, 1.0)
    return [np.nan_to_num((a - mu) / sd) for a in (train, *others)]


def fit_predict(hours: pd.DataFrame) -> pd.DataFrame:
    """Train on the training seasons and return predictions for every issue hour."""
    import torch
    from torch import nn

    torch.manual_seed(config.RANDOM_SEED)
    torch.set_num_threads(4)
    X, S, Y, keys = sequences(hours)
    persistence = keys.pop("persistence").to_numpy()
    is_train = keys["season"].isin(config.TRAIN_YEARS).to_numpy() & ~np.isnan(Y).any(axis=1)
    tr_idx = np.flatnonzero(is_train)
    tr_idx = tr_idx[np.argsort(keys["issue_utc"].to_numpy()[tr_idx], kind="stable")]
    n_fit = int(len(tr_idx) * 0.8)
    fit_idx, stop_idx = tr_idx[:n_fit], tr_idx[n_fit + SEQ_H:]
    Xall = standardise(X[fit_idx], X)[1]
    Sall = standardise(S[fit_idx], S)[1]
    y_mu, y_sd = Y[fit_idx].mean(axis=0), Y[fit_idx].std(axis=0)
    Yall = (Y - y_mu) / y_sd

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.lstm = nn.LSTM(X.shape[2], HIDDEN, batch_first=True)
            self.head = nn.Sequential(nn.Linear(HIDDEN + S.shape[1], 32), nn.ReLU(), nn.Linear(32, Y.shape[1]))

        def forward(self, seq, static):
            _, (h, _) = self.lstm(seq)
            return self.head(torch.cat([h[-1], static], dim=1))

    def tensors(idx):
        return (torch.tensor(Xall[idx], dtype=torch.float32), torch.tensor(Sall[idx], dtype=torch.float32),
                torch.tensor(Yall[idx], dtype=torch.float32))

    net = Net()
    opt = torch.optim.Adam(net.parameters(), lr=1e-3, weight_decay=1e-4)
    loss_fn = nn.MSELoss()
    xf, sf, yf = tensors(fit_idx)
    xv, sv, yv = tensors(stop_idx)
    gen = torch.Generator().manual_seed(config.RANDOM_SEED)
    best, best_state, wait = np.inf, None, 0
    for _ in range(EPOCHS):
        net.train()
        for b in torch.randperm(len(xf), generator=gen).split(BATCH):
            opt.zero_grad()
            loss = loss_fn(net(xf[b], sf[b]), yf[b])
            loss.backward()
            opt.step()
        net.eval()
        with torch.no_grad():
            val = float(loss_fn(net(xv, sv), yv))
        if val < best - 1e-4:
            best, best_state, wait = val, {k: v.clone() for k, v in net.state_dict().items()}, 0
        else:
            wait += 1
            if wait >= PATIENCE:
                break
    net.load_state_dict(best_state)
    net.eval()
    with torch.no_grad():
        pred = net(torch.tensor(Xall, dtype=torch.float32), torch.tensor(Sall, dtype=torch.float32)).numpy()
    pred = pred * y_sd + y_mu
    out = keys.copy()
    for j, h in enumerate(features.HORIZONS):
        out[f"lstm_{h}"] = persistence * np.exp(pred[:, j])
    return out
