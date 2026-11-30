"""PM2.5 surfaces over Delhi-NCR from the station network: IDW and ordinary kriging.

Station values are season means (stations with at least 75% of season hours,
or of the hours so far for the live season)
or daily means (at least 18 hours). Coordinates are UTM 43N in kilometres.

  IDW: inverse distance weighting with power 2 over all stations; exact at a station.
  Ordinary kriging: an empirical semivariogram fitted with a spherical or an
  exponential model (pykrige, least squares over 6 lag bins), then the usual
  kriging system; also returns the kriging variance.

Methods are compared by leave-one-out cross-validation: each station is
predicted from all the others, and RMSE, MAE and bias of those predictions are
reported, on the season means and on every season day.
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from pykrige.ok import OrdinaryKriging
from pyproj import Transformer

from pipeline import config

IDW_POWER = 2
KRIGING_MODELS = ("spherical", "exponential")
METHODS = ("idw", *[f"ok_{m}" for m in KRIGING_MODELS])
SURFACE_CELL_KM = 0.5
SURFACE_PAD_KM = 5
MIN_SEASON_SHARE = 0.75
MIN_DAY_HOURS = 18
TO_UTM = Transformer.from_crs(config.CRS_STORAGE, config.CRS_ANALYSIS, always_xy=True)


def station_values(pm: pd.DataFrame, season: int, day=None) -> pd.DataFrame:
    """Mean PM2.5 per station for a season, or for one UTC day if `day` is given."""
    df = pm[pm["season"] == season]
    start, end = config.season_bounds(season)
    df = df[(df["hour_end"].dt.date >= start) & (df["hour_end"].dt.date <= end)]
    if day is not None:
        df, need = df[df["hour_end"].dt.date == day], MIN_DAY_HOURS
    else:
        # a season still in progress is judged on the hours elapsed so far
        last = min(end, df["hour_end"].max().date()) if len(df) else end
        need = MIN_SEASON_SHARE * ((last - start).days + 1) * 24
    g = df.groupby(["location_id", "name", "lat", "lon"]).agg(pm25=("pm25", "mean"), hours=("pm25", "size")).reset_index()
    g = g[g["hours"] >= need].reset_index(drop=True)
    x, y = TO_UTM.transform(g["lon"].to_numpy(), g["lat"].to_numpy())
    g["x_km"], g["y_km"] = x / 1000, y / 1000
    return g


def idw(xy: np.ndarray, z: np.ndarray, query: np.ndarray, power: float = IDW_POWER) -> np.ndarray:
    d = np.hypot(query[:, None, 0] - xy[None, :, 0], query[:, None, 1] - xy[None, :, 1])
    exact = d < 1e-9
    w = 1.0 / np.where(exact, 1.0, d) ** power
    out = (w * z).sum(axis=1) / w.sum(axis=1)
    hit = exact.any(axis=1)
    out[hit] = z[exact[hit].argmax(axis=1)]
    return out


def kriging(xy: np.ndarray, z: np.ndarray, query: np.ndarray, model: str) -> tuple[np.ndarray, np.ndarray, dict]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ok = OrdinaryKriging(xy[:, 0], xy[:, 1], z, variogram_model=model, nlags=6)
        pred, var = ok.execute("points", query[:, 0], query[:, 1])
    # pykrige orders spherical and exponential parameters as partial sill, range, nugget
    params = dict(zip(("psill", "range_km", "nugget"), ok.variogram_model_parameters))
    return np.asarray(pred), np.asarray(var), {k: round(float(v), 2) for k, v in params.items()}


def predict(method: str, xy: np.ndarray, z: np.ndarray, query: np.ndarray) -> np.ndarray:
    if method == "idw":
        return idw(xy, z, query)
    return kriging(xy, z, query, method.removeprefix("ok_"))[0]


def loocv(xy: np.ndarray, z: np.ndarray, method: str) -> np.ndarray:
    """Prediction at each station from all the other stations."""
    preds = np.empty(len(z))
    for i in range(len(z)):
        keep = np.arange(len(z)) != i
        preds[i] = predict(method, xy[keep], z[keep], xy[i : i + 1])[0]
    return preds


def scores(observed: np.ndarray, predicted: np.ndarray) -> dict:
    err = predicted - observed
    return {"rmse": float(np.sqrt(np.mean(err**2))), "mae": float(np.mean(np.abs(err))), "bias": float(np.mean(err))}


def cv_table(pm: pd.DataFrame, season: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """LOOCV scores on the season means and on each day; returns (summary, per-day rows)."""
    rows = []
    means = station_values(pm, season)
    xy, z = means[["x_km", "y_km"]].to_numpy(), means["pm25"].to_numpy()
    for method in METHODS:
        rows.append({"season": season, "target": "season mean", "method": method, "stations": len(z), **scores(z, loocv(xy, z, method))})
    start, end = config.season_bounds(season)
    days = []
    for day in pd.date_range(start, end, freq="D").date:
        st = station_values(pm, season, day)
        if len(st) < 10:
            continue
        dxy, dz = st[["x_km", "y_km"]].to_numpy(), st["pm25"].to_numpy()
        for method in METHODS:
            days.append({"season": season, "date": day, "method": method, "stations": len(dz), **scores(dz, loocv(dxy, dz, method))})
    days = pd.DataFrame(days)
    if len(days):
        agg = days.groupby("method").agg(stations=("stations", "median"), rmse=("rmse", "mean"), mae=("mae", "mean"), bias=("bias", "mean"))
        for method, r in agg.iterrows():
            rows.append({"season": season, "target": f"daily ({days['date'].nunique()} days, mean)", "method": method, **r.to_dict()})
    out = pd.DataFrame(rows)
    out[["rmse", "mae", "bias"]] = out[["rmse", "mae", "bias"]].round(2)
    return out, days


def surface_grid(stations: pd.DataFrame, cell_km: float = SURFACE_CELL_KM, pad_km: float = SURFACE_PAD_KM):
    x0 = np.floor((stations["x_km"].min() - pad_km) / cell_km) * cell_km
    y1 = np.ceil((stations["y_km"].max() + pad_km) / cell_km) * cell_km
    x1 = np.ceil((stations["x_km"].max() + pad_km) / cell_km) * cell_km
    y0 = np.floor((stations["y_km"].min() - pad_km) / cell_km) * cell_km
    xs = np.arange(x0 + cell_km / 2, x1, cell_km)
    ys = np.arange(y1 - cell_km / 2, y0, -cell_km)  # north to south, row 0 at the top
    gx, gy = np.meshgrid(xs, ys)
    return gx, gy, (x0 * 1000, y1 * 1000, cell_km * 1000)


def surfaces(stations: pd.DataFrame, kriging_model: str) -> dict[str, np.ndarray]:
    gx, gy, _ = surface_grid(stations)
    query = np.column_stack([gx.ravel(), gy.ravel()])
    xy, z = stations[["x_km", "y_km"]].to_numpy(), stations["pm25"].to_numpy()
    pred, var, _ = kriging(xy, z, query, kriging_model)
    return {
        "idw": idw(xy, z, query).reshape(gx.shape),
        "kriging": pred.reshape(gx.shape),
        "kriging_sd": np.sqrt(np.clip(var, 0, None)).reshape(gx.shape),
    }
