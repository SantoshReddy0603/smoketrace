"""The live state shared by all routes: one HTTP client, the cache, the fire
mask and the forecast models. Each feed is fetched through the cache with its
own time to live (plan: FIRMS 15 min, wind forecast 3 h, CAMS 1 h)."""

from __future__ import annotations

import warnings
from datetime import datetime, timezone
from typing import Callable

import httpx
import numpy as np
import pandas as pd

from api import live, upstream
from api.cache import TTLCache
from pipeline import config
from pipeline.analysis import interpolate
from pipeline.fetch import http

TTL_S = {
    "fires": 15 * 60,
    "met": 3 * 3600,
    "cams": 3600,
    "delhi_pm": 30 * 60,
    "stations": 30 * 60,
    "smoke": 15 * 60,
}
INTERP_STEP_DEG = 0.01
MIN_STATIONS = 5


class Service:
    def __init__(self, client: httpx.Client | None = None, clock: Callable[[], datetime] | None = None,
                 mask: upstream.FireMask | None = None, model: live.Forecaster | None = None):
        self.client = client or http.make_client()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.cache = TTLCache()
        self.mask = mask or upstream.FireMask()
        self.model = model or live.Forecaster()

    def now(self) -> pd.Timestamp:
        return pd.Timestamp(self.clock()).tz_convert("UTC")

    def get(self, key: str, fetch: Callable):
        return self.cache.get(key, TTL_S[key], fetch).value

    def fires(self) -> pd.DataFrame:
        return self.get("fires", lambda: upstream.fires(self.client, self.mask))

    def met(self) -> pd.DataFrame:
        return self.get("met", lambda: upstream.met(self.client, self.now()))

    def cams(self) -> pd.DataFrame:
        return self.get("cams", lambda: upstream.cams(self.client, self.now()))

    def delhi_pm(self) -> pd.Series:
        return self.get("delhi_pm", lambda: upstream.delhi_pm(self.client, self.now()))

    def stations(self) -> pd.DataFrame:
        return self.get("stations", lambda: upstream.ncr_stations(self.client, self.now()))

    def warm(self) -> None:
        """Fill the caches once at start-up, so the first visitor does not wait for every feed."""
        for feed in (self.fires, self.met, self.delhi_pm, self.cams, self.smoke, self.stations):
            try:
                feed()
            except Exception as exc:  # a failing feed is reported by /health and retried on request
                print(f"[api] warm-up: {feed.__name__} failed: {type(exc).__name__}: {exc}")

    def primary_fires(self) -> pd.DataFrame:
        f = self.fires()
        return f[f["primary"]].reset_index(drop=True)

    def smoke(self) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
        """Trajectories of the primary-series fires (the series the model was trained on)."""
        return self.get("smoke", lambda: live.smoke(self.primary_fires(), self.met()))

    def forecast(self) -> dict:
        hits, _, _ = self.smoke()
        try:
            cams = self.cams()
        except httpx.HTTPError:
            cams = None
        return live.forecast(self.model, self.now(), self.delhi_pm(), self.met(), hits, self.primary_fires(), cams)

    def interp(self, method: str) -> dict:
        st = self.stations()
        if len(st) < MIN_STATIONS:
            raise ValueError(f"only {len(st)} stations reporting PM2.5; at least {MIN_STATIONS} are needed")
        return self.cache.get(f"interp_{method}", TTL_S["stations"], lambda: interpolation(st, method)).value


def interpolation(st: pd.DataFrame, method: str, step: float = INTERP_STEP_DEG) -> dict:
    """PM2.5 surface on a lon/lat grid over Delhi-NCR, from the current station values.

    Distances are computed in UTM 43N kilometres, as in the analysis stage. For
    kriging both variogram models are fitted and the one with the lower
    leave-one-out RMSE is used.
    """
    x, y = interpolate.TO_UTM.transform(st["lon"].to_numpy(), st["lat"].to_numpy())
    xy, z = np.column_stack([x, y]) / 1000, st["pm25"].to_numpy(float)
    min_lon, min_lat, max_lon, max_lat = config.OPENAQ_PROBE_BBOX
    lons = np.arange(min_lon + step / 2, max_lon, step)
    lats = np.arange(max_lat - step / 2, min_lat, -step)  # north to south
    glon, glat = np.meshgrid(lons, lats)
    qx, qy = interpolate.TO_UTM.transform(glon.ravel(), glat.ravel())
    query = np.column_stack([qx, qy]) / 1000

    cv = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        candidates = ["idw"] if method == "idw" else [f"ok_{m}" for m in interpolate.KRIGING_MODELS]
        for m in candidates:
            cv[m] = interpolate.scores(z, interpolate.loocv(xy, z, m))
    best = min(cv, key=lambda m: cv[m]["rmse"])
    out = {
        "method": best,
        "bounds": [min_lon, min_lat, max_lon, max_lat],
        "shape": list(glon.shape),
        "step_deg": step,
        "loocv": cv,
        "stations": st.assign(last_update_utc=st["last_update_utc"].astype(str)).to_dict("records"),
    }
    if best == "idw":
        out["values"] = np.round(interpolate.idw(xy, z, query), 1).reshape(glon.shape).tolist()
    else:
        pred, var, params = interpolate.kriging(xy, z, query, best.removeprefix("ok_"))
        out["values"] = np.round(pred, 1).reshape(glon.shape).tolist()
        out["sd"] = np.round(np.sqrt(np.clip(var, 0, None)), 1).reshape(glon.shape).tolist()
        out["variogram"] = params
    return out
