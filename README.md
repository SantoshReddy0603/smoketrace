# SmokeTrace

**From Farm Fires to Delhi Smog: satellite-based spatio-temporal monitoring, replay and forecasting of stubble-burning impact on urban air quality.**

Every October and November, paddy-residue burning in Punjab and Haryana sends smoke towards Delhi. SmokeTrace combines satellite fire detections, wind fields and PM2.5 observations in one web GIS. It shows where fires burn, where the smoke travels and when it reaches the city, live and as a replay of the 2023-2025 seasons, and forecasts Delhi PM2.5 24-48 h ahead.

> Live demo: _link added after deployment_ (web) · API: _link added after deployment_

## Research questions

1. Where and when do stubble fires concentrate, and has this pattern shifted between 2023 and 2025?
2. What is the time lag between upwind fire activity and Delhi PM2.5 peaks, and under which wind and boundary-layer conditions is the impact strongest?
3. Does adding satellite fire information improve 24-48 h PM2.5 forecasts over meteorology-only and persistence baselines?

## Study frame

| Item | Value |
|---|---|
| Area | Punjab, Haryana, Chandigarh and Delhi NCT (bbox 72-78°E, 27-33°N) |
| Seasons | 1 Oct - 30 Nov, 2023-2025 (historical) and 2026 (live) |
| Analysis CRS | EPSG:32643 (WGS 84 / UTM 43N) |
| Storage / web CRS | EPSG:4326 / EPSG:3857 |

## Repository layout

```
pipeline/     data fetching, cleaning, geodatabase, spatial analysis, models, web export
collectors/   scheduled snapshot collectors for live feeds
api/          FastAPI backend for live layers and forecasts
web/          React + MapLibre + deck.gl web GIS
docs/         report, figures and slides
tests/        pytest suite
```

## Setup

Requires Python 3.12 and Node.js 20+. There are two Python environments: the full one runs the
pipeline and every test, the small one is what the API server installs.

```bash
# Pipeline, analysis and models
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-lstm.txt   # optional, for the LSTM model (CPU build of torch)
cp .env.example .env                   # then add your API keys

# API only (same packages as the Render server)
python -m venv .venv-api
.venv-api/bin/pip install -r requirements-api.txt pytest==9.2.0

# Web
cd web
npm ci
cp .env.example .env.local             # VITE_API_URL, the API base URL
```

Keys (all free, all optional; a missing key only skips that source):

| Variable | Used by | Register at |
|---|---|---|
| `FIRMS_MAP_KEY` | 2026 fire backfill in `fetch` | https://firms.modaps.eosdis.nasa.gov/api/map_key |
| `OPENAQ_API_KEY` | Delhi PM2.5 for the live forecast, NCR stations, v3 probe | https://explore.openaq.org/register |
| `DATA_GOV_IN_KEY` | CPCB live stations (falls back to OpenAQ) | https://data.gov.in |
| `ALLOWED_ORIGINS` | API CORS: deployed front-end origins, comma separated (the local Vite ports are always allowed) | - |
| `VITE_API_URL` | front end (`web/.env.local`): API base URL | - |

### Tests

```bash
pytest                          # whole suite, full environment
pytest -m "not network"         # skip the tests that call real services
.venv-api/bin/python -m pytest tests/test_api.py   # API against mocked upstreams, API environment
```

Tests that read pipeline outputs skip when `data/` has not been built yet, so a fresh clone runs
green before any download.

Run the pipeline:

```bash
python -m pipeline.run all                 # every stage, every season
python -m pipeline.run fetch --years 2024  # one stage, one season
```

Stages: `fetch`, `build`, `analyse`, `model`, `export`.

| Stage | Does | Writes |
|---|---|---|
| `fetch` | downloads FIRMS, boundaries, OpenAQ, Open-Meteo/ERA5, CAMS, WorldCover tiles | `data/raw/` |
| `build` | clip, confidence filter, cropland mask, sensor dedupe, 0.1° grid, QA report | `data/processed/smog.duckdb`, `data/processed/smog.gpkg`, `docs/qa_report.md` |
| `analyse` | KDE, DBSCAN, Gi*, Moran's I, ellipses, zonal stats, buffers, IDW/kriging, trajectories, UFI, lag | `data/processed/analysis/` |
| `model` | features, persistence, XGBoost met-only and met+fire, LSTM, CAMS reference, SHAP | `api/models/`, `docs/figures/` |
| `export` | season JSON/GeoJSON/PNG layers for the web app, live fire mask | `web/public/data/`, `api/data/` |

`python -m pipeline.run --help` lists the options. A full run downloads several GB the first time.

`fetch` saves raw inputs under `data/raw/` and prints a row-count summary. Downloads are cached, so a re-run fetches only what is missing and refreshes the live season.

| Output | Source | Key |
|---|---|---|
| `firms/firms_{snpp,noaa20,modis}_{2023..2025}.parquet` | FIRMS yearly India archives, clipped to the bbox and season | none |
| `firms/firms_{noaa20,noaa21,modis}_2026.parquet` | FIRMS area API backfill from 1 Oct, collector snapshots and the 7-day file, de-duplicated | `FIRMS_MAP_KEY` for the backfill |
| `boundaries/study_{states,districts}.geojson` | geoBoundaries ADM1/ADM2, study states only | none |
| `openaq/openaq_8118_{year}.parquet` | OpenAQ S3 archive, New Delhi station, hourly, season ± 3 days | none |
| `openaq/openaq_v3_locations.csv` | OpenAQ v3 probe of Delhi-NCR stations and sensors | `OPENAQ_API_KEY` |

A missing key only skips that source; everything else still runs.

Record the live 2026 feeds (CPCB hourly, FIRMS daily) on a schedule; see [`collectors/README.md`](collectors/README.md):

```bash
python -m collectors.cpcb_hourly
python -m collectors.firms_daily
python -m collectors.status
```

Results so far are summarised in [`docs/findings.md`](docs/findings.md); the build checks are in
[`docs/qa_report.md`](docs/qa_report.md).

### Report maps

```bash
python -m pipeline.export.report_maps              # every figure
python -m pipeline.export.report_maps kde_2023     # one figure by name
```

Writes the report maps and charts (study area, density, Gi*, choropleths, ellipses, trajectories, lag, forecast skill)
to [`docs/figures/maps/`](docs/figures/maps/). It is not part of `pipeline.run export` because it renders about 25 figures.

### Web app

```bash
python -m pipeline.run export     # writes web/public/data/
cd web
npm install
npm run dev                       # http://localhost:5173
npm test
npm run build
```

Replay mode plays one season hour by hour: fires of the last 24 h, the daily 0.1° fire grid, wind
particles at 100 m, smoke paths from the fire clusters (red when they reach 50 km of Delhi), the
back trajectory from Delhi and the PM2.5 / UFI chart (click it to jump). A link can open a given
moment, for example `?season=2024&day=37` (day 0 is 1 October).

### API

```bash
uvicorn api.main:app --reload     # http://127.0.0.1:8000/docs
```

The API serves only the live layer; Replay and Analysis read static files, so the site still works
while it sleeps. It needs `OPENAQ_API_KEY` for Delhi PM2.5 (the forecast) and either
`DATA_GOV_IN_KEY` (CPCB feed) or the OpenAQ key for the NCR stations. `ALLOWED_ORIGINS` sets the
CORS origins (comma separated). Install with `pip install -r requirements-api.txt` on the server;
it leaves out geopandas, rasterio, scikit-learn and torch.

| Route | Returns | Cache |
|---|---|---|
| `/health` | status, loaded models, age and last error of each cached feed | - |
| `/live/fires?hours=48` | filtered FIRMS detections (NOAA-20, NOAA-21, MODIS) and 24 h counts | 15 min |
| `/live/wind` | 100 m u/v on the 13 x 13 grid, every 3 h for the next 48 h | 3 h |
| `/live/smoke?hours=24` | 48 h smoke paths from the last day's fires, with Delhi hits | 15 min |
| `/live/stations` | latest PM2.5 at the Delhi-NCR stations | 30 min |
| `/live/summary` | fires and FRP in 24 h, PM2.5 now, whether current smoke reaches Delhi | - |
| `/interp?method=kriging\|idw` | PM2.5 surface on a 0.01° grid over NCR, with LOOCV scores (and kriging SD) | 30 min |
| `/forecast` | 24/48 h PM2.5 at Delhi: XGBoost met+fire and met-only, persistence, CAMS | - |

If an upstream fails, the last good value is served and `/health` shows the error.

## Deployment

The front end goes on Vercel and the API on Render's free tier. Both build from the `main` branch
of the GitHub repository; nothing in the pipeline runs on either host, which is why
`web/public/data/`, `api/data/` and `api/models/` are committed.

### API on Render

1. Sign in at https://dashboard.render.com with GitHub.
2. Click **New** > **Blueprint**, pick the `smoketrace` repository and click **Connect**. Render reads
   `render.yaml`: a free Python web service named `smoketrace-api`, build command
   `pip install -r requirements-api.txt`, start command
   `uvicorn api.main:app --host 0.0.0.0 --port $PORT`, health check `/health`, Python 3.12.3.
3. Render asks for the variables marked `sync: false`. Fill in:
   - `OPENAQ_API_KEY`: the key from https://explore.openaq.org/register
   - `DATA_GOV_IN_KEY`: the data.gov.in key, or leave empty to use OpenAQ for stations
   - `ALLOWED_ORIGINS`: leave empty for now; set it in step 6 of the Vercel part
4. Click **Apply**. When the deploy is live, open `https://smoketrace-api.onrender.com/health`
   (Render shows the exact URL at the top of the service page). It should return `"status": "ok"`.

The server peaks at about 210 MB, well inside the 512 MB free instance. A free instance sleeps
after 15 minutes without traffic and takes about a minute to wake.

### Front end on Vercel

1. Sign in at https://vercel.com with GitHub.
2. Click **Add New** > **Project** and import the `smoketrace` repository.
3. Set **Root Directory** to `web`. Vercel picks up `web/vercel.json`: framework Vite, install
   `npm ci`, build `npm run build`, output `dist`, and a rewrite so every app route serves
   `index.html` (files under `data/` and `assets/` are served as they are).
4. Under **Environment Variables** add `VITE_API_URL` = the Render URL from above, for example
   `https://smoketrace-api.onrender.com` (no trailing slash).
5. Click **Deploy** and note the site URL, for example `https://smoketrace.vercel.app`.
6. Back on Render, open `smoketrace-api` > **Environment**, set `ALLOWED_ORIGINS` to the Vercel URL
   (several origins comma separated, no trailing slash) and click **Save Changes**; the service
   redeploys.
7. Put both URLs in the "Live demo" line at the top of this README.

### Keep-warm ping

`.github/workflows/keep-warm.yml` calls `/health` every 10 minutes so the API is awake during the
demo. In GitHub open the repository > **Settings** > **Secrets and variables** > **Actions** >
**Variables** > **New repository variable**, name `API_URL`, value the Render URL. Without the
variable the job exits straight away. Delete the variable after the demo to stop the pings.

### Smoke test after deploying

- `https://<render-url>/health` returns `"status": "ok"` and lists the models.
- The Vercel site opens Replay and Analysis with the API stopped (they read static files).
- Live mode shows fires and stations, and the forecast card shows 24/48 h values.

## Screenshots

Screenshots of each mode are in [`docs/figures/screenshots/`](docs/figures/screenshots/).

![Replay mode](docs/figures/screenshots/replay.png)

![Analysis mode](docs/figures/screenshots/analysis.png)

## Data sources

| Dataset | Provider | Access | Licence |
|---|---|---|---|
| Active fires (VIIRS SNPP, NOAA-20/21, MODIS) | NASA FIRMS | https://firms.modaps.eosdis.nasa.gov | Open (NASA EOSDIS data use policy) |
| Wind, temperature, humidity, boundary-layer height (ERA5 and forecasts) | Open-Meteo / ECMWF | https://open-meteo.com | CC BY 4.0 |
| PM2.5 and aerosol optical depth (CAMS) | Open-Meteo / Copernicus | https://open-meteo.com/en/docs/air-quality-api | CC BY 4.0 |
| Ground PM2.5, New Delhi (station 8118) and NCR stations | OpenAQ | https://openaq.org | CC BY 4.0 |
| Real-time station PM2.5 | CPCB via data.gov.in | https://data.gov.in | Government Open Data Licence - India |
| Land cover (cropland mask, class 40) | ESA WorldCover 2021 | https://esa-worldcover.org | CC BY 4.0 |
| Administrative boundaries (ADM1, ADM2) | geoBoundaries | https://www.geoboundaries.org | ODbL |
| Basemaps | CARTO, OpenStreetMap contributors | https://carto.com/basemaps | ODbL (map data), CARTO terms |

## Team

| Member | Roll no. | Area |
|---|---|---|
| Santosh Reddy | BT2024012 | Web GIS, integration, deployment |
| Rishi Raj | BT2024017 | Data acquisition, pre-processing, geodatabase |
| Ranga Reddy | BT2024185 | Spatial analysis and interpolation |
| Rohith | IMT2025055 | Smoke transport, lag analysis, forecasting |

## Licence

Code is released under the MIT licence (see `LICENSE`). Data remain under their providers' licences.
