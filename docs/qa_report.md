# Build QA report

Written by `python -m pipeline.run build`. Status: **PASS**

## Fires kept after each cleaning step

Confidence (VIIRS n/h, MODIS >= 30), study states, same-overpass
duplicates, then cropland (>= 50% of WorldCover pixels within
375 m are class 40).

| season | source | raw | confidence | study_area | deduplicated | cropland | kept_by_cropland |
|---|---|---|---|---|---|---|---|
| 2023 | modis | 9681 | 9249 | 8799 | 8799 | 8662 | 98% |
| 2023 | noaa20 | 39294 | 37930 | 35469 | 34366 | 34086 | 99% |
| 2023 | snpp | 36579 | 34920 | 32645 | 31611 | 31378 | 99% |
| 2024 | modis | 4941 | 4751 | 4109 | 4109 | 4055 | 99% |
| 2024 | noaa20 | 16216 | 14873 | 11682 | 11353 | 11178 | 98% |
| 2024 | snpp | 14512 | 13270 | 10176 | 9911 | 9785 | 99% |
| 2025 | modis | 4154 | 4000 | 3316 | 3316 | 3274 | 99% |
| 2025 | noaa20 | 9407 | 8276 | 5113 | 4950 | 4795 | 97% |
| 2025 | snpp | 9087 | 8026 | 4908 | 4748 | 4605 | 97% |
| 2026 | modis | 9223 | 8904 | 6661 | 6661 | 6563 | 99% |
| 2026 | noaa20 | 19916 | 18725 | 5679 | 5501 | 5342 | 97% |
| 2026 | noaa21 | 18779 | 17102 | 4894 | 4752 | 4622 | 97% |

## Primary series (SNPP 2023-25, NOAA-20 2026)

| season | source | fires | frp_sum | median_cropland |
|---|---|---|---|---|
| 2023 | snpp | 31378 | 198537.92 | 0.98 |
| 2024 | snpp | 9785 | 50092.2 | 0.98 |
| 2025 | snpp | 4605 | 24565.48 | 0.98 |
| 2026 | noaa20 | 5342 | 28658.64 | 0.98 |

## Key columns

| table | rows | nulls_in_key_columns |
|---|---|---|
| fires | 128345 | 0 |
| meteo | 1056720 | 0 |
| cams | 1056720 | 0 |
| pm25_delhi | 5526 | 0 |

- All fires inside the study box: True
- Largest EPSG:32643 to EPSG:4326 round-trip error: 0.077 m

## DuckDB spatial join vs geopandas (primary fires per state)

| season | state_iso | fires_duckdb | fires_geopandas | match |
|---|---|---|---|---|
| 2023 | IN-DL | 12 | 12 | True |
| 2023 | IN-HR | 2405 | 2405 | True |
| 2023 | IN-PB | 28961 | 28961 | True |
| 2024 | IN-CH | 1 | 1 | True |
| 2024 | IN-DL | 13 | 13 | True |
| 2024 | IN-HR | 1559 | 1559 | True |
| 2024 | IN-PB | 8212 | 8212 | True |
| 2025 | IN-DL | 11 | 11 | True |
| 2025 | IN-HR | 907 | 907 | True |
| 2025 | IN-PB | 3687 | 3687 | True |
| 2026 | IN-DL | 18 | 18 | True |
| 2026 | IN-HR | 584 | 584 | True |
| 2026 | IN-PB | 4740 | 4740 | True |

## PM2.5 at station 8118

| season | hours_with_pm25 | season_hours | coverage | mean_pm25 |
|---|---|---|---|---|
| 2023 | 1430 | 1464 | 98% | 160.7 |
| 2024 | 1442 | 1464 | 98% | 161.8 |
| 2025 | 1309 | 1464 | 89% | 143.0 |
| 2026 | 931 | 1464 | 64% | 147.8 |

## Delhi-NCR station network (OpenAQ v3, hours with >= 75% coverage)

| season | stations | station_hours |
|---|---|---|
| 2025 | 58 | 70157 |
| 2026 | 60 | 66027 |
