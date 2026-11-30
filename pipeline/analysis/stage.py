"""Analyse stage steps; see the package docstring for the outputs."""

from __future__ import annotations

import json

import geopandas as gpd
import pandas as pd

from pipeline import config
from pipeline.analysis import (
    buffers, centrography, clusters, common, density, hotspots, interpolate, lag, trajectories, zonal,
)
from pipeline.fetch import worldcover
from pipeline.process import grid

OUT = config.ANALYSIS_DIR
CHANGE_PAIR = (2023, 2025)  # earlier, later: the 2025 - 2023 change maps


def run_density(fires: pd.DataFrame) -> dict:
    rasters, h = density.season_kdes(fires)
    for season, raster in rasters.items():
        density.write_geotiff(raster, OUT / f"kde_{season}.tif")
    early, late = CHANGE_PAIR
    if early in rasters and late in rasters:
        density.write_geotiff(density.difference(rasters[early], rasters[late]), OUT / f"kde_diff_{late}_{early}.tif")
    peaks = {str(s): round(float(r.data.max()), 3) for s, r in rasters.items()}
    return {"bandwidth_km": round(h / 1000, 2), "cell_km": config.KDE_CELL_M / 1000, "peak_fires_per_km2": peaks}


def run_clusters(fires: pd.DataFrame) -> tuple[gpd.GeoDataFrame, list[dict]]:
    labels = clusters.label_fires(fires)
    summary = clusters.summarise(fires, labels)
    summary.to_parquet(OUT / "clusters.parquet", index=False)
    seeds = clusters.trajectory_seeds(fires, labels, summary)
    seeds.to_parquet(OUT / "seeds.parquet", index=False)
    stats = clusters.noise_share(labels, fires).merge(
        summary.groupby("season").agg(clusters=("cluster_id", "size"), median_fires=("n_fires", "median")).reset_index(),
        on="season",
        how="left",
    )
    stats = stats.merge(
        seeds.groupby("season").agg(seeds=("seed_id", "size"), seed_frp=("frp_sum", "sum")).round(1).reset_index(), on="season"
    )
    return summary, stats.to_dict("records")


def run_hotspots(fires: pd.DataFrame) -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    cells = hotspots.study_cells(grid.grid_cells(), common.study_states())
    daily = grid.aggregate(fires, "D")
    w = hotspots.queen_weights(cells)
    result, moran = hotspots.season_hotspots(cells, daily, w)
    result.to_parquet(OUT / "hotspots.parquet", index=False)
    moran.to_csv(OUT / "moran.csv", index=False)
    return result, moran


def run_ellipses(fires: pd.DataFrame) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    ellipses, centres = centrography.season_ellipses(fires, base_season=CHANGE_PAIR[0])
    ellipses.to_crs(config.CRS_STORAGE).to_parquet(OUT / "ellipses.parquet", index=False)
    centres.to_crs(config.CRS_STORAGE).to_parquet(OUT / "centres.parquet", index=False)
    return ellipses, centres


def run_zonal(fires: pd.DataFrame) -> tuple[gpd.GeoDataFrame, dict]:
    districts = common.study_districts()
    tiles = [worldcover.tile_path(t) for t in config.WORLDCOVER_TILES]
    districts["cropland_km2"] = zonal.cropland_area_km2(districts, tiles)
    stats = zonal.district_stats(fires, districts)
    stats["jenks_class"], breaks = zonal.jenks_classes(stats["fires_per_1000km2_crop"])
    early, late = CHANGE_PAIR
    delta = zonal.change(stats, early, late)
    stats.to_parquet(OUT / "districts.parquet", index=False)
    delta.to_csv(OUT / "district_change.csv", index=False)
    rings = buffers.daily_ring_counts(fires)
    rings.to_csv(OUT / "ring_daily.csv", index=False)
    wide = districts[["district", "state_iso", "geometry"]].merge(
        stats.pivot_table(index=["district", "state_iso"], columns="season", values="fires").add_prefix("fires_").reset_index(),
        on=["district", "state_iso"],
    )
    top = stats.sort_values("fires", ascending=False).groupby("season").head(3)[["season", "district", "fires"]]
    ring_totals = rings.groupby("season")[[c for c in rings.columns if c.startswith("ring_")]].sum()
    return wide, {
        "jenks_breaks_per_1000km2_crop": breaks,
        "top_districts": top.to_dict("records"),
        "ring_totals": {str(k): v for k, v in ring_totals.to_dict("index").items()},
        "cropland_km2_total": round(float(districts["cropland_km2"].sum()), 0),
    }


def interp_seasons(years: tuple[int, ...]) -> tuple[int, ...]:
    return tuple(y for y in years if y >= 2025)  # the station history starts in 2025


def run_interpolation(years: tuple[int, ...]) -> dict:
    pm = common.read_table("SELECT season, location_id, name, lat, lon, hour_end, pm25 FROM pm25_stations")
    if pm.empty:
        return {}
    tables, daily, used, surfaces_meta = [], [], [], {}
    for season in interp_seasons(years):
        table, days = interpolate.cv_table(pm, season)
        tables.append(table)
        daily.append(days)
        season_mean = table[table["target"] == "season mean"]
        kriged = season_mean[season_mean["method"].str.startswith("ok_")]
        model = kriged.sort_values("rmse")["method"].iloc[0].removeprefix("ok_")
        network = pm[pm["season"] == season].groupby(pm["hour_end"].dt.date)["pm25"].mean()
        start, end = config.season_bounds(season)
        network = network[(network.index >= start) & (network.index <= end)]
        worst_day = network.idxmax()
        for label, day in (("season", None), ("peak", worst_day)):
            stations = interpolate.station_values(pm, season, day)
            grids = interpolate.surfaces(stations, model)
            _, _, (x0, y1, cell) = interpolate.surface_grid(stations)
            for name, data in grids.items():
                raster = density.Raster(data.astype("float32"), density.from_origin(x0, y1, cell, cell))
                density.write_geotiff(raster, OUT / f"pm_{season}_{label}_{name}.tif")
            used.append(stations.assign(season=season, surface=label))
            _, _, params = interpolate.kriging(stations[["x_km", "y_km"]].to_numpy(), stations["pm25"].to_numpy(), stations[["x_km", "y_km"]].to_numpy()[:1], model)
            surfaces_meta[f"{season}_{label}"] = {
                "date": str(day) if day else "season mean", "stations": len(stations), "variogram": model, **params,
                "network_mean": round(float(stations["pm25"].mean()), 1),
            }
    cv = pd.concat(tables, ignore_index=True)
    cv.to_csv(OUT / "interp_cv.csv", index=False)
    pd.concat(daily, ignore_index=True).to_csv(OUT / "interp_cv_daily.csv", index=False)
    pd.concat(used, ignore_index=True).drop(columns=["x_km", "y_km"]).to_csv(OUT / "pm_stations.csv", index=False)
    return {"cv": cv.to_dict("records"), "surfaces": surfaces_meta}


def run_trajectories(years: tuple[int, ...]) -> dict:
    seeds = pd.read_parquet(OUT / "seeds.parquet")
    punjab = common.study_states().set_index("state_iso").loc["IN-PB", "geometry"]
    hits, forward, back, ufi, stats = [], [], [], [], []
    for season in years:
        meteo = pd.read_parquet(config.RAW_DIR / "meteo" / f"meteo_{season}.parquet")
        field = trajectories.WindField.from_meteo(meteo)
        out, lon, lat = trajectories.forward(seeds[seeds["season"] == season].reset_index(drop=True), field)
        hits.append(out)
        forward.append(trajectories.long_table(out[["seed_id", "release_utc"]], lon, lat).assign(season=season))
        b = trajectories.backward_from_delhi(field, season).assign(season=season)
        b["over_punjab"] = gpd.GeoSeries.from_xy(b["lon"], b["lat"]).within(punjab).to_numpy()
        back.append(b)
        u = trajectories.ufi_hourly(out, season)
        ufi.append(u)
        crossed = b.groupby("traj_id").agg(release=("time_utc", "first"), over=("over_punjab", "any"))
        daily_back = crossed.groupby(crossed["release"].dt.date)["over"].mean()
        daily_ufi = u.groupby(u["hour_utc"].dt.date)["ufi"].sum()
        both = pd.concat([daily_ufi, daily_back], axis=1, join="inner").dropna()
        hit = out[out["hit"]]
        stats.append({
            "season": season, "seeds": len(out), "hit_share": round(float(out["hit"].mean()), 3),
            "frp_hit_share": round(float(hit["frp_sum"].sum() / out["frp_sum"].sum()), 3),
            "median_hours_to_delhi": float(hit["hours_to_delhi"].median()),
            "back_over_punjab_share": round(float(crossed["over"].mean()), 3),
            "corr_daily_ufi_vs_back_over_punjab": round(float(both.iloc[:, 0].corr(both.iloc[:, 1], method="spearman")), 3),
        })
    hits = pd.concat(hits, ignore_index=True)
    hits.to_parquet(OUT / "seed_hits.parquet", index=False)
    pd.concat(forward, ignore_index=True).to_parquet(OUT / "traj_forward.parquet", index=False)
    pd.concat(back, ignore_index=True).to_parquet(OUT / "traj_back.parquet", index=False)
    ufi = pd.concat(ufi, ignore_index=True)
    ufi.to_parquet(OUT / "ufi_hourly.parquet", index=False)
    daily = ufi.assign(date=ufi["hour_utc"].dt.date).groupby(["season", "date"]).agg(ufi=("ufi", "sum"), seeds=("seeds", "sum")).reset_index()
    daily.to_csv(OUT / "ufi_daily.csv", index=False)
    for row in stats:
        print(f"[analyse] {row['season']}: {row['hit_share']:.0%} of seeds reach Delhi, median {row['median_hours_to_delhi']} h")
    return {"trajectories": stats}


def run_lag(years: tuple[int, ...]) -> dict:
    """Lag analysis on the complete historical seasons (the live season is still filling in)."""
    seasons = tuple(y for y in years if y != config.LIVE_YEAR)
    ufi = pd.read_parquet(OUT / "ufi_hourly.parquet")
    hits = pd.read_parquet(OUT / "seed_hits.parquet")
    fires = common.load_fires(years)
    pm = common.read_table("SELECT season, hour_end, pm25 FROM pm25_delhi")
    cams = common.read_table("SELECT season, time, pm2_5 FROM cams WHERE point = 'delhi'")
    met = common.read_table("SELECT season, time, u100, v100, boundary_layer_height FROM meteo WHERE point = 'delhi'")
    frames = {s: lag.season_series(s, ufi, hits, fires, pm, cams, met) for s in years}
    pd.concat([f.assign(season=s) for s, f in frames.items()]).rename_axis("hour_utc").reset_index().to_parquet(
        OUT / "lag_series.parquet", index=False
    )
    curves, summary = lag.lag_tables({s: frames[s] for s in seasons})
    curves.to_csv(OUT / "lag_curves.csv", index=False)
    summary.to_csv(OUT / "lag_summary.csv", index=False)
    main = summary[(summary["fire"] == "ufi_arrival") & (summary["target"] == "pm25") & (summary["stratum"] == "all")]
    for row in main.itertuples():
        print(f"[analyse] UFI vs PM2.5 (detrended={row.detrended}): peak r {row.peak_r} at {row.peak_lag_h} h "
              f"(95% CI {row.peak_lag_lo}-{row.peak_lag_hi} h)")
    return {"lag": {"seasons": list(seasons), "table": summary.to_dict(orient="records")}}


def add_to_gpkg(layers: dict[str, gpd.GeoDataFrame]) -> None:
    if not config.GPKG_PATH.exists():
        return
    for name, gdf in layers.items():
        out = gdf.to_crs(config.CRS_STORAGE).copy()
        for col in out.columns:
            if col != "geometry" and not pd.api.types.is_numeric_dtype(out[col]):
                out[col] = out[col].astype(str)
        out.to_file(config.GPKG_PATH, layer=name, driver="GPKG", mode="w")


def run(years: tuple[int, ...]) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    fires = common.load_fires(years)
    kde = run_density(fires)
    cluster_gdf, cluster_stats = run_clusters(fires)
    hot, moran = run_hotspots(fires)
    ellipses, centres = run_ellipses(fires)
    district_layer, zonal_summary = run_zonal(fires)
    interp_summary = run_interpolation(years)
    traj_summary = run_trajectories(years)
    lag_summary = run_lag(years)
    add_to_gpkg(
        {"clusters": cluster_gdf, "hotspots": hot, "ellipses": ellipses, "mean_centres": centres, "district_fires": district_layer}
    )

    summary = {
        "seasons": list(years),
        "fires": fires.groupby("season").size().to_dict(),
        "kde": kde,
        "clusters": cluster_stats,
        "dbscan_sensitivity": clusters.sensitivity(fires).to_dict("records"),
        "moran": moran.to_dict("records"),
        "ellipses": ellipses.drop(columns="geometry")[
            ["season", "fires", "major_km", "minor_km", "rotation_deg", "area_km2", "shift_km", "shift_bearing_deg"]
        ].round(1).to_dict("records"),
        "zonal": zonal_summary,
        "interpolation": interp_summary,
        **traj_summary,
        **lag_summary,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    for row in moran.itertuples():
        print(f"[analyse] {row.season}: Moran's I {row.moran_i} (p {row.p_sim}), {row.hot_cells} hot / {row.cold_cells} cold cells")
    return summary
