"""State (ADM1) and district (ADM2) boundaries from geoBoundaries, cut to the study states.

The ADM2 file carries no parent-state code, so each district is assigned to the
state that contains its representative point (a point guaranteed to lie inside
the polygon, unlike the centroid). The join runs in UTM 43N.

Outputs in data/raw/boundaries/:
  geoBoundaries-IND-ADM{1,2}_simplified.geojson   all of India, as downloaded
  study_states.geojson, study_districts.geojson   EPSG:4326, study states only
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import httpx

from pipeline import config
from pipeline.fetch.http import download

OUT_DIR = config.RAW_DIR / "boundaries"
STATES_FILE = "study_states.geojson"
DISTRICTS_FILE = "study_districts.geojson"


def raw_path(level: str, out_dir: Path = OUT_DIR) -> Path:
    return out_dir / config.BOUNDARY_URLS[level].rsplit("/", 1)[1]


def read(path: Path) -> gpd.GeoDataFrame:
    gdf = gpd.read_file(path)
    if gdf.crs is None:
        gdf = gdf.set_crs(config.CRS_STORAGE)
    return gdf.to_crs(config.CRS_STORAGE)


def study_states(adm1: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    states = adm1[adm1["shapeISO"].isin(config.STUDY_STATE_ISO)].copy()
    found = set(states["shapeISO"])
    missing = set(config.STUDY_STATE_ISO) - found
    if missing:
        raise ValueError(f"ADM1 file has no polygons for {sorted(missing)}")
    states["state_iso"] = states["shapeISO"]
    states["state"] = states["state_iso"].map(config.STATE_LABELS)
    return states[["state_iso", "state", "shapeID", "geometry"]].reset_index(drop=True)


def study_districts(adm2: gpd.GeoDataFrame, states: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Districts whose representative point lies inside a study state, tagged with that state."""
    districts = adm2.to_crs(config.CRS_ANALYSIS)
    points = districts[["shapeID"]].copy()
    points = gpd.GeoDataFrame(points, geometry=districts.representative_point(), crs=config.CRS_ANALYSIS)
    joined = gpd.sjoin(
        points, states[["state_iso", "state", "geometry"]].to_crs(config.CRS_ANALYSIS), predicate="within"
    )
    tags = joined[["shapeID", "state_iso", "state"]].drop_duplicates("shapeID")
    out = adm2.merge(tags, on="shapeID", how="inner")
    out = out.rename(columns={"shapeName": "district"})
    out["area_km2"] = out.to_crs(config.CRS_ANALYSIS).area / 1e6
    cols = ["district", "state_iso", "state", "shapeID", "area_km2", "geometry"]
    return out[cols].sort_values(["state_iso", "district"]).reset_index(drop=True)


def run(client: httpx.Client, out_dir: Path = OUT_DIR, force: bool = False) -> list[dict]:
    for level, url in config.BOUNDARY_URLS.items():
        path = raw_path(level, out_dir)
        if force or not path.exists():
            download(client, url, path)
    states = study_states(read(raw_path("adm1", out_dir)))
    districts = study_districts(read(raw_path("adm2", out_dir)), states)
    states.to_file(out_dir / STATES_FILE, driver="GeoJSON")
    districts.to_file(out_dir / DISTRICTS_FILE, driver="GeoJSON")
    per_state = districts["state_iso"].value_counts().sort_index()
    return [
        {"dataset": "boundaries states", "rows": len(states), "note": ", ".join(states["state"]), "file": STATES_FILE},
        {
            "dataset": "boundaries districts",
            "rows": len(districts),
            "note": ", ".join(f"{config.STATE_LABELS[k]} {v}" for k, v in per_state.items()),
            "file": DISTRICTS_FILE,
        },
    ]
