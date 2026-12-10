<div class="title">
<h1>From Farm Fires to Delhi Smog: SmokeTrace</h1>
<p class="sub">Satellite-based spatio-temporal monitoring, replay and forecasting of stubble-burning impact on urban air quality</p>
<table>
<thead><tr><th>Team member</th><th>Roll number</th></tr></thead>
<tbody>
<tr><td>Santosh</td><td>BT2024012</td></tr>
<tr><td>Rishi Raj</td><td>BT2024017</td></tr>
<tr><td>Ranga Reddy</td><td>BT2024185</td></tr>
<tr><td>Rohith</td><td>IMT2025055</td></tr>
</tbody>
</table>
<p class="meta">GIS course project, final report<br>December 2026</p>
</div>


## Abstract

<div class="abstract">

Every October and November, paddy-residue burning in Punjab and Haryana coincides with the worst air of the year in Delhi. SmokeTrace is a GIS that links satellite fire detections, hourly wind fields and ground PM2.5 for the 2023-2025 burning seasons and the live 2026 season. VIIRS fires were filtered by confidence, clipped to the study states, de-duplicated and kept only on cropland, then stored with ERA5 meteorology and CAMS fields in a DuckDB spatial geodatabase. Kernel density, Getis-Ord Gi*, Moran's I, DBSCAN, standard deviational ellipses and district zonal statistics show that primary fire detections fell from 31378 in 2023 to 4605 in 2025 (85%), while the burning belt in south-west and central Punjab stayed in place (mean centre shift 3.6 km). Forward RK2 trajectories through the hourly 100 m wind reached Delhi in 19-30% of cases with a median transit of 14-16 h. An Upwind Fire Index (UFI) built from the arriving trajectories leads PM2.5 anomalies at New Delhi by 6 h (r = 0.37), while total fire power without wind shows no clear link. On a held-out 2025 test, fire features cut the 24 h XGBoost forecast RMSE to 39.8 µg/m³ (R² 0.74), 9.7% better than meteorology alone in the smokiest third of hours, and placed 69.4% of forecasts in the correct CPCB AQI band (persistence 64.8%), with 98% within one band. Interpolation, trajectory and processing errors are also measured. Results are delivered in a web GIS with live, replay, analysis and forecast modes.

</div>

**Keywords:** stubble burning; VIIRS active fire; PM2.5; smoke trajectories; hotspot analysis; forecast accuracy; web GIS; Delhi.

## 1 Introduction

Paddy residue in Punjab and Haryana is often burned in October and early November to clear fields for wheat. In the same weeks the winds over north-west India turn north-westerly and the boundary layer becomes shallow, so the smoke reaches Delhi and is trapped near the ground. PM2.5 in Delhi often exceeds 300 µg/m³, several times the national 24-hour standard of 60 µg/m³, and transport-model studies attribute 7-78% of peak enhancements to these fires (Cusworth et al., 2018). The data to study this link (FIRMS fires, reanalysis wind, station PM2.5) are open but usually studied separately. SmokeTrace combines them in one geodatabase, applies standard GIS analysis and presents the results in a live and replayable web GIS.

The objectives from our proposal were to (1) build a spatio-temporal geodatabase of fires, meteorology and PM2.5 for 2023-2025 plus live 2026; (2) map fire hotspots and trends; (3) quantify the lag between upwind fires and Delhi PM2.5 using wind trajectories; (4) forecast Delhi PM2.5 24-48 h ahead and measure the value of fire information; and (5) deliver an interactive web GIS. They lead to three research questions:

- **RQ1.** Where and when do stubble fires concentrate, and has the pattern shifted between 2023 and 2025?
- **RQ2.** What is the lag between upwind fire activity and Delhi PM2.5, and under which wind and boundary-layer conditions is it strongest?
- **RQ3.** Does satellite fire information improve 24-48 h PM2.5 forecasts over meteorology-only and persistence baselines, and how accurate are they?

## 2 Study area and data

The study area is Punjab, Haryana, Chandigarh and Delhi NCT inside 72-78°E, 27-33°N (Figure 1), a flat alluvial plain under rice-wheat rotation with 80643 km² of WorldCover cropland. The Delhi reference point is 28.6139°N, 77.2090°E and the season is 1 October-30 November. Most burning lies 200-450 km north-west of Delhi, so any fire-PM2.5 link should be lagged by most of a day.

![Study area with the 55 districts, the 50-300 km rings around Delhi and the analysis box. Source: geoBoundaries ADM1/ADM2; rings buffered in EPSG:32643.](../figures/maps/study_area.png)

Table 1 lists the datasets, all free. Fires come from NASA FIRMS (NASA FIRMS, 2026): the VIIRS 375 m product (Schroeder et al., 2014) and MODIS C6.1 (Giglio et al., 2016). VIIRS SNPP is the primary 2023-2025 series because one sensor and algorithm makes years comparable and its 375 m pixels catch small agricultural fires that MODIS misses (Vadrevu and Lasko, 2018); its live feed was empty, so 2026 uses NOAA-20. Meteorology is ERA5 (Hersbach et al., 2020) via Open-Meteo (Zippenfenig, 2023), with CAMS PM2.5 (Copernicus Atmosphere Monitoring Service, 2026), land cover from ESA WorldCover (Zanaga et al., 2022) and boundaries from geoBoundaries (Runfola et al., 2020), selected by ISO code because names carry diacritics. Ground truth is OpenAQ (2026) station 8118, the only Delhi station with free hourly history for every season (coverage 98%, 98%, 89% and 64% of season hours in 2023-2026). We kept values in 0-1000 µg/m³, assigned each reading to the hour it closes and averaged within the hour, which handles the archive's mixed :00/:30 stamps and 349 negative values in 2023.

<p class="tcap">Datasets used.</p>

| Dataset | Source | Resolution | Period | Licence |
|---|---|---|---|---|
| Active fires, VIIRS SNPP (primary) | NASA FIRMS archive | 375 m, ~2 overpasses/day | 2023-2025 seasons | NASA open data |
| Active fires, VIIRS NOAA-20/21, MODIS | FIRMS archive, area API, 7-day files | 375 m / 1 km | 2023-2026 | NASA open data |
| Wind 10/100 m, BLH, T, RH | ERA5 via Open-Meteo; forecast for live | Hourly, 169 points on 0.5° grid | 2023-2026; 48 h live | CC BY 4.0 |
| PM2.5, AOD | CAMS via Open-Meteo | Hourly, ~0.4° | 2023-2026 | CC BY 4.0 |
| Ground PM2.5, New Delhi | OpenAQ archive, station 8118 | Hourly, point | 2023-2026 | CC BY 4.0 |
| Ground PM2.5, Delhi-NCR | OpenAQ v3 API | Hourly, 58-60 stations | 2025-2026 | CC BY 4.0 |
| Land cover (cropland, class 40) | ESA WorldCover 2021 v200 | 10 m | 2021 | CC BY 4.0 |
| District and state boundaries | geoBoundaries (pinned) | Polygons | Current | ODbL |

## 3 Methods

A Python pipeline runs five stages (`fetch`, `build`, `analyse`, `model`, `export`; Figure 2). The export stage writes static layers for the web GIS and a FastAPI service adds live layers and the live forecast.

<figure class="flow"><img src="flowchart.png" alt=""><figcaption>Methods workflow from the data sources to the research questions and the web GIS.</figcaption></figure>

### 3.1 CRS, pre-processing and geodatabase

Data are stored in EPSG:4326. Every distance or area operation (deduplication, KDE, DBSCAN, buffers, ellipses, kriging) runs in UTM zone 43N (EPSG:32643), whose central meridian at 75°E is the centre of the study box; at 29°N a degree of longitude is 97 km but a degree of latitude 111 km, so degrees would distort distances. Web rasters are warped to EPSG:3857. Fires pass four filters: VIIRS nominal/high confidence (MODIS ≥ 30); a spatial join to the study states; same-overpass deduplication on a 375 m UTM grid keeping the highest FRP; and a cropland test keeping a fire only if at least 50% of WorldCover pixels within 375 m are class 40 (windowed raster reads). Fires are then aggregated to a 0.1° fishnet (1023 cells touch the study states). Meteorology on a 13 × 13 grid at 0.5° is converted to u and v. All tables go into DuckDB with the spatial extension, with a GeoPackage export for QGIS and a QA report.

### 3.2 Spatial analysis (RQ1)

Per season, using PySAL (Rey and Anselin, 2007) and scikit-learn (Pedregosa et al., 2011): **Gaussian KDE** on a 1 km grid with one Silverman bandwidth (Silverman, 1986) for all seasons (15.45 km) so maps compare fairly; **DBSCAN** (Ester et al., 1996) per day with eps 2 km and 5 fires, giving hulls and FRP-weighted centroids, with a sensitivity run over eps 2-10 km; **Getis-Ord Gi\*** (Getis and Ord, 1992; Ord and Getis, 1995) on 0.1° counts with queen weights and Benjamini-Hochberg FDR correction (Benjamini and Hochberg, 1995); **global Moran's I** (Moran, 1950) with 999 permutations; **mean centre and standard deviational ellipse** (Lefever, 1926); **district zonal statistics** of fires per 1000 km² cropland with pooled Jenks breaks (Jenks, 1967); **buffer rings** of 50-300 km around Delhi; and **interpolation** of NCR station PM2.5 to a 0.5 km grid by IDW with power 2 (Shepard, 1968) and ordinary kriging (Matheron, 1963), compared by leave-one-out cross-validation (LOOCV).

### 3.3 Trajectories, UFI and lag (RQ2)

Seeds are FRP-weighted DBSCAN centroids, plus noise fires grouped by 0.1° cell and overpass, so all fire power is released. Each seed is advected forward for 48 h with a 1 h midpoint (RK2) step through the hourly 100 m wind, interpolated bilinearly in space and linearly in time. A trajectory hits when it first enters the 50 km Delhi buffer; that hour is its arrival. The **Upwind Fire Index** is UFI(t) = Σ FRP of seeds whose trajectories reach Delhi in hour t. Backward 48 h trajectories from Delhi every 3 h give an independent check. For the lag, the hour-of-day mean is removed from PM2.5 (a second run also removes a 15-day running mean), and log(1 + fire series) is cross-correlated with the anomaly at 0-96 h, pooled over 2023-2025. The 95% interval of the peak lag comes from a 48 h moving-block bootstrap (Künsch, 1989) with 500 resamples, repeated within terciles of wind speed and boundary-layer height (BLH).

### 3.4 Forecasting and accuracy measures (RQ3)

At each issue hour we predict mean PM2.5 at station 8118 over the next 24 h and over hours 24-48. The meteorology set (27 features) holds current and lagged PM2.5, Delhi meteorology and calendar terms; the fire set (35) adds past UFI, expected UFI for the target window from seeds already released, total FRP and ring FRP. We train on 2023-2024 and test on 2025: persistence, XGBoost (Chen and Guestrin, 2016) with each feature set, a 32-unit LSTM (Hochreiter and Schmidhuber, 1997) and CAMS raw and bias-corrected. Hyper-parameters and the target form (level or log-ratio to persistence) were chosen by five time-ordered folds with a 48 h gap. A unit test changes every value after a cut time and checks that no earlier feature changes (leakage guard). SHAP (Lundberg and Lee, 2017) explains the fire model.

Accuracy is measured in two ways. **Continuous errors:** RMSE, MAE, R² and bias in µg/m³, and the skill gain of fire over meteorology as relative RMSE reduction with a 95% block-bootstrap interval, overall and in the smoky third of hours (highest expected UFI). **Categorical accuracy:** observed and forecast means are put in the six CPCB AQI bands for PM2.5 (Good 0-30, Satisfactory 31-60, Moderate 61-90, Poor 91-120, Very Poor 121-250, Severe > 250 µg/m³) and compared in a confusion matrix, giving exact-band accuracy and within-one-band accuracy. Treating "Very Poor or worse" as an alert, we report the probability of detection POD = hits / (hits + misses), the false alarm ratio FAR = false alarms / (hits + false alarms) and the critical success index CSI = hits / (hits + misses + false alarms).

## 4 Results

### 4.1 RQ1: Where fires concentrate and how the pattern changed

Table 2 shows each cleaning step. The study-state clip removes the most points; the cropland test removes only 1-3%, mainly non-field heat sources such as brick kilns (median cropland fraction of kept fires 0.98). Primary detections fell 85% from 2023 to 2025: Punjab from 28961 to 3687 (87%) and Haryana from 2405 to 907 (62%).

<p class="tcap">Primary fire counts after each cleaning step (<code>docs/qa_report.md</code>).</p>

| Season | Sensor | Raw | Confidence | Study states | Deduplicated | Cropland (kept) | FRP sum (MW) |
|---|---|---|---|---|---|---|---|
| 2023 | SNPP | 36579 | 34920 | 32645 | 31611 | 31378 (99%) | 198538 |
| 2024 | SNPP | 14512 | 13270 | 10176 | 9911 | 9785 (99%) | 50092 |
| 2025 | SNPP | 9087 | 8026 | 4908 | 4748 | 4605 (97%) | 24565 |
| 2026 | NOAA-20 | 19916 | 18725 | 5679 | 5501 | 5342 (97%) | 28659 |

KDE (Figure 3) places the densest burning in south-west and central Punjab every season, with peak density falling from 1.593 to 0.407 and 0.213 fires/km². Gi\* finds a contiguous hot-spot belt in the same area each season (180, 189 and 131 hot cells; Figure 4), and Moran's I stays high and significant while easing from 0.84 to 0.62 (Table 3).

<figure class="row3"><img src="../figures/maps/kde_2023.png" alt=""><img src="../figures/maps/kde_2024.png" alt=""><img src="../figures/maps/kde_2025.png" alt=""><figcaption>Kernel density of primary fires, 2023, 2024 and 2025 (bandwidth 15.45 km, 1 km cells, EPSG:32643). Source: NASA FIRMS VIIRS SNPP (cleaned); geoBoundaries.</figcaption></figure>

<figure class="row3"><img src="../figures/maps/gistar_2023.png" alt=""><img src="../figures/maps/gistar_2024.png" alt=""><img src="../figures/maps/gistar_2025.png" alt=""><figcaption>Getis-Ord Gi* hot and cold spots on the 0.1° grid (queen weights, FDR 90/95/99%), 2023-2025. Source: NASA FIRMS VIIRS SNPP (cleaned); geoBoundaries; EPSG:32643.</figcaption></figure>

<p class="tcap">Global Moran's I (1023 cells, 999 permutations), Gi* cells and standard deviational ellipses (<code>moran.csv</code>, <code>summary.json</code>).</p>

| Season | Moran's I | z | Pseudo p | Hot / cold cells | Ellipse axes (km) | Ellipse area (km²) | Centre shift from 2023 |
|---|---|---|---|---|---|---|---|
| 2023 | 0.842 | 53.3 | 0.001 | 180 / 0 | 73.5 × 48.4 | 11165 | - |
| 2024 | 0.727 | 46.6 | 0.001 | 189 / 32 | 89.8 × 52.8 | 14875 | 7.4 km at 146° |
| 2025 | 0.621 | 41.1 | 0.001 | 131 / 0 | 103.3 × 51.9 | 16828 | 3.6 km at 159° |
| 2026 | 0.614 | 39.3 | 0.001 | 169 / 0 | - | - | - |

The decline was steepest in the former core districts (Figure 5): Sangrur fell from 4817 to 434 fires (-91%), and Bathinda, Firozpur, Moga and Barnala by 88-98%; 38 of 55 districts decreased. The ellipses stay elongated NW-SE (rotation 135-144°) while growing, and the mean centre barely moved (Figure 6). DBSCAN placed 15.1%, 3.9% and 1.0% of fires in clusters in 2023-2025; this share depends strongly on eps (91.6% at 10 km), so only its trend is meaningful. By distance, 88% of 2023 fires lay beyond 200 km of Delhi and only 85 within 50 km.

<figure class="pair"><img src="../figures/maps/kde_diff_2025_2023.png" alt=""><img src="../figures/maps/choropleth_change.png" alt=""><figcaption>Change from 2023 to 2025: kernel density difference (left) and district fire counts (right). Source: NASA FIRMS VIIRS SNPP (cleaned); geoBoundaries; EPSG:32643.</figcaption></figure>

<figure class="pair"><img src="../figures/maps/ellipses.png" alt=""><img src="../figures/maps/dbscan_peak_day.png" alt=""><figcaption>Mean centres and standard deviational ellipses by season (left); DBSCAN clusters and noise on the 2024 peak day, 18 November (right). Source: NASA FIRMS VIIRS SNPP (cleaned); geoBoundaries; EPSG:32643.</figcaption></figure>

**Answer to RQ1.** Fires concentrate in south-west and central Punjab, 200-450 km north-west of Delhi, in late October and November. Burning seen by VIIRS fell 85% from 2023 to 2025 but stayed in the same belt, becoming more dispersed within it.

### 4.2 RQ2: Lag between upwind fires and Delhi PM2.5

Between 19% and 30% of seeds reached the Delhi buffer within 48 h, with a median transit of 14-16 h (Table 4, Figure 7). Back trajectories from Delhi crossed Punjab 47-63% of the time, and the daily UFI agrees with that share (Spearman 0.54-0.67).

<p class="tcap">Forward trajectory hits and the backward check (<code>summary.json</code>).</p>

| Season | Seeds | Seeds reaching Delhi | FRP reaching Delhi | Median transit | Back trajectories over Punjab | Spearman, daily UFI vs back share |
|---|---|---|---|---|---|---|
| 2023 | 10541 | 19% | 17% | 16 h | 63% | 0.67 |
| 2024 | 5396 | 24% | 26% | 16 h | 47% | 0.67 |
| 2025 | 3192 | 30% | 28% | 14 h | 62% | 0.54 |
| 2026 | 3569 | 24% | 21% | 16 h | 63% | 0.54 |

<figure class="pair"><img src="../figures/maps/trajectories_peak_day.png" alt=""><img src="../figures/maps/lag_chart.png" alt=""><figcaption>Forward trajectories on 18 November 2024, with paths reaching the 50 km Delhi buffer highlighted (left); cross-correlation of fire series with PM2.5 anomalies at New Delhi, 0-96 h, with the 95% bootstrap band (right). Source: NASA FIRMS; ERA5 100 m wind; OpenAQ station 8118.</figcaption></figure>

UFI timed by arrival peaks at 6 h with r = 0.37 (95% interval of the lag 0-7 h, 4181 hourly pairs; Table 5); with the 15-day trend also removed, r = 0.26 at 5 h. The same hitting fires timed by burning peak at 16 h, matching the transit, while total FRP without wind has no clear peak (r < 0.06). UFI already contains the transport time, so its 6 h lag is the PM2.5 build-up after arrival; the field-to-response delay is about 20 h. The link is weaker in calm hours (r = 0.29) than in moderate or strong wind (0.43-0.44), and with a low boundary layer the response is immediate (peak at 0 h, r = 0.33) against 5-8 h otherwise. Against CAMS PM2.5, UFI peaks only at 89 h; CAMS uses its own fire emissions (GFAS; Kaiser et al., 2012) and does not reproduce station timing.

<p class="tcap">Peak cross-correlation with PM2.5 anomalies at station 8118, 2023-2025 pooled (<code>lag_summary.csv</code>).</p>

| Fire series or stratum | Hours | Peak lag | Peak r | 95% interval of lag |
|---|---|---|---|---|
| UFI by arrival (diurnal removed) | 4181 | 6 h | 0.372 | 0-7 h |
| UFI by arrival (diurnal + 15-day trend removed) | 4181 | 5 h | 0.264 | 0-7 h |
| FRP of hitting seeds, timed by burning | 4181 | 16 h | 0.076 | 0-46 h |
| All FRP in study area | 4181 | no clear peak | 0.059 | - |
| UFI, wind speed low / mid / high tercile | ~1400 each | 6 / 2 / 4 h | 0.29 / 0.43 / 0.44 | 0-20 / 1-15 / 2-28 h |
| UFI, BLH low / mid / high tercile | ~1400 each | 0 / 5 / 8 h | 0.33 / 0.42 / 0.39 | 0-23 / 0-18 / 2-13 h |

**Answer to RQ2.** UFI leads PM2.5 anomalies at New Delhi by about 6 h after arrival, and smoke takes 14-16 h from field to city, about 20 h in total, shorter than the expected one to two days. The link is strongest under moderate to strong wind; a low boundary layer makes the response immediate.

### 4.3 RQ3: Forecast value of fire information

Table 6 gives continuous errors on 2025. Persistence is strong (R² 0.71 at 24 h) because smog episodes last days. The fire model is best at both horizons: RMSE 39.8 µg/m³, MAE 29.2 µg/m³ and R² 0.74 at 24 h. The overall 24 h gain over meteorology-only is 3.7% (95% interval -5.3 to 10.2%), not significant; in the smoky third of hours (375 hours) it is 9.7% (1.9 to 17.2%), significant. At 48 h the gains are 2.7% and 5.3% with intervals including zero. The log-ratio target was needed because 2025 was cleaner than the training seasons (season mean 143.0 against 160.7 and 161.8 µg/m³); it was chosen by training-season CV (RMSE 60.45 against about 79 for the level target). The LSTM lost to persistence with only about 2900 training rows, and CAMS reads 61 µg/m³ low.

<p class="tcap">Continuous forecast errors on 2025, µg/m³; 1172 forecasts at 24 h, 1132 at 48 h (<code>data/processed/model/metrics.csv</code>).</p>

| Model | RMSE 24 h | MAE 24 h | R² 24 h | Bias 24 h | RMSE 48 h | MAE 48 h | R² 48 h | Bias 48 h |
|---|---|---|---|---|---|---|---|---|
| Persistence | 42.16 | 30.40 | 0.712 | -3.24 | 51.99 | 40.52 | 0.566 | -7.72 |
| XGBoost, meteorology | 41.32 | 30.35 | 0.724 | -1.83 | 51.61 | 38.08 | 0.572 | -7.54 |
| XGBoost, met + fire | **39.78** | **29.24** | **0.744** | -5.11 | **50.22** | **37.47** | **0.595** | -9.81 |
| LSTM, met + fire | 44.95 | 32.41 | 0.673 | 10.45 | 54.97 | 40.87 | 0.514 | 5.96 |
| CAMS, raw | 90.54 | 64.59 | -0.326 | -61.08 | 92.30 | 66.89 | -0.369 | -63.74 |
| CAMS, bias-corrected | 68.48 | 59.19 | 0.241 | 16.75 | 66.15 | 57.93 | 0.297 | 15.03 |

**Confusion matrix and categorical accuracy.** Table 7 and Figure 8 score the forecasts as AQI bands. At 24 h the fire model puts 69.4% of forecasts in the correct band against 64.8% for persistence and 66.2% for meteorology only, and 98.0% within one band. It detects 88.5% of Very Poor or worse windows with a false alarm ratio of 13.6% (CSI 0.777), the best CSI of all models. The confusion matrix is almost entirely on and next to the diagonal: no forecast is more than two bands off. The main confusions are between neighbouring high bands: 44% of Poor windows were forecast as Very Poor, and 51% of Severe windows as Very Poor, so the model under-calls the most extreme days. At 48 h exact accuracy falls to 59.5% (persistence 53.2%), and Severe is almost never forecast (4 of 98), because the log-ratio target damps large jumps. CAMS raw detects only 14% of alerts because of its low bias.

<p class="tcap">AQI band accuracy and Very Poor+ alert scores on 2025 (<code>data/processed/model/categories.csv</code>).</p>

| Model | Accuracy 24 h | Within one band 24 h | POD 24 h | FAR 24 h | CSI 24 h | Accuracy 48 h | CSI 48 h |
|---|---|---|---|---|---|---|---|
| Persistence | 64.8% | 98.3% | 0.846 | 0.143 | 0.742 | 53.2% | 0.663 |
| XGBoost, meteorology | 66.2% | 98.6% | 0.864 | 0.141 | 0.756 | **60.3%** | 0.743 |
| XGBoost, met + fire | **69.4%** | 98.0% | 0.885 | **0.136** | **0.777** | 59.5% | **0.748** |
| LSTM, met + fire | 63.2% | 99.6% | 0.895 | 0.186 | 0.743 | 54.2% | 0.684 |
| CAMS, raw | 30.7% | 67.9% | 0.144 | 0.000 | 0.144 | 28.5% | 0.126 |
| CAMS, bias-corrected | 31.7% | 74.6% | 0.874 | 0.388 | 0.562 | 33.7% | 0.554 |

<figure class="cm"><img src="../figures/maps/confusion_matrix.png" alt=""><figcaption>Confusion matrix of observed against forecast CPCB AQI band for the XGBoost met + fire model on the 2025 test season, 24 h (left) and 48 h (right); counts and row percentages. Source: OpenAQ station 8118; <code>confusion_24.csv</code>, <code>confusion_48.csv</code>.</figcaption></figure>

SHAP ranks the last 24 h PM2.5 mean first (0.092 log-ratio units), then the north-south 100 m wind (0.052), day of year (0.050) and the expected UFI for the window (0.042, fourth of 35; Figure 9); the forecast rises steadily with expected UFI.

<figure class="pair"><img src="../figures/shap_summary_24h.png" alt=""><img src="../figures/shap_dependence_ufi_next24.png" alt=""><figcaption>SHAP summary of the 24 h met + fire model (left) and dependence on expected UFI (right), 2025 test season.</figcaption></figure>

**Answer to RQ3.** Yes, modestly. Fire information through the expected UFI gives the lowest RMSE at both horizons and the highest 24 h band accuracy (69.4%) and alert CSI. The gain is significant only in smoky hours (9.7%), exactly when it matters.

### 4.4 Accuracy and error assessment of the GIS chain

Table 8 gathers the error measures for every step, not only the forecast.

<p class="tcap">Accuracy and error measures across the pipeline.</p>

| Step | Check | Result | Source |
|---|---|---|---|
| Reprojection | Max round-trip error EPSG:32643 to 4326, all fire points | 0.077 m | `qa_report.md` |
| Spatial join | DuckDB `ST_Within` counts vs geopandas join per state and season | Identical | `qa_report.md` |
| Cropland mask | Fires removed; median cropland share of kept fires | 1-3%; 0.98 | Table 2 |
| Live fire mask | Live raster mask vs build-stage filters, 2024 / 2025 / 2026 | 9737 vs 9785, 4572 vs 4605, 5322 vs 5342 (within 1%) | `findings.md` |
| Trajectory integrator | Uniform 10 km/h wind for 48 h; RK2 vs Euler in rotating wind | Within 1% of 480 km; RK2 closer | unit tests |
| Trajectory direction | Daily UFI vs back-trajectory share over Punjab | Spearman 0.54-0.67 | Table 4 |
| Interpolation, 2025 season mean (45 stations) | LOOCV RMSE / MAE / bias, IDW · OK spherical · OK exponential | 26.12 / 21.13 / -0.83 · 26.26 / 20.81 / -0.08 · 26.23 / 20.73 / -0.44 | `interp_cv.csv` |
| Interpolation, 2026 season mean (50 stations) | Same | 30.06 / 23.44 / 2.19 · 27.15 / 21.65 / 0.09 · **25.84 / 21.21 / -0.20** | `interp_cv.csv` |
| Interpolation, daily (mean of 54 / 47 days) | LOOCV RMSE, IDW · OK spherical · OK exponential | 2025: 37.25 · **37.02** · 37.41; 2026: 35.82 · **34.80** · 35.90 | `interp_cv.csv` |
| Forecast, 24 h | RMSE / MAE / R²; band accuracy; alert CSI | 39.78 / 29.24 / 0.744; 69.4%; 0.777 | Tables 6, 7 |

Kriging is unbiased within 0.5 µg/m³ in every case and is best in three of four comparisons; in 2026 the variogram is near a pure nugget, so kriging stays near the mean while IDW follows noisy stations (Figure 10).

![Season-mean PM2.5 over Delhi-NCR, 2025, by IDW (left) and ordinary kriging, exponential variogram (right), with 45 station means. Source: OpenAQ v3, CPCB/DPCC stations; geoBoundaries; EPSG:32643.](../figures/maps/pm25_interpolation.png)

### 4.5 Web GIS

Five modes (Appendix A) meet the fifth objective. Live shows current fires sized by FRP, a hand-written particle layer of 2500 wind particles, 48 h forecast smoke paths, kriged NCR PM2.5 and the forecast card. Replay plays past seasons hour by hour with a PM2.5 and UFI chart; Analysis shows the KDE, Gi\*, cluster, district, ellipse and PM2.5 layers with a season swipe; Forecast shows 2025 predictions, scores and SHAP; Methods lists the pipeline, sources and limitations. Every map has a legend, scale bar, compass and coordinate readout. Replay, Analysis, Forecast and Methods read static files, so only Live waits when the free API sleeps; the API peaks at about 210 MB, inside Render's 512 MB limit. The GIS operations used are reprojection, clip and spatial join, raster sampling and masking, gridding, buffers, zonal statistics, KDE, clustering, Gi\*, Moran's I, central tendency, interpolation, trajectories, spatio-temporal replay and cartography.

## 5 Discussion and limitations

The three questions form one chain: a stable fire belt 200-450 km away, wind that carries its smoke to Delhi in 14-16 h on a fifth to a third of occasions, a PM2.5 response within hours of arrival, and a forecast that does measurably better when smoke is on its way. Fire counts alone say little; the signal appears only once wind decides which fires can reach the city and when.

- **One ground station.** Lag and forecast use only station 8118, so results hold "at New Delhi station 8118"; CAMS and 45-54 NCR stations are checks.
- **Meteorology.** ERA5 on 0.5° does not resolve local flows, and trajectories are 2-D at one level with no vertical mixing or deposition. The 50 km buffer and backward check limit this, but no perturbed-wind test was run.
- **Perfect meteorology in the test.** The 2025 test uses reanalysis over the forecast window, which isolates the fire value but overstates operational skill; the live API uses the Open-Meteo forecast.
- **Extreme days.** The confusion matrix shows half of Severe windows forecast one band low at 24 h and almost all at 48 h, so alerts should use the Very Poor+ threshold, where POD is 0.89.
- **VIIRS timing.** 94-99% of kept fires come from the early-afternoon pass, so counts are a lower bound; later burning to avoid detection would make part of the 85% fall apparent.
- **Small training set and DBSCAN.** Two seasons (~2900 rows) limit the LSTM and widen the gain interval; the DBSCAN clustered share depends on parameters, which is why noise fires are also seeded.

## 6 Conclusion

SmokeTrace joins satellite fires, wind and ground PM2.5 for three seasons plus live 2026 in one geodatabase and web GIS. Burning fell 85% from 2023 to 2025 while staying in south-west and central Punjab. Trajectories carry smoke to Delhi in 14-16 h and PM2.5 responds about 6 h after arrival. Fire information through the UFI gives the most accurate forecasts tested (24 h RMSE 39.8 µg/m³, R² 0.74, 69.4% correct AQI band, 98% within one band) and a significant 9.7% gain in smoke episodes. Fires matter for Delhi only through the wind that connects them to the city, and modelling that connection is what turns fire maps into air-quality information.



## References

<div class="refs">

Benjamini, Y. and Hochberg, Y. (1995). Controlling the false discovery rate: a practical and powerful approach to multiple testing. *Journal of the Royal Statistical Society, Series B*, 57(1), 289-300.

Chen, T. and Guestrin, C. (2016). XGBoost: a scalable tree boosting system. In *Proceedings of the 22nd ACM SIGKDD International Conference on Knowledge Discovery and Data Mining*, 785-794.

Copernicus Atmosphere Monitoring Service (2026). CAMS global atmospheric composition forecasts and analyses, accessed through the Open-Meteo air-quality API. https://atmosphere.copernicus.eu

Cusworth, D. H., Mickley, L. J., Sulprizio, M. P., Liu, T., Marlier, M. E., DeFries, R. S., Guttikunda, S. K. and Gupta, P. (2018). Quantifying the influence of agricultural fires in northwest India on urban air pollution in Delhi, India. *Environmental Research Letters*, 13, 044018.

Ester, M., Kriegel, H.-P., Sander, J. and Xu, X. (1996). A density-based algorithm for discovering clusters in large spatial databases with noise. In *Proceedings of the 2nd International Conference on Knowledge Discovery and Data Mining (KDD-96)*, 226-231.

Getis, A. and Ord, J. K. (1992). The analysis of spatial association by use of distance statistics. *Geographical Analysis*, 24(3), 189-206.

Giglio, L., Schroeder, W. and Justice, C. O. (2016). The collection 6 MODIS active fire detection algorithm and fire products. *Remote Sensing of Environment*, 178, 31-41.

Hersbach, H. et al. (2020). The ERA5 global reanalysis. *Quarterly Journal of the Royal Meteorological Society*, 146(730), 1999-2049.

Hochreiter, S. and Schmidhuber, J. (1997). Long short-term memory. *Neural Computation*, 9(8), 1735-1780.

Jenks, G. F. (1967). The data model concept in statistical mapping. *International Yearbook of Cartography*, 7, 186-190.

Kaiser, J. W. et al. (2012). Biomass burning emissions estimated with a global fire assimilation system based on observed fire radiative power. *Biogeosciences*, 9, 527-554.

Künsch, H. R. (1989). The jackknife and the bootstrap for general stationary observations. *The Annals of Statistics*, 17(3), 1217-1241.

Lefever, D. W. (1926). Measuring geographic concentration by means of the standard deviational ellipse. *American Journal of Sociology*, 32(1), 88-94.

Lundberg, S. M. and Lee, S.-I. (2017). A unified approach to interpreting model predictions. In *Advances in Neural Information Processing Systems 30*, 4765-4774.

Matheron, G. (1963). Principles of geostatistics. *Economic Geology*, 58(8), 1246-1266.

Moran, P. A. P. (1950). Notes on continuous stochastic phenomena. *Biometrika*, 37(1/2), 17-23.

NASA FIRMS (2026). Fire Information for Resource Management System: VIIRS (S-NPP, NOAA-20, NOAA-21) 375 m and MODIS Collection 6.1 active fire products. NASA LANCE / EOSDIS. https://firms.modaps.eosdis.nasa.gov

OpenAQ (2026). OpenAQ open air-quality data archive and API v3. https://openaq.org

Ord, J. K. and Getis, A. (1995). Local spatial autocorrelation statistics: distributional issues and an application. *Geographical Analysis*, 27(4), 286-306.

Pedregosa, F. et al. (2011). Scikit-learn: machine learning in Python. *Journal of Machine Learning Research*, 12, 2825-2830.

Rey, S. J. and Anselin, L. (2007). PySAL: a Python library of spatial analytical methods. *The Review of Regional Studies*, 37(1), 5-27.

Runfola, D. et al. (2020). geoBoundaries: a global database of political administrative boundaries. *PLoS ONE*, 15(4), e0231866.

Schroeder, W., Oliva, P., Giglio, L. and Csiszar, I. A. (2014). The new VIIRS 375 m active fire detection data product: algorithm description and initial assessment. *Remote Sensing of Environment*, 143, 85-96.

Shepard, D. (1968). A two-dimensional interpolation function for irregularly-spaced data. In *Proceedings of the 23rd ACM National Conference*, 517-524.

Silverman, B. W. (1986). *Density Estimation for Statistics and Data Analysis*. London: Chapman and Hall.

Vadrevu, K. P. and Lasko, K. (2018). Intercomparison of MODIS AQUA and VIIRS I-band fires and emissions in an agricultural landscape: implications for air pollution research. *Remote Sensing*, 10(7), 978.

Zanaga, D. et al. (2022). ESA WorldCover 10 m 2021 v200. Zenodo. https://doi.org/10.5281/zenodo.7254221

Zippenfenig, P. (2023). Open-Meteo.com Weather API. Zenodo. https://doi.org/10.5281/zenodo.7970649

</div>

## Appendix A: Web GIS screenshots

<figure class="pair shot"><img src="../figures/screenshots/live.png" alt=""><img src="../figures/screenshots/replay.png" alt=""><figcaption>Live mode with near-real-time fires, wind particles, forecast smoke paths, kriged NCR PM2.5 and the forecast card (left); Replay mode with a past season hour by hour and the PM2.5 and UFI chart (right). Basemap: CARTO, © OpenStreetMap contributors.</figcaption></figure>

<figure class="pair shot"><img src="../figures/screenshots/analysis.png" alt=""><img src="../figures/screenshots/forecast.png" alt=""><figcaption>Analysis mode with season layers and season compare (left); Forecast mode with 2025 predictions, scores and SHAP (right). Basemap: CARTO, © OpenStreetMap contributors.</figcaption></figure>

## Appendix B: Contributions

<p class="tcap">Module ownership and report sections.</p>

| Member | Roll number | Owned modules | Report sections |
|---|---|---|---|
| Santosh | BT2024012 | Repository scaffold, web front end (all five modes), integration, deployment | 4.5, Appendix A |
| Rishi Raj | BT2024017 | Data fetchers, cleaning, cropland mask, DuckDB geodatabase and GeoPackage, collectors, report maps | 2, 3.1, cleaning results in 4.1 |
| Ranga Reddy | BT2024185 | KDE, DBSCAN, Gi*, Moran's I, zonal choropleths, ellipses, buffers, IDW and kriging | 3.2, 4.1, interpolation in 4.4 |
| Rohith | IMT2025055 | Trajectories, UFI, lag analysis, forecasting models, accuracy assessment, SHAP, forecast API | 3.3, 3.4, 4.2-4.4 |
