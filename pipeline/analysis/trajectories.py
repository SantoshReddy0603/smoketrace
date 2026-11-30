"""Smoke trajectories through the hourly 100 m wind field, and the Upwind Fire Index.

Wind field: u and v at 100 m on the 0.5 degree grid (13 x 13 nodes), hourly.
Between nodes the wind is interpolated bilinearly, between hours linearly.

Advection: second-order Runge-Kutta (midpoint) with a 1 h step,
    k1 = wind(p, t)
    k2 = wind(p + k1 * dt / 2, t + dt / 2)
    p(t + dt) = p + k2 * dt
Positions are longitude/latitude; a wind of u, v m/s moves a point by
u * dt / (111 320 cos(lat)) degrees east and v * dt / 111 320 degrees north.
A trajectory stops when it leaves the wind grid.

Forward trajectories start at each release point (seed) at its overpass hour
and run 48 h. A trajectory "hits" Delhi when it first comes within 50 km of the
Delhi point; the hour it does so is its arrival time.

UFI(t), the Upwind Fire Index, is the total FRP (MW) of seeds whose smoke
arrives in Delhi in hour t. Backward trajectories from Delhi (every 3 h) show
where the air over Delhi came from.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from pipeline import config

M_PER_DEG = 111_320.0
BACK_EVERY_H = 3


@dataclass
class WindField:
    t0: pd.Timestamp  # time of the first slice (UTC)
    lats: np.ndarray  # ascending
    lons: np.ndarray  # ascending
    u: np.ndarray  # (time, lat, lon) m/s
    v: np.ndarray

    @classmethod
    def from_meteo(cls, meteo: pd.DataFrame, u_col: str = "u100", v_col: str = "v100") -> "WindField":
        grid = meteo[meteo["point"] == "grid"] if "point" in meteo else meteo
        lats, lons = np.sort(grid["lat"].unique()), np.sort(grid["lon"].unique())
        times = pd.DatetimeIndex(np.sort(grid["time"].unique()))
        if (times[1:] - times[:-1] != pd.Timedelta(hours=1)).any():
            raise ValueError("wind field must be hourly without gaps")
        full = pd.MultiIndex.from_product([times, lats, lons], names=["time", "lat", "lon"])
        g = grid.set_index(["time", "lat", "lon"])[[u_col, v_col]].reindex(full)
        if g.isna().any().any():
            g = g.groupby(level=["lat", "lon"]).transform(lambda s: s.interpolate(limit_direction="both"))
        shape = (len(times), len(lats), len(lons))
        return cls(times[0], lats, lons, g[u_col].to_numpy().reshape(shape), g[v_col].to_numpy().reshape(shape))

    def hours(self, when: pd.Series | pd.DatetimeIndex) -> np.ndarray:
        return (pd.DatetimeIndex(when) - self.t0) / pd.Timedelta(hours=1)

    def inside(self, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
        return (lon >= self.lons[0]) & (lon <= self.lons[-1]) & (lat >= self.lats[0]) & (lat <= self.lats[-1])

    def sample(self, lon: np.ndarray, lat: np.ndarray, hour: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Wind (u, v) at each point and fractional hour; bilinear in space, linear in time."""
        dead = np.isnan(lon) | np.isnan(lat)  # trajectories that already left the grid
        lon, lat = np.where(dead, self.lons[0], lon), np.where(dead, self.lats[0], lat)
        dlon, dlat = self.lons[1] - self.lons[0], self.lats[1] - self.lats[0]
        fx = np.clip((lon - self.lons[0]) / dlon, 0, len(self.lons) - 1 - 1e-9)
        fy = np.clip((lat - self.lats[0]) / dlat, 0, len(self.lats) - 1 - 1e-9)
        ft = np.clip(hour, 0, self.u.shape[0] - 1 - 1e-9)
        ix, iy, it = fx.astype(int), fy.astype(int), ft.astype(int)
        ax, ay, at = fx - ix, fy - iy, ft - it

        def interp(field: np.ndarray) -> np.ndarray:
            out = 0.0
            for dt_, wt in ((0, 1 - at), (1, at)):
                t = it + dt_
                south = (1 - ax) * field[t, iy, ix] + ax * field[t, iy, ix + 1]
                north = (1 - ax) * field[t, iy + 1, ix] + ax * field[t, iy + 1, ix + 1]
                out = out + wt * ((1 - ay) * south + ay * north)
            return out

        return np.where(dead, np.nan, interp(self.u)), np.where(dead, np.nan, interp(self.v))


def step_rk2(field: WindField, lon: np.ndarray, lat: np.ndarray, hour: np.ndarray, dt_h: float) -> tuple[np.ndarray, np.ndarray]:
    """One midpoint step of dt_h hours (negative for backward trajectories)."""
    dt = dt_h * 3600

    def move(lo, la, u, v, seconds):
        return lo + u * seconds / (M_PER_DEG * np.cos(np.deg2rad(la))), la + v * seconds / M_PER_DEG

    u1, v1 = field.sample(lon, lat, hour)
    mid_lon, mid_lat = move(lon, lat, u1, v1, dt / 2)
    u2, v2 = field.sample(mid_lon, mid_lat, hour + dt_h / 2)
    return move(lon, lat, u2, v2, dt)


def advect(
    field: WindField, lon0: np.ndarray, lat0: np.ndarray, start_hour: np.ndarray,
    hours: int = config.TRAJ_HOURS, dt_h: float = config.TRAJ_STEP_H, backward: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Positions (steps + 1, n) for all seeds at once; NaN after a trajectory leaves the grid."""
    steps = int(round(hours / dt_h))
    sign = -1 if backward else 1
    lon = np.full((steps + 1, len(lon0)), np.nan)
    lat = np.full_like(lon, np.nan)
    lon[0], lat[0] = lon0, lat0
    alive = field.inside(lon0, lat0)
    for k in range(steps):
        hour = start_hour + sign * k * dt_h
        nlon, nlat = step_rk2(field, lon[k], lat[k], hour, sign * dt_h)
        alive = alive & field.inside(nlon, nlat) & ~np.isnan(nlon)
        lon[k + 1] = np.where(alive, nlon, np.nan)
        lat[k + 1] = np.where(alive, nlat, np.nan)
    return lon, lat


def distance_km(lon: np.ndarray, lat: np.ndarray, lon0: float = config.DELHI_LON, lat0: float = config.DELHI_LAT) -> np.ndarray:
    """Great-circle distance (haversine, mean Earth radius) to a point."""
    p1, p2 = np.deg2rad(lat), np.deg2rad(lat0)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.deg2rad(lon0 - lon) / 2) ** 2
    return 2 * 6371.0088 * np.arcsin(np.sqrt(a))


def first_hit(lon: np.ndarray, lat: np.ndarray, radius_km: float = config.HIT_RADIUS_KM) -> np.ndarray:
    """Step at which each trajectory first enters the Delhi buffer; -1 if never."""
    within = distance_km(lon, lat) <= radius_km  # NaN compares False
    hit = within.any(axis=0)
    return np.where(hit, within.argmax(axis=0), -1)


def forward(seeds: pd.DataFrame, field: WindField, dt_h: float = config.TRAJ_STEP_H) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Seed table with hit flag and arrival time, plus the position arrays."""
    start = field.hours(seeds["release_utc"])
    lon, lat = advect(field, seeds["lon"].to_numpy(), seeds["lat"].to_numpy(), np.asarray(start))
    step = first_hit(lon, lat)
    out = seeds.copy()
    out["hit"] = step >= 0
    out["hours_to_delhi"] = np.where(step >= 0, step * dt_h, np.nan)
    out["arrival_utc"] = out["release_utc"] + pd.to_timedelta(out["hours_to_delhi"], unit="h")
    out["end_step"] = (~np.isnan(lon)).sum(axis=0) - 1
    return out, lon, lat


def ufi_hourly(hits: pd.DataFrame, season: int) -> pd.DataFrame:
    """UFI per UTC hour over the season (zeros included): FRP and seeds arriving in that hour."""
    start, end = config.season_bounds(season)
    margin = pd.Timedelta(hours=config.TRAJ_HOURS)
    hours = pd.date_range(pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC") + pd.Timedelta(hours=23) + margin, freq="h")
    arrived = hits[hits["hit"]].assign(hour=lambda d: d["arrival_utc"].dt.floor("h"))
    g = arrived.groupby("hour").agg(ufi=("frp_sum", "sum"), seeds=("seed_id", "size"), fires=("n_fires", "sum"))
    out = g.reindex(hours, fill_value=0).rename_axis("hour_utc").reset_index()
    out.insert(0, "season", season)
    out["ufi"] = out["ufi"].round(2)
    return out


def backward_from_delhi(field: WindField, season: int, every_h: int = BACK_EVERY_H) -> pd.DataFrame:
    start, end = config.season_bounds(season)
    times = pd.date_range(pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC") + pd.Timedelta(hours=21), freq=f"{every_h}h")
    n = len(times)
    lon, lat = advect(field, np.full(n, config.DELHI_LON), np.full(n, config.DELHI_LAT), np.asarray(field.hours(times)), backward=True)
    return long_table(pd.DataFrame({"traj_id": [f"back-{t:%Y-%m-%dT%H}" for t in times], "release_utc": times}), lon, lat, sign=-1)


def long_table(ids: pd.DataFrame, lon: np.ndarray, lat: np.ndarray, sign: int = 1, dt_h: float = config.TRAJ_STEP_H) -> pd.DataFrame:
    steps, n = lon.shape
    df = pd.DataFrame(
        {
            "traj_id": np.tile(ids.iloc[:, 0].to_numpy(), steps),
            "step": np.repeat(np.arange(steps), n),
            "lon": lon.ravel().round(4),
            "lat": lat.ravel().round(4),
        }
    )
    release = np.tile(ids["release_utc"].to_numpy(), steps)
    df["time_utc"] = pd.DatetimeIndex(release) + pd.to_timedelta(sign * df["step"] * dt_h, unit="h")
    return df.dropna(subset=["lon"]).reset_index(drop=True)
