"""Live layers: fires, wind, smoke paths, CPCB stations and the headline numbers."""

from __future__ import annotations

import numpy as np
import pandas as pd
from fastapi import APIRouter, Request

from pipeline import config

router = APIRouter(prefix="/live", tags=["live"])
WIND_STEP_H = 3  # wind frames sent to the map


def svc(request: Request):
    return request.app.state.service


def iso(t) -> str | None:
    return None if pd.isna(t) else pd.Timestamp(t).isoformat()


@router.get("/fires")
def fires(request: Request, hours: int = 48):
    """Filtered detections from the last `hours` (all live sources), as compact rows."""
    s = svc(request)
    f = s.fires()
    now = s.now()
    recent = f[f["acq_datetime"] >= now - pd.Timedelta(hours=hours)]
    last24 = f[f["acq_datetime"] >= now - pd.Timedelta(hours=24)]
    return {
        "as_of": now.isoformat(),
        "columns": ["lon", "lat", "frp", "source", "time_utc"],
        "rows": [
            [round(r.lon, 4), round(r.lat, 4), round(r.frp, 1), r.source, r.acq_datetime.isoformat()]
            for r in recent.itertuples()
        ],
        "count_24h": {src: int(n) for src, n in last24["source"].value_counts().items()},
        "frp_24h": round(float(last24.loc[last24["primary"], "frp"].sum()), 1),
        "latest_utc": iso(f["acq_datetime"].max()) if len(f) else None,
    }


@router.get("/wind")
def wind(request: Request, hours: int = config.TRAJ_HOURS):
    """u/v at 100 m on the 13 x 13 grid, every WIND_STEP_H hours from now."""
    s = svc(request)
    m = s.met()
    grid = m[m["point"] == "grid"]
    now = s.now().floor("h")
    times = sorted(t for t in grid["time"].unique() if now <= t <= now + pd.Timedelta(hours=hours))[::WIND_STEP_H]
    lats, lons = np.sort(grid["lat"].unique())[::-1], np.sort(grid["lon"].unique())
    frames = []
    for t in times:
        g = grid[grid["time"] == t].set_index(["lat", "lon"])
        frames.append({
            "time_utc": pd.Timestamp(t).isoformat(),
            "u": [[round(float(g.loc[(la, lo), "u100"]), 2) for lo in lons] for la in lats],
            "v": [[round(float(g.loc[(la, lo), "v100"]), 2) for lo in lons] for la in lats],
        })
    return {"lats": lats.tolist(), "lons": lons.tolist(), "frames": frames}


@router.get("/smoke")
def smoke(request: Request, hours: int = 24):
    """48 h forward paths of seeds released in the last `hours`, with hit flags."""
    s = svc(request)
    seeds, lon, lat = s.smoke()
    cutoff = s.now() - pd.Timedelta(hours=hours)
    paths = []
    for i, r in enumerate(seeds.itertuples()):
        if r.release_utc < cutoff:
            continue
        ok = ~np.isnan(lon[:, i])
        paths.append({
            "seed_id": r.seed_id,
            "release_utc": r.release_utc.isoformat(),
            "frp": float(r.frp_sum),
            "hit": bool(r.hit),
            "hours_to_delhi": None if pd.isna(r.hours_to_delhi) else float(r.hours_to_delhi),
            "path": np.round(np.column_stack([lon[ok, i], lat[ok, i]]), 3).tolist(),
        })
    return {"step_h": config.TRAJ_STEP_H, "radius_km": config.HIT_RADIUS_KM, "paths": paths}


@router.get("/stations")
def stations(request: Request):
    st = svc(request).stations()
    return {"stations": st.assign(last_update_utc=st["last_update_utc"].astype(str)).to_dict("records")}


@router.get("/summary")
def summary(request: Request):
    """Headline numbers for the Live panel. Each part is optional, so one failing feed
    does not hide the others."""
    s = svc(request)
    out: dict = {"as_of": s.now().isoformat()}
    try:
        f = s.fires()
        last24 = f[(f["acq_datetime"] >= s.now() - pd.Timedelta(hours=24)) & f["primary"]]
        out["fires_24h"], out["frp_24h"] = len(last24), round(float(last24["frp"].sum()), 1)
    except Exception as exc:
        out["fires_error"] = str(exc)
    try:
        seeds, _, _ = s.smoke()
        recent = seeds[seeds["release_utc"] >= s.now() - pd.Timedelta(hours=24)]
        out["smoke_toward_delhi"] = bool(recent["hit"].any())
        out["frp_reaching_delhi_48h"] = round(float(recent.loc[recent["hit"], "frp_sum"].sum()), 1)
    except Exception as exc:
        out["smoke_error"] = str(exc)
    try:
        pm = s.delhi_pm()
        out["pm_now"], out["pm_time_utc"] = float(pm.iloc[-1]), pm.index[-1].isoformat()
    except Exception as exc:
        out["pm_error"] = str(exc)
    return out
