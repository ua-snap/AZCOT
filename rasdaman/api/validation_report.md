# Validation of the AZCOT API coverages

Build: `/import/beegfs/CMIP6/jdpaul3/azcot_preprocess/rasdaman_api`; validated 2026-12-16 12:31 by rasdaman/api/validate.py (commit 44cddf1+uncommitted changes).

## 1. Values reproduce the mock API generator

### Community coverages: 26 places (Fairbanks AK124 + random, seed 1)

- AK16 Anderson: 7,609 values, 0 mismatches (8 s)
- AK21 Anvik: 7,609 values, 0 mismatches (7 s)
- AK46 Boswell Bay: 7,609 values, 0 mismatches (7 s)
- AK561 Chena River Research: 7,609 values, 0 mismatches (7 s)
- AK103 Eagle River: 7,609 values, 0 mismatches (7 s)
- AK563 Eielson Alpa Research (1-1): 7,609 values, 0 mismatches (7 s)
- AK567 Eielson Alpa Research (3-3): 7,609 values, 0 mismatches (7 s)
- AK123 Eyak: 7,609 values, 0 mismatches (7 s)
- AK124 Fairbanks: 7,609 values, 0 mismatches (7 s)
- AK151 Holy Cross: 7,609 values, 0 mismatches (7 s)
- AK156 Houston: 7,609 values, 0 mismatches (7 s)
- AK177 Kalifornsky: 7,609 values, 0 mismatches (7 s)
- AK198 Kivalina: 7,609 values, 0 mismatches (7 s)
- AK228 Lime Village: 7,609 values, 0 mismatches (8 s)
- AK229 Livengood: 7,609 values, 0 mismatches (7 s)
- AK265 Nelchina: 7,609 values, 0 mismatches (7 s)
- AK303 Paxson: 7,609 values, 0 mismatches (7 s)
- AK325 Port Mackenzie: 7,609 values, 0 mismatches (7 s)
- AK344 Salcha: 7,609 values, 0 mismatches (7 s)
- AK354 Seward: 7,609 values, 0 mismatches (7 s)
- AK544 Silver Springs: 7,609 values, 0 mismatches (7 s)
- AK545 South Lakes: 7,609 values, 0 mismatches (7 s)
- AK546 South Van Horn: 7,609 values, 0 mismatches (7 s)
- AK376 Summit: 7,609 values, 0 mismatches (7 s)
- AK387 Tazlina: 7,609 values, 0 mismatches (7 s)
- AK394 Tetlin Junction: 7,609 values, 0 mismatches (7 s)

### xy coverages: 26 land cells (Fairbanks 64.75 N 147.75 W + random, seed 1)

- 64.75 N -147.75 E (land): 7,609 values, 0 mismatches (7 s)
- 68.25 N 156.25 E (land): 7,609 values, 0 mismatches (7 s)
- 63.75 N 148.25 E (land): 7,609 values, 0 mismatches (8 s)
- 60.50 N 94.75 E (land): 7,609 values, 0 mismatches (8 s)
- 68.75 N 110.25 E (land): 7,609 values, 0 mismatches (7 s)
- 69.25 N -156.75 E (land): 7,609 values, 0 mismatches (7 s)
- 67.25 N -112.25 E (land): 7,609 values, 0 mismatches (7 s)
- 61.00 N -112.75 E (land): 7,609 values, 0 mismatches (7 s)
- 66.00 N 141.25 E (land): 7,609 values, 0 mismatches (8 s)
- 61.00 N 75.25 E (land): 7,609 values, 0 mismatches (7 s)
- 67.25 N -149.25 E (land): 7,609 values, 0 mismatches (7 s)
- 77.50 N -90.75 E (land): 7,609 values, 0 mismatches (6 s)
- 73.00 N 83.25 E (land): 7,609 values, 0 mismatches (7 s)
- 63.00 N 28.25 E (land): 7,609 values, 0 mismatches (7 s)
- 63.00 N 79.50 E (land): 7,609 values, 0 mismatches (7 s)
- 69.00 N -163.25 E (land): 7,609 values, 0 mismatches (7 s)
- 65.00 N 132.25 E (land): 7,609 values, 0 mismatches (8 s)
- 69.25 N 179.25 E (land): 7,609 values, 0 mismatches (8 s)
- 67.50 N 154.25 E (land): 7,609 values, 0 mismatches (8 s)
- 71.75 N 111.50 E (land): 7,609 values, 0 mismatches (8 s)
- 74.00 N 108.75 E (land): 7,609 values, 0 mismatches (8 s)
- 63.75 N 163.75 E (land): 7,609 values, 0 mismatches (8 s)
- 60.25 N -114.75 E (land): 7,609 values, 0 mismatches (7 s)
- 65.00 N -77.50 E (land): 7,609 values, 0 mismatches (7 s)
- 66.25 N 84.00 E (land): 7,609 values, 0 mismatches (7 s)
- 67.00 N 86.25 E (land): 7,609 values, 0 mismatches (7 s)

- PASS: 395,668 values at 52 points match the mock generator (within 0.0051 for numbers, exact for codes); 0 mismatches
- Largest differences (stat: max |diff|): frostbite_time_min 0.0050, wct_le_0 0.0050, wspd_gt_12 0.0050, frostbite_none_share 0.0050, t2_le_0 0.0050

## 2-3. Structure and rasdaman-audit checks

### azcot_xy_wcs

- PASS: dimensions ('stat', 'period', 'lon', 'lat')
- PASS: stat encoding = stats.py (80 stats)
- PASS: period encoding (7 values)
- PASS: stat values 0..N-1
- PASS: period values 0..N-1
- PASS: lat 90.0..60.0 (descending: Rasdaman's lat resolution must be negative), lon -180.0..179.75 ascending, 0.25 degree
- PASS: stat_units = stats.py
- PASS: values: no NaN; codes in their tables; shares within 0-100; season-only stats empty in the months
- PASS: frostbite shares sum to 100 (max |sum - 100| = 1.53e-05)
- Land cells with a value (first period): t2_min 100.00%, sl_max 100.00%, sd_max 95.43%, frostbite_time_min 99.99%, sf24_max 100.00%, t2_design_1pct 100.00%, verdict_T3a 95.43%, verdict_SLc 100.00%, verdict_WNa 100.00%
- PASS: recipe coverage_id and path (/opt/rasdaman-storage/user_data/jdpaul3/azcot/azcot_xy_wcs/azcot_xy_wcs.nc)
- PASS: recipe gridOrder follows the netCDF dimension order ('stat', 'period', 'lon', 'lat')
- PASS: crs Index1D axes ['stat', 'period']
- PASS: one band `value`, nil -9999
- PASS: tiling `ALIGNED [0:79, 0:6, 0:159, 0:10] tile size 3942400`: explicit, divides every axis, 3.942 MB per tile, 99 tiles
- PASS: no "into" in ncdump -h (rasdaman_metadata_check.py: clean: no "into")
- PASS: no "into" in ingest.json (rasdaman_metadata_check.py: clean: no "into")
- tile_calc.py --check:

  ```
  bands (1): value
  axes (gridOrder, as given): stat=80, period=7, lon=1440, lat=121
  bytes per cell: 4   spatial: ['lat', 'lon']   time: None
  logical size: 390,297,600 bytes (0.390 GB) -- tiling does not change this
  CHECK: bracket positions follow the recipe's gridOrder, not crs/DescribeCoverage order.
  [check: ALIGNED]
    chunk        stat=80, period=7, lon=160, lat=11
    tiling       ALIGNED [0:79, 0:6, 0:159, 0:10] tile size 3942400
    tile size    3,942,400 bytes (3.76 MiB)
    total tiles  99
    point amp    1,760x   map amp 560x
  ```

### azcot_xy_daily_wcs

- PASS: dimensions ('stat', 'day', 'lon', 'lat')
- PASS: stat encoding = stats.py (40 stats)
- PASS: day encoding (182 values)
- PASS: stat values 0..N-1
- PASS: day values 0..N-1
- PASS: lat 90.0..60.0 (descending: Rasdaman's lat resolution must be negative), lon -180.0..179.75 ascending, 0.25 degree
- PASS: stat_units = stats.py
- PASS: values: no NaN; codes in their tables; shares within 0-100; season-only stats empty in the months
- PASS: frostbite shares sum to 100 (max |sum - 100| = 1.53e-05)
- Land cells with a value (first period): t2_min 100.00%, sl_max 100.00%, sd_max 95.43%, frostbite_time_min 87.68%, sf24_max 100.00%
- PASS: recipe coverage_id and path (/opt/rasdaman-storage/user_data/jdpaul3/azcot/azcot_xy_daily_wcs/azcot_xy_daily_wcs.nc)
- PASS: recipe gridOrder follows the netCDF dimension order ('stat', 'day', 'lon', 'lat')
- PASS: crs Index1D axes ['stat', 'day']
- PASS: one band `value`, nil -9999
- PASS: tiling `ALIGNED [0:39, 0:181, 0:11, 0:10] tile size 3843840`: explicit, divides every axis, 3.844 MB per tile, 1,320 tiles
- PASS: no "into" in ncdump -h (rasdaman_metadata_check.py: clean: no "into")
- PASS: no "into" in ingest.json (rasdaman_metadata_check.py: clean: no "into")
- tile_calc.py --check:

  ```
  bands (1): value
  axes (gridOrder, as given): stat=40, day=182, lon=1440, lat=121
  bytes per cell: 4   spatial: ['lat', 'lon']   time: None
  logical size: 5,073,868,800 bytes (5.074 GB) -- tiling does not change this
  CHECK: bracket positions follow the recipe's gridOrder, not crs/DescribeCoverage order.
  [check: ALIGNED]
    chunk        stat=40, day=182, lon=12, lat=11
    tiling       ALIGNED [0:39, 0:181, 0:11, 0:10] tile size 3843840
    tile size    3,843,840 bytes (3.67 MiB)
    total tiles  1,320
    point amp    132x   map amp 7,280x
  ```

### azcot_community_wcs

- PASS: dimensions ('location', 'stat', 'period')
- PASS: stat encoding = stats.py (80 stats)
- PASS: period encoding (7 values)
- PASS: location encoding = communities_ak.csv (385 places)
- PASS: location values 0..N-1
- PASS: stat values 0..N-1
- PASS: period values 0..N-1
- PASS: stat_units = stats.py
- PASS: values: no NaN; codes in their tables; shares within 0-100; season-only stats empty in the months
- PASS: frostbite shares sum to 100 (max |sum - 100| = 7.63e-06)
- Stats with nodata anywhere: frostbite_time_min 0.1%
- PASS: recipe coverage_id and path (/opt/rasdaman-storage/user_data/jdpaul3/azcot/azcot_community_wcs/azcot_community_wcs.nc)
- PASS: recipe gridOrder follows the netCDF dimension order ('location', 'stat', 'period')
- PASS: crs Index1D axes ['location', 'stat', 'period']
- PASS: one band `value`, nil -9999
- PASS: tiling `ALIGNED [0:0, 0:79, 0:6] tile size 2240`: explicit, divides every axis, 0.002 MB per tile, 385 tiles
- PASS: no "into" in ncdump -h (rasdaman_metadata_check.py: clean: no "into")
- PASS: no "into" in ingest.json (rasdaman_metadata_check.py: clean: no "into")

### azcot_community_daily_wcs

- PASS: dimensions ('location', 'stat', 'day')
- PASS: stat encoding = stats.py (40 stats)
- PASS: day encoding (182 values)
- PASS: location encoding = communities_ak.csv (385 places)
- PASS: location values 0..N-1
- PASS: stat values 0..N-1
- PASS: day values 0..N-1
- PASS: stat_units = stats.py
- PASS: values: no NaN; codes in their tables; shares within 0-100; season-only stats empty in the months
- PASS: frostbite shares sum to 100 (max |sum - 100| = 7.63e-06)
- Stats with nodata anywhere: frostbite_time_min 2.4%
- PASS: recipe coverage_id and path (/opt/rasdaman-storage/user_data/jdpaul3/azcot/azcot_community_daily_wcs/azcot_community_daily_wcs.nc)
- PASS: recipe gridOrder follows the netCDF dimension order ('location', 'stat', 'day')
- PASS: crs Index1D axes ['location', 'stat', 'day']
- PASS: one band `value`, nil -9999
- PASS: tiling `ALIGNED [0:0, 0:39, 0:181] tile size 29120`: explicit, divides every axis, 0.029 MB per tile, 385 tiles
- PASS: no "into" in ncdump -h (rasdaman_metadata_check.py: clean: no "into")
- PASS: no "into" in ingest.json (rasdaman_metadata_check.py: clean: no "into")

## Result: PASS
