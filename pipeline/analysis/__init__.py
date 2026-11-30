"""Analyse stage: spatial statistics of the cleaned fires.

Reads data/processed/fires_<year>.parquet (from the build stage) and writes to
data/processed/analysis/:
  kde_<season>.tif, kde_diff_<later>_<earlier>.tif   fire density, fires per km2 (UTM 43N)
  clusters.parquet                                   daily DBSCAN clusters (hulls, centroids, FRP)
  seeds.parquet                                      trajectory release points (clusters + gridded noise)
  hotspots.parquet, moran.csv                        Gi* classes per grid cell, Moran's I per season
  ellipses.parquet, centres.parquet                  standard deviational ellipses and mean centres
  districts.parquet, district_change.csv             zonal fire statistics per district, Jenks classes, change
  ring_daily.csv                                     daily fires per Delhi distance ring
  pm_<season>_<idw|kriging|kriging_sd>.tif           PM2.5 surfaces (season mean and worst day)
  interp_cv.csv, interp_cv_daily.csv, pm_stations.csv  LOOCV scores and the station values used
  traj_forward.parquet, traj_back.parquet            trajectory points (forward from seeds, backward from Delhi)
  seed_hits.parquet                                  each seed with hit flag and arrival time
  ufi_hourly.parquet, ufi_daily.csv                  Upwind Fire Index
  lag_series.parquet                                 hourly fire, PM2.5 and met series per season
  lag_curves.csv, lag_summary.csv                    cross-correlation r(k) with bootstrap intervals
  summary.json                                       the numbers quoted in the report and app
The same layers are added to smog.gpkg for QGIS.
"""

from __future__ import annotations


def run(years: tuple[int, ...]) -> dict:
    # Imported here so the API can use single modules (trajectories, features)
    # without loading the whole stage and its dependencies.
    from pipeline.analysis.stage import run as run_stage

    return run_stage(years)
