# Findings and method notes

Numbers from `python -m pipeline.run analyse` and `model` (seasons 2023-2025 for the
statistics; 2026 is the live season and is kept out of the lag analysis and model tests).
The full tables are in `data/processed/analysis/` and `data/processed/model/`.

## Trajectories and the upwind fire index

Forward trajectories start from every DBSCAN cluster and from the fires DBSCAN leaves as noise,
grouped by 0.1° cell and overpass hour (most burning here is scattered, so most fires are noise at
eps 2 km). Each seed sits at the FRP-weighted centre of its fires and carries their total FRP. They run 48 h at 1 h steps through the hourly 100 m wind on the
13 x 13 grid (RK2 midpoint, bilinear in space, linear in time), and count as a hit when they
first come within 50 km of Delhi.

| Season | Seeds reaching Delhi | Median transit |
|---|---|---|
| 2023 | 19% | 16 h |
| 2024 | 24% | 16 h |
| 2025 | 30% | 14 h |
| 2026 (to date) | 24% | 16 h |

Backward trajectories from Delhi every 3 h pass over Punjab 47-63% of the time. Daily UFI and the
daily share of back trajectories over Punjab agree (Spearman 0.67, 0.67, 0.54 for 2023-25), which
is an independent check on the forward method.

## Lag between fires and Delhi PM2.5

Cross-correlation of log fire series against PM2.5 anomalies (diurnal cycle removed), lags 0-96 h,
pooled across seasons without crossing season boundaries, with a 48 h moving-block bootstrap
(500 resamples) for the peak-lag interval.

| Fire series | Peak lag | Peak r | 95% interval of peak lag |
|---|---|---|---|
| UFI (timed by arrival) | 6 h | 0.37 | 0-7 h |
| UFI, 15-day trend also removed | 5 h | 0.26 | 0-7 h |
| FRP of seeds that hit (timed by burning) | 16 h | 0.08 | 0-46 h |
| All FRP in the study area | weak, no clear peak | | |

How to read this: the proposal expected a 24-48 h lag between burning and Delhi PM2.5. UFI is
already timed at the hour the smoke arrives, so its peak should sit near zero, and it does (a few
hours of mixing down and build-up). The transport time itself shows in the burn-timed series,
which peaks at 16 h, the same as the median trajectory transit. Total FRP with no wind
information barely correlates, which is the case for using trajectories at all.

By stratum, the UFI link is stronger with moderate to high wind (r 0.43) and peaks at 0 h when the
boundary layer is low, where smoke that arrives is trapped near the ground at once.

CAMS check: UFI against CAMS PM2.5 at Delhi peaks only at 89 h and is slightly negative at lag 0.
The station and CAMS agree only moderately hour by hour (r 0.52), and CAMS underestimates
station PM2.5 by about 60 ug/m3 on average in these seasons. CAMS uses its own fire emissions
(GFAS) and transport, so it does not reproduce the station timing; we report this rather than
tune it away.

## Forecast

Targets: mean PM2.5 over the next 24 h and over hours 24-48, issued every hour. Training seasons
2023 and 2024, test season 2025. Hyper-parameters and the target form are chosen by five
time-ordered folds on the training seasons with a 48 h gap between train and validation.

| Model (2025 test) | RMSE 24 h | R2 24 h | RMSE 48 h | R2 48 h |
|---|---|---|---|---|
| Persistence (last 24 h mean) | 42.2 | 0.71 | 52.0 | 0.57 |
| XGBoost, meteorology only | 41.3 | 0.72 | 51.6 | 0.57 |
| XGBoost, meteorology + fire | **39.8** | **0.74** | **50.2** | **0.60** |
| LSTM, meteorology + fire | 45.0 | 0.67 | 55.0 | 0.51 |
| CAMS forecast, raw | 90.5 | -0.33 | 92.3 | -0.37 |
| CAMS forecast, bias-corrected | 68.5 | 0.24 | 66.2 | 0.30 |

Adding the fire features lowers RMSE by 3.7% at 24 h (block-bootstrap 95% interval -5.3 to 10.2%)
and by 9.7% (1.9 to 17.2%) in the smoky third of hours, those with the highest expected UFI. At
48 h the gain is 2.7% overall and 5.3% in smoky hours, both with intervals that include zero.

Notes for the report and viva:

- Target form. 2025 was cleaner than 2023-24, so a model trained on PM2.5 levels was biased high
  and lost to persistence. Predicting log(future mean / last 24 h mean) and multiplying back
  removes the level shift. The choice between the two forms was made by the training-season CV
  (scored in ug/m3), not on the test season.
- Perfect meteorology. The meteorology features for the forecast window are the reanalysis values,
  i.e. a perfect weather forecast. This isolates what fire information adds; the live API uses the
  Open-Meteo forecast instead, which will be somewhat less accurate.
- Expected UFI uses only seeds released before the issue time, so it is known at forecast time.
  `tests/test_model.py` changes all data after a cut and checks that features issued before it do
  not move.
- SHAP (log-ratio units): the top features at 24 h are the last 24 h PM2.5 mean, the north-south
  wind over the window, day of year and the expected UFI (fourth). PM2.5 rises steadily with
  expected UFI in the dependence plot (`docs/figures/shap_dependence_ufi_next24.png`).

## Live forecast

The API rebuilds the training features for the current hour with the same function
(`features.hourly_features`) over the last 72 h and the next 48 h; a test checks that this window
reproduces a training row exactly. Three things differ from the historical runs:

- The met forecast features read the Open-Meteo forecast instead of the reanalysis, so live errors
  include the weather forecast error that the test-season scores leave out.
- Smoke release points group all fires by 0.1° cell and overpass hour; DBSCAN (scikit-learn) does
  not fit the server's memory. In the 2023-25 seasons 85-99% of fires were already seeded this way
  as DBSCAN noise, so the live UFI is close to the trained one.
- Fires are filtered with a 0.005° raster that folds the study-state test and the cropland test
  into one lookup (`pipeline/export/live_mask.py`). Applied to the raw 2024-2026 detections, it
  keeps within 1% as many fires as the build stage (9737 vs 9785, 4572 vs 4605, 5322 vs 5342), and
  98.5-99% of the fires the build stage keeps pass it.

The forecast is issued at the last hour with a PM2.5 reading and is flagged stale when that reading
is more than 12 h old.

