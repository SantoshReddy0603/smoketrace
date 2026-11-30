"""Build the spatial geodatabase (DuckDB + spatial extension) and the GeoPackage.

smog.duckdb tables (geometry in EPSG:4326, built with ST_Point / ST_GeomFromWKB):
  states, districts, grid_cells        polygons
  fires                                cleaned detections, all sources, POINT
  fire_grid_daily, fire_grid_hourly    primary-series counts and FRP per 0.1 degree cell
  meteo, cams                          hourly values on the wind grid and at Delhi, POINT
  pm25_delhi                           station 8118, hourly
  pm25_stations, stations              Delhi-NCR network (2025 on), hourly, POINT
  clean_counts                         fires per source after each cleaning step

smog.gpkg holds the vector layers for QGIS: states, districts, grid_cells with
seasonal totals, fires (primary series), wind_nodes and stations.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd

from pipeline import config

POINT_TABLES = {"fires": ("lon", "lat"), "meteo": ("lon", "lat"), "cams": ("lon", "lat"), "stations": ("lon", "lat")}


def connect(path: Path = config.DB_PATH) -> duckdb.DuckDBPyConnection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.install_extension("spatial")
    con.load_extension("spatial")
    return con


def write_table(con: duckdb.DuckDBPyConnection, name: str, df: pd.DataFrame) -> None:
    """Replace a table from a DataFrame; add a POINT geometry for point tables."""
    con.register("incoming", df)
    if name in POINT_TABLES:
        x, y = POINT_TABLES[name]
        con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT *, ST_Point({x}, {y}) AS geom FROM incoming")
    else:
        con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM incoming")
    con.unregister("incoming")


def write_polygons(con: duckdb.DuckDBPyConnection, name: str, gdf: gpd.GeoDataFrame) -> None:
    df = pd.DataFrame(gdf.drop(columns="geometry"))
    df["wkb"] = gdf.geometry.to_wkb()
    con.register("incoming", df)
    con.execute(
        f"CREATE OR REPLACE TABLE {name} AS SELECT * EXCLUDE (wkb), ST_GeomFromWKB(wkb) AS geom FROM incoming"
    )
    con.unregister("incoming")


def state_counts_sql(con: duckdb.DuckDBPyConnection, season: int) -> pd.DataFrame:
    """Primary fires per state by a spatial join inside DuckDB (used to cross-check geopandas)."""
    return con.execute(
        """
        SELECT s.state_iso, count(*) AS fires
        FROM fires f JOIN states s ON ST_Within(f.geom, s.geom)
        WHERE f.season = ? AND f."primary"
        GROUP BY s.state_iso ORDER BY s.state_iso
        """,
        [season],
    ).df()


def season_cell_totals(daily: pd.DataFrame) -> pd.DataFrame:
    totals = daily.groupby(["cell_id", "season"]).agg(fires=("fires", "sum"), frp=("frp_sum", "sum"))
    wide = totals.unstack("season").fillna(0)
    wide.columns = [f"{measure}_{season}" for measure, season in wide.columns]
    return wide.reset_index()


def export_gpkg(
    path: Path,
    states: gpd.GeoDataFrame,
    districts: gpd.GeoDataFrame,
    cells: gpd.GeoDataFrame,
    daily: pd.DataFrame,
    fires: pd.DataFrame,
    stations: pd.DataFrame,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    states.to_file(path, layer="states", driver="GPKG")
    districts.to_file(path, layer="districts", driver="GPKG")
    totals = season_cell_totals(daily)
    cells.merge(totals, on="cell_id", how="inner").to_file(path, layer="grid_cells", driver="GPKG")
    primary = fires[fires["primary"]].copy()
    primary["acq_datetime"] = primary["acq_datetime"].dt.strftime("%Y-%m-%dT%H:%MZ")
    primary["acq_date"] = primary["acq_date"].astype(str)
    gpd.GeoDataFrame(primary, geometry=gpd.points_from_xy(primary["lon"], primary["lat"]), crs=config.CRS_STORAGE).to_file(
        path, layer="fires", driver="GPKG"
    )
    nodes = pd.DataFrame(config.wind_grid_points(), columns=["lat", "lon"])
    gpd.GeoDataFrame(nodes, geometry=gpd.points_from_xy(nodes["lon"], nodes["lat"]), crs=config.CRS_STORAGE).to_file(
        path, layer="wind_nodes", driver="GPKG"
    )
    if len(stations):
        gpd.GeoDataFrame(
            stations, geometry=gpd.points_from_xy(stations["lon"], stations["lat"]), crs=config.CRS_STORAGE
        ).to_file(path, layer="stations", driver="GPKG")
    return path
