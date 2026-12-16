"""Validate the AZCOT API coverages built by build.py; writes validation_report.md (exit 1 if any check fails).

1. Reproduction: at sample places (community coverages) and land cells (xy coverages), every value is compared with
   what the mock API generator (mock_api/make_point_json.py) computes from the Level 1/2 files with its own code. The
   mock rounds to 2 decimals, so values must agree within 0.005 (codes exactly). Two documented differences:
   - design cold, season: the coverages hold the lowest monthly value; compared with min(mock monthly values);
   - xy snow depth: the coverages read the nearest valid 0.1 degree cell inside the 0.25 degree cell, the mock the
     nearest valid cell to the point; snow-depth stats are compared only where both chose the same cell.
2. Structure: dimensions, axis encodings vs stats.py / communities_ak.csv, no NaN, codes in their tables, shares in
   0-100, frostbite shares sum to 100, season-only stats empty in the months, land-cell completeness (xy).
3. rasdaman-audit checks: "into" scan of `ncdump -h` and ingest.json (scripts/rasdaman_metadata_check.py), recipe
   axes/gridOrder vs the netCDF dimension order, tiling (tile_calc.py --check for lat/lon coverages).

Usage: python validate.py [--out DIR] [--n-places 25] [--n-cells 25] [--audit-repo PATH]
"""
import argparse
import ast
import json
import subprocess
import sys
import time
from pathlib import Path

import netCDF4
import numpy as np
import pandas as pd
import xarray as xr

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "mock_api"))
import build as B  # noqa: E402
import make_point_json as M  # noqa: E402
import stats as S  # noqa: E402
from characterize import nearest  # noqa: E402

TOL = 0.0051
CODE = {k: {v: c for c, v in t.items()} for k, t in S.CODE_TABLES.items()}  # label -> code
FAILS = []
LINES = []


def log(s=""):
    print(s, flush=True)
    LINES.append(s)


def check(ok, what):
    log(f"- {'PASS' if ok else '**FAIL**'}: {what}")
    if not ok:
        FAILS.append(what)


# ---- 1. reproduction with the mock generator -----------------------------------------------------------------------
class Ref:
    def __init__(self):
        self.st = xr.open_dataset(B.PREP / "azcot_surface_type.nc").surface_type.load()
        self.sdv = xr.open_dataset(B.PREP / "azcot_sd_climatology_monthly.nc").sd_mean.sel(month=1).notnull().load()

    def mock(self, lat, lon):
        """The mock API body at a point, using make_point_json's own functions (as its main() does)."""
        i, j, _ = nearest(self.st == 1, lat, lon)
        si, sj, _ = nearest(self.sdv, lat, lon)
        stype = {0: "ocean", 1: "land", 2: "glacier", 3: "perennial_snow"}[int(self.st.isel(lat=i, lon=j))]
        p = M.Point(i, j, si, sj)
        t2h = M.Hist(p, "azcot_t2_hour_counts_monthly", "t2_hour_counts")
        wsh = M.Hist(p, "azcot_wspd_hour_counts_monthly", "wspd_hour_counts")
        sdh = M.Hist(p, "azcot_sd_hour_counts_monthly", "sd_hour_counts", "era5land")
        body = {"climatology": M.climatology(p, 0, 0), "design_and_zones": M.design(p, t2h),
                "exceedance": M.exceedance(p, t2h, wsh, sdh), "frostbite": M.frostbite(p),
                "snowfall_loads": M.snowfall(p), "climate_limit_verdicts": M.verdicts(p, stype, sdh, wsh)}
        for ds in p._open.values():
            ds.close()
        return body, (i, j), (si, sj), stype


def flatten(body, stype):
    """{(stat, period-or-day label): value} from a mock body, in the coverages' stat names and codes."""
    out = {}

    def res(stat, block):
        for mon, x in block.get("monthly", {}).items():
            out[(stat, mon)] = x
        for day, x in block.get("daily", {}).items():
            out[(stat, day)] = x
        if "seasonal" in block:
            out[(stat, "season")] = block["seasonal"]

    cl = body["climatology"]
    for name, (v, *_rest) in M.CLIM_VARS.items():
        for s in ("min", "mean", "max"):
            res(f"{v}_{s}", cl[name][s])
    res("t2_freeze_thaw_days", cl["freeze_thaw_days"]["value"])

    dz = body["design_and_zones"]
    for q in S.DESIGN_PCT:
        m = dz["design_cold"]["monthly"][f"{q}pct"]
        res(f"t2_design_{q}pct", {"monthly": m, "seasonal": min(m.values())})
    out[("coldest_month", "season")] = CODE["month"][dz["coldest_month"]["month"]]
    out[("t2_min_month", "season")] = CODE["month"][dz["record_low"]["month"]]
    dt_label = dz["ar70_38_design_type"]["value"]
    out[("ar70_38_design_type", "season")] = 5 if dt_label.startswith("colder") else int(dt_label[1])
    for k in ("typical", "design", "record"):
        out[(f"atp_zone_{k}", "season")] = CODE["atp_cold_zone"][dz["atp_cold_zone"][k]]

    ex = body["exceedance"]
    for key, pre in [("air_temperature_at_or_below", "t2_le"), ("wind_chill_at_or_below", "wct_le"),
                     ("wind_speed_above", "wspd_gt"), ("snow_depth_above", "sd_gt"),
                     ("snow_load_at_or_above", "sl_ge")]:
        for t, block in ex[key]["thresholds"].items():
            res(f"{pre}_{t}", block)

    fb = body["frostbite"]
    for c, block in fb["share"].items():
        res(f"frostbite_{c}_share", block)
    res("frostbite_time_min", fb["shortest_time_to_frostbite"]["value"])
    for band, v in body["snowfall_loads"]["variables"].items():
        res(band, v["value"])
    out[("surface_type", "season")] = CODE["surface_type"][stype]
    for it in body["climate_limit_verdicts"]["items"]:
        out[(f"verdict_{it['id']}", "season")] = CODE["verdict"][it["verdict"]]
        for mon, x in it["by_month"].items():
            out[(f"verdict_{it['id']}", mon)] = CODE["verdict"][x]
    return out


def coverage_values(cov, cov_daily, idx):
    """{(stat, label): value} from the coverages at one point; idx indexes the spatial/location dims."""
    out = {}
    for path, names, labels in [(cov, S.NAMES, S.PERIODS), (cov_daily, [s.name for s in S.DAILY_STATS], S.DAYS)]:
        with netCDF4.Dataset(path) as nc:
            v = nc["value"]
            v.set_auto_mask(False)
            if np.ndim(idx) == 0:
                a = v[int(idx)]  # (stat, period|day) of one location
            else:  # idx = (lat row, lon column), whatever the order of the two dims in the file
                ij = {"lat": idx[0], "lon": idx[1]}
                a = v[(slice(None), slice(None)) + tuple(ij[d] for d in v.dimensions[2:])]
        for k, n in enumerate(names):
            for p, lab in enumerate(labels):
                out[(n, lab)] = None if a[k, p] == S.NODATA else float(a[k, p])
    return out


def compare(mock, cov, skip=lambda stat: False):
    """Compare mock values with coverage values; returns (n compared, list of mismatches, {stat: max diff})."""
    n, bad, maxd = 0, [], {}
    for key, mv in mock.items():
        stat = key[0]
        if skip(stat) or stat not in S.NAMES:
            continue
        cv = cov.get(key, "absent")
        if cv == "absent":
            if key[1] in S.DAYS:  # mock has a daily value where the daily coverage has no such stat
                bad.append((key, mv, "not in daily coverage"))
            continue
        n += 1
        if mv is None or cv is None:
            if not (mv is None and cv is None):
                bad.append((key, mv, cv))
            continue
        d = abs(mv - cv)
        maxd[stat] = max(maxd.get(stat, 0), d)
        tol = 0 if S.STATS[S.NAMES.index(stat)].units.startswith("code") else TOL + 1e-6 * abs(mv)
        if d > tol:
            bad.append((key, mv, cv))
    # values the coverage has but the mock does not (stats added for the API): count them
    extra = sum(1 for k, v in cov.items() if k not in mock and v is not None)
    return n, bad, maxd, extra


def reproduce(out, n_places, n_cells, seed=1):
    ref = Ref()
    rng = np.random.default_rng(seed)
    all_bad, totals = [], dict(points=0, values=0, sd_skipped=0)
    maxd_all = {}

    cdir = out / "azcot_community_wcs"
    if cdir.exists():
        places = pd.read_csv(HERE / "communities_ak.csv", keep_default_na=False)
        pick = sorted(set([int(places.index[places.id == "AK124"][0])]
                          + list(rng.choice(len(places), size=min(n_places, len(places)), replace=False))))
        log(f"\n### Community coverages: {len(pick)} places (Fairbanks AK124 + random, seed {seed})\n")
        for loc in pick:
            p = places.iloc[loc]
            t0 = time.time()
            body, *_ , stype = ref.mock(p.latitude, p.longitude)
            mock = flatten(body, stype)
            cov = coverage_values(cdir / "azcot_community_wcs.nc",
                                  out / "azcot_community_daily_wcs" / "azcot_community_daily_wcs.nc", loc)
            n, bad, maxd, extra = compare(mock, cov)
            totals["points"] += 1
            totals["values"] += n
            for k, d in maxd.items():
                maxd_all[k] = max(maxd_all.get(k, 0), d)
            all_bad += [(f"{p.id} {p['name']}",) + b for b in bad]
            log(f"- {p.id} {p['name']}: {n:,} values, {len(bad)} mismatches ({time.time() - t0:.0f} s)")

    xdir = out / "azcot_xy_wcs"
    if xdir.exists():
        st = ref.st.values
        with netCDF4.Dataset(xdir / "azcot_xy_wcs.nc") as nc:
            lat, lon = nc["lat"][:], nc["lon"][:]
        land = np.argwhere(st[np.searchsorted(ref.st.lat.values, lat)] == 1)  # (i, j) within the built rows
        fb = [(int(np.argmin(abs(lat - 64.75))), int(np.argmin(abs(lon + 147.75))))]
        cells = fb + [tuple(x) for x in land[rng.choice(len(land), size=min(n_cells, len(land)), replace=False)]]
        log(f"\n### xy coverages: {len(cells)} land cells (Fairbanks 64.75 N 147.75 W + random, seed {seed})\n")
        for (i, j) in cells:
            t0 = time.time()
            gi = int(np.argmin(abs(ref.st.lat.values - lat[i])))
            body, (mi, mj), (msi, msj), stype = ref.mock(float(lat[i]), float(lon[j]))
            assert (mi, mj) == (gi, j), "mock chose another cell for a land-cell centre"
            pts, _ = B.xy_points(ref.st, ref.sdv, slice(gi, gi + 1))
            same_sd = (pts.si[j], pts.sj[j]) == (msi, msj)
            sd_stat = lambda s: (not same_sd) and (s.startswith("sd_") or s.startswith("verdict_T3"))  # noqa: E731
            mock = flatten(body, stype)
            cov = coverage_values(xdir / "azcot_xy_wcs.nc", out / "azcot_xy_daily_wcs" / "azcot_xy_daily_wcs.nc",
                                  (i, j))
            n, bad, maxd, extra = compare(mock, cov, skip=sd_stat)
            totals["points"] += 1
            totals["values"] += n
            totals["sd_skipped"] += 0 if same_sd else 1
            for k, d in maxd.items():
                maxd_all[k] = max(maxd_all.get(k, 0), d)
            all_bad += [(f"cell {lat[i]:.2f} {lon[j]:.2f}",) + b for b in bad]
            log(f"- {lat[i]:.2f} N {lon[j]:.2f} E ({stype}): {n:,} values, {len(bad)} mismatches"
                + ("" if same_sd else "; snow depth not compared (different 0.1 degree cell)")
                + f" ({time.time() - t0:.0f} s)")

    log("")
    check(not all_bad, f"{totals['values']:,} values at {totals['points']} points match the mock generator "
                       f"(within {TOL} for numbers, exact for codes); {len(all_bad)} mismatches")
    if totals["sd_skipped"]:
        log(f"  (xy: snow-depth stats skipped at {totals['sd_skipped']} cells where the mock picked a different "
            f"0.1 degree cell; see the module docstring)")
    for b in all_bad[:40]:
        log(f"  - {b}")
    worst = sorted(maxd_all.items(), key=lambda kv: -kv[1])[:5]
    log(f"- Largest differences (stat: max |diff|): " + ", ".join(f"{k} {v:.4f}" for k, v in worst))


# ---- 2. structure ---------------------------------------------------------------------------------------------------
def structure(out):
    places = pd.read_csv(HERE / "communities_ak.csv", keep_default_na=False)
    for cid in B.COVERAGES:
        path = out / cid / f"{cid}.nc"
        if not path.exists():
            check(False, f"{cid}: file missing")
            continue
        log(f"\n### {cid}\n")
        daily = "daily" in cid
        names = [s.name for s in (S.DAILY_STATS if daily else S.STATS)]
        stats = S.DAILY_STATS if daily else S.STATS
        with netCDF4.Dataset(path) as nc:
            dims = tuple(nc["value"].dimensions)
            exp = (("location",) if "community" in cid else ()) + ("stat", "day" if daily else "period") + \
                (("lon", "lat") if "xy" in cid else ())  # X first, as SNAP's other EPSG:4326 coverages
            check(dims == exp, f"dimensions {dims}")
            enc = {d: ast.literal_eval(nc[d].encoding) for d in dims if d not in ("lat", "lon")}
            check(list(enc["stat"].values()) == names, f"stat encoding = stats.py ({len(names)} stats)")
            lab = S.DAYS if daily else S.PERIODS
            ax = "day" if daily else "period"
            check(list(enc[ax].values()) == lab, f"{ax} encoding ({len(lab)} values)")
            if "location" in enc:
                check(list(enc["location"].values()) == list(places.id), f"location encoding = communities_ak.csv "
                                                                          f"({len(places)} places)")
            for d in dims:
                if d not in ("lat", "lon"):
                    check(np.array_equal(nc[d][:], np.arange(nc.dimensions[d].size)), f"{d} values 0..N-1")
            if "xy" in cid:
                lat, lon = nc["lat"][:], nc["lon"][:]
                # Rasdaman needs a negative latitude resolution for netCDF EPSG:4326: rows north to south
                check(np.allclose(np.diff(lat), -0.25) and np.allclose(np.diff(lon), 0.25) and lat[0] == 90
                      and lat[-1] == 60 and lon[0] == -180,
                      f"lat {lat[0]}..{lat[-1]} (descending: Rasdaman's lat resolution must be negative), "
                      f"lon {lon[0]}..{lon[-1]} ascending, 0.25 degree")
            attrs = nc.__dict__
            for k in ("stat_units", "stat_definitions") + (() if daily else ("code_tables", "verdict_items")):
                json.loads(attrs[k])
            check(json.loads(attrs["stat_units"]) == {s.name: s.units for s in stats}, "stat_units = stats.py")

            v = nc["value"]
            v.set_auto_mask(False)
            sidx = dims.index("stat")
            bad = []
            fill_share = {}
            for k, s in enumerate(stats):
                a = np.asarray(v[(slice(None),) * sidx + (k,)])  # stat k: remaining dims in order
                if "community" in cid:
                    a = np.moveaxis(a, 0, -1)  # (period|day, location)
                if np.isnan(a).any():
                    bad.append(f"{s.name}: NaN present")
                ok = a != S.NODATA
                x = a[ok]
                fill_share[s.name] = 1 - ok.mean()
                if s.units.startswith("code:"):
                    table = S.CODE_TABLES[s.units[5:]]
                    if not np.isin(x, list(table)).all():
                        bad.append(f"{s.name}: values outside its code table {sorted(set(np.unique(x)) - set(table))[:5]}")
                if s.units.startswith("%") and x.size and (x.min() < -1e-3 or x.max() > 100 + 1e-3):
                    bad.append(f"{s.name}: share outside 0-100 ({x.min():.3f}..{x.max():.3f})")
                if s.season_only and not daily and (a[1:] != S.NODATA).any():
                    bad.append(f"{s.name}: season-only stat has month values")
            check(not bad, "values: no NaN; codes in their tables; shares within 0-100; season-only stats empty "
                           "in the months" + ("" if not bad else ": " + "; ".join(bad[:8])))
            fb = [names.index(f"frostbite_{c}_share") for c in ("red", "amber", "green", "none")]
            arrs = [np.asarray(v[(slice(None),) * sidx + (k,)]) for k in fb]
            okm = np.all([x != S.NODATA for x in arrs], axis=0)
            tot = np.sum(arrs, axis=0)[okm]
            check(tot.size > 0 and np.abs(tot - 100).max() < 0.01,
                  f"frostbite shares sum to 100 (max |sum - 100| = {np.abs(tot - 100).max():.2e})")
            if "xy" in cid:
                sta = xr.open_dataset(B.PREP / "azcot_surface_type.nc").surface_type
                st = sta.values[np.searchsorted(sta.lat.values, nc["lat"][:])]
                land = st == 1
                rows = []
                for nm in ("t2_min", "sl_max", "sd_max", "frostbite_time_min", "sf24_max") + \
                        (() if daily else ("t2_design_1pct", "verdict_T3a", "verdict_SLc", "verdict_WNa")):
                    k = names.index(nm)
                    a = np.asarray(v[k, 0])
                    if dims[-2:] == ("lon", "lat"):
                        a = a.T  # -> (lat, lon), like st
                    rows.append(f"{nm} {np.mean(a[land] != S.NODATA) * 100:.2f}%")
                log("- Land cells with a value (first period): " + ", ".join(rows))
            else:
                log("- Stats with nodata anywhere: " + (", ".join(f"{k} {x * 100:.1f}%" for k, x in fill_share.items()
                                                           if x > 0 and k not in [s.name for s in stats if s.season_only])
                                                   or "none"))
        audit(cid, out / cid, dims, path)


# ---- 3. rasdaman-audit checks ---------------------------------------------------------------------------------------
AUDIT = None


def audit(cid, d, dims, path):
    r = json.loads((d / "ingest.json").read_text())
    check(r["input"]["coverage_id"] == cid and r["input"]["paths"] == [f"{B.STORAGE}/{cid}/{cid}.nc"],
          f"recipe coverage_id and path ({r['input']['paths'][0]})")
    opt = r["recipe"]["options"]
    axes = opt["coverage"]["slicer"]["axes"]
    check([a for a, _ in sorted(axes.items(), key=lambda kv: kv[1]["gridOrder"])] == list(dims),
          f"recipe gridOrder follows the netCDF dimension order {dims}")
    crs_labels = [c.split('axis-label="')[1].rstrip('"') for c in opt["coverage"]["crs"].split("@") if "Index1D" in c]
    check(crs_labels == [x for x in dims if x not in ("lat", "lon")], f"crs Index1D axes {crs_labels}")
    bands = opt["coverage"]["slicer"]["bands"]
    check(bands == [{"name": "value", "identifier": "value", "nilValue": "-9999"}], "one band `value`, nil -9999")
    tiling = opt["tiling"]
    br = tiling.split("[")[1].split("]")[0]
    chunks = [int(x.split(":")[1]) + 1 for x in br.split(",")]
    with netCDF4.Dataset(path) as nc:
        shape = [nc.dimensions[x].size for x in dims]
    nbytes = int(np.prod(chunks)) * 4
    check(len(chunks) == len(dims) and all(s % c == 0 for s, c in zip(shape, chunks)) and "*" not in tiling
          and nbytes <= B.TILE_TARGET and tiling.endswith(f"tile size {nbytes}"),
          f"tiling `{tiling}`: explicit, divides every axis, {nbytes / 1e6:.3f} MB per tile, "
          f"{int(np.prod([s // c for s, c in zip(shape, chunks)])):,} tiles")
    if AUDIT is None:
        log("- (rasdaman-audit repo not found: into-scan and tile_calc skipped)")
        return
    hdr = subprocess.run(["ncdump", "-h", str(path)], capture_output=True, text=True).stdout
    for label, text in [("ncdump -h", hdr), ("ingest.json", (d / "ingest.json").read_text())]:
        p = subprocess.run([sys.executable, str(AUDIT / "scripts/rasdaman_metadata_check.py"), "--text", "-"],
                           input=text, capture_output=True, text=True)
        check(p.returncode == 0, f'no "into" in {label} (rasdaman_metadata_check.py: {p.stdout.strip()[:80]})')
    if "lat" in dims:
        p = subprocess.run([sys.executable, str(AUDIT / ".claude/skills/rasdaman-tiling/scripts/tile_calc.py"),
                            "--ncdump", "-", "--spatial", "lat,lon", "--check", tiling],
                           input=hdr, capture_output=True, text=True)
        keep = [x for x in p.stdout.splitlines() if x.strip()]
        log("- tile_calc.py --check:\n\n  ```\n" + "\n".join("  " + x for x in keep) + "\n  ```")


def main():
    global AUDIT
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(B.OUT))
    ap.add_argument("--n-places", type=int, default=25)
    ap.add_argument("--n-cells", type=int, default=25)
    ap.add_argument("--audit-repo", help="clone of github.com/ua-snap/rasdaman-audit")
    ap.add_argument("--report", default=str(HERE / "validation_report.md"))
    a = ap.parse_args()
    out = Path(a.out)
    AUDIT = Path(a.audit_repo) if a.audit_repo and Path(a.audit_repo).exists() else None
    log(f"# Validation of the AZCOT API coverages\n\nBuild: `{out}`; validated "
        f"{time.strftime('%Y-%m-%d %H:%M')} by rasdaman/api/validate.py (commit {B.git_rev()}).\n")
    log("## 1. Values reproduce the mock API generator")
    reproduce(out, a.n_places, a.n_cells)
    log("\n## 2-3. Structure and rasdaman-audit checks")
    structure(out)
    log(f"\n## Result: {'PASS' if not FAILS else f'FAIL ({len(FAILS)} checks)'}")
    Path(a.report).write_text("\n".join(LINES) + "\n")
    print("wrote", a.report)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
