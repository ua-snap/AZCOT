# Decoding the AZCOT API coverages

This guide is for whoever builds the SNAP API endpoint on top of the AZCOT coverages. It covers how to turn what
Rasdaman returns, plain arrays of numbers, into labelled values, codes and verdict evidence. The front end writes all
text, so the API passes on numbers, labels and codes only.

Why the coverages hold what they hold (fixed thresholds, precomputed verdicts, snow-depth cells, the community list)
is in the [README](README.md#decisions). The full stat list is in [stats.csv](stats.csv).

- [The coverages](#the-coverages)
- [Where the metadata is, and its two formats](#where-the-metadata-is-and-its-two-formats)
- [Axes](#axes)
- [Values](#values)
- [Stats and units](#stats-and-units)
- [Code tables](#code-tables)
- [Verdicts: `verdict_items` and `verdict_rule`](#verdicts-verdict_items-and-verdict_rule)
- [Coverage-specific attributes](#coverage-specific-attributes)
- [Requests](#requests)
- [Example: decoding in Python](#example-decoding-in-python)
- [Every global attribute](#every-global-attribute)

## The coverages

| Coverage | Axes | Use |
|---|---|---|
| `azcot_xy_wcs` | `stat` 80 × `period` 7 × `lon` 1440 × `lat` 121 | any point: season and monthly values |
| `azcot_xy_daily_wcs` | `stat` 40 × `day` 182 × `lon` × `lat` | any point: daily values |
| `azcot_community_wcs` | `location` 385 × `stat` 80 × `period` 7 | a SNAP API place: season and monthly values |
| `azcot_community_daily_wcs` | `location` 385 × `stat` 40 × `day` 182 | a SNAP API place: daily values |

One query for a place or a grid cell returns a `[stat][period]` (or `[stat][day]`) block. Everything below is about
decoding that block.

## Where the metadata is, and its two formats

The recipes ingest with `"global": "auto"`: wcst_import copies the netCDF attributes into the coverage. In the netCDF
files they're ordinary attributes; on the server they're in the `DescribeCoverage` response, inside
`<ras:covMetadata>`. Each global attribute is an element there, and each axis's attributes sit under `<ras:axes>`. This
is how the NG-IDF coverages, built the same way, appear on Zeus; confirm once these are ingested.

Read the metadata once per coverage and cache it. It changes only when the coverage is rebuilt.

**Two formats; don't mix them up:**

| Where | Format | Parse with | Keys |
|---|---|---|---|
| each axis's `encoding` | **Python literal**, e.g. `{0: 'season', 1: 'oct'}` | `ast.literal_eval` (not `json.loads`: single quotes, integer keys) | integers |
| global attributes holding structures (`stat_units`, `code_tables`, `verdict_items`, …) | **JSON** strings | `json.loads` | **strings**: `code_tables["verdict"]["2"]`, so convert to `int` |

The axis format follows NG-IDF, so the same parsing code works for both projects.

## Axes

Every axis except lat/lon is an integer index 0…N−1. Its `encoding` maps index → label.

| Axis | Labels | Notes |
|---|---|---|
| `stat` | `0: 't2_min'`, `1: 't2_mean'`, … `19: 'coldest_month'`, … `79: 'verdict_WNa'` | **The daily coverages have their own `stat` axis** (40 stats, different indices: `wct_le_0` is 33 in the monthly coverages, 15 in the daily ones) |
| `period` | `0: 'season'`, `1: 'oct'`, `2: 'nov'`, `3: 'dec'`, `4: 'jan'`, `5: 'feb'`, `6: 'mar'` | `season` = October–March as a whole. Months are in season order, not calendar order |
| `day` | `0: 'oct_01'` … `181: 'mar_31'` | 182 days; no Feb 29 |
| `location` | `0: 'AK3'`, … `116: 'AK124'` (Fairbanks), … `384: …` | SNAP API place ids, in the order of [communities_ak.csv](communities_ak.csv) |
| `lat`, `lon` | real coordinates, EPSG:4326 | 0.25° cell centres; stored `lon` first, then `lat`; `lat` runs north to south, 90…60 °N (Rasdaman needs a negative latitude step); `lon` −180…179.75 °E; no encoding. A point query subsets both, so the result is still `[stat][period]` |

**Rules:**
- **Index by label, never by a hard-coded position.** Adding a stat shifts later indices.
- **Look place ids up in this coverage's `location` encoding.** The indices differ from NG-IDF's (Fairbanks is 116 here, 117 there), because this list leaves out the 180 Alaska places south of the AZCOT grid. A place id missing from the encoding means "no AZCOT data for this place".

## Values

- **One band, `value`, float32.** Values are as computed, not rounded: round for display (the mock API used 2 decimals).
- **Nodata is −9999.** In netCDF it's the `_FillValue`. In Rasdaman JSON output nil values are expected as `null`, as for NG-IDF (confirm after ingest). Nodata means one of three things:
  - **not defined there.** `frostbite_time_min` is nodata wherever frostbite is never possible. Codes that describe the season as a whole (below) are nodata in the month columns;
  - **no data at that cell,** e.g. snow-depth stats on a few coastal cells of the xy coverages, or ocean cells;
  - **not applicable.** Snowpack load (`sl_*`) is nodata off land cells.
- **Categorical stats are codes stored as floats** (`4.0`): convert with `int()` before looking them up.

## Stats and units

`stat_units` (JSON, stat → units) says how to read each stat:

| Units | Meaning |
|---|---|
| `degF`, `kn`, `in`, `lbf/ft2`, `min` | physical values: °F, knots (hourly mean 10 m wind), inches, pounds-force per square foot, minutes |
| `%` | % of hours |
| `% of years` | % of the 30 years |
| `days`, `days/year`, `storms/year` | counts per year (`t2_freeze_thaw_days` is `days`: days per year) |
| `code:<table>` | a categorical stat: look the value up in `code_tables[<table>]` |

`stat_definitions` (JSON, stat → one line) is for developers, not for display.

**Season-only stats** (`season_only_stats`, JSON list): `coldest_month`, `t2_min_month`, `ar70_38_design_type`,
`atp_zone_typical`, `atp_zone_design`, `atp_zone_record`, `surface_type`. Only their `season` column has a value.

**Stat names follow a pattern**, so a threshold can be read from the name: `<variable>_<test>_<threshold>`.
- The tests are `le` (≤), `gt` (>) and `ge` (≥).
- The variables are `t2` (air temperature), `wct` (wind chill), `wspd` (wind), `sd` (snow depth) and `sl` (snowpack load).
- Negative thresholds keep their sign: `t2_le_-40` = % of hours with air temperature ≤ −40 °F.

## Code tables

`code_tables` (JSON; keys are strings):

| Table | Codes | Used by |
|---|---|---|
| `verdict` | 0 OK, 1 CAUTION, 2 NO, 3 N/A | `verdict_*` |
| `atp_cold_zone` | 0 above zone 1, 1 "1", 2 "2", 3 "3", 4 "4", 5 "5A", 6 "5B", 7 "5C" | `atp_zone_*` |
| `ar70_38_design_type` | 1 C1, 2 C2, 3 C3, 4 C4, 5 colder than C4 | `ar70_38_design_type` |
| `surface_type` | 0 ocean, 1 land, 2 glacier, 3 perennial snow | `surface_type` |
| `month` | 1 oct, 2 nov, 3 dec, 4 jan, 5 feb, 6 mar | `coldest_month`, `t2_min_month` |

A month code is the same number as its `period` index, so it can also be used to pick that month's column. For example,
`t2_design_1pct[coldest_month]` is the design cold of the coldest month.

**Class bounds**, to report the basis of a class:
- `ar70_38_design_type_lower_bounds_degF` = `{"C1": -25, "C2": -50, "C3": -60, "C4": -70}`. The class is the first whose bound the value reaches (≥); colder than −70 °F is code 5.
- `atp_cold_zone_lower_bounds_degF` = `{"1": 20, "2": -4, "3": -24, "4": -40, "5A": -50, "5B": -60}`. Same rule; below −60 °F is 5C.

  One bound isn't in the metadata: "above zone 1" means **warmer than 39 °F** (in [stats.py](stats.py),
  `ATP_ZONE_UPPER_OF_ZONE_1`). In this build it occurs only in `atp_zone_typical`: 2,147 xy cells, none of the community places.

What the three zones are taken from:

| Stat | Zone of |
|---|---|
| `atp_zone_typical` | the coldest month's mean air temperature |
| `atp_zone_design` | `t2_design_1pct` (season) |
| `atp_zone_record` | `t2_min` (season), the 30-year record low |

## Verdicts: `verdict_items` and `verdict_rule`

The coverage holds one verdict stat per design limit, `verdict_T3a` … `verdict_WNa`, coded with the `verdict` table.
On its own a code says *what* the verdict is, not *why*. **`verdict_items`** (JSON) is the key: for each item, the limit
it tests and the two other stats, in the same coverage, that the verdict was computed from.

```json
"T3b": {
  "label": "Wheeled 4x4 or greater",
  "limit": 15,
  "units": "in",
  "record_stat": "sd_max",
  "share_stat": "sd_gt_15",
  "caution_share_pct": 1.0,
  "na_unless_land": false
}
```

| Field | Meaning |
|---|---|
| `label` | what is judged (from the threshold catalogue, [thresholds.csv](../../site_characterization/thresholds.csv); the key is the catalogue row id) |
| `limit`, `units` | the design limit (`null` = no limit) |
| `record_stat` | the stat holding the 30-year record that is compared with the limit |
| `share_stat` | the stat holding how often the limit is exceeded |
| `caution_share_pct` | how often counts as "rarely": 1 (% of hours) or 10 (% of years, for the snowfall loads SLa and SLb) |
| `na_unless_land` | true: N/A wherever `surface_type` isn't land (the snowpack loads SLc and SLd) |

**`verdict_rule`** says how the fields combine. For each month:
1. **NO (2)** if `share_stat` > `caution_share_pct`: the limit is exceeded too often;
2. otherwise **CAUTION (1)** if `record_stat` ≥ `limit`: it happens, but rarely;
3. otherwise **OK (0)**: the 30-year record never reached the limit;
4. **N/A (3)** if `na_unless_land` and the cell isn't land.

**The season verdict is the worst month.**

The items:

| Item | Label | Limit | `record_stat` | `share_stat` | Caution |
|---|---|---|---|---|---|
| T3a | Wheeled vehicle | 8 in | `sd_max` | `sd_gt_8` | 1% of hours |
| T3b | Wheeled 4x4 or greater | 15 in | `sd_max` | `sd_gt_15` | 1% of hours |
| T3c | Wheeled 4x4 or greater with snow chains | 20 in | `sd_max` | `sd_gt_20` | 1% of hours |
| T3d | Tracked vehicle | 40 in | `sd_max` | `sd_gt_40` | 1% of hours |
| T3e | Over-snow vehicle | none | `sd_max` | (unused) | always OK where there is snow-depth data |
| SLa | Portable equipment / tentage (24-hour snowfall) | 10 lbf/ft² | `sf24_max` | `sf24_ge10_years` | 10% of years |
| SLb | Temporary rigid shelters / portable hangars (storm total) | 20 lbf/ft² | `storm_max` | `storm_ge20_years` | 10% of years |
| SLc | Life-sustaining structures (snowpack) | 25 lbf/ft² | `sl_max` | `sl_ge_25` | 1% of hours; N/A off land |
| SLd | Semipermanent structures (snowpack) | 48 lbf/ft² | `sl_max` | `sl_ge_45` | 1% of hours; N/A off land |
| WNa | Life-sustaining structures (100 mph wind) | 87 kn | `wspd_max` | `wspd_gt_87` | 1% of hours |

### Example: Fairbanks (`azcot_community_wcs`, `location` 116)

| | season | oct | nov | dec | jan | feb | mar |
|---|---|---|---|---|---|---|---|
| `verdict_T3b` | **NO** | OK | **NO** | **NO** | **NO** | **NO** | **NO** |
| `sd_max` (in) | 39.2 | 12.7 | 21.6 | 30.6 | 39.2 | 36.7 | 37.5 |
| `sd_gt_15` (% of hours) | 24.8 | 0.0 | 2.81 | 13.23 | 39.85 | 48.09 | 45.56 |

- **October, OK:** the deepest snow in 30 Octobers, 12.7 in, never reached the 15 in limit.
- **November, NO:** snow was deeper than 15 in during 2.81% of November hours, more than the 1% allowed. A month at 0.5% would be CAUTION.
- **Season, NO:** the worst month.
- **T3d** (tracked vehicle, 40 in) reads the same `sd_max`: the record of 39.2 in never reaches 40, so every period is OK.

The API can return each verdict with its evidence (the limit, the record and the share), all from the same query result.
The front end can then write "No: snow deeper than 15 in during 40% of January hours" with no rule logic of its own.
When a limit or rule changes, the rebuild updates the codes and this metadata together.

### Quirks

- **T3e has `"limit": null`.** Over-snow vehicles have no upper limit; the verdict is OK wherever there is snow-depth data. Its `share_stat` is listed but not used.
- **SLd's share is measured at 45, its limit is 48.** AZCOT's snow-load frequencies exist only in 5 lbf/ft² steps, so `share_stat` is `sl_ge_45`, which errs toward NO. The record is compared with 48.
- **SLa and SLb count years, not hours:** a month is NO if the load was reached in more than 3 of the 30 years.
- **Don't recompute a season verdict from the season columns.** The season `share_stat` is the share over the whole season, but the season verdict is the worst month. At Fairbanks the season snowpack-load share for SLc is 6.3%, and its season verdict is NO because January, February and March are each above 1%. For the season, use the stored code.
- **Snow-depth verdicts (T3) can differ between the two coverage pairs.** The community coverages read the 0.1° snow-depth cell nearest the place; the xy coverages read one inside the 0.25° cell ([README, decision 3](README.md#3-snow-depth-on-the-025-grid-xy-only)).

## Coverage-specific attributes

**Community coverages:**
- `location_cells` (JSON): location index (as a string) → `[cell_lat, cell_lon, cell_km, sd_cell_lat, sd_cell_lon, sd_cell_km]`. The column names are in `location_cells_columns`. These are the 0.25° cell every value comes from, the 0.1° cell the snow-depth values come from, and their distances from the place. Return them so the app can say how far the data are from the place; e.g. King Island's cell is 60.8 km away.
- `places_source`: the place list's source, snapshot date and checksum.
- `cell_selection`: how the cells were chosen. Each place reads the nearest *land* cell.

**xy coverages:**
- `grid`: the grid.
- `snow_depth_cells`: how snow-depth values were placed on the 0.25° grid.
- **The API's choice of cell.** A lat/lon subset returns the cell that contains the point, which may be ocean, glacier or perennial snow (`surface_type` says which). The mock API and the site pages used the nearest *land* cell instead. To do the same, read `surface_type` around the point and move to the nearest land cell, or send named places to the community coverage.

## Requests

Endpoint `https://zeus.snap.uaf.edu/rasdaman/ows`, WCS 2.1.0. These will work once the coverages are ingested; the
expected response shapes follow NG-IDF's and should be confirmed then.

```
# metadata: once per coverage, then cache
...?SERVICE=WCS&VERSION=2.1.0&REQUEST=DescribeCoverage&COVERAGEID=azcot_community_wcs

# a place: [stat][period], 80 x 7 values
...&REQUEST=GetCoverage&COVERAGEID=azcot_community_wcs&SUBSET=location(116)&FORMAT=application/json

# a place, daily: [stat][day], 40 x 182 values
...&REQUEST=GetCoverage&COVERAGEID=azcot_community_daily_wcs&SUBSET=location(116)&FORMAT=application/json

# a grid cell: the cell containing the point
...&REQUEST=GetCoverage&COVERAGEID=azcot_xy_wcs&SUBSET=lat(64.84)&SUBSET=lon(-147.72)&FORMAT=application/json

# one value: Fairbanks record low for the season (stat 0 = t2_min, period 0 = season) -> -55.51869
...&REQUEST=GetCoverage&COVERAGEID=azcot_community_wcs&SUBSET=location(116)&SUBSET=stat(0)&SUBSET=period(0)&FORMAT=application/json
```

`SUBSET` takes the integer index, so look it up in the encoding first.

## Example: decoding in Python

This decodes one `[stat][period]` block into labelled values and assembles a verdict with its evidence. It was tested
on the netCDF files (2026-12-16). Against the server, use the same functions:
- build `axes`, `units`, `codes` and `items` from the `DescribeCoverage` metadata instead of the netCDF attributes;
- pass the parsed JSON of the GetCoverage response as `block`.

```python
import ast
import json

import netCDF4

NODATA = -9999.0


def read_metadata(nc):
    """Axis labels, stat units, code tables and verdict items of an AZCOT API coverage."""
    attrs = {k: nc.getncattr(k) for k in nc.ncattrs()}
    axes = {d: ast.literal_eval(nc[d].getncattr("encoding"))          # Python literal, not JSON
            for d in nc["value"].dimensions if d not in ("lat", "lon")}
    units = json.loads(attrs["stat_units"])
    codes = {table: {int(c): label for c, label in t.items()}          # JSON keys are strings
             for table, t in json.loads(attrs.get("code_tables", "{}")).items()}
    items = json.loads(attrs.get("verdict_items", "{}"))
    return axes, units, codes, items


def decode(block, axes, units, codes):
    """A (stat, period|day) block, e.g. one place or one grid cell, as {stat: {period: value or label}}."""
    periods = axes["period"] if "period" in axes else axes["day"]
    out = {}
    for s, name in axes["stat"].items():
        u = units[name]
        row = {}
        for p, plabel in periods.items():
            x = float(block[s][p])
            if x == NODATA:
                row[plabel] = None
            elif u.startswith("code:"):
                row[plabel] = codes[u[len("code:"):]][int(x)]
            else:
                row[plabel] = x
        out[name] = row
    return out


def verdict_evidence(values, items, item_id):
    """One verdict with the numbers it rests on, all from the same block."""
    it = items[item_id]
    return {"item": it["label"], "limit": it["limit"], "units": it["units"],
            "verdict": values[f"verdict_{item_id}"],
            "record": values[it["record_stat"]],
            "share_over_limit": values[it["share_stat"]],
            "caution_share_pct": it["caution_share_pct"]}


with netCDF4.Dataset("azcot_community_wcs.nc") as nc:
    axes, units, codes, items = read_metadata(nc)
    loc = {label: i for i, label in axes["location"].items()}["AK124"]   # Fairbanks
    v = nc["value"]
    v.set_auto_mask(False)
    block = v[loc].tolist()          # (stat, period): the shape GetCoverage SUBSET=location(i) returns

values = decode(block, axes, units, codes)
values["coldest_month"]              # {'season': 'jan', 'oct': None, ..., 'mar': None}
values["atp_zone_design"]["season"]  # '5A'
values["t2_min"]["season"]           # -55.51869201660156
verdict_evidence(values, items, "T3b")
# {'item': 'Wheeled 4x4 or greater', 'limit': 15, 'units': 'in',
#  'verdict': {'season': 'NO', 'oct': 'OK', 'nov': 'NO', ...},
#  'record': {'season': 39.18, 'oct': 12.69, ...},
#  'share_over_limit': {'season': 24.80, 'oct': 0.0, 'nov': 2.81, ...},
#  'caution_share_pct': 1.0}
```

The daily coverages decode the same way: `decode()` uses the `day` axis when there is no `period`. They have no
`code_tables` or `verdict_items`, and none of their stats are codes.

## Every global attribute

| Attribute | Format | In | Contents |
|---|---|---|---|
| `title`, `summary` | text | all | what the coverage is |
| `stat_units` | JSON | all | stat → units ([above](#stats-and-units)) |
| `stat_definitions` | JSON | all | stat → one-line definition (developers only) |
| `nodata` | text | all | `-9999.0` |
| `source`, `processing_code`, `creator`, `date_created` | text | all | provenance; `processing_code` names the AZCOT repo commit |
| `season_only_stats` | JSON list | monthly | stats with a season value only |
| `code_tables` | JSON | monthly | [code tables](#code-tables) |
| `atp_cold_zone_lower_bounds_degF`, `ar70_38_design_type_lower_bounds_degF` | JSON | monthly | [class bounds](#code-tables) |
| `verdict_items` | JSON | monthly | [verdict key](#verdicts-verdict_items-and-verdict_rule) |
| `verdict_rule` | text | monthly | the rule in one sentence |
| `grid`, `snow_depth_cells` | text | xy | grid and snow-depth cell choice |
| `places_source`, `cell_selection` | text | community | place list provenance; cell choice |
| `location_cells`, `location_cells_columns` | JSON | community | each place's cells and distances |

"Monthly" means the two coverages with a `period` axis (`azcot_xy_wcs`, `azcot_community_wcs`).
