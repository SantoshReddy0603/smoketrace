# SmokeTrace demo script (5 minutes, 4 speakers)

Run order follows the plan: Live today, Replay 2024 peak week, hotspot shift 2023 to 2025, lag, forecast skill, Methods. Open the deployed site in a fresh tab at the start and keep the laptop on mains. The static tabs (everything except Live) work without the API.

Before the demo: open the Live tab once, 60 s before going on stage, so a sleeping Render API has woken up (the first call can take a while). Light theme, browser zoom 100%.

| # | Speaker | Tab | Budget | Running |
|---|---|---|---|---|
| 1 | Santosh | Live | 0:35 | 0:35 |
| 2 | Santosh | Replay | 0:45 | 1:20 |
| 3 | Rishi | Replay (grid layer) | 0:40 | 2:00 |
| 4 | Ranga | Analysis | 1:10 | 3:10 |
| 5 | Rohith | Replay chart (lag) | 0:35 | 3:45 |
| 6 | Rohith | Forecast | 0:45 | 4:30 |
| 7 | Santosh | Methods | 0:30 | 5:00 |

## 1. Live today (Santosh, 0:35)

Clicks:
1. Open the site with `?mode=live`, or click the **Live** tab in the top bar.
2. Left panel **Layers** keeps the defaults on: "PM2.5 surface, kriged now", "Air quality stations", "Fires, last 24 h (NRT)", "Wind at 100 m, now", "Smoke paths, next 48 h".
3. Point at the four KPI cards on the right: "Fires, last 24 h", "PM2.5 now, New Delhi", "Smoke heading for Delhi", "Forecast 24 h / 48 h".

Say: "This is today's picture. The dots are fires in the last 24 hours, the particles are the forecast wind at 100 m, and the smoke paths marked "Reaches 50 km of Delhi" are the ones that come within 50 km of Delhi. The cards give the live PM2.5, whether smoke is heading to Delhi, and our 24 and 48 hour forecast."
Numbers are live: read them off the cards, do not quote any from memory.

Fallback if the API is asleep: the panel shows "Live service offline" and the other tabs are unaffected. Do not wait. Say "the live service is on a free tier and sleeping; it feeds only this tab", show `docs/figures/screenshots/live.png` for five seconds, then go straight to step 2. Use 2026 in Replay later if a "now" view is wanted: it is the current season to date.

## 2. Replay, 2024 peak week (Santosh, 0:45)

Clicks:
1. Click **Replay**. Season dropdown (bottom bar) set to **2024**. To jump straight there, open `?mode=replay&season=2024&day=47` (day 0 is 1 Oct, so day 47 is 17 Nov).
2. Drag the **Replay time** slider (or use the URL above) to 18 Nov 2024, 11:30 IST (06:00 UTC), where station PM2.5 reaches 984 ug/m3, the season maximum in the replay file (`web/public/data/replay/2024/series.json`, hour 1158, counted from 1 Oct 00:00 UTC; the slider shows IST).
3. Layers on: "Fires, last 24 h", "Wind at 100 m", "Smoke paths". Tick "Back trajectory from Delhi" to show where the air came from.
4. Press play at 24 h/s (Speed dropdown) for a few seconds, then pause.

Say: "Each season is replayed hour by hour from static files. Fires, 100 m wind and smoke paths that reach Delhi are drawn together, and the chart underneath follows the slider. In 2024 the 17 to 19 November spike is where the station peaks and where the upwind fire index, the orange area, is highest."

## 3. Data and cropland mask (Rishi, 0:40)

Clicks:
1. Stay in Replay. Tick the layer "Fire grid, 0.1° daily FRP" and untick "Smoke paths" so the grid reads cleanly.
2. Click a cell to show the popup.

Say: "Every fire here passed four filters: a confidence filter, a clip to the study states, de-duplication within each overpass, and a WorldCover cropland mask that keeps a fire only if at least half of the land within 375 m is cropland. For VIIRS 2023 that takes 36,579 raw detections to 31,378 fires, and about 99% of the study-area fires that survive de-duplication are on cropland. Everything is stored in a DuckDB geodatabase with a GeoPackage export for QGIS." (Source: `docs/qa_report.md`, SNPP 2023 row.)

## 4. Hotspot shift 2023 to 2025 (Ranga, 1:10)

Clicks:
1. Click **Analysis**. Season dropdown (right panel) to **2023**; "Swipe compare with" to **2025**. Drag the handle across the map.
2. Layers on: "Kernel density of fires", "DBSCAN daily clusters", "Mean centre and ellipse". Optionally tick "Density change, 2025 − 2023" and "District change, 2025 − 2023" from the Change group.
3. Scroll the right panel to "Global Moran's I" and "Mean centre and standard deviational ellipse".
4. Last 15 s: in "Delhi-NCR PM2.5 surface" choose Season 2025, Target Peak day, Method Ordinary kriging, then tick "PM2.5 surface (IDW / kriging)". Point at the leave-one-out cross-validation table.

Say: "Fires fall from 31,378 in 2023 to 4,605 in 2025, but they stay clustered: Moran's I is 0.84 in 2023 and 0.62 in 2025, both significant at p 0.001. The 1 SD ellipse grows from 11,165 to 16,828 km2, so the burning is thinner and more spread out. Measured from the 2023 mean centre, the 2024 centre sits 7.4 km away and the 2025 centre 3.6 km away, so the core burning area has barely moved. For the PM2.5 surface, 2025 season-mean cross-validation errors are RMSE 26.1 ug/m3 for IDW and 26.2 for exponential kriging, so we report both rather than claim kriging wins."

## 5. Lag between fires and Delhi PM2.5 (Rohith, 0:35)

Clicks:
1. Back in **Replay**, season **2024**, bottom chart. Point at the orange "UFI arriving" area and the purple "PM2.5, station 8118" line. Click on the chart to seek to 19 Nov, where UFI is highest.

Say: "The upwind fire index adds up the FRP of fires whose trajectories reach 50 km of Delhi, timed at arrival. Against PM2.5 it peaks at a lag of 6 hours, r 0.37, with a 95% interval of 0 to 7 hours. Timed by burning instead, the peak is 16 hours, the same as the median trajectory transit. So the 24 to 48 hour lag in our proposal turns out to be about 16 hours of transport plus a few hours of mixing." (Source: `docs/findings.md`.)

## 6. Forecast skill (Rohith, 0:45)

Clicks:
1. Click **Forecast**. In "Predicted vs observed, 2025 test season", horizon buttons **Next 24 h** then **24-48 h**; series toggles "XGBoost met + fire" and "Persistence" on.
2. Scroll to the scores table, then the SHAP chart "What drives the met + fire model (SHAP)".

Say: "Trained on 2023 and 2024, tested on 2025. At 24 hours the model with fire features has RMSE 39.8 against 42.2 for persistence and 41.3 for meteorology only, R2 0.74. That is a 3.7% gain overall, and 9.7% in the smokiest hours, though the overall interval still includes zero. Expected UFI is the fourth most important feature."

## 7. Methods (Santosh, 0:30)

Clicks: click **Methods**; scroll the "Pipeline" list, "GIS operations", "Data sources and licences" and finish on "Limitations".

Say: "Pipeline, operations and licences are all listed here. The limits to be honest about: one ground station, perfect-weather inputs in the test scores, and CAMS underestimating the station by about 61 ug/m3."
Close with the repo and site URLs: https://github.com/SantoshReddy0603/smoketrace and https://smoketrace.onrender.com.

## Backup

If anything fails to load, reload with the URLs above (`?mode=replay&season=2024&day=47`, `?mode=analysis`, `?mode=forecast`, `?mode=methods`). Screenshots of every tab are in `docs/figures/screenshots/`.
