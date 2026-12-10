# Report map captions

All maps are drawn in EPSG:32643 (UTM 43N), so scale bars are true kilometres. Fires are NASA FIRMS VIIRS SNPP 375 m, cleaned (nominal/high confidence, cropland), 1 Oct - 30 Nov.

- study_area: Punjab, Haryana and Delhi NCT with the 50/100/200/300 km rings around Delhi and the 72-78E, 27-33N study box.
- cropland_filter_2024: 2024 fires before and after the WorldCover cropland filter; 9,911 fires reduced to 9,785 (98.7% kept, 126 removed), so the two panels look almost identical.
- kde_2023: Gaussian KDE of 31,378 fires, bandwidth 15.4 km, peak 1.59 fires/km2.
- kde_2024: Gaussian KDE of 9,785 fires, same bandwidth, peak 0.41 fires/km2.
- kde_2025: Gaussian KDE of 4,605 fires, same bandwidth, peak 0.21 fires/km2.
- kde_diff_2025_2023: 2025 minus 2023 density; the 2023 peak of 1.59 fell to 0.21 fires/km2.
- gistar_2023: Getis-Ord Gi* hot spots, 180 hot and 0 cold cells of 1,023; Moran's I 0.84 (p = 0.001).
- gistar_2024: Gi* hot spots, 189 hot and 32 cold cells; Moran's I 0.73 (p = 0.001).
- gistar_2025: Gi* hot spots, 131 hot and 0 cold cells; Moran's I 0.62 (p = 0.001).
- choropleth_2023: fires per 1000 km2 of cropland by district, 31,303 fires in 55 districts, most in Sangrur (4,817).
- choropleth_2024: same measure, 9,741 fires, most in Sangrur (1,419).
- choropleth_2025: same measure, 4,592 fires, most in Tarn Taran (575).
- choropleth_change: change per 1000 km2 of cropland, 2025 minus 2023; district fires fell from 31,303 to 4,592 (-85%).
- ellipses: standard deviational ellipses and mean centres; shift from 2023 is 7.4 km SE (2024), 3.6 km S (2025), 15.1 km N (2026, season to date).
- dbscan_peak_day: DBSCAN (eps 2 km, min 5) on 2024-11-18; 22 clusters hold 138 of 1,004 detections (86% noise).
- trajectories_peak_day: 48 h forward trajectories from the 2024-11-18 clusters; 222 of 303 releases enter the 50 km Delhi buffer, median transit 22 h, daily UFI 1,757.
- pm25_interpolation: 2025 season-mean PM2.5 from 45 CPCB/DPCC stations (OpenAQ v3 API); IDW LOOCV RMSE 26.1 vs exponential kriging 26.2 ug/m3 (peak-day surface not available, so the season mean is shown).
- rings_stacked_area: daily fires by distance ring; within 300 km 18,208 (2023), 5,481 (2024), 2,349 (2025); within 100 km 342, 331, 300.
- lag_chart: lag cross-correlation of UFI with Delhi PM2.5, peak r = 0.37 at 6 h (interval 0-7 h), 4,181 hourly pairs.
- forecast_skill: 2025 test RMSE at 24 h: persistence 42.2, XGBoost met-only 41.3, met+fire 39.8, LSTM 45.0, CAMS raw 90.5, CAMS corrected 68.5; at 48 h: 52.0, 51.6, 50.2, 55.0, 92.3, 66.2 ug/m3.
