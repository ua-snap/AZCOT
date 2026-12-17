# Mock AZCOT API response, v2 (streamlined)

These files mock what the AZCOT endpoint could return once it's built on the `azcot_xy_wcs` Rasdaman coverage:

| File | Request it mocks |
|---|---|
| [`fairbanks_ak_community.json`](fairbanks_ak_community.json) | `/azcot/point/64.8378/-147.716?community=AK124` (Fairbanks, picked by community) |
| [`fairbanks_ak_point.json`](fairbanks_ak_point.json) | `/azcot/point/64.84/-147.72` (a free lat/lon) |

The endpoint path is a proposal. It follows the Data API's point routes, which take `?community=<id>` alongside the community's lat/lon.

The values are real: they come from the built coverage file, at the 0.25° cell containing the point. Both requests fall in the same cell (64.75 °N, 147.75 °W), so the `data` blocks are identical and only `metadata` differs.

v2 replaces v1 ([`../fairbanks_ak.json`](../fairbanks_ak.json), 211 KB). v1 stays in the repo for comparison.

## Layout

```json
{
 "metadata": {
  "community": {"id": "AK124", "name": "Fairbanks"},
  "lat": 64.8378,
  "lon": -147.716,
  "citation": "Affleck, R. T., ... 2026. Arctic and Subarctic Zonal Characterization and Operational Thresholding (AZCOT). ERDC/CRREL TR-26-5. ..."
 },
 "data": {
  "t2_min": {
   "description": "Record low air temperature",
   "units": "degF",
   "values": {"season": -55.52, "oct": -29.06, "nov": -42.79, "dec": -51.63, "jan": -54.04, "feb": -55.52, "mar": -37.04}
  },
  "atp_zone_design": {"description": "ATP cold zone, design", "units": null, "values": {"season": "5A"}},
  "verdict_T3b": {"description": "Verdict: Wheeled 4x4 or greater (15 in)", "units": null,
                  "values": {"season": "NO", "oct": "OK", "nov": "NO", "dec": "NO", "jan": "NO", "feb": "NO", "mar": "NO"}},
  ...
 }
}
```

- **`metadata`** holds the query and the dataset citation. `lat`/`lon` are the query point. `community` is always present: it is `{"id", "name"}` when the request named a community and `null` for a plain lat/lon query.
- **Every response has the same keys**, whatever the query or location. The `data` block always holds all 80 stats, and each stat always has the same period keys. Where there's no value, the key is still there with `null`.
- **`data`** has one entry per stat, keyed by stat ID and in coverage order. There are 80 stats, listed with their definitions in [`rasdaman/api/stats.csv`](../../rasdaman/api/stats.csv).
  - `description` is a short label. The front end owns any longer text.
  - `units` is a machine unit: `degF`, `kn`, `in`, `lbf/ft2`, `%`, `% of years`, `days`, `days/year`, `storms/year` or `min`. It is `null` for stats whose values are labels.
  - `values` is keyed by period: `season` (the October–March season), then `oct` … `mar`.

### Value rules

- **Numbers** are rounded to 2 decimals.
- **`null`** means no data at that cell or period. For example, the snowpack loads are `null` over ocean, and the time to frostbite is `null` in a month that never got cold enough.
- **Verdicts can be `null`, not only `N/A`.** The vehicle verdicts `verdict_T3a`–`T3e` are `null` where the cell has no snow-depth data. That covers 99.4% of ocean cells, 4.6% of land cells and 10% of perennial-snow cells. The snowpack-load verdicts `verdict_SLc` and `verdict_SLd` are `N/A` off land.
- **Season-only stats** carry only `season`. There are 7: `coldest_month`, `t2_min_month`, `ar70_38_design_type`, the three `atp_zone_*`, and `surface_type`.
- **Coded stats are returned as labels.** The coverage stores them as integers, and the API decodes them using the coverage's own code tables.

  | Stats | Possible values |
  |---|---|
  | `verdict_*` | `OK`, `CAUTION`, `NO`, `N/A` |
  | `atp_zone_*` | `above zone 1`, `1`, `2`, `3`, `4`, `5A`, `5B`, `5C` |
  | `ar70_38_design_type` | `C1`, `C2`, `C3`, `C4`, `colder than C4` |
  | `coldest_month`, `t2_min_month` | `oct` … `mar` |
  | `surface_type` | `ocean`, `land`, `glacier`, `perennial_snow` |

## What moved out of the API (v1 → v2)

v1 carried the following, and the front end now owns all of it.

| v1 had | Where it lives now |
|---|---|
| The `mock`, `description`, `generator` and `proposed_endpoint` fields | Nowhere (they were mock bookkeeping) |
| The grid cell and snow-depth cell used (coordinates, distance, surface type, selection rule) | Gone. `surface_type` is still a stat. |
| Climatology period (1991–2020, Oct–Mar, no Feb 29), period definitions, units system | Front-end text |
| `caveats` (grid cell vs site, wind chill from skin temperature, storm definition, no gusts) | Front-end text |
| `coverages_used`, every `source` block, example WCPS queries | Gone; that is the API's business |
| Section titles and descriptions; frostbite classes; storm definition | Front-end text |
| ATP cold-zone and AR 70-38 temperature bounds | Front-end constants. They're also in the coverage metadata: see [DECODING.md](../../rasdaman/api/DECODING.md). |
| The verdict legend (OK / CAUTION / NO / N/A meanings) | Front-end text |
| Verdict `evidence` (record and share behind each verdict) | Both numbers are ordinary stats in `data`. For example, `verdict_T3b` rests on `sd_max` and `sd_gt_15`. The pairing for every verdict is in [DECODING.md](../../rasdaman/api/DECODING.md). |
| Daily values (`oct_01` … `mar_31`) | Dropped: the app won't show daily data |
| Section nesting (`climatology`, `exceedance`, `frostbite`, ...) | A flat stat list. The stat ID prefixes (`t2_`, `wct_`, `sd_`, `sl_`, `frostbite_`, `sf24_`, `storm_`, `sf72_`, `verdict_`) give the grouping. |

v2 also adds `sl_ge_45` (the share behind `verdict_SLd`) and `surface_type`.

## Values that differ from v1

The temperature, wind, snow-load, design-cold, zone and verdict values are identical to v1.

Snow depth (`sd_*`) differs slightly. For example, the season `sd_max` is 39.29 in in v2 against 39.18 in in v1. The two pick different ERA5-Land cells:
- **v1** used the 0.1° snow-depth cell nearest the site.
- **The xy coverage** uses the snow-depth cell nearest the centre of the 0.25° cell, so that every point in a 0.25° cell gets the same answer.

The verdicts that use snow depth are identical in v1 and v2 for Fairbanks.

## Regenerating, or another point

```bash
P=/import/home/jdpaul3/micromamba/envs/azcot-preprocess/bin/python
$P make_mock.py --community AK124 --out fairbanks_ak_community.json   # IDs: rasdaman/api/communities_ak.csv
$P make_mock.py --lat 64.84 --lon -147.72 --out fairbanks_ak_point.json
```

[`make_mock.py`](make_mock.py) works the way the API would. It reads:
- the values, from the cell containing the point;
- the stat and period encodings, units, code tables and verdict items, from the coverage's own metadata.

The one table it owns supplies the `description` strings (`short_label()` and its tables). In the real API that table would go in the Data API's `luts.py`.

A point outside the coverage (south of 59.875 °N) exits with an error. The real API would return a 4xx response there.
