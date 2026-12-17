"""Mock AZCOT API response (v2, streamlined) for one point, read from the azcot_xy_wcs coverage.

v2 carries only numbers and short labels: for each stat its ID, a short description, its units, and one value per
period (season, oct ... mar). Narrative text, methods, caveats, grid-cell details and coverage plumbing are left to
the front end. See README.md here for the layout and how it differs from v1 (../fairbanks_ak.json).

Everything is read the way the API would get it from Rasdaman: values at the 0.25 degree cell that contains the
point, and the stat/period encodings, units, code tables and verdict items from the coverage's own metadata. The only
API-side table is the short stat descriptions (short_label() and its tables), which would live in the data-api's luts.

Usage:
  python make_mock.py --lat 64.84 --lon -147.72 --out fairbanks_ak_point.json
  python make_mock.py --community AK124 --out fairbanks_ak_community.json
"""
import argparse
import ast
import csv
import json
import sys
from pathlib import Path

import numpy as np
import xarray as xr

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO / "preprocess"))
from config import OUT_ROOT  # noqa: E402

COVERAGE = OUT_ROOT / "rasdaman_api" / "azcot_xy_wcs" / "azcot_xy_wcs.nc"
COMMUNITIES = REPO / "rasdaman" / "api" / "communities_ak.csv"  # stands in for data-api's places lookup
RES = 0.25

CITATION = ("Affleck, R. T., M. L. Michaels, B. Hoch, E. P. Barrett, J. N. Williams, Z. J. Zody, P. Toebben, and "
            "M. E. Hefner. 2026. Arctic and Subarctic Zonal Characterization and Operational Thresholding (AZCOT). "
            "ERDC/CRREL TR-26-5. Hanover, NH: US Army Engineer Research and Development Center, Cold Regions "
            "Research and Engineering Laboratory.")

# Short descriptions, one per stat. Plain labels for a UI or a table header; the front end owns the real prose.
_FIXED = {
    "t2_min": "Record low air temperature",
    "t2_mean": "Mean air temperature",
    "t2_max": "Record high air temperature",
    "wct_min": "Record low wind chill",
    "wct_mean": "Mean wind chill",
    "wct_max": "Record high wind chill",
    "wspd_min": "Lowest wind speed",
    "wspd_mean": "Mean wind speed",
    "wspd_max": "Highest wind speed",
    "sd_min": "Lowest snow depth",
    "sd_mean": "Mean snow depth",
    "sd_max": "Highest snow depth",
    "sl_min": "Lowest snowpack load",
    "sl_mean": "Mean snowpack load",
    "sl_max": "Highest snowpack load",
    "t2_freeze_thaw_days": "Freeze-thaw days per year",
    "t2_design_1pct": "Design cold, 1%",
    "t2_design_5pct": "Design cold, 5%",
    "t2_design_10pct": "Design cold, 10%",
    "coldest_month": "Coldest month",
    "t2_min_month": "Month of the record low air temperature",
    "ar70_38_design_type": "AR 70-38 design type",
    "atp_zone_typical": "ATP cold zone, typical",
    "atp_zone_design": "ATP cold zone, design",
    "atp_zone_record": "ATP cold zone, record low",
    "frostbite_red_share": "Hours at frostbite danger level red",
    "frostbite_amber_share": "Hours at frostbite danger level amber",
    "frostbite_green_share": "Hours at frostbite danger level green",
    "frostbite_none_share": "Hours with no frostbite danger",
    "frostbite_time_min": "Shortest time to frostbite",
    "sf24_max": "Record 24-hour snowfall load",
    "sf24_mean_annual_max": "Mean annual largest 24-hour snowfall load",
    "sf24_ge10_years": "Years with a 24-hour snowfall load ≥ 10 lbf/ft²",
    "sf24_ge10_days": "Days per year with a 24-hour snowfall load ≥ 10 lbf/ft²",
    "storm_max": "Record storm-total snowfall load",
    "storm_mean_annual_max": "Mean annual largest storm-total snowfall load",
    "storm_ge20_years": "Years with a storm-total snowfall load ≥ 20 lbf/ft²",
    "storm_ge20_per_year": "Storms per year with a total snowfall load ≥ 20 lbf/ft²",
    "sf72_max": "Record 72-hour snowfall load",
    "sf72_mean_annual_max": "Mean annual largest 72-hour snowfall load",
    "surface_type": "Surface type",
}
_THRESHOLD = {  # stat prefix -> (description template, comparison symbol)
    "t2_le": ("Hours with air temperature {op} {v} °F", "≤"),
    "wct_le": ("Hours with wind chill {op} {v} °F", "≤"),
    "wspd_gt": ("Hours with wind speed {op} {v} kn", ">"),
    "sd_gt": ("Hours with snow depth {op} {v} in", ">"),
    "sl_ge": ("Hours with snowpack load {op} {v} lbf/ft²", "≥"),
}
_UNIT_SYMBOL = {"in": "in", "lbf/ft2": "lbf/ft²", "kn": "kn", "degF": "°F"}


def short_label(stat, verdict_items):
    if stat in _FIXED:
        return _FIXED[stat]
    for prefix, (tmpl, op) in _THRESHOLD.items():
        if stat.startswith(prefix + "_"):
            return tmpl.format(op=op, v=stat[len(prefix) + 1:])
    if stat.startswith("verdict_"):
        it = verdict_items[stat[len("verdict_"):]]
        lim = "" if it["limit"] is None else f" ({it['limit']:g} {_UNIT_SYMBOL.get(it['units'], it['units'])})"
        return f"Verdict: {it['label']}{lim}"
    raise KeyError(f"no short label for stat {stat!r}")


def find_community(cid):
    for row in csv.DictReader(open(COMMUNITIES)):
        if row["id"] == cid:
            return row
    sys.exit(f"community {cid} is not in {COMMUNITIES.name}")


def cell_index(coord, x):
    """Index of the cell whose centre is nearest x (= the 0.25 degree cell containing x); None outside the grid."""
    i = int(np.abs(coord - x).argmin())
    return i if abs(float(coord[i]) - x) <= RES / 2 else None


def build(lat, lon, community=None):
    ds = xr.open_dataset(COVERAGE)  # read-only
    a = ds.attrs
    stats = ast.literal_eval(ds["stat"].attrs["encoding"])
    periods = ast.literal_eval(ds["period"].attrs["encoding"])
    units = json.loads(a["stat_units"])
    codes = {k: {int(c): lab for c, lab in t.items()} for k, t in json.loads(a["code_tables"]).items()}
    verdict_items = json.loads(a["verdict_items"])
    season_only = set(json.loads(a["season_only_stats"]))

    lon180 = (lon + 180) % 360 - 180
    i_lat, i_lon = cell_index(ds["lat"].values, lat), cell_index(ds["lon"].values, lon180)
    if i_lat is None or i_lon is None:
        sys.exit(f"({lat}, {lon}) is outside the coverage (60-90 N); the API would return a 400/404 here")
    v = ds["value"].isel(lat=i_lat, lon=i_lon).transpose("stat", "period").values  # NaN = nodata

    data = {}
    for s, stat in sorted(stats.items()):
        u = units[stat]
        table = codes[u.split(":", 1)[1]] if u.startswith("code:") else None
        vals = {}
        for p, period in sorted(periods.items()):
            if stat in season_only and period != "season":
                continue
            x = float(v[s, p])
            if not np.isfinite(x):
                vals[period] = None
            elif table is not None:
                vals[period] = table[int(round(x))]
            else:
                vals[period] = round(x, 2)
        data[stat] = {"description": short_label(stat, verdict_items),
                      "units": None if table is not None else u,
                      "values": vals}

    # Every response has the same keys: community is null for a plain lat/lon query.
    meta = {"community": {"id": community["id"], "name": community["name"]} if community else None,
            "lat": lat, "lon": lon, "citation": CITATION}
    return {"metadata": meta, "data": data}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--community", help="community ID, e.g. AK124 (its lat/lon comes from the places lookup)")
    g.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.community:
        c = find_community(a.community)
        out = build(float(c["latitude"]), float(c["longitude"]), c)
    else:
        if a.lon is None:
            ap.error("--lat needs --lon")
        out = build(a.lat, a.lon)
    path = HERE / a.out if not Path(a.out).is_absolute() else Path(a.out)
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {path} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
