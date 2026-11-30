"""District zonal statistics of fires, natural-breaks classes and change.

Per district and season: fire count, total FRP and fires per 1000 km2 of
cropland. Cropland area per district is counted from WorldCover 2021 class 40,
read at one tenth of full resolution (about 100 m pixels), with each pixel's
true area from its latitude. Classes are Jenks natural breaks (k = 5) computed
on all seasons pooled, so the same colour means the same density in every map.
The change map is the later season minus the earlier one.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import mapclassify
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize

from pipeline import config

DECIMATE = 10
JENKS_K = 5


def cropland_area_km2(districts: gpd.GeoDataFrame, tiles: list[Path], decimate: int = DECIMATE) -> pd.Series:
    """Cropland km2 per district (index = row position in `districts`)."""
    totals = np.zeros(len(districts))
    shapes = list(zip(districts.to_crs(config.CRS_STORAGE).geometry, range(1, len(districts) + 1)))
    for tile in tiles:
        with rasterio.open(tile) as src:
            h, w = src.height // decimate, src.width // decimate
            data = src.read(1, out_shape=(h, w), resampling=Resampling.nearest)
            transform = src.transform * src.transform.scale(src.width / w, src.height / h)
        zones = rasterize(shapes, out_shape=(h, w), transform=transform, fill=0, dtype="int32")
        lat = transform.f + (np.arange(h) + 0.5) * transform.e
        px_km2 = (abs(transform.a) * 111.32) * (abs(transform.e) * 111.32) * np.cos(np.deg2rad(lat))
        area = np.broadcast_to(px_km2[:, None], (h, w))
        crop = (data == config.WORLDCOVER_CROPLAND) & (zones > 0)
        totals += np.bincount(zones[crop] - 1, weights=area[crop], minlength=len(districts))
    return pd.Series(totals.round(1), index=districts.index, name="cropland_km2")


def district_stats(fires: pd.DataFrame, districts: gpd.GeoDataFrame) -> pd.DataFrame:
    """Long table: one row per district and season, zeros included."""
    seasons = sorted(fires["season"].unique())
    agg = fires.dropna(subset=["district"]).groupby(["season", "state_iso", "district"]).agg(
        fires=("fire_id", "size"), frp_sum=("frp", "sum")
    )
    base = districts[["district", "state_iso", "state", "area_km2", "cropland_km2"]]
    full = base.merge(pd.DataFrame({"season": seasons}), how="cross")
    out = full.merge(agg.reset_index(), on=["season", "state_iso", "district"], how="left").fillna({"fires": 0, "frp_sum": 0})
    out["fires"] = out["fires"].astype(int)
    crop = out["cropland_km2"].where(out["cropland_km2"] > 1)
    out["fires_per_1000km2_crop"] = (out["fires"] / crop * 1000).fillna(0).round(2)
    out["frp_sum"] = out["frp_sum"].round(1)
    return out


def jenks_classes(values: pd.Series, k: int = JENKS_K) -> tuple[pd.Series, list[float]]:
    """Class 0 for zero, 1..k by natural breaks of the positive values."""
    positive = values[values > 0]
    if positive.nunique() < k:
        bins = sorted(positive.unique().tolist())
    else:
        bins = [float(b) for b in mapclassify.NaturalBreaks(positive.to_numpy(), k=k).bins]
    classes = np.where(values > 0, np.searchsorted(bins, values.to_numpy(), side="left") + 1, 0)
    return pd.Series(np.minimum(classes, len(bins)), index=values.index), [round(b, 2) for b in bins]


def change(stats: pd.DataFrame, early: int, late: int) -> pd.DataFrame:
    keys = ["district", "state_iso"]
    a = stats[stats["season"] == early].set_index(keys)
    b = stats[stats["season"] == late].set_index(keys)
    out = pd.DataFrame(
        {
            f"fires_{early}": a["fires"],
            f"fires_{late}": b["fires"],
            "fires_change": b["fires"] - a["fires"],
            "density_change": (b["fires_per_1000km2_crop"] - a["fires_per_1000km2_crop"]).round(2),
        }
    )
    out["fires_change_pct"] = (out["fires_change"] / a["fires"].where(a["fires"] > 0) * 100).round(1)
    return out.reset_index()
