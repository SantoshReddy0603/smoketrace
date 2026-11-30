"""Mean centre and standard deviational ellipse of fires per season (UTM 43N).

The ellipse is the one-standard-deviation ellipse: its axes are the square
roots of the eigenvalues of the coordinate covariance matrix, and the major
axis points along the leading eigenvector (the direction of greatest spread). FRP is not used as a
weight so the ellipse describes where fires are, not how hot they are.
The shift between seasons is the distance and compass bearing between centres.
"""

from __future__ import annotations

import math

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.affinity import rotate, scale, translate
from shapely.geometry import LineString, Point

from pipeline import config


def ellipse_params(x: np.ndarray, y: np.ndarray) -> dict:
    """Mean centre, axis standard deviations and major-axis bearing (degrees clockwise from north)."""
    mx, my = float(np.mean(x)), float(np.mean(y))
    cov = np.cov(np.vstack([x - mx, y - my]), bias=True)
    eigvals, eigvecs = np.linalg.eigh(cov)  # ascending order
    major_vec = eigvecs[:, 1]
    rotation = math.degrees(math.atan2(major_vec[0], major_vec[1])) % 180
    return {
        "mean_x": mx,
        "mean_y": my,
        "sd_major": math.sqrt(max(eigvals[1], 0.0)),
        "sd_minor": math.sqrt(max(eigvals[0], 0.0)),
        "rotation_deg": rotation,
    }


def ellipse_polygon(p: dict, segments: int = 128):
    """Unit circle stretched to the axis SDs (major along north), turned clockwise, moved to the mean centre."""
    circle = Point(0, 0).buffer(1, quad_segs=segments // 4)
    shaped = scale(circle, p["sd_minor"], p["sd_major"], origin=(0, 0))
    turned = rotate(shaped, -p["rotation_deg"], origin=(0, 0))
    return translate(turned, p["mean_x"], p["mean_y"])


def bearing_deg(x0: float, y0: float, x1: float, y1: float) -> float:
    return math.degrees(math.atan2(x1 - x0, y1 - y0)) % 360


def season_ellipses(fires: pd.DataFrame, base_season: int) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    rows = []
    for season, g in fires.groupby("season"):
        p = ellipse_params(g["x_utm"].to_numpy(), g["y_utm"].to_numpy())
        rows.append({"season": int(season), "fires": len(g), **p, "geometry": ellipse_polygon(p)})
    ell = gpd.GeoDataFrame(rows, geometry="geometry", crs=config.CRS_ANALYSIS)
    base = ell.set_index("season").loc[base_season]
    ell["shift_km"] = (np.hypot(ell["mean_x"] - base["mean_x"], ell["mean_y"] - base["mean_y"]) / 1000).round(1)
    ell["shift_bearing_deg"] = [round(bearing_deg(base["mean_x"], base["mean_y"], x, y), 0) for x, y in zip(ell["mean_x"], ell["mean_y"])]
    ell["major_km"] = (ell["sd_major"] / 1000).round(1)
    ell["minor_km"] = (ell["sd_minor"] / 1000).round(1)
    ell["area_km2"] = (ell.area / 1e6).round(0)
    centres = gpd.GeoDataFrame(
        ell[["season", "fires", "shift_km", "shift_bearing_deg"]],
        geometry=gpd.points_from_xy(ell["mean_x"], ell["mean_y"]),
        crs=config.CRS_ANALYSIS,
    )
    return ell, centres


def centre_path(centres: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Line through the mean centres in season order, for the shift arrows."""
    ordered = centres.sort_values("season")
    segments = [
        {"from": int(a.season), "to": int(b.season), "geometry": LineString([a.geometry, b.geometry])}
        for a, b in zip(ordered.itertuples(), ordered.iloc[1:].itertuples())
    ]
    return gpd.GeoDataFrame(segments, geometry="geometry", crs=centres.crs)
