# SmokeTrace

**From Farm Fires to Delhi Smog: satellite-based spatio-temporal monitoring, replay and forecasting of stubble-burning impact on urban air quality.**

Every October and November, paddy-residue burning in Punjab and Haryana sends smoke towards Delhi. SmokeTrace combines satellite fire detections, wind fields and PM2.5 observations in one web GIS. It shows where fires burn, where the smoke travels and when it reaches the city, live and as a replay of the 2023-2025 seasons, and forecasts Delhi PM2.5 24-48 h ahead.

> Live demo: _coming soon_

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
qgis/         QGIS project and print layouts
docs/         report, figures and slides
tests/        pytest suite
```

## Setup

Requires Python 3.12 and Node.js 20+.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-lstm.txt   # optional, for the LSTM model
cp .env.example .env                   # then add your API keys
pytest
```

Run the pipeline:

```bash
python -m pipeline.run all                 # every stage, every season
python -m pipeline.run fetch --years 2024  # one stage, one season
```

Stages: `fetch`, `build`, `analyse`, `model`, `export`.

Record the live 2026 feeds (CPCB hourly, FIRMS daily) on a schedule; see [`collectors/README.md`](collectors/README.md):

```bash
python -m collectors.cpcb_hourly
python -m collectors.firms_daily
python -m collectors.status
```

## Data sources

| Dataset | Provider | Licence |
|---|---|---|
| Active fires (VIIRS, MODIS) | NASA FIRMS | Open (NASA EOSDIS data use policy) |
| Wind, temperature, humidity, boundary-layer height (ERA5 and forecasts) | Open-Meteo / ECMWF | CC BY 4.0 |
| PM2.5 and aerosol optical depth (CAMS) | Open-Meteo / Copernicus | CC BY 4.0 |
| Ground PM2.5, New Delhi | OpenAQ | CC BY 4.0 |
| Real-time station PM2.5 | CPCB via data.gov.in | Government Open Data Licence - India |
| Land cover (cropland mask) | ESA WorldCover 2021 | CC BY 4.0 |
| Administrative boundaries | geoBoundaries | ODbL |

## Team

| Member | Roll no. | Area |
|---|---|---|
| Santosh Reddy | BT2024012 | Web GIS, integration, deployment |
| Rishi Raj | BT2024017 | Data acquisition, pre-processing, geodatabase |
| Ranga Reddy | BT2024185 | Spatial analysis and interpolation |
| Rohith | IMT2025055 | Smoke transport, lag analysis, forecasting |

## Licence

Code is released under the MIT licence (see `LICENSE`). Data remain under their providers' licences.
