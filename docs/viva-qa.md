# Viva questions and answers

Short answers to the questions we expect in the viva, grouped by topic and owner. The numbers come from `docs/findings.md`, `docs/qa_report.md` and the pipeline outputs in `data/processed/` (the analysis and model summaries, `lag_summary.csv`, `interp_cv.csv`, `moran.csv`, `metrics.csv`).

## 1. Project overview (all)

**Q1. What is the project in one sentence?**
It links stubble fires in Punjab and Haryana to PM2.5 in Delhi. We go from satellite fires to wind transport, then to the delay before PM2.5 responds, then to a 24/48 h forecast, and we show the results in a public web GIS.

**Q2. What are the three research questions?**
1. Where and when do the fires concentrate, and did this shift between 2023 and 2025?
2. What is the lag between upwind fires and Delhi PM2.5, and under which wind and boundary-layer conditions is the impact strongest?
3. Do fire features improve 24-48 h forecasts over meteorology-only and persistence baselines?

**Q3. What is the study area and period?**
- Area: Punjab, Haryana, Delhi and Chandigarh, inside the box 72-78°E, 27-33°N.
- Period: 1 Oct-30 Nov for 2023, 2024 and 2025, plus the live 2026 season.
- Models are trained on 2023 and 2024 and tested on 2025.

**Q4. Why is Chandigarh included?**
It is a small union territory surrounded by Punjab and Haryana. Leaving it out would leave a hole in the study area and in the grid cells.

**Q5. What are the main results?**
- RQ1:
  - Primary fires fell from 31378 in 2023 to 4605 in 2025.
  - The belt stayed in the same place: the mean centre moved only 3.6 km, and Moran's I stayed high (0.84 in 2023, 0.62 in 2025).
- RQ2: the Upwind Fire Index leads PM2.5 by 6 h (r 0.37). The median transit from field to Delhi is 14-16 h.
- RQ3: fire features cut 24 h RMSE by 3.7% overall and by 9.7% in smoky hours. Only the smoky-hours gain is significant.

## 2. Data and the geodatabase (Rishi)

**Q6. Which fire data do you use and why?**
NASA FIRMS VIIRS SNPP (375 m) for 2023-2025, so all historical years come from one sensor and compare fairly. For 2026 we use NOAA-20, because the SNPP near-real-time feed is empty. NOAA-21 and MODIS are kept only for cross-checks.

**Q7. How do you clean the fires?**
In this order:
1. Confidence filter: VIIRS nominal or high; MODIS 30 or more.
2. A spatial join that keeps only fires inside the study area: two states (Punjab, Haryana) and two union territories (Chandigarh, Delhi).
3. Same-overpass dedupe: one detection per 375 m cell, keeping the highest FRP.
4. A cropland test: at least half of the 375 m disc around the fire must be WorldCover class 40.

| Season | Raw | Kept |
|---|---|---|
| 2023 | 36579 | 31378 |
| 2024 | 14512 | 9785 |
| 2025 | 9087 | 4605 |
| 2026 (NOAA-20) | 19916 | 5342 |

**Q8. Why 375 m for the dedupe and the cropland disc?**
375 m is the VIIRS I-band pixel size. Overlapping pixels at the scan edge can report one fire twice in the same overpass. Detections in the same cell on a different overpass are kept, because they are new observations.

**Q9. The cropland map is from 2021. Is that a problem?**
Very little. Rice-wheat fields in Punjab and Haryana are stable land use. The cropland step keeps 97-99% of the fires, and the median cropland fraction of the kept fires is 0.98 (`qa_report.md`), so a newer map would change very few points. It mainly removes non-field heat sources such as kilns and industry.

**Q10. What is the PM2.5 ground truth?**
OpenAQ station 8118 (New Delhi). It is the only Delhi station with free hourly history for every season. CPCB stations are not in the OpenAQ archive. Coverage over 2023-2026 is 98, 98, 89 and 64%.

**Q11. What quirks did the PM2.5 data have?**
- 2023 mixes :00 and :30 timestamps and has 349 negative values.
- The 2026 archive has no files for 28 Sep-8 Oct.
- We keep values above 0 and below 1000, round each stamp up to the hour it closes, and average readings within the same hour.

**Q12. Where does the meteorology come from?**
The Open-Meteo ERA5 archive. It gives hourly wind at 10 m and 100 m, boundary-layer height, temperature and humidity on a 0.5° grid of 13 × 13 points plus the Delhi point. The live API uses the Open-Meteo forecast. We convert speed and direction into u and v components.

**Q13. Why geoBoundaries and not GADM?**
GADM downloads timed out repeatedly. geoBoundaries is openly licensed (ODbL), and we pin it to one commit so the boundaries are reproducible. State names carry diacritics (for example Haryāna), so we select states by their ISO code, not by name.

**Q14. How are districts assigned to states?**
By a representative point of each district. A representative point is always inside the polygon, while the centroid of an odd-shaped district can fall outside it.

**Q15. Why DuckDB?**
- It is a single-file database that needs no server, so every teammate can open it.
- It runs SQL fast on columnar data and reads parquet directly.
- Its spatial extension gives `ST_Point` and `ST_Within`.
- We export a GeoPackage from it for QGIS.
- As a QA check, the DuckDB `ST_Within` counts equal the geopandas counts for every state and season (Punjab: 28961, 8212, 3687, 4740).

**Q16. What else does the QA report check?**
- Nulls in key columns (zero).
- Every point lies inside the bbox.
- A round trip to UTM and back has an error of 0.077 m.
- PM2.5 coverage per season.
- Row counts: 128345 fires, 1056720 meteorology rows, 1056720 CAMS rows and 5526 Delhi PM2.5 hours.

**Q17. Why do you need the collectors?**
CPCB live readings and the FIRMS 7-day file keep no free history. The collectors save an hourly CPCB snapshot and a daily FIRMS file for 2026. The FIRMS files overlap by six days, so missing one day loses nothing. Writes go to a temporary file and are then renamed, so a crash never leaves a half-written file.

**Q18. Why was Sentinel-5P dropped?**
It needs a Google Earth Engine account, and it was the first item on our cut line. It would add evidence of the plume, but it is not part of the fire-to-forecast chain.

## 3. Spatial analysis, RQ1 (Ranga)

**Q19. Why UTM zone 43N (EPSG:32643)?**
KDE, DBSCAN, buffers, dedupe cells and kriging all need distances in metres. A degree of longitude is about 97 km at 29°N but a degree of latitude is about 111 km, so working in degrees would distort distances. UTM 43N is centred on 75°E, the middle of our box, so distortion is small. We store data in EPSG:4326 and draw it in EPSG:3857.

**Q20. Why a 0.1° grid?**
A cell is about 10 × 11 km, which resolves districts. Burning cells still hold enough fires for stable Gi* counts. 60 × 60 cells cover the box exactly, and 1023 of them touch the study states.

**Q21. How is the KDE bandwidth chosen?**
- We use Silverman's spatial rule, the same rule ArcGIS uses: h = 0.9 × min(SD, sqrt(1/ln2) × Dm) × n^-0.2.
- We use one bandwidth, the mean over seasons (15.45 km), for every season. With different bandwidths, a change in the map could come from the smoothing and not from the fires.

**Q22. What does the KDE show?**
The peak density fell from 1.593 fires/km² in 2023 to 0.213 in 2025. The 2025-minus-2023 difference map shows the biggest drop in Sangrur and the surrounding districts.

**Q23. What are the DBSCAN settings and why?**
- eps 2 km and minPts 5, run per day in UTM metres.
- Neighbouring burning fields lie within about 2 km of each other, and five fires avoids calling any few adjacent pixels a cluster.
- We run it per day because fires on different days are separate events.
- Sensitivity, share of 2023 fires clustered:

  | eps, minPts | Share |
  |---|---|
  | 2 km, 3 | 38.3% |
  | 2 km, 5 | 15.1% |
  | 5 km, 5 | 62.6% |
  | 10 km, 3 | 91.6% |

**Q24. Most fires are DBSCAN noise. Is that a problem?**
No. It is a real result: burning is scattered. The noise share is 0.849 in 2023 and 0.99 in 2025. For the smoke paths, the noise fires are grouped by 0.1° cell and overpass hour, so all FRP is still released.

**Q25. What is the difference between KDE, DBSCAN and Gi*?**
- KDE is a smooth descriptive surface of fires per km², with no significance test.
- DBSCAN finds discrete groups of points. We use the groups as smoke sources.
- Gi* is a statistical test on counts per cell. It says where high values cluster more than chance would allow.

They answer different questions and agree on the same belt in south-west and central Punjab.

**Q26. How does Gi* work in your project?**
- Gi* compares the fire count of each cell plus its neighbours with the mean over the study cells, and gives a z-score.
- We use queen weights (8 neighbours) and binary weights, with the cell included in its own sum.
- p-values are corrected with Benjamini-Hochberg FDR at 90, 95 and 99%.
- Hot cells: 180 (2023), 189 (2024), 131 (2025).

**Q27. Why FDR and not just p < 0.05?**
We test about 1000 cells at once. At p < 0.05, about 50 cells would look significant by chance alone. FDR controls the expected share of false hot spots among the cells we flag.

**Q28. Why only cells that touch the states?**
Cells outside the states can never have a fire in our data. Including them would add hundreds of structural zeros, which would create fake cold spots and inflate Moran's I.

**Q29. Why queen and not rook contiguity?**
Fires do not line up with grid edges, and a fire field often spans a cell corner. Queen weights count the diagonal neighbours too.

**Q30. What does Moran's I show?**

| Season | I | z |
|---|---|---|
| 2023 | 0.84 | 53.3 |
| 2024 | 0.73 | 46.6 |
| 2025 | 0.62 | 41.1 |
| 2026 | 0.61 | 39.3 |

The expected value is about -0.001, and the pseudo p is 0.001, the smallest possible with 999 permutations. Fires are strongly clustered every year, and slightly less so as burning falls.

**Q31. What do the ellipses show?**
- The standard deviational ellipse runs NW-SE (rotation 135-144°) along the Punjab-Haryana belt.
- The centre moved 7.4 km by 2024 and only 3.6 km by 2025, compared with 2023.
- The major axis grew from 73.5 km to 103.3 km.
- So the remaining burning is spread more thinly over the same area, not moved somewhere else.

**Q32. How are the district statistics made?**
- We count fires per district and divide by the district's cropland area from WorldCover, giving fires per 1000 km² of cropland.
- Classes are Jenks natural breaks with k = 5, pooled over all seasons so one legend fits every year. The breaks are 108.7, 281.9, 675.0, 1080.3 and 1457.4.
- The top district changed from Sangrur (4817 fires in 2023) to Tarn Taran (575 in 2025).

**Q33. What do the distance rings show?**
Most fire mass lies roughly 200-450 km north-west of Delhi, in Punjab; the farthest fires (Pathankot) are about 450 km away. In 2023, 14288 fires (46%) were in the 200-300 km ring and 13170 (42%) beyond 300 km, against 85 within 50 km. In 2025 the 200-300 km ring held 1368 (30%) and 2256 (49%) were beyond 300 km.

**Q34. How did you interpolate the NCR stations?**
- IDW with power 2, and ordinary kriging with spherical and exponential variograms.
- Distances are in UTM km, and the variogram is fitted with 6 lags.
- Both methods are compared by leave-one-out cross-validation (LOOCV): remove one station, predict it from the others, and repeat for every station.
- This is done for 2025 and 2026 only, because the network history starts in 2025.

**Q35. Which interpolator won?**

| Target | IDW | OK spherical | OK exponential |
|---|---|---|---|
| 2025 season mean, 45 stations | 26.12 | 26.26 | 26.23 |
| 2026 season mean, 50 stations | 30.06 | 27.15 | 25.84 |

In 2025 the three are effectively tied, within 0.14 µg/m³. In 2026 exponential kriging is clearly best. On daily surfaces spherical kriging was slightly best in both years (37.02 and 34.8).

**Q36. How did you choose the variogram?**
We fit both the spherical and the exponential model and keep the one with the lower LOOCV RMSE on the season mean; exponential won both years. The 2025 season variogram has a range of about 40 km and a nugget of about 304. The 2026 season variogram is close to pure nugget, so there is little spatial structure at the city scale that season. Kriging then stays near the mean and still beats IDW, which follows noisy single stations.

**Q37. What does kriging give that IDW does not?**
A standard-error map. IDW cannot estimate how uncertain a prediction is, while kriging gives a variance at every point, which we show in the app.

## 4. Transport and lag, RQ2 (Rohith)

**Q38. How are the trajectories integrated?**
- Forward trajectories run for 48 h with a 1 h step, using the 100 m wind.
- Each step is a midpoint (RK2) step:
  1. Read the wind at the start point.
  2. Move half a step and read the wind there, half an hour later.
  3. Take the full step with that midpoint wind.
- The wind at any point is bilinear between the four nearest grid nodes and linear in time between hours.
- Metres are converted to degrees with 111320 m per degree of latitude, and 111320 × cos(latitude) per degree of longitude.

**Q39. Why RK2 and not Euler?**
Euler uses only the start-point wind, so it cuts corners when the wind turns. RK2 follows curving flow much better at almost no extra cost. A test checks that RK2 tracks a rotating wind field better than Euler.

**Q40. How do you know the integrator is right?**
- A uniform 10 km/h wind must move a parcel 480 km in 48 h; the test passes within 1%.
- A backward trajectory in steady wind retraces the forward one.
- Back trajectories from Delhi every 3 h pass over Punjab 47-63% of the time, and daily UFI agrees with them (Spearman 0.67, 0.67 and 0.54 for 2023-2025).

**Q41. Why the 100 m wind and a 0.5° grid?**
- Smoke rises above the surface layer, and the 100 m wind is less slowed by surface friction than the 10 m wind.
- The 0.5° grid (169 points) covers the whole box and keeps the downloads and the API memory small.
- Post-monsoon transport is large-scale flow, which 0.5° resolves.

**Q42. What counts as a hit?**
A path that comes within 50 km of the Delhi point (haversine distance). The first such hour is the arrival time. 50 km is roughly the size of Delhi-NCR, and it allows for some position error from a coarse wind field.

**Q43. How many seeds reach Delhi?**
19% in 2023, 24% in 2024 and 30% in 2025. The median transit is 16, 16 and 14 h.

**Q44. What is the Upwind Fire Index (UFI)?**
UFI(t) is the total FRP of all seeds whose paths reach Delhi in hour t. It combines how much is burning, whether the wind carries it to Delhi, and when it arrives. Seeds are FRP-weighted DBSCAN cluster centroids plus noise fires grouped by 0.1° cell and overpass hour.

**Q45. How did you measure the lag?**
- Cross-correlation between log(1 + UFI) and the PM2.5 anomaly at lags 0-96 h.
- Seasons are pooled, but no pair crosses a season boundary.
- The 95% interval of the peak lag comes from a moving-block bootstrap with 48 h blocks and 500 resamples.

**Q46. Why use anomalies, not raw PM2.5?**
PM2.5 has a strong daily cycle (night inversions) and a seasonal rise into November. Fires also peak in November, so two raw series would correlate just because of the season. We remove the mean for each hour of the day, and in a check we also remove a 15-day running mean.

**Q47. Why a block bootstrap?**
Hourly values are autocorrelated. Resampling single hours would treat them as independent and give intervals that are far too narrow. 48 h blocks keep the short-range dependence inside each block.

**Q48. The proposal expected 1-2 days. Why is the UFI lag only about 6 h?**
UFI is already timed at arrival, because the trajectory has done the transport. So the 6 h lag is the response of PM2.5 after the smoke arrives. The transport delay shows when the same fires are timed at burning: that series peaks at 16 h, matching the 14-16 h median transit. The 1-2 day idea came from correlating raw fire totals with PM2.5, which here gives no clear peak (r 0.06).

**Q49. How strong is the lag result?**
- UFI: peak r 0.372 at 6 h, 95% interval of the lag 0-7 h, 4181 hourly pairs.
- After also removing the 15-day trend: r 0.264 at 5 h.
- All-area FRP without wind: r 0.06.

So using the wind is what makes the fire signal visible.

**Q50. Under which conditions is the link strongest?**
We split the hours into terciles of the wind speed and the BLH at Delhi.
- Wind: r 0.29 in calm hours, against 0.43 in mid and high wind. Wind carries the smoke, while calm hours are dominated by local sources.
- BLH: in the low tercile the peak is at 0 h (r 0.33). The mid and high terciles peak at 5 and 8 h.

**Q51. Why does a low boundary layer amplify the effect?**
The boundary layer is the mixed layer near the ground. When it is shallow, the same amount of smoke is mixed into less air, so the concentration at the ground is higher and rises immediately. That is why the low-BLH response peaks at 0 h. To be honest about it, the strongest correlation is in the mid-BLH tercile (0.42), so low BLH mainly changes the timing.

**Q52. What if the wind data are wrong?**
A direction error moves the paths sideways, and a speed error shifts the arrival time. The 50 km buffer absorbs some position error, and the backward check agrees with the forward hits. We did not run a perturbed-wind test. That is a limitation. In live use the wind is a forecast, so the error is larger.

## 5. Forecasting, RQ3 (Rohith)

**Q53. What exactly do you forecast?**
At each issue hour t, two targets at station 8118:
- the mean PM2.5 over the next 24 h;
- the mean PM2.5 over hours 24-48.

Each window needs at least 18 of its 24 hours.

**Q54. What features does the model use?**
- PM2.5 now, lags of 1-48 h, the 24 h mean and the 24 h change.
- Meteorology at Delhi now and averaged over the target window.
- Hour of day and day of year.

That is the met set, 27 features. The met + fire set (35 features) adds past UFI, the expected UFI for the target window from seeds already released, and FRP within the 50-300 km rings.

**Q55. How do you prevent leakage?**
- Every feature uses only values at or before the issue time.
- The expected UFI counts only seeds released at or before t.
- Cross-validation is time-ordered: each fold trains on earlier blocks only, with a 48 h gap.
- The test season 2025 is never used for tuning.
- The CAMS bias correction is fitted on the training seasons only.
- A test changes every value after a cut time and checks that no feature issued before the cut changes.

**Q56. Is there anything optimistic left?**
Yes. In the test season the window meteorology is the reanalysis, a perfect weather forecast, and the expected-UFI paths use reanalysis wind too. This isolates the fire signal, but live skill will be lower. The live API uses the real Open-Meteo forecast.

**Q57. Why XGBoost?**
We have about 2900 training hours of mixed tabular features with non-linear effects. Gradient-boosted trees work well with this, need no scaling and give exact SHAP values. The chosen models are small: depth 3, with 200 trees (met) or 400 trees (met + fire), and a learning rate of 0.03.

**Q58. What is the log-ratio target?**
The model predicts log(y / persistence), and the forecast is persistence × exp(prediction). 2025 was cleaner than the training years (season means 143.0 against about 161). A model of the level learned "PM2.5 is about 160" and ran high in 2025. The ratio form learns relative change, which carries over to cleaner or dirtier seasons. It was chosen by training CV (24 h CV RMSE 60.45 against about 79 for the level target), not by the test set.

**Q59. What is persistence and why compare with it?**
Persistence says the next 24 h mean equals the last 24 h mean. Smog episodes last days, so it is a strong baseline (R² 0.712 at 24 h). A model that cannot beat it is not useful.

**Q60. What are the test scores?**
2025 season, 1172 hours at 24 h.

| Model | RMSE | MAE | R² |
|---|---|---|---|
| Persistence | 42.16 | 30.4 | 0.712 |
| XGBoost met | 41.32 | 30.35 | 0.724 |
| XGBoost met + fire | 39.78 | 29.24 | 0.744 |
| LSTM | 44.95 | 32.41 | 0.673 |
| CAMS bias-corrected | 68.48 | 59.19 | 0.241 |

At 48 h, met + fire is again best (RMSE 50.22, R² 0.595).

**Q61. Is the 3.7% gain significant?**
Not overall. The 95% block-bootstrap interval for 24 h is -5.3% to 10.2%, which includes zero. On the smoky third of hours (highest expected UFI, 375 hours) the gain is 9.7% with an interval of 1.9% to 17.2%, which is significant. At 48 h neither gain is significant (2.7% overall, 5.3% smoky). Fire information helps when smoke is actually coming, and most hours have little arriving smoke.

**Q62. Why does the LSTM lose?**
- We have only two training seasons, about 2900 overlapping hourly rows, and the LSTM has more parameters to fit.
- Trees are known to do better on small tabular data.
- It also transferred poorly to the cleaner 2025 season (bias +10.45 at 24 h, against -5.11 for XGBoost).
- We kept it small (one layer of 32 units, with early stopping), but it still lost.

**Q63. Why does CAMS do so badly?**
- CAMS is a global model at about 0.4°, so it cannot resolve the city.
- It uses its own fire emissions and transport.
- At Delhi it reads about 61 µg/m³ low: bias -61.08, R² -0.326.
- Even after a linear bias correction (RMSE 68.48) it is worse than persistence, because it also misses the timing (hourly r with the station 0.52).
- We even used the CAMS analysis rather than an archived forecast, which favours CAMS.

**Q64. What does SHAP show?**
At 24 h:

| Rank | Feature | Mean abs SHAP |
|---|---|---|
| 1 | Past 24 h PM2.5 mean | 0.092 |
| 2 | North-south 100 m wind over the window | 0.052 |
| 3 | Day of year | 0.050 |
| 4 | Expected UFI for the window | 0.042 |

In log-ratio units, 0.04 is about a 4% change in the forecast. The dependence plot shows the forecast rising with expected UFI. At 48 h the fire feature that ranks highest is FRP in the 200 km ring (7th).

**Q65. How is the live forecast made?**
- The API takes the last 72 h of station 8118, the Open-Meteo forecast and the live fires.
- It builds features with the same function used in training. A test checks that the live window reproduces a training row exactly.
- It runs the saved XGBoost models.
- The issue hour is the last hour with a PM2.5 reading, and the card is flagged stale if that reading is more than 12 h old.

## 6. Web GIS and architecture (Santosh)

**Q66. What is the architecture?**
Three tiers.
- A Python pipeline run offline. It writes static files into `web/public/data/` plus the saved models.
- A FastAPI server on Render's free tier for the live layers and the live forecast.
- A React + Vite web app with MapLibre and deck.gl, hosted as a Render static site.

Both parts are on Render: the API is a free web service and the front end is a static site.

**Q67. Why static files?**
Replay, Analysis, Forecast and Methods read only static files, so they work even when the free API is asleep (it can take about a minute to wake). Only the Live view and the live forecast card call the API. The demo cannot fail because of the server.

**Q68. How does the API cache work?**
- Each feed has a time-to-live: fires 15 min, wind 3 h, CAMS 1 h, stations and PM2.5 30 min.
- There is one lock per key, so many requests trigger one refresh.
- If a refresh fails, the API serves the last good value and retries after 60 s.
- An error is returned only if there was never a value.

**Q69. How does the API stay under 512 MB?**
It installs only the light packages: no geopandas, rasterio, scikit-learn or torch. It peaks at about 210 MB. The cropland and state tests are folded into a 0.005° bit-packed raster of about 30 kB. Live seeds are grouped by cell and hour instead of DBSCAN.

**Q70. What are the modes in the app?**
- Live: today's fires, wind particles, smoke paths, a kriged NCR surface and the forecast card.
- Replay: a season played hour by hour, with fires, smoke paths, back paths, wind and a PM2.5/UFI chart.
- Analysis: KDE, Gi*, clusters, districts, ellipses and the PM2.5 surfaces, with a swipe to compare two seasons.
- Forecast: test-season predictions against observations, the scores and SHAP.
- Methods: the pipeline, the GIS operations, the sources with their licences, and the limitations.

**Q71. Why MapLibre and deck.gl?**
MapLibre is an open-source vector basemap with a scale bar and a compass. deck.gl draws many points and animated paths on the GPU, for example the trips layer for the smoke and the fading fires. They share one camera through the deck.gl overlay.

**Q72. How are the wind particles drawn?**
It is a small hand-written canvas layer. 2500 particles move with the 100 m wind, sampled with the same bilinear and time interpolation as the Python code. Each frame fades the canvas slightly to leave trails. Particles respawn after 90 frames or when they leave the grid.

**Q73. How do the raster overlays line up with the basemap?**
Each GeoTIFF is warped to Web Mercator (EPSG:3857) before it is exported as a PNG, then placed by its corner coordinates. A raster left in latitude and longitude would be stretched north-south on a Mercator map.

**Q74. Why are times shown in IST but stored in UTC?**
The satellites, ERA5 and the models all work in UTC, so the pipeline uses UTC throughout and never mixes time zones. People in Delhi read PM2.5 in IST, so the web converts at display time.

## 7. Limitations (all)

**Q75. What are the limits of using one station?**
One point cannot represent all of Delhi, and it also sees local traffic and other sources. We frame every result as "at New Delhi station 8118". We use CAMS as a gridded check and 45-54 NCR stations for the 2025-2026 surfaces. A city-wide answer would need the full CPCB history, which is not freely available.

**Q76. How does the VIIRS overpass timing affect the results?**
VIIRS passes over about twice a day. 94-99% of our kept fires are from the early-afternoon pass, around 12:30-14:30 IST. Fires lit after the pass, short fires, and fires under smoke or cloud are missed. So the counts are a lower bound, and FRP is a snapshot, not a daily total. If farmers burn later in the day to avoid the pass, the real drop since 2023 would be smaller than the satellite drop.

**Q77. Is ERA5 at 0.5° too coarse?**
It cannot resolve local flows such as valley winds, and the paths are two-dimensional, with no vertical mixing or deposition. But the transport over 200-450 km is large-scale flow, the 50 km buffer absorbs small errors, and the backward check agrees with the forward hits.

**Q78. Is the drop in fires real or an artefact?**
- Mostly real in terms of what the satellite sees. The same sensor and the same filters are used for 2023-2025, and the cropland step removes only 1-3% each year.
- Overpass avoidance could make part of the drop apparent rather than real; we cannot test that with our data.

**Q79. What would you do with more time?**
- A perturbed-wind sensitivity test for the trajectories.
- More stations as ground truth.
- Archived weather forecasts instead of reanalysis in the test.
- Sentinel-5P or aerosol optical depth as a plume check.
- A longer training period.
