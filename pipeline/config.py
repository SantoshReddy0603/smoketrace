"""Project-wide constants: study frame, CRS, paths, method parameters and API keys.

Every other module imports its settings from here so the study frame is defined once.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
COLLECTED_DIR = DATA_DIR / "collected"
DB_PATH = PROCESSED_DIR / "smog.duckdb"
GPKG_PATH = PROCESSED_DIR / "smog.gpkg"
WEB_DATA_DIR = PROJECT_ROOT / "web" / "public" / "data"
FIGURES_DIR = PROJECT_ROOT / "docs" / "figures"
MODELS_DIR = PROJECT_ROOT / "api" / "models"
ANALYSIS_DIR = PROCESSED_DIR / "analysis"

load_dotenv(PROJECT_ROOT / ".env")

# ---------------------------------------------------------------------------
# Study frame
# ---------------------------------------------------------------------------
# (min_lon, min_lat, max_lon, max_lat) in EPSG:4326
BBOX: tuple[float, float, float, float] = (72.0, 27.0, 78.0, 33.0)

# geoBoundaries ADM1 ISO codes. Chandigarh is enclosed by Punjab and Haryana,
# so it is kept to avoid a hole in the study area.
STUDY_STATE_ISO: tuple[str, ...] = ("IN-PB", "IN-HR", "IN-DL", "IN-CH")
STATE_LABELS: dict[str, str] = {
    "IN-PB": "Punjab",
    "IN-HR": "Haryana",
    "IN-DL": "Delhi",
    "IN-CH": "Chandigarh",
}

DELHI_LAT = 28.6139
DELHI_LON = 77.2090

HIST_YEARS: tuple[int, ...] = (2023, 2024, 2025)
LIVE_YEAR = 2026
TRAIN_YEARS: tuple[int, ...] = (2023, 2024)
TEST_YEAR = 2025

SEASON_START = (10, 1)  # (month, day)
SEASON_END = (11, 30)

# All timestamps are stored in UTC; local time is used only for display.
LOCAL_TZ = "Asia/Kolkata"

# ---------------------------------------------------------------------------
# Coordinate reference systems
# ---------------------------------------------------------------------------
CRS_STORAGE = "EPSG:4326"
CRS_ANALYSIS = "EPSG:32643"  # WGS 84 / UTM zone 43N, metres
CRS_WEB = "EPSG:3857"

# ---------------------------------------------------------------------------
# Grids
# ---------------------------------------------------------------------------
FIRE_GRID_DEG = 0.1
WIND_GRID_DEG = 0.5
KDE_CELL_M = 1000

# ---------------------------------------------------------------------------
# Method parameters
# ---------------------------------------------------------------------------
VIIRS_KEEP_CONFIDENCE: frozenset[str] = frozenset({"n", "h", "nominal", "high"})
MODIS_MIN_CONFIDENCE = 30
WORLDCOVER_CROPLAND = 40

DELHI_RINGS_KM: tuple[int, ...] = (50, 100, 200, 300)
HIT_RADIUS_KM = 50

DBSCAN_EPS_M = 2000
DBSCAN_MIN_SAMPLES = 5

TRAJ_HOURS = 48
TRAJ_STEP_H = 1

LAG_MAX_H = 96
FORECAST_HORIZONS_H: tuple[int, ...] = (24, 48)

GISTAR_FDR_ALPHA = 0.05
PERMUTATIONS = 999
RANDOM_SEED = 42

# ---------------------------------------------------------------------------
# Data sources
# ---------------------------------------------------------------------------
OPENAQ_LOCATION_ID = 8118  # New Delhi
OPENAQ_DELHI_SENSOR_ID = 23534  # its PM2.5 sensor in the v3 API (live hours for the forecast)

# FIRMS near-real-time 7-day files for South Asia (no key). The Suomi NPP
# 7-day file has been empty since 2026, so it is left out.
FIRMS_ACTIVE_FIRE = "https://firms.modaps.eosdis.nasa.gov/data/active_fire"
FIRMS_LIVE_7D_URLS: dict[str, str] = {
    "noaa20": f"{FIRMS_ACTIVE_FIRE}/noaa-20-viirs-c2/csv/J1_VIIRS_C2_South_Asia_7d.csv",
    "noaa21": f"{FIRMS_ACTIVE_FIRE}/noaa-21-viirs-c2/csv/J2_VIIRS_C2_South_Asia_7d.csv",
    "modis": f"{FIRMS_ACTIVE_FIRE}/modis-c6.1/csv/MODIS_C6_1_South_Asia_7d.csv",
}

# CPCB real-time station readings published on data.gov.in. One record per
# station and pollutant; last_update is local time (IST).
CPCB_RESOURCE_URL = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
CPCB_COLLECTED_DIR = COLLECTED_DIR / "cpcb"
FIRMS_COLLECTED_DIR = COLLECTED_DIR / "firms"

# FIRMS yearly country archives (standard processing, no key), one CSV per
# sensor and year: <FIRMS_COUNTRY>/<product>/<year>/<product>_<year>_India.csv.
# Suomi NPP is the consistent historical series; NOAA-20 and MODIS are cross-checks.
FIRMS_COUNTRY = "https://firms.modaps.eosdis.nasa.gov/data/country"
FIRMS_YEARLY_PRODUCTS: dict[str, str] = {
    "snpp": "viirs-snpp",
    "noaa20": "viirs-jpss1",
    "modis": "modis",
}

# FIRMS area API (needs FIRMS_MAP_KEY), used to backfill the live season from
# 1 Oct, since the yearly archive for the current year is not published yet.
FIRMS_AREA_API = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
FIRMS_AREA_PRODUCTS: dict[str, str] = {
    "noaa20": "VIIRS_NOAA20_NRT",
    "noaa21": "VIIRS_NOAA21_NRT",
    "modis": "MODIS_NRT",
}
FIRMS_AREA_MAX_DAYS = 5

# geoBoundaries gbOpen (ODbL), pinned to one commit so the polygons never change.
GEOBOUNDARIES_BASE = "https://github.com/wmgeolab/geoBoundaries/raw/9469f09/releaseData/gbOpen/IND"
BOUNDARY_URLS: dict[str, str] = {
    "adm1": f"{GEOBOUNDARIES_BASE}/ADM1/geoBoundaries-IND-ADM1_simplified.geojson",
    "adm2": f"{GEOBOUNDARIES_BASE}/ADM2/geoBoundaries-IND-ADM2_simplified.geojson",
}

# OpenAQ public archive on S3: one gzipped CSV per station and local (IST) day.
OPENAQ_ARCHIVE = "https://openaq-data-archive.s3.amazonaws.com/records/csv.gz"
OPENAQ_API = "https://api.openaq.org/v3"
# Bounding box (min_lon, min_lat, max_lon, max_lat) for the Delhi-NCR station probe.
OPENAQ_PROBE_BBOX: tuple[float, float, float, float] = (76.8, 28.4, 77.4, 28.9)
# Days fetched either side of the season for PM2.5, meteorology and CAMS, so
# lags before 1 Oct and 48 h trajectories and targets after 30 Nov are covered.
SEASON_MARGIN_DAYS = 3

# Open-Meteo (no key). The archive serves ERA5/ERA5T and fills the last few
# days from the operational forecast, so one endpoint covers every season.
OPEN_METEO_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
OPEN_METEO_FORECAST = "https://api.open-meteo.com/v1/forecast"
# Other Open-Meteo hosts that serve the same current forecast (checked equal for all
# METEO_VARS, past and coming days); the live API falls back to them when the main
# host rate-limits the shared outgoing address of a free cloud instance.
OPEN_METEO_FORECAST_MIRRORS: tuple[str, ...] = (
    "https://previous-runs-api.open-meteo.com/v1/forecast",
    "https://historical-forecast-api.open-meteo.com/v1/forecast",
)
OPEN_METEO_AIR = "https://air-quality-api.open-meteo.com/v1/air-quality"
METEO_VARS: tuple[str, ...] = (
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_speed_100m",
    "wind_direction_100m",
    "boundary_layer_height",
    "temperature_2m",
    "relative_humidity_2m",
)
CAMS_VARS: tuple[str, ...] = ("pm2_5", "aerosol_optical_depth", "dust")
# Locations per Open-Meteo request; keeps the URL short and each call light.
OPEN_METEO_BATCH = 50

# ESA WorldCover 2021 v200 (CC BY 4.0), 3x3 degree cloud-optimised GeoTIFF tiles.
WORLDCOVER_URL = (
    "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
    "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
)
WORLDCOVER_TILES: tuple[str, ...] = ("N27E072", "N27E075", "N30E072", "N30E075")
# A fire is kept when at least this share of the WorldCover pixels within one
# VIIRS footprint radius (375 m) of it is cropland.
CROPLAND_RADIUS_M = 375
CROPLAND_MIN_FRACTION = 0.5

FIRMS_MAP_KEY = os.getenv("FIRMS_MAP_KEY", "")
DATA_GOV_IN_KEY = os.getenv("DATA_GOV_IN_KEY", "")
OPENAQ_API_KEY = os.getenv("OPENAQ_API_KEY", "")


def season_bounds(year: int) -> tuple[date, date]:
    """First and last day (inclusive) of the burning season in `year`."""
    return date(year, *SEASON_START), date(year, *SEASON_END)


def grid_axis(start: float, stop: float, step: float) -> list[float]:
    """Inclusive, rounding-safe axis from `start` to `stop`."""
    n = round((stop - start) / step)
    return [round(start + i * step, 6) for i in range(n + 1)]


def wind_grid_points() -> list[tuple[float, float]]:
    """(lat, lon) nodes of the wind grid covering BBOX, row-major from south-west."""
    min_lon, min_lat, max_lon, max_lat = BBOX
    lats = grid_axis(min_lat, max_lat, WIND_GRID_DEG)
    lons = grid_axis(min_lon, max_lon, WIND_GRID_DEG)
    return [(lat, lon) for lat in lats for lon in lons]


def ensure_dirs() -> None:
    for path in (RAW_DIR, PROCESSED_DIR, ANALYSIS_DIR, COLLECTED_DIR, WEB_DATA_DIR, FIGURES_DIR, MODELS_DIR):
        path.mkdir(parents=True, exist_ok=True)
