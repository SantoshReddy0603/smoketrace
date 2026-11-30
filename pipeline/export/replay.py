"""Season replay files for the web app, one folder per season (web/public/data/replay/<season>/).

Times are whole hours counted from the season start (1 Oct 00:00 UTC), so every
file shares one clock with the replay slider.
  meta.json     season, start time, number of hours, wind grid description
  fires.json    primary fires as flat [hour, lon, lat, frp] rows
  grid.json     daily 0.1 degree cells as flat [day, cell_id, fires, frp] rows
  wind.bin      u, v at 100 m on the 13 x 13 grid, int8 in steps of WIND_SCALE m/s,
                ordered hour, row (south to north), column (west to east), u then v
  traj.json     forward trajectories of seeds that reach Delhi (cut at arrival), plus
                the largest seeds that do not, for context
  back.json     backward trajectories from Delhi every 3 h
  series.json   hourly PM2.5 at station 8118, CAMS PM2.5 and UFI
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.analysis import common, trajectories
from pipeline.process import grid

WIND_SCALE = 0.25
CONTEXT_MISSES = 400
OUT = config.WEB_DATA_DIR / "replay"


def write_compact(obj, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    return path


def hours_since(times: pd.Series | pd.DatetimeIndex, t0: pd.Timestamp) -> np.ndarray:
    return ((pd.DatetimeIndex(times).tz_convert("UTC") - t0) / pd.Timedelta(hours=1)).to_numpy()


def nullable(values: np.ndarray, digits: int = 1) -> list:
    return [None if np.isnan(v) else round(float(v), digits) for v in values]


def season_clock(season: int) -> tuple[pd.Timestamp, int]:
    start, end = config.season_bounds(season)
    t0 = pd.Timestamp(start, tz="UTC")
    return t0, ((end - start).days + 1) * 24


def wind_bytes(field: trajectories.WindField, t0: pd.Timestamp, n_hours: int) -> bytes:
    first = int(round((t0 - field.t0) / pd.Timedelta(hours=1)))
    uv = np.stack([field.u[first : first + n_hours], field.v[first : first + n_hours]], axis=-1)
    return np.clip(np.round(uv / WIND_SCALE), -127, 127).astype(np.int8).tobytes()


def flat_paths(lon: np.ndarray, lat: np.ndarray, last: np.ndarray) -> list[list[float]]:
    paths = []
    for j in range(lon.shape[1]):
        n = int(last[j]) + 1
        pts = np.column_stack([lon[:n, j], lat[:n, j]])
        pts = pts[~np.isnan(pts[:, 0])]
        paths.append(np.round(pts, 3).ravel().tolist())
    return paths


def export_season(season: int, fires: pd.DataFrame, hits: pd.DataFrame, ufi: pd.DataFrame,
                  pm: pd.DataFrame, cams: pd.DataFrame, out: Path = OUT) -> list[Path]:
    t0, n_hours = season_clock(season)
    dest = out / str(season)
    files = []

    meteo = pd.read_parquet(config.RAW_DIR / "meteo" / f"meteo_{season}.parquet")
    field = trajectories.WindField.from_meteo(meteo)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "wind.bin").write_bytes(wind_bytes(field, t0, n_hours))
    files.append(dest / "wind.bin")

    f = fires[fires["season"] == season]
    h = np.floor(hours_since(f["acq_datetime"], t0)).astype(int)
    keep = (h >= 0) & (h < n_hours)
    rows = np.column_stack([h[keep], f["lon"].to_numpy()[keep].round(4), f["lat"].to_numpy()[keep].round(4), f["frp"].to_numpy()[keep].round(1)])
    files.append(write_compact({"cols": ["hour", "lon", "lat", "frp"], "data": rows.ravel().tolist()}, dest / "fires.json"))

    cells = f[keep].assign(day=h[keep] // 24, cell_id=grid.cell_index(f["lat"][keep], f["lon"][keep]).to_numpy())
    g = cells.groupby(["day", "cell_id"]).agg(n=("frp", "size"), frp=("frp", "sum")).reset_index()
    files.append(write_compact({"cols": ["day", "cell_id", "fires", "frp"],
                                "data": np.column_stack([g["day"], g["cell_id"], g["n"], g["frp"].round(0)]).astype(int).ravel().tolist()},
                               dest / "grid.json"))

    s = hits[hits["season"] == season].reset_index(drop=True)
    shown = pd.concat([s[s["hit"]], s[~s["hit"]].nlargest(CONTEXT_MISSES, "frp_sum")])
    lon, lat = trajectories.advect(field, shown["lon"].to_numpy(), shown["lat"].to_numpy(),
                                   np.asarray(field.hours(shown["release_utc"])))
    last = np.where(shown["hit"], shown["hours_to_delhi"].fillna(0), shown["end_step"]).astype(int)
    release = np.round(hours_since(shown["release_utc"], t0)).astype(int)
    files.append(write_compact(
        {"step_h": config.TRAJ_STEP_H,
         "trajectories": [{"r": int(r), "f": round(float(fr), 1), "hit": bool(hit), "p": p}
                          for r, fr, hit, p in zip(release, shown["frp_sum"], shown["hit"], flat_paths(lon, lat, last))]},
        dest / "traj.json"))

    back = trajectories.backward_from_delhi(field, season)
    back["r"] = np.round(hours_since(back.groupby("traj_id")["time_utc"].transform("first"), t0)).astype(int)
    files.append(write_compact(
        {"every_h": trajectories.BACK_EVERY_H,
         "trajectories": [{"r": int(r), "p": np.round(grp[["lon", "lat"]].to_numpy(), 3).ravel().tolist()}
                          for r, grp in back.groupby("r")]},
        dest / "back.json"))

    idx = t0 + pd.to_timedelta(np.arange(n_hours), unit="h")

    def on_clock(df: pd.DataFrame, time_col: str, value_col: str) -> np.ndarray:
        x = df.set_index(time_col)[value_col]
        x.index = pd.DatetimeIndex(x.index).tz_convert("UTC")
        return x.groupby(level=0).mean().reindex(idx).to_numpy(float)

    series = {
        "pm25": nullable(on_clock(pm[pm["season"] == season], "hour_end", "pm25")),
        "cams_pm25": nullable(on_clock(cams[cams["season"] == season], "time", "pm2_5")),
        "ufi": nullable(on_clock(ufi[ufi["season"] == season], "hour_utc", "ufi"), 0),
    }
    files.append(write_compact(series, dest / "series.json"))

    meta = {
        "season": season, "t0": t0.strftime("%Y-%m-%dT%H:%MZ"), "hours": n_hours,
        "fires": int(keep.sum()), "trajectories_hit": int(s["hit"].sum()),
        "wind": {"lat0": float(field.lats[0]), "lon0": float(field.lons[0]), "step": float(field.lats[1] - field.lats[0]),
                 "nlat": len(field.lats), "nlon": len(field.lons), "scale": WIND_SCALE},
        "grid": {"lat0": config.BBOX[1], "lon0": config.BBOX[0], "step": config.FIRE_GRID_DEG, "ncol": grid.grid_shape()[1]},
        "delhi": [config.DELHI_LON, config.DELHI_LAT], "hit_radius_km": config.HIT_RADIUS_KM,
    }
    files.append(write_compact(meta, dest / "meta.json"))
    return files


def export_all(years: tuple[int, ...]) -> list[Path]:
    hits_path = config.ANALYSIS_DIR / "seed_hits.parquet"
    if not hits_path.exists():
        return []
    fires = common.load_fires(years)
    hits = pd.read_parquet(hits_path)
    ufi = pd.read_parquet(config.ANALYSIS_DIR / "ufi_hourly.parquet")
    pm = common.read_table("SELECT season, hour_end, pm25 FROM pm25_delhi")
    cams = common.read_table("SELECT season, time, pm2_5 FROM cams WHERE point = 'delhi'")
    files = []
    for season in years:
        files += export_season(season, fires, hits, ufi, pm, cams)
    return files
