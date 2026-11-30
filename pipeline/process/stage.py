"""Build stage steps; see the package docstring for the outputs."""

from __future__ import annotations

import pandas as pd

from pipeline import config
from pipeline.fetch import boundaries, worldcover
from pipeline.process import clean, db, grid, qa


def read_season_table(folder: str, prefix: str, years: tuple[int, ...]) -> pd.DataFrame:
    frames = []
    for year in years:
        df = pd.read_parquet(config.RAW_DIR / folder / f"{prefix}_{year}.parquet")
        df.insert(0, "season", year)
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def run(years: tuple[int, ...]) -> dict:
    states = boundaries.read(boundaries.OUT_DIR / boundaries.STATES_FILE)
    districts = boundaries.read(boundaries.OUT_DIR / boundaries.DISTRICTS_FILE)
    tiles = [worldcover.tile_path(t) for t in config.WORLDCOVER_TILES]
    missing = [t for t in tiles if not t.exists()]
    if missing:
        raise FileNotFoundError(f"WorldCover tiles missing, run the fetch stage first: {missing}")

    fire_frames, count_frames = [], []
    for year in years:
        fires, counts = clean.clean_fires(year, states, districts, tiles)
        fires.to_parquet(config.PROCESSED_DIR / f"fires_{year}.parquet", index=False)
        fire_frames.append(fires)
        count_frames.append(counts)
        print(f"[build] {year}: {fires['primary'].sum()} primary fires, {len(fires)} all sources")
    fires = pd.concat(fire_frames, ignore_index=True)
    counts = pd.concat(count_frames, ignore_index=True)

    cells = grid.grid_cells()
    daily = grid.aggregate(fires, "D")
    hourly = grid.aggregate(fires, "h")
    pm_delhi = pd.concat([clean.clean_delhi_pm(y) for y in years], ignore_index=True)
    pm_stations = pd.concat([clean.clean_station_pm(y) for y in years], ignore_index=True)
    station_points = (
        pm_stations.drop_duplicates("location_id")[["location_id", "name", "provider", "lat", "lon"]]
        if len(pm_stations)
        else pd.DataFrame(columns=["location_id", "name", "provider", "lat", "lon"])
    )
    tables = {
        "fires": fires,
        "fire_grid_daily": daily,
        "fire_grid_hourly": hourly,
        "meteo": read_season_table("meteo", "meteo", years),
        "cams": read_season_table("cams", "cams", years),
        "pm25_delhi": pm_delhi,
        "pm25_stations": pm_stations,
        "stations": station_points,
        "clean_counts": counts,
    }

    con = db.connect()
    try:
        for name, gdf in (("states", states), ("districts", districts), ("grid_cells", cells)):
            db.write_polygons(con, name, gdf)
        for name, df in tables.items():
            db.write_table(con, name, df)
        checks = []
        for year in years:
            sql = db.state_counts_sql(con, year)
            gpd_counts = qa.geopandas_state_counts(fires, states, year)
            merged = sql.merge(gpd_counts, on="state_iso", how="outer", suffixes=("_duckdb", "_geopandas")).fillna(0)
            merged.insert(0, "season", year)
            merged["match"] = merged["fires_duckdb"] == merged["fires_geopandas"]
            checks.append(merged)
    finally:
        con.close()
    sql_vs_gpd = pd.concat(checks, ignore_index=True)

    db.export_gpkg(config.GPKG_PATH, states, districts, cells, daily, fires, station_points)
    report, problems = qa.write_report(counts, tables, sql_vs_gpd, pm_stations)
    print(f"[build] geodatabase {config.DB_PATH.name}, GeoPackage {config.GPKG_PATH.name}, report {report}")
    if problems:
        raise RuntimeError(f"QA failed: {', '.join(problems)}")
    return {"fires": len(fires), "counts": counts}
