"""Daily DBSCAN clusters of fires in UTM 43N.

Each day's fires are clustered with DBSCAN (eps 2 km, at least 5 fires). A
cluster is a burning area; its FRP-weighted centroid and total FRP seed the
smoke trajectories, released at the cluster's median overpass hour. Fires not in
any cluster are noise; they are grouped by 0.1 degree cell and overpass hour
and seeded too (see seeds below).
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import MultiPoint
from sklearn.cluster import DBSCAN

from pipeline import config

HULL_PAD_M = 375  # half a VIIRS pixel, so hulls of thin clusters still have an area


def label_day(xy: np.ndarray, eps_m: float = config.DBSCAN_EPS_M, min_samples: int = config.DBSCAN_MIN_SAMPLES) -> np.ndarray:
    if len(xy) < min_samples:
        return np.full(len(xy), -1)
    return DBSCAN(eps=eps_m, min_samples=min_samples).fit_predict(xy)


def label_fires(fires: pd.DataFrame) -> pd.Series:
    """Cluster label per fire, unique within a season (e.g. '2024-11-03#2'); NaN for noise."""
    labels = pd.Series(np.nan, index=fires.index, dtype=object)
    for (season, day), g in fires.groupby(["season", "acq_date"]):
        lab = label_day(g[["x_utm", "y_utm"]].to_numpy())
        keep = lab >= 0
        labels.loc[g.index[keep]] = [f"{day}#{k}" for k in lab[keep]]
    return labels


def summarise(fires: pd.DataFrame, labels: pd.Series) -> gpd.GeoDataFrame:
    df = fires.assign(cluster=labels).dropna(subset=["cluster"])
    rows = []
    for (season, cluster), g in df.groupby(["season", "cluster"]):
        w = g["frp"].clip(lower=0.01).to_numpy()
        cx, cy = np.average(g["x_utm"], weights=w), np.average(g["y_utm"], weights=w)
        hull = MultiPoint(g[["x_utm", "y_utm"]].to_numpy()).convex_hull.buffer(HULL_PAD_M)
        release = g["acq_datetime"].sort_values().iloc[len(g) // 2].floor("h")
        rows.append(
            {
                "season": int(season),
                "cluster_id": f"{season}-{cluster}",
                "date": g["acq_date"].iloc[0],
                "release_utc": release,
                "n_fires": len(g),
                "frp_sum": round(float(g["frp"].sum()), 2),
                "x_utm": round(cx, 1),
                "y_utm": round(cy, 1),
                "area_km2": round(hull.area / 1e6, 2),
                "geometry": hull,
            }
        )
    gdf = gpd.GeoDataFrame(rows, geometry="geometry", crs=config.CRS_ANALYSIS)
    centroids = gpd.GeoSeries.from_xy(gdf["x_utm"], gdf["y_utm"], crs=config.CRS_ANALYSIS).to_crs(config.CRS_STORAGE)
    gdf["lon"], gdf["lat"] = centroids.x.round(5), centroids.y.round(5)
    return gdf.to_crs(config.CRS_STORAGE)


def noise_share(labels: pd.Series, fires: pd.DataFrame) -> pd.DataFrame:
    df = fires.assign(clustered=labels.notna())
    return df.groupby("season")["clustered"].agg(fires="size", clustered="sum").assign(
        noise_share=lambda t: (1 - t["clustered"] / t["fires"]).round(3)
    ).reset_index()


SENSITIVITY = ((2000, 3), (2000, 5), (5000, 3), (5000, 5), (10000, 3))


def sensitivity(fires: pd.DataFrame, settings=SENSITIVITY) -> pd.DataFrame:
    """Share of fires clustered and number of clusters for other eps / minPts choices."""
    rows = []
    for eps, min_samples in settings:
        for season, g in fires.groupby("season"):
            clustered = n_clusters = 0
            for _, day in g.groupby("acq_date"):
                lab = label_day(day[["x_utm", "y_utm"]].to_numpy(), eps, min_samples)
                clustered += int((lab >= 0).sum())
                n_clusters += len(set(lab[lab >= 0]))
            rows.append({"eps_km": eps / 1000, "min_fires": min_samples, "season": int(season),
                         "clustered_share": round(clustered / len(g), 3), "clusters": n_clusters})
    return pd.DataFrame(rows)


def trajectory_seeds(fires: pd.DataFrame, labels: pd.Series, summary: gpd.GeoDataFrame) -> pd.DataFrame:
    """Release points for smoke trajectories: every DBSCAN cluster, plus the fires
    DBSCAN left as noise grouped by 0.1 degree cell and overpass hour.

    Burning in Punjab and Haryana is scattered, so most fires are noise at
    eps 2 km; grouping them by cell keeps their FRP in the Upwind Fire Index.
    Each seed sits at the FRP-weighted centre of its fires.
    """
    from pipeline.process.grid import cell_index

    seeds = summary[["season", "cluster_id", "release_utc", "n_fires", "frp_sum", "x_utm", "y_utm", "lon", "lat"]].copy()
    seeds = pd.DataFrame(seeds).rename(columns={"cluster_id": "seed_id"})
    seeds["kind"] = "cluster"
    noise = fires[labels.isna()].copy()
    noise["cell_id"] = cell_index(noise["lat"], noise["lon"])
    noise["release_utc"] = noise["acq_datetime"].dt.floor("h")
    noise["w"] = noise["frp"].clip(lower=0.01)
    for col in ("x_utm", "y_utm", "lon", "lat"):
        noise[f"w_{col}"] = noise[col] * noise["w"]
    g = noise.groupby(["season", "release_utc", "cell_id"]).agg(
        n_fires=("frp", "size"), frp_sum=("frp", "sum"), w=("w", "sum"),
        **{f"w_{c}": (f"w_{c}", "sum") for c in ("x_utm", "y_utm", "lon", "lat")},
    ).reset_index()
    cells = pd.DataFrame(
        {
            "season": g["season"],
            "seed_id": [f"{s}-{t:%Y-%m-%dT%H}-c{c}" for s, t, c in zip(g["season"], g["release_utc"], g["cell_id"])],
            "release_utc": g["release_utc"],
            "n_fires": g["n_fires"],
            "frp_sum": g["frp_sum"].round(2),
            **{c: (g[f"w_{c}"] / g["w"]).round(5 if c in ("lon", "lat") else 1) for c in ("x_utm", "y_utm", "lon", "lat")},
            "kind": "cell",
        }
    )
    return pd.concat([seeds, cells], ignore_index=True).sort_values(["release_utc", "seed_id"]).reset_index(drop=True)
