"""Getis-Ord Gi* hot and cold spots and global Moran's I on the 0.1 degree grid.

The variable is the season's fire count per grid cell. Only cells that touch
the study states are used, so the empty land outside them does not create
artificial cold spots. Neighbours are queen contiguity (cells sharing an edge
or a corner, found from each cell's row and column); Gi* includes the cell itself.

Significance uses the normal approximation of the Gi* z-score (two-sided).
The Benjamini-Hochberg false discovery rate is applied separately at the 90,
95 and 99% levels, and each cell gets the highest level it passes, so the
classes are -3..3 (cold 99/95/90, not significant, hot 90/95/99).
Moran's I is reported with its permutation pseudo p-value.
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
from esda import fdr
from esda.getisord import G_Local
from esda.moran import Moran
from libpysal.weights import W
from scipy.stats import norm

from pipeline import config

LEVELS = ((0.01, 3), (0.05, 2), (0.10, 1))


def study_cells(cells: gpd.GeoDataFrame, states: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    area = states.to_crs(cells.crs).union_all()
    return cells[cells.intersects(area)].reset_index(drop=True)


def queen_weights(cells: pd.DataFrame) -> W:
    """Queen contiguity from grid positions: neighbours differ by at most one row and one column."""
    position = {(r, c): i for i, (r, c) in enumerate(zip(cells["row"], cells["col"]))}
    neighbours = {}
    for (r, c), i in position.items():
        around = [(r + dr, c + dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1) if (dr, dc) != (0, 0)]
        neighbours[i] = [position[p] for p in around if p in position]
    w = W(neighbours, silence_warnings=True)
    w.transform = "B"
    return w


def classify(z: np.ndarray) -> np.ndarray:
    """Hot/cold class from Gi* z-scores with an FDR threshold at each confidence level."""
    p = 2 * norm.sf(np.abs(z))
    classes = np.zeros(len(z), dtype=int)
    for alpha, level in reversed(LEVELS):  # 90% first, then overwrite with stronger levels
        threshold = fdr(p, alpha)
        sig = p <= threshold
        classes[sig] = level * np.sign(z[sig]).astype(int)
    return classes


def gi_star(values: np.ndarray, w: W, seed: int = config.RANDOM_SEED) -> pd.DataFrame:
    g = G_Local(values.astype(float), w, transform="B", star=True, permutations=0, seed=seed)
    z = np.nan_to_num(g.Zs)
    return pd.DataFrame({"gi_z": z.round(3), "gi_p": (2 * norm.sf(np.abs(z))).round(5), "gi_class": classify(z)})


def morans_i(values: np.ndarray, w: W, seed: int = config.RANDOM_SEED) -> dict:
    w.transform = "R"
    np.random.seed(seed)  # Moran draws its permutations from numpy's global generator
    m = Moran(values.astype(float), w, permutations=config.PERMUTATIONS)
    w.transform = "B"
    return {"moran_i": round(float(m.I), 4), "expected_i": round(float(m.EI), 4), "z": round(float(m.z_sim), 2), "p_sim": float(m.p_sim)}


def season_hotspots(cells: gpd.GeoDataFrame, daily: pd.DataFrame, w: W) -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    """Gi* per season for every study cell, plus a Moran's I row per season."""
    frames, stats = [], []
    for season, g in daily.groupby("season"):
        counts = g.groupby("cell_id")["fires"].sum()
        values = cells["cell_id"].map(counts).fillna(0).to_numpy()
        result = gi_star(values, w)
        frame = cells[["cell_id", "geometry"]].assign(season=int(season), fires=values.astype(int)).join(result)
        frames.append(frame)
        row = {"season": int(season), "cells": len(cells), **morans_i(values, w)}
        row.update({"hot_cells": int((result["gi_class"] > 0).sum()), "cold_cells": int((result["gi_class"] < 0).sum())})
        stats.append(row)
    return gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=cells.crs), pd.DataFrame(stats)
