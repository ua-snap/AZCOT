# AZCOT coverages for the SNAP API

This folder builds the Rasdaman coverages behind the AZCOT API endpoint. The API returns numbers and labels only; the
front end writes all text. One request returns everything for one place or grid cell.

| Coverage | Axes | Size in Rasdaman | Read by |
|---|---|---:|---|
| `azcot_xy_wcs` | `stat` 80 × `period` 7 × `lat` 121 × `lon` 1440 | 390 MB | any lat/lon |
| `azcot_xy_daily_wcs` | `stat` 40 × `day` 182 × `lat` 121 × `lon` 1440 | 5.07 GB | any lat/lon, daily |
| `azcot_community_wcs` | `location` 385 × `stat` 80 × `period` 7 | 0.9 MB | SNAP API place id |
| `azcot_community_daily_wcs` | `location` 385 × `stat` 40 × `day` 182 | 11 MB | SNAP API place id, daily |

**Status:** built and validated (see [validation_report.md](validation_report.md)). **Not ingested.** The daily pair
can be dropped later if the front end doesn't show daily values; nothing else depends on it.

## Files

| In this folder | |
|---|---|
| [`stats.py`](stats.py) | **The single definition** of every stat, axis label, code table, threshold and verdict rule. Everything else reads it |
| [`stats.csv`](stats.csv) | The stat catalogue as a table: index on the `stat` axis (monthly and daily coverages), units, periods, definition. Written by `build.py` |
| [`build.py`](build.py) | Builds the four coverages and their recipes from the Level 1/2 ingest-ready files |
| [`build.slurm`](build.slurm) | Build + validate on a compute node: 45 min build + 20 min validation, 3 GB RAM peak (job 759219) |
| [`validate.py`](validate.py) | Checks the values against the mock API generator, the structure, and the rasdaman-audit rules; writes `validation_report.md` |
| [`make_communities.py`](make_communities.py), [`communities_ak.csv`](communities_ak.csv) | The 385 places of the community coverages and where they came from (`communities_ak.source.json`) |

**Outputs**, with each recipe kept next to its coverage: `/beegfs/CMIP6/jdpaul3/azcot_preprocess/rasdaman_api/`

```
azcot_xy_wcs/                azcot_xy_wcs.nc               ingest.json
azcot_xy_daily_wcs/          azcot_xy_daily_wcs.nc         ingest.json
azcot_community_wcs/         azcot_community_wcs.nc        ingest.json   azcot_community_cells.csv
azcot_community_daily_wcs/   azcot_community_daily_wcs.nc  ingest.json   azcot_community_cells.csv
```

**On Zeus** the recipes read the coverages from **`/opt/rasdaman-storage/user_data/jdpaul3/azcot/<coverage_id>/<coverage_id>.nc`**:
the same folder layout, so the whole `rasdaman_api/` folder can be copied across as it is. To change that path,
edit `STORAGE` in `build.py` and run `python build.py --recipes-only`.

Inputs: the Level 1/2 ingest-ready files in `/beegfs/CMIP6/jdpaul3/azcot_preprocess/rasdaman/` (built by
[`../prep_coverages.py`](../README.md)). Nothing is recomputed from raw data.

## Layout

Every coverage has **one float32 band, `value`**. Nodata is **−9999** (`null` in JSON). Every axis except lat/lon is an
integer index 0…N−1 with an **`encoding` attribute**: a Python-literal dict, index → label, read with
`ast.literal_eval`. This is the same layout as the NG-IDF coverages
([ng-idf_curation](https://github.com/ua-snap/ng-idf_curation/blob/main/docs/using_the_coverages.md)).

| Axis | Labels |
|---|---|
| `stat` | Stat names, e.g. `0: 't2_min'`, `19: 'coldest_month'`, `79: 'verdict_WNa'`. See [stats.csv](stats.csv). The daily coverages have their own, shorter `stat` axis (40 stats) |
| `period` | `0: 'season'` (Oct–Mar), `1: 'oct'` … `6: 'mar'` |
| `day` | `0: 'oct_01'` … `181: 'mar_31'` (no Feb 29) |
| `location` | SNAP API place ids in the order of [communities_ak.csv](communities_ak.csv): `0: 'AK3'` … `116: 'AK124'` (Fairbanks) … |
| `lat`, `lon` | EPSG:4326 0.25° cell centres, 60…90 °N, −180…179.75 °E |

**Global metadata** (`"global": "auto"`: wcst_import copies the netCDF attributes; in `DescribeCoverage` they're in
`<ras:covMetadata>`):

| Attribute | Contents |
|---|---|
| `stat_units` | JSON: stat → units. `%` = % of hours; `code:<table>` = a categorical stat |
| `stat_definitions` | JSON: stat → one-line definition (for developers; not for display) |
| `code_tables` | JSON: the categorical codes (below) |
| `verdict_items`, `verdict_rule` | JSON: per verdict, its label, limit, units, the record and share stats it uses and its caution level; the rule in one sentence |
| `atp_cold_zone_lower_bounds_degF`, `ar70_38_design_type_lower_bounds_degF` | JSON: the class bounds |
| `season_only_stats` | JSON: stats with a value for the season only |
| `location_cells`, `places_source`, `cell_selection` | community coverages: each place's grid cell and snow-depth cell `[lat, lon, km, sd_lat, sd_lon, sd_km]`, and the place list's provenance |
| `snow_depth_cells`, `grid` | xy coverages: how snow-depth values were placed on the 0.25° grid |
| `title`, `summary`, `source`, `processing_code`, `creator`, `date_created`, `nodata` | Provenance |

### Code tables

| Table | Codes |
|---|---|
| `verdict` | 0 OK, 1 CAUTION, 2 NO, 3 N/A |
| `atp_cold_zone` | 0 above zone 1, 1 "1", 2 "2", 3 "3", 4 "4", 5 "5A", 6 "5B", 7 "5C" |
| `ar70_38_design_type` | 1 C1, 2 C2, 3 C3, 4 C4, 5 colder than C4 |
| `surface_type` | 0 ocean, 1 land, 2 glacier, 3 perennial snow |
| `month` | the `period` index: 1 oct … 6 mar |

### What's in it

| Group | Stats | Periods | Daily |
|---|---|---|---|
| Climatology | `{t2,wct,wspd,sd,sl}_{min,mean,max}`, `t2_freeze_thaw_days` | season, months | yes (not freeze–thaw) |
| Design cold and zones | `t2_design_{1,5,10}pct`; `coldest_month`, `t2_min_month`, `ar70_38_design_type`, `atp_zone_{typical,design,record}` | season, months; codes season only | no |
| Exceedance (% of hours) | `t2_le_{32,0,-20,-25,-40,-50,-60,-65}`, `wct_le_{0,-20,-40,-60,-65}`, `wspd_gt_{12,20,30,45,87}`, `sd_gt_{8,15,20,40}`, `sl_ge_{10,20,25,30,40,45,50}` | season, months | `wct_le_*`, `sl_ge_*` |
| Frostbite | `frostbite_{red,amber,green,none}_share`, `frostbite_time_min` | season, months | yes |
| Snowfall loads | `sf24_*`, `storm_*`, `sf72_*` (10) | season, months | 8 of 10 |
| Site | `surface_type` | season | no |
| Verdicts | `verdict_{T3a…T3e, SLa…SLd, WNa}` | season, months | no |

Units are US customary: °F, knots, inches, lbf/ft². Values are as computed (float32), not rounded.
`frostbite_time_min` is nodata where frostbite is never possible (the mock's `null`).

## Reading it (for the API)

Endpoint `https://zeus.snap.uaf.edu/rasdaman/ows`, WCS 2.1.0. Once ingested:

```
# a place: every stat and period (nested lists [stat][period]; 80 x 7 values)
...&REQUEST=GetCoverage&COVERAGEID=azcot_community_wcs&SUBSET=location(116)&FORMAT=application/json

# a grid cell: the cell containing the point (cell centres, +-0.125 degree)
...&REQUEST=GetCoverage&COVERAGEID=azcot_xy_wcs&SUBSET=lat(64.84)&SUBSET=lon(-147.72)&FORMAT=application/json

# the labels, units and code tables: once, then cache
...&REQUEST=DescribeCoverage&COVERAGEID=azcot_xy_wcs
```

Index with the `encoding` dicts, never with hard-coded positions: the `stat` axis grows when a stat is added.
**Look place ids up in this coverage's `location` encoding**: the indices differ from NG-IDF's (Fairbanks is 116 here,
117 there), because this list leaves out the places south of 60 °N.

**One open choice for the API: the xy cell.** A lat/lon subset returns the cell that contains the point, which may be
ocean, glacier or perennial snow (`surface_type` says which). The mock and the site pages instead use the nearest
*land* cell. To do the same, the API reads `surface_type` around the point and moves to the nearest land cell, or
sends places to the community coverage.

## Decisions

These were agreed with the user on 2026-12-16. Each one is recorded here, in `stats.py`, and in the coverage metadata.

### 1. Fixed thresholds, not histograms

The exceedance shares are stored **at fixed thresholds only**, the ones the mock API used plus the verdict limits:

| Stat | Thresholds | Where they come from |
|---|---|---|
| air temperature ≤ t (°F) | 32, 0, −20, −25, −40, −50, −60, −65 | Item and clothing limits in [thresholds.csv](../../site_characterization/thresholds.csv) (TR-26-5 Tables 7–20; e.g. −25 °F for vehicle crew heaters and the extreme-cold clothing level, −65 °F for hydraulic fluids and greases), plus the AR 70-38 class bounds −25/−50/−60 |
| wind chill ≤ t (°F) | 0, −20, −40, −60, −65 | Levels of AZCOT's own wind chill frequency grid (Metrics), every 20 °F, chosen for the mock. No catalogue row |
| wind > t (kn) | 12, 20, 30, 45, 87 | Aviation limits (TR-26-5 Table 6: airborne 12, UAV 20, rotary wing 30/45) and the 100 mph structure rating (87 kn, item WNa, TR-26-5 section 1) |
| snow depth > t (in) | 8, 15, 20, 40 | Vehicle limits T3a–T3d (TR-26-5 / ATP 3-90.96) |
| snowpack load ≥ t (lbf/ft²) | 10, 20, 25, 30, 40, 45, 50 | Levels of AZCOT's snow-load frequency grid (Metrics). 25 is item SLc; 45 stands in for SLd's 48 |

**Why.**
- One small coverage answers a whole query.
- The histograms that would allow any threshold are 10–75× bigger. The Level 1 hourly histograms are 401 MB (air temperature), 241 MB (wind) and 1.5 GB (snow depth), against 39, 24 and 20 MB for the fixed shares here.
- The front end currently shows these levels only.

**Consequence: the API can't answer an arbitrary threshold**, such as a piece of equipment rated to −53 °F.
- *To add a fixed threshold:* add it to the list in `stats.py` and rebuild (about an hour, mostly the xy daily coverage). The air temperature, wind and snow depth shares come from 1-unit histograms, so any whole number works. Wind chill and snow load can only use levels of the AZCOT Metrics grids (wind chill every 5 °F from −100 to 0; snow load every 5 lbf/ft² from 0 to 50).
- *For arbitrary thresholds:* ingest the Level 1 histogram coverages ([../README.md](../README.md)), which the "shopping list" will need anyway.

### 2. Verdicts and classes are precomputed

The coverages store the **results as integer codes**: verdicts, design types, cold zones, coldest month, month of
record low, surface type. The API only decodes them. The rules are exactly those of the mock API and the site pages
([characterize.py](../../site_characterization/scripts/characterize.py)); validation checks every code against the mock.

**Verdict rule**, per month, for each climate limit of the threshold catalogue:
- **NO** if the share over the limit is above the caution level;
- **CAUTION**, failing that, if the 30-year monthly record reaches the limit;
- **OK** otherwise.

The **season** verdict is the worst month. The caution levels are:
- **1% of the month's hours** (MIL-HDBK-310 / AR 70-38 design convention) for snow depth, snowpack load and wind;
- **10% of years** for the single-event snowfall loads (SLa, SLb).

| Item | Limit | Record stat | Share stat | Notes |
|---|---|---|---|---|
| T3a–T3d vehicles | 8 / 15 / 20 / 40 in snow depth | `sd_max` | `sd_gt_*` | |
| T3e over-snow vehicle | none | `sd_max` | — | Always OK where there is snow-depth data |
| SLa tentage | 10 lbf/ft², 24-hour snowfall | `sf24_max` | `sf24_ge10_years` | |
| SLb rigid shelters | 20 lbf/ft², storm total | `storm_max` | `storm_ge20_years` | Depends on our storm definition ([../../preprocess/storm_definition](../../preprocess/storm_definition/README.md)) |
| SLc life-sustaining | 25 lbf/ft² snowpack | `sl_max` | `sl_ge_25` | N/A (3) off land cells |
| SLd semipermanent | 48 lbf/ft² snowpack | `sl_max` | `sl_ge_45` | No 48 level in the AZCOT frequencies; ≥ 45 errs toward NO. N/A off land |
| WNa structures | 87 kn (100 mph) | `wspd_max` | `wspd_gt_87` | Hourly-mean wind; no gusts |

**Classes:**
- **Design cold** `t2_design_{1,5,10}pct`: the air temperature with 1/5/10% of the month's hours colder (MIL-HDBK-310), as the upper edge of a 1 °F bin. **Season = the lowest monthly value.** This differs from the mock, whose "coldest month" design cold was the value in the month with the lowest *mean* temperature. The two differ in 23% of land cells for the 1% value (10% for 5%, 9% for 10%), by 1 °F at the median and 7 °F at most. The lowest monthly 1% value is what the AR 70-38 design type and the ATP design zone use, so the season value now matches them. The mock's value is still available: the month value at `coldest_month`.
- **AR 70-38 design type**, from `t2_design_1pct` (season): C1 ≥ −25, C2 ≥ −50, C3 ≥ −60, C4 ≥ −70 °F, colder than −70 °F → 5.
- **ATP cold zones** (ATP 3-90.96 Table 1-3) of three temperatures:
  - **typical:** the coldest month's mean;
  - **design:** `t2_design_1pct`, season;
  - **record:** the 30-year low.

**Consequence: changing a rule or a limit means a rebuild.** The rules and limits are also in the metadata
(`verdict_items`, `verdict_rule`, class bounds). The API can therefore report the basis of each verdict without
copying it into code.

### 3. Snow depth on the 0.25° grid (xy only)

Snow depth comes from ERA5-Land at 0.1°. In the xy coverages, each 0.25° cell takes its snow-depth stats (`sd_*` and
the T3 verdicts) from **the nearest 0.1° cell with data whose centre lies inside the 0.25° cell**:
- nearest by great-circle distance;
- among equidistant cells, the southern, then western one wins;
- if there is none, nodata.

That gives snow depth to 95.4% of land cells. The rest are coastal cells, or cells classed as land because ERA5 had
snow on them, with no ERA5-Land cell inside.

The **community coverages use the 0.1° cell nearest the place itself** (median 3.7 km away). So a place's snow-depth
values can differ from its 0.25° cell's values in `azcot_xy_wcs`. Every other stat is the same in both.

### 4. Communities

- **The places:** the Alaska places of the SNAP API place list (`https://earthmaps.io/places/communities`, the 2026-11-17 snapshot NG-IDF used) that lie inside the AZCOT grid: latitude ≥ 59.875 °N. That is **385 of 565**. The other 180 (e.g. Juneau, Kodiak, Dillingham) are south of the grid.
- **The cell:** each place reads the **nearest 0.25° cell with surface type land**, as the mock and site pages do. Median distance 7.9 km; see `azcot_community_cells.csv`.
- **Exceptions** are islands too small for an ERA5 land cell, and places among glaciers:
  - King Island: 61 km;
  - Diomede: 42 km;
  - McCarthy: 21 km.
- **Shared cells:** 64 cells serve more than one place. 385 places use 274 distinct cells.

### 5. One band and a `stat` axis

The alternative was one band per stat. The `stat` axis was chosen instead:
- It's the NG-IDF/GIPL house pattern.
- Adding a stat changes no recipe.
- A point query returns one plain `[stat][period]` array.

Categorical codes are stored as floats in the same band.

## Rasdaman-audit conformance

Followed ([ua-snap/rasdaman-audit](https://github.com/ua-snap/rasdaman-audit) tiling guide and metadata note); each is
checked by `validate.py`:

- **Point (`_wcs`) coverages:** non-spatial axes whole in every tile.
  - lat/lon coverages: 11 × 160 cells (monthly, 3.9 MB) and 11 × 12 cells (daily, 3.8 MB) per tile;
  - community coverages: one place per tile, which is the audit's rule for coverages without lat/lon (as NG-IDF does).
- **Tiling:** explicit `ALIGNED` with no `0:*`, chunks that divide each axis, brackets in `gridOrder` order (checked with `tile_calc.py --check`).
- **`gridOrder` = the `ncdump -h` dimension order;** the `crs` Index1D labels are in the same order.
- **Metadata:** no " into " anywhere (`rasdaman_metadata_check.py` on `ncdump -h` and `ingest.json`). Band attributes are cut down to `long_name` (and `_FillValue`).
- **Nodata:** `nilValue` −9999 = `_FillValue`.

**Still to do at ingest** (for whoever ingests):
1. Copy the coverage folders to Zeus, e.g.
   `rsync -av /beegfs/CMIP6/jdpaul3/azcot_preprocess/rasdaman_api/ <zeus>:/opt/rasdaman-storage/user_data/jdpaul3/azcot/`.
   Then do a `wcst_import.sh --analyze` dry run of each `ingest.json`.
2. Ingest under a coverage id that doesn't exist yet. Never re-ingest into a live id.
3. The audit's five post-ingest checks, including tile count vs geometry and the index duplication factor.
4. A spot-check of one known value. For example, Fairbanks (`azcot_community_wcs`, `location(116)`), stat `t2_min`, season = **−55.52 °F**.
5. `rasdaman_metadata_check.py --coverage <id> --probe all`.

## Rebuilding

```bash
cd rasdaman/api
python make_communities.py         # only if the place list changes
sbatch build.slurm                 # build all four + validate (log: azcot_preprocess/logs/api_coverages_<job>.log)
# or pieces, e.g. on the login node (light):
python build.py --only azcot_community_wcs azcot_community_daily_wcs
python build.py --out /tmp/x --lat-rows 18:22      # a 4-row xy test
python validate.py --audit-repo ~/tmp/rasdaman-audit
```

Python: `~/micromamba/envs/azcot-preprocess`.
