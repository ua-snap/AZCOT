"""What the AZCOT API coverages hold: the one place that defines every stat, axis label, code table and threshold.

build.py, validate.py and the README tables all read this module. To add or drop a quantity, edit STATS (and, if it
needs new logic, build.py) and rebuild; the axis encodings and the stats.csv catalogue follow.

Four coverages share these definitions (see README.md):
  azcot_xy_wcs               (stat, period, lon, lat)   period = season + 6 months; lat north to south
  azcot_xy_daily_wcs         (stat, day, lon, lat)      day = Oct 1 ... Mar 31 (182, no Feb 29)
  azcot_community_wcs        (location, stat, period)
  azcot_community_daily_wcs  (location, stat, day)
Each coverage has one float32 band, `value`. Missing values are -9999.
"""
import datetime as dt
from dataclasses import dataclass

NODATA = -9999.0

# ---- periods ---------------------------------------------------------------------------------------------------------
SEASON_MONTHS = [10, 11, 12, 1, 2, 3]                      # season order
MONTH_ABBR = {10: "oct", 11: "nov", 12: "dec", 1: "jan", 2: "feb", 3: "mar"}
PERIODS = ["season"] + [MONTH_ABBR[m] for m in SEASON_MONTHS]  # period axis: 0 season, 1 oct ... 6 mar


def season_days():
    """(month, day) of the 182 days Oct 1 ... Mar 31, in season order (no Feb 29)."""
    out = []
    for m in SEASON_MONTHS:
        d = dt.date(2001 if m < 10 else 2000, m, 1)
        while d.month == m:
            out.append((m, d.day))
            d += dt.timedelta(days=1)
    return out


DAYS = [f"{MONTH_ABBR[m]}_{d:02d}" for m, d in season_days()]  # day axis: 0 oct_01 ... 181 mar_31
DAY_MMDD = [m * 100 + d for m, d in season_days()]             # same days as month*100+day (the source files' mmdd axis)
assert len(DAYS) == 182

# ---- code tables (categorical stats are stored as these integer codes) ------------------------------------------------
CODE_TABLES = {
    "verdict": {0: "OK", 1: "CAUTION", 2: "NO", 3: "N/A"},
    "atp_cold_zone": {0: "above zone 1", 1: "1", 2: "2", 3: "3", 4: "4", 5: "5A", 6: "5B", 7: "5C"},
    "ar70_38_design_type": {1: "C1", 2: "C2", 3: "C3", 4: "C4", 5: "colder than C4"},
    "surface_type": {0: "ocean", 1: "land", 2: "glacier", 3: "perennial_snow"},
    "month": {i: p for i, p in enumerate(PERIODS) if i > 0},  # a month code is its period index
}

# ATP 3-90.96 Table 1-3 / TR-26-5 Table 2 cold zones, degF: (code, lower bound). A temperature t is in the first zone with
# t >= lower bound; 7 (5C) has no lower bound; t > 39 is code 0. Same rule as site_characterization/characterize.zone().
ATP_ZONE_LOWER = [(1, 20), (2, -4), (3, -24), (4, -40), (5, -50), (6, -60)]
ATP_ZONE_UPPER_OF_ZONE_1 = 39
# AR 70-38 / TR-26-5 Table 1 design types from the lowest monthly 1% temperature: (code, lower bound degF).
DESIGN_TYPE_LOWER = [(1, -25), (2, -50), (3, -60), (4, -70)]  # below -70 -> 5

# ---- verdict rules ----------------------------------------------------------------------------------------------------
CAUTION_SHARE = 1.0   # % of the month's hours (MIL-HDBK-310 / AR 70-38 design convention)
CAUTION_YEARS = 10.0  # % of years, for the single-event snowfall loads


@dataclass(frozen=True)
class Item:
    id: str               # row id in site_characterization/thresholds.csv
    label: str
    limit: float | None   # None: no limit (always OK where there is data)
    units: str
    record_stat: str      # monthly 30-year record compared with the limit (record >= limit -> at least CAUTION)
    share_stat: str       # monthly share compared with the caution share (share > caution -> NO)
    caution: float        # CAUTION_SHARE or CAUTION_YEARS, in %
    na_if_not_land: bool  # N/A on glacier / perennial-snow cells


# The climate-limit rows of site_characterization/thresholds.csv (the ones the mock API judged).
ITEMS = [
    Item("T3a", "Wheeled vehicle", 8, "in", "sd_max", "sd_gt_8", CAUTION_SHARE, False),
    Item("T3b", "Wheeled 4x4 or greater", 15, "in", "sd_max", "sd_gt_15", CAUTION_SHARE, False),
    Item("T3c", "Wheeled 4x4 or greater with snow chains", 20, "in", "sd_max", "sd_gt_20", CAUTION_SHARE, False),
    Item("T3d", "Tracked vehicle", 40, "in", "sd_max", "sd_gt_40", CAUTION_SHARE, False),
    Item("T3e", "Over-snow vehicle", None, "in", "sd_max", "sd_gt_40", CAUTION_SHARE, False),
    Item("SLa", "Portable equipment / tentage (24-hour snowfall)", 10, "lbf/ft2", "sf24_max", "sf24_ge10_years",
         CAUTION_YEARS, False),
    Item("SLb", "Temporary rigid shelters / portable hangars (storm total)", 20, "lbf/ft2", "storm_max",
         "storm_ge20_years", CAUTION_YEARS, False),
    Item("SLc", "Life-sustaining structures (snowpack)", 25, "lbf/ft2", "sl_max", "sl_ge_25", CAUTION_SHARE, True),
    # No 48 lbf/ft2 level in the AZCOT snow-load frequencies: the share uses >= 45 (errs toward NO), as the mock did.
    Item("SLd", "Semipermanent structures (snowpack)", 48, "lbf/ft2", "sl_max", "sl_ge_45", CAUTION_SHARE, True),
    Item("WNa", "Life-sustaining structures (100 mph wind)", 87, "kn", "wspd_max", "wspd_gt_87", CAUTION_SHARE, False),
]

# ---- fixed exceedance thresholds (decision: fixed levels, not histograms; see README "Decisions") ---------------------
T2_LE = [32, 0, -20, -25, -40, -50, -60, -65]  # degF, share of hours <= t (from the 1 degF hourly histograms)
WCT_LE = [0, -20, -40, -60, -65]               # degF, share of hours <= t (AZCOT Metrics frequencies)
WSPD_GT = [12, 20, 30, 45, 87]                 # kn, share of hours > t (from the 1 kn hourly histograms)
SD_GT = [8, 15, 20, 40]                        # in, share of hours > t (from the 1 in hourly histograms)
SL_GE = [10, 20, 25, 30, 40, 45, 50]           # lbf/ft2, share of hours >= t (AZCOT Metrics frequencies)
DESIGN_PCT = [1, 5, 10]                        # design cold: % of hours colder


def tname(t):
    return f"{t:g}"


# ---- the stat catalogue ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Stat:
    name: str
    units: str           # physical units, "%", or "code:<table>" for categorical stats
    daily: bool          # also in the daily coverages
    season_only: bool    # only the season period has a value (months are nodata)
    group: str
    definition: str


S = []


def add(name, units, group, definition, daily=False, season_only=False):
    S.append(Stat(name, units, daily, season_only, group, definition))


CLIM = {"t2": ("degF", "2 m air temperature (ERA5)"),
        "wct": ("degF", "wind chill temperature (AZCOT; computed from skin temperature)"),
        "wspd": ("kn", "10 m wind speed, hourly mean (ERA5)"),
        "sd": ("in", "snow depth (ERA5-Land)"),
        "sl": ("lbf/ft2", "snowpack load on a flat surface, SWE x 5.2 (TR-26-5 eq. 4); land cells only")}
for v, (u, what) in CLIM.items():
    add(f"{v}_min", u, "climatology", f"lowest hourly {what} in 30 years", daily=True)
    add(f"{v}_mean", u, "climatology", f"mean hourly {what}", daily=True)
    add(f"{v}_max", u, "climatology", f"highest hourly {what} in 30 years", daily=True)
add("t2_freeze_thaw_days", "days", "climatology",
    "freeze-thaw days per year (air temperature both <= and > 32 degF on the same day)")

for q in DESIGN_PCT:
    add(f"t2_design_{q}pct", "degF", "design",
        f"design cold: air temperature with {q}% of hours colder (1 degF bin upper edge); season = lowest month")
add("coldest_month", "code:month", "design", "month with the lowest mean air temperature", season_only=True)
add("t2_min_month", "code:month", "design", "month of the 30-year record low air temperature", season_only=True)
add("ar70_38_design_type", "code:ar70_38_design_type", "design",
    "AR 70-38 design type from t2_design_1pct (season): C1 >= -25, C2 >= -50, C3 >= -60, C4 >= -70 degF",
    season_only=True)
add("atp_zone_typical", "code:atp_cold_zone", "design", "ATP 3-90.96 cold zone of the coldest month's mean air temperature",
    season_only=True)
add("atp_zone_design", "code:atp_cold_zone", "design", "ATP 3-90.96 cold zone of t2_design_1pct (season)",
    season_only=True)
add("atp_zone_record", "code:atp_cold_zone", "design", "ATP 3-90.96 cold zone of the 30-year record low (t2_min)",
    season_only=True)

for t in T2_LE:
    add(f"t2_le_{tname(t)}", "%", "exceedance", f"share of hours with air temperature <= {t} degF")
for t in WCT_LE:
    add(f"wct_le_{tname(t)}", "%", "exceedance", f"share of hours with wind chill <= {t} degF", daily=True)
for t in WSPD_GT:
    add(f"wspd_gt_{tname(t)}", "%", "exceedance", f"share of hours with hourly-mean wind > {t} kn")
for t in SD_GT:
    add(f"sd_gt_{tname(t)}", "%", "exceedance", f"share of hours with snow depth > {t} in")
for t in SL_GE:
    add(f"sl_ge_{tname(t)}", "%", "exceedance", f"share of hours with snowpack load >= {t} lbf/ft2", daily=True)

for c, rng in [("red", "FT <= 5 min"), ("amber", "5 < FT <= 45 min"), ("green", "45 < FT <= 120 min"),
               ("none", "FT > 120 min or no frostbite possible")]:
    add(f"frostbite_{c}_share", "%", "frostbite", f"share of hours in frostbite danger level {c} ({rng}; TR-26-5 Eq. 5)",
        daily=True)
add("frostbite_time_min", "min", "frostbite", "shortest time to frostbite in any hour of 30 years", daily=True)

for name, u, d, daily in [
        ("sf24_max", "lbf/ft2", "record 24-hour snowfall load", True),
        ("sf24_mean_annual_max", "lbf/ft2", "mean of each year's largest 24-hour snowfall load", True),
        ("sf24_ge10_years", "% of years", "years with a 24-hour load >= 10 lbf/ft2", True),
        ("sf24_ge10_days", "days/year", "days per year whose largest 24-hour load is >= 10 lbf/ft2", False),
        ("storm_max", "lbf/ft2", "record storm-total snowfall load (storm definition: preprocess/storm_definition)", True),
        ("storm_mean_annual_max", "lbf/ft2", "mean of each year's largest storm-total load", True),
        ("storm_ge20_years", "% of years", "years with a storm total >= 20 lbf/ft2", True),
        ("storm_ge20_per_year", "storms/year", "storms per year with a total >= 20 lbf/ft2", False),
        ("sf72_max", "lbf/ft2", "record 72-hour snowfall load", True),
        ("sf72_mean_annual_max", "lbf/ft2", "mean of each year's largest 72-hour snowfall load", True)]:
    add(name, u, "snowfall", d, daily=daily)

add("surface_type", "code:surface_type", "site", "ERA5 surface type of the grid cell", season_only=True)

for it in ITEMS:
    lim = "no limit" if it.limit is None else f"{it.limit:g} {it.units}"
    add(f"verdict_{it.id}", "code:verdict", "verdict", f"{it.label} ({lim}): OK / CAUTION / NO / N/A; season = worst month")

STATS = S
NAMES = [s.name for s in STATS]
DAILY_STATS = [s for s in STATS if s.daily]
assert len(set(NAMES)) == len(NAMES)


def stat_index(names):
    return {n: i for i, n in enumerate(names)}


def encoding(labels):
    """The axis `encoding` attribute (as in NG-IDF): Python-literal dict index -> label, read with ast.literal_eval."""
    return repr({i: lab for i, lab in enumerate(labels)})
