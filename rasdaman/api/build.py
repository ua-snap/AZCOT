"""Build the AZCOT API coverages and their wcst_import recipes.

  azcot_xy_wcs               (stat, period, lon, lat)   every 0.25 degree cell; season + 6 months
  azcot_xy_daily_wcs         (stat, day, lon, lat)      every 0.25 degree cell; Oct 1 ... Mar 31
  xy layout as SNAP's other EPSG:4326 coverages (rasdaman-ingest ardac/cmip6_common_grid): lon before lat (X first, so
  WMS styles and GeoTIFF output aren't transposed) and lat north to south (Rasdaman requires a negative lat step).
  azcot_community_wcs        (location, stat, period)   the places in communities_ak.csv
  azcot_community_daily_wcs  (location, stat, day)

Everything is read from the ingest-ready Level 1/2 files (<OUT_ROOT>/rasdaman/<coverage_id>.nc, built by
rasdaman/prep_coverages.py); nothing is recomputed from raw data. What each stat is, and every code table and threshold,
is defined in stats.py. Output: <out>/<coverage_id>/<coverage_id>.nc + ingest.json (+ azcot_community_cells.csv).

Usage:
  python build.py                                   # all four (compute node: ~20 GB RAM for the xy daily coverage)
  python build.py --only azcot_community_wcs        # some of them
  python build.py --out /tmp/x --lat-rows 0:8       # quick test on the first 8 grid rows (xy coverages only)
  python build.py --recipes-only                    # rewrite the recipes only (e.g. a new storage path on Zeus)
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
import warnings
from pathlib import Path

import netCDF4
import numpy as np
import pandas as pd
import xarray as xr

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "preprocess"))
sys.path.insert(0, str(REPO / "site_characterization" / "scripts"))
import stats as S  # noqa: E402
from config import OUT_ROOT  # noqa: E402
from characterize import nearest  # noqa: E402

PREP = OUT_ROOT / "rasdaman"
OUT = OUT_ROOT / "rasdaman_api"
STORAGE = "/opt/rasdaman-storage/user_data/jdpaul3/azcot"  # on Zeus; copy <out>/<coverage_id>/ here
COVERAGES = ["azcot_xy_wcs", "azcot_xy_daily_wcs", "azcot_community_wcs", "azcot_community_daily_wcs"]
TILE_TARGET = 4 * 1024 * 1024  # bytes; rasdaman-audit: aim for 1-4 MB tiles


# ---- where each output point reads from -------------------------------------------------------------------------------
class Points:
    """Output points: an ERA5 0.25 degree cell (ii, jj) and an ERA5-Land 0.1 degree snow-depth cell (si, sj; -1 = none)."""

    def __init__(self, ii, jj, si, sj):
        self.ii, self.jj = np.asarray(ii), np.asarray(jj)
        self.si, self.sj = np.asarray(si), np.asarray(sj)
        self.n = len(self.ii)
        self.sd_ok = self.si >= 0

    def take(self, da, grid):
        """Sample a DataArray whose last two dims are (lat, lon) at the points -> (..., P) float64. Reads only the
        bounding box of the points."""
        i, j = (self.ii, self.jj) if grid == "era5" else (self.si, self.sj)
        ok = i >= 0
        if not ok.any():
            return np.full(da.shape[:-2] + (self.n,), np.nan)
        i0, i1, j0, j1 = i[ok].min(), i[ok].max() + 1, j[ok].min(), j[ok].max() + 1
        sub = da.isel(lat=slice(i0, i1), lon=slice(j0, j1)).values
        out = sub[..., np.where(ok, i - i0, 0), np.where(ok, j - j0, 0)].astype(np.float64)
        out[..., ~ok] = np.nan
        return out


def xy_points(st, sd_valid, rows=None):
    """Every 0.25 degree cell (optionally a subset of rows); snow depth from the nearest valid 0.1 degree cell whose
    centre lies inside the 0.25 degree cell (|dlat|, |dlon| <= 0.125 degree), nearest by great-circle distance."""
    lat, lon = st.lat.values, st.lon.values
    # Rows north to south: Rasdaman rejects a netCDF EPSG:4326 latitude axis that increases ("Geo resolution for axis
    # 'lat' must be negative"); SNAP's other EPSG:4326 coverages sort latitude descending for the same reason.
    i_rows = (np.arange(len(lat)) if rows is None else np.arange(len(lat))[rows])[::-1]
    ii, jj = np.meshgrid(i_rows, np.arange(len(lon)), indexing="ij")
    ii, jj = ii.ravel(), jj.ravel()
    slat, slon = sd_valid.lat.values, sd_valid.lon.values
    v = sd_valid.values
    plat, plon = lat[ii], lon[jj]
    # candidate 0.1 degree centres: offsets -0.2 .. +0.2 degree in steps of 0.1, kept if inside the footprint
    best_d = np.full(len(ii), np.inf)
    si = np.full(len(ii), -1)
    sj = np.full(len(ii), -1)
    i0 = np.rint((plat - slat[0]) / 0.1).astype(int)
    j0 = np.rint((plon - slon[0]) / 0.1).astype(int)
    for di in (-2, -1, 0, 1, 2):
        ci = i0 + di
        okl = (ci >= 0) & (ci < len(slat))
        cil = np.clip(ci, 0, len(slat) - 1)
        for dj in (-2, -1, 0, 1, 2):
            cj = (j0 + dj) % len(slon)
            dlat = slat[cil] - plat
            dlon = ((slon[cj] - plon + 180) % 360) - 180
            inside = okl & (np.abs(dlat) <= 0.125 + 1e-9) & (np.abs(dlon) <= 0.125 + 1e-9) & v[cil, cj]
            d = haversine(plat, plon, slat[cil], slon[cj])
            better = inside & (d < best_d - 1e-9)  # ties: the first candidate (southern, western) wins
            best_d = np.where(better, d, best_d)
            si = np.where(better, cil, si)
            sj = np.where(better, cj, sj)
    return Points(ii, jj, si, sj), i_rows


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dl = np.radians(((lon2 - lon1 + 180) % 360) - 180)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def community_points(st, sd_valid, places):
    """Each place: its nearest ERA5 cell with surface_type = land, and nearest ERA5-Land cell with snow-depth data
    (the selection of the mock API and the site pages)."""
    rows, ii, jj, si, sj = [], [], [], [], []
    for p in places.itertuples():
        i, j, d = nearest(st == 1, p.latitude, p.longitude)
        a, b, sdd = nearest(sd_valid, p.latitude, p.longitude)
        ii.append(i), jj.append(j), si.append(a), sj.append(b)
        rows.append(dict(location=p.location, id=p.id, name=p.name, latitude=p.latitude, longitude=p.longitude,
                         cell_lat=float(st.lat[i]), cell_lon=float(st.lon[j]), cell_km=round(d, 1),
                         sd_cell_lat=round(float(sd_valid.lat[a]), 2), sd_cell_lon=round(float(sd_valid.lon[b]), 2),
                         sd_cell_km=round(sdd, 1)))
    return Points(ii, jj, si, sj), pd.DataFrame(rows)


# ---- reading the source coverages ---------------------------------------------------------------------------------------
class Source:
    def __init__(self, pts):
        self.pts = pts
        self._ds = {}

    def ds(self, cid):
        if cid not in self._ds:
            self._ds[cid] = xr.open_dataset(PREP / f"{cid}.nc")
        return self._ds[cid]

    def months(self, cid, band, grid="era5", **sel):
        """(6, P), months in season order."""
        da = self.ds(cid)[band].sel(month=S.SEASON_MONTHS, **sel)
        return self.pts.take(da, grid)

    def season(self, cid, band, grid="era5", **sel):
        return self.pts.take(self.ds(cid)[band].sel(**sel), grid)

    def days(self, cid, band, grid="era5", **sel):
        """(182, P), days in season order."""
        da = self.ds(cid)[band].sel(mmdd=S.DAY_MMDD, **sel)
        return self.pts.take(da, grid)

    def hist(self, cid, band, grid="era5"):
        da = self.ds(cid)[band].sel(month=S.SEASON_MONTHS).transpose("month", "bin", "lat", "lon")
        return Hist(da["bin"].values, self.pts.take(da, grid))


class Hist:
    """Monthly histograms of hourly values at the points; bin u holds u-1 < x <= u. counts: (6, nbin, P)."""

    def __init__(self, bins, counts):
        self.bins, self.c = bins, counts
        self.n = counts.sum(axis=1)  # (6, P)
        with np.errstate(invalid="ignore", divide="ignore"):
            self.n_safe = np.where(self.n > 0, self.n, np.nan)

    def shares(self, sel):
        """(7, P): season (hour-weighted) + months, % of hours in the selected bins."""
        k = self.c[:, sel, :].sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            season = k.sum(axis=0) / np.where(self.n.sum(axis=0) > 0, self.n.sum(axis=0), np.nan) * 100
        return np.vstack([season[None], k / self.n_safe * 100])

    def le(self, t):
        return self.shares(self.bins <= t)

    def gt(self, t):
        return self.shares(self.bins > t)

    def percentile(self, q):
        """(6, P): upper edge of the bin where the cumulative share first reaches q %."""
        out = np.full(self.n.shape, np.nan)
        for m in range(self.c.shape[0]):
            cum = np.cumsum(self.c[m], axis=0) / self.n_safe[m]
            hit = cum >= q / 100
            idx = np.argmax(hit, axis=0)
            out[m] = np.where(hit.any(axis=0), self.bins[idx], np.nan)
        return out


def with_season(season, months):
    return np.vstack([np.asarray(season)[None], months])


def zone_code(t):
    out = np.full(t.shape, np.nan)
    left = np.isfinite(t)
    out[left & (t > S.ATP_ZONE_UPPER_OF_ZONE_1)] = 0
    left &= ~(t > S.ATP_ZONE_UPPER_OF_ZONE_1)
    for code, lo in S.ATP_ZONE_LOWER:
        hit = left & (t >= lo)
        out[hit] = code
        left &= ~hit
    out[left] = 7
    return out


def design_type_code(p1):
    out = np.full(p1.shape, np.nan)
    left = np.isfinite(p1)
    for code, lo in S.DESIGN_TYPE_LOWER:
        hit = left & (p1 >= lo)
        out[hit] = code
        left &= ~hit
    out[left] = 5
    return out


def verdict(item, rec, share, stype):
    """(7, P) codes: months by the rule, season = worst month. rec, share: (6, P) monthly record and share (%)."""
    if item.limit is None:
        m = np.where(np.isfinite(rec), 0.0, np.nan)
    else:
        m = np.where(share > item.caution, 2.0, np.where(rec >= item.limit, 1.0, 0.0))
        m[~(np.isfinite(rec) & np.isfinite(share))] = np.nan
    if item.na_if_not_land:
        m[:, stype != 1] = 3.0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN columns -> NaN
        season = np.nanmax(m, axis=0)
    return with_season(season, m)


# ---- the stats ------------------------------------------------------------------------------------------------------------
def monthly_stats(src):
    """{stat: (7, P)} for every stat in stats.STATS (rows: season, oct ... mar)."""
    v = {}
    for var in ("t2", "wct", "wspd", "sl", "sd"):
        grid = "era5land" if var == "sd" else "era5"
        stem = f"azcot_{var}_climatology"
        for s in ("min", "mean", "max"):
            b = f"{var}_{s}"
            v[b] = with_season(src.season(f"{stem}_seasonal", b, grid), src.months(f"{stem}_monthly", b, grid))
    v["t2_freeze_thaw_days"] = with_season(src.season("azcot_t2_climatology_seasonal", "t2_freeze_thaw_days"),
                                           src.months("azcot_t2_climatology_monthly", "t2_freeze_thaw_days"))

    t2h = src.hist("azcot_t2_hour_counts_monthly", "t2_hour_counts")
    for q in S.DESIGN_PCT:
        pm = t2h.percentile(q)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            v[f"t2_design_{q}pct"] = with_season(np.nanmin(pm, axis=0), pm)
    for t in S.T2_LE:
        v[f"t2_le_{S.tname(t)}"] = t2h.le(t)
    del t2h

    nan_months = np.full((6, src.pts.n), np.nan)
    mean_m, min_m = v["t2_mean"][1:], v["t2_min"][1:]
    ok = np.isfinite(mean_m).all(axis=0)
    coldest = np.where(ok, np.argmin(np.where(np.isfinite(mean_m), mean_m, np.inf), axis=0) + 1.0, np.nan)
    ok = np.isfinite(min_m).all(axis=0)
    rec_month = np.where(ok, np.argmin(np.where(np.isfinite(min_m), min_m, np.inf), axis=0) + 1.0, np.nan)
    v["coldest_month"] = with_season(coldest, nan_months)
    v["t2_min_month"] = with_season(rec_month, nan_months)
    p1 = v["t2_design_1pct"][0]
    v["ar70_38_design_type"] = with_season(design_type_code(p1), nan_months)
    v["atp_zone_typical"] = with_season(zone_code(np.nanmin(mean_m, axis=0)), nan_months)
    v["atp_zone_design"] = with_season(zone_code(p1), nan_months)
    v["atp_zone_record"] = with_season(zone_code(v["t2_min"][0]), nan_months)

    for t in S.WCT_LE:
        kw = dict(wct_threshold=float(t))
        v[f"wct_le_{S.tname(t)}"] = with_season(src.season("azcot_wct_frequency_seasonal", "wct_frequency", **kw),
                                                src.months("azcot_wct_frequency_monthly", "wct_frequency", **kw))
    wsh = src.hist("azcot_wspd_hour_counts_monthly", "wspd_hour_counts")
    for t in S.WSPD_GT:
        v[f"wspd_gt_{S.tname(t)}"] = wsh.gt(t)
    del wsh
    sdh = src.hist("azcot_sd_hour_counts_monthly", "sd_hour_counts", "era5land")
    for t in S.SD_GT:
        v[f"sd_gt_{S.tname(t)}"] = sdh.gt(t)
    del sdh
    for t in S.SL_GE:
        kw = dict(sl_threshold=float(t))
        v[f"sl_ge_{S.tname(t)}"] = with_season(src.season("azcot_sl_frequency_seasonal", "sl_frequency", **kw),
                                               src.months("azcot_sl_frequency_monthly", "sl_frequency", **kw))

    for b in [s.name for s in S.STATS if s.group in ("frostbite", "snowfall")]:
        stem = "azcot_frostbite" if b.startswith("frostbite") else "azcot_snowfall"
        v[b] = with_season(src.season(f"{stem}_seasonal", b), src.months(f"{stem}_monthly", b))

    stype = src.season("azcot_surface_type", "surface_type")
    v["surface_type"] = with_season(stype, nan_months)
    for it in S.ITEMS:
        v[f"verdict_{it.id}"] = verdict(it, v[it.record_stat][1:], v[it.share_stat][1:], stype)

    missing = set(S.NAMES) - set(v)
    assert not missing, missing
    for s in S.STATS:
        if s.season_only:
            assert np.isnan(v[s.name][1:]).all(), s.name
    return v


def daily_stat(src, name):
    """(182, P) for one stat of stats.DAILY_STATS."""
    var = name.split("_")[0]
    if name.startswith(("t2_", "wct_", "wspd_", "sd_", "sl_")) and name.split("_")[1] in ("min", "mean", "max"):
        return src.days(f"azcot_{var}_climatology_daily", name, "era5land" if var == "sd" else "era5")
    if name.startswith("wct_le_"):
        return src.days("azcot_wct_frequency_daily", "wct_frequency", wct_threshold=float(name[7:]))
    if name.startswith("sl_ge_"):
        return src.days("azcot_sl_frequency_daily", "sl_frequency", sl_threshold=float(name[6:]))
    if name.startswith("frostbite_"):
        return src.days("azcot_frostbite_daily", name)
    return src.days("azcot_snowfall_daily", name)


# ---- writing ---------------------------------------------------------------------------------------------------------------
def git_rev():
    try:
        rev = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--", "rasdaman/api"],
                               capture_output=True, text=True).stdout.strip()
        return rev + ("+uncommitted changes" if dirty else "")
    except OSError:
        return "unknown"


def global_attrs(stat_list, daily, extra):
    a = dict(
        title="AZCOT cold-season climate statistics for the SNAP API" + (" (daily)" if daily else ""),
        summary=("Cold-season (Oct-Mar) climate statistics of ERA5 1991-2020 (Feb 29 excluded) for AZCOT: air "
                 "temperature, wind chill, wind, snow depth, snow load, frostbite danger, snowfall loads"
                 + ("" if daily else ", design cold, cold zones and climate-limit verdicts") + ". One value per "
                 "stat and " + ("calendar day" if daily else "period") + "; the stat axis encoding names each stat, "
                 "stat_units gives its units, and code_tables decodes the categorical stats."),
        stat_units=json.dumps({s.name: s.units for s in stat_list}),
        stat_definitions=json.dumps({s.name: s.definition for s in stat_list}),
        nodata=str(S.NODATA),
        source=("AZCOT hourly ERA5 data (ERDC/CRREL TR-26-5, SR-25-2), reprocessed by SNAP; ERA5 hourly snowfall from "
                "SNAP holdings for the snowfall loads"),
        processing_code=f"AZCOT repo rasdaman/api/build.py, commit {git_rev()}",
        creator="Scenarios Network for Alaska and Arctic Planning (SNAP), University of Alaska Fairbanks",
        date_created=dt.date.today().isoformat(),
    )
    if not daily:
        a.update(
            season_only_stats=json.dumps([s.name for s in stat_list if s.season_only]),
            code_tables=json.dumps(S.CODE_TABLES),
            atp_cold_zone_lower_bounds_degF=json.dumps({S.CODE_TABLES["atp_cold_zone"][c]: lo
                                                        for c, lo in S.ATP_ZONE_LOWER}),
            ar70_38_design_type_lower_bounds_degF=json.dumps({S.CODE_TABLES["ar70_38_design_type"][c]: lo
                                                              for c, lo in S.DESIGN_TYPE_LOWER}),
            verdict_items=json.dumps({it.id: dict(label=it.label, limit=it.limit, units=it.units,
                                                  record_stat=it.record_stat, share_stat=it.share_stat,
                                                  caution_share_pct=it.caution, na_unless_land=it.na_if_not_land)
                                      for it in S.ITEMS}),
            verdict_rule=("per month: NO if share_stat > caution_share_pct; else CAUTION if record_stat >= limit; "
                          "else OK. N/A for snowpack loads off land cells. Season: the worst month."),
        )
    a.update(extra)
    return a


def axis_var(nc, name, values, encoding, long_name, dtype="i4"):
    var = nc.createVariable(name, dtype, (name,))
    var[:] = values
    var.long_name = long_name
    if encoding is not None:
        var.encoding = encoding
    return var


def largest_divisor_at_most(n, cap):
    return max(d for d in range(1, n + 1) if n % d == 0 and d <= max(cap, 1))


def tiling(shape, dims):
    """ALIGNED tiling in gridOrder (= netCDF dimension) order, for point queries (rasdaman-audit tiling guide): the stat
    and period/day axes whole; lat/lon chunked so a tile is at most TILE_TARGET bytes (float32) with chunks that divide
    each axis exactly; a location axis chunked to 1. Axes are found by name, so their order doesn't matter."""
    spatial = [k for k, n in enumerate(dims) if n in ("lat", "lon", "location")]
    whole = int(np.prod([n for k, n in enumerate(shape) if k not in spatial])) * 4
    chunks = list(shape)
    if "lat" in dims:  # 11 rows (121 = 11 x 11) and as many columns as fit
        ilat, ilon = dims.index("lat"), dims.index("lon")
        chunks[ilat] = largest_divisor_at_most(shape[ilat], 11)
        chunks[ilon] = largest_divisor_at_most(shape[ilon], TILE_TARGET // (whole * chunks[ilat]))
    else:  # location: one place per tile (rasdaman-audit rule for coverages with no lat/lon; as NG-IDF)
        chunks[dims.index("location")] = 1
    nbytes = int(np.prod(chunks)) * 4
    return "ALIGNED [" + ", ".join(f"0:{c - 1}" for c in chunks) + f"] tile size {nbytes}", chunks, nbytes


def recipe(cid, dims, chunks_str):
    crs = "@".join(f'OGC/0/Index1D?axis-label="{d}"' for d in dims if d not in ("lat", "lon"))
    if "lat" in dims:
        crs += "@EPSG/0/4326"
    axes = {}
    for k, d in enumerate(dims):
        ax = {"min": f"${{netcdf:variable:{d}:min}}", "max": f"${{netcdf:variable:{d}:max}}", "gridOrder": k}
        ax["resolution"] = f"${{netcdf:variable:{d}:resolution}}" if d in ("lat", "lon") else 1
        axes[d] = ax
    return {
        "config": {"service_url": "https://localhost/rasdaman/ows", "tmp_directory": "/tmp/",
                   "default_null_values": [f"{S.NODATA:g}"], "mock": False, "automated": True},
        "input": {"coverage_id": cid, "paths": [f"{STORAGE}/{cid}/{cid}.nc"]},
        "recipe": {"name": "general_coverage", "options": {
            "tiling": chunks_str, "wms_import": False, "import_order": "ascending",
            "coverage": {"crs": crs, "metadata": {"type": "xml", "global": "auto"},
                         "slicer": {"type": "netcdf", "pixelIsPoint": True,
                                    "bands": [{"name": "value", "identifier": "value", "nilValue": f"{S.NODATA:g}"}],
                                    "axes": axes}}}},
    }


def write(cid, out_dir, dims, sizes, coords, attrs, fill):
    """Create <out_dir>/<cid>/<cid>.nc with dims and a float32 `value` band; fill(var) writes the data."""
    d = out_dir / cid
    d.mkdir(parents=True, exist_ok=True)
    tile_str, chunks, nbytes = tiling([sizes[n] for n in dims], list(dims))
    path = d / f"{cid}.nc"
    tmp = path.with_suffix(".nc.tmp")
    with netCDF4.Dataset(tmp, "w") as nc:
        for n in dims:
            nc.createDimension(n, sizes[n])
        for n in dims:
            coords[n](nc)
        var = nc.createVariable("value", "f4", dims, fill_value=np.float32(S.NODATA), zlib=True, complevel=4,
                                chunksizes=chunks)
        var.long_name = "AZCOT statistic: see the stat axis encoding, stat_units and stat_definitions"
        nc.setncatts(attrs)
        fill(var)
    tmp.replace(path)
    (d / "ingest.json").write_text(json.dumps(recipe(cid, dims, tile_str), indent=2) + "\n")
    print(f"  wrote {path} ({path.stat().st_size / 1e6:.1f} MB on disk; "
          f"{np.prod([sizes[n] for n in dims]) * 4 / 1e6:.0f} MB in rasdaman); tiling {tile_str}", flush=True)


def as_f32(a):
    return np.where(np.isfinite(a), a, S.NODATA).astype(np.float32)


def build_xy(out_dir, only, rows):
    st = xr.open_dataset(PREP / "azcot_surface_type.nc").surface_type.load()
    sd_valid = xr.open_dataset(PREP / "azcot_sd_climatology_monthly.nc").sd_mean.sel(month=1).notnull().load()
    pts, i_rows = xy_points(st, sd_valid, rows)
    nlat, nlon = len(i_rows), st.sizes["lon"]
    print(f"xy: {nlat} x {nlon} cells; snow-depth cell found for {pts.sd_ok.mean() * 100:.1f}% "
          f"(land: {pts.sd_ok[st.values[pts.ii, pts.jj] == 1].mean() * 100:.1f}%)", flush=True)
    src = Source(pts)
    lat, lon = st.lat.values[i_rows], st.lon.values

    coords = {
        "lat": lambda nc: _ll(nc, "lat", lat, "degrees_north", "latitude of the 0.25 degree cell centre"),
        "lon": lambda nc: _ll(nc, "lon", lon, "degrees_east", "longitude of the 0.25 degree cell centre"),
    }
    xy_extra = dict(grid="ERA5 0.25 degree, EPSG:4326, cell centres, 60-90 N",
                    snow_depth_cells=("snow-depth stats (sd_*, verdict_T3*) come from the ERA5-Land 0.1 degree cell "
                                      "nearest the cell centre among those with data whose centres lie inside the 0.25 "
                                      "degree cell; nodata if there is none"))

    if "azcot_xy_wcs" in only:
        v = monthly_stats(src)
        coords.update(stat=lambda nc: axis_var(nc, "stat", np.arange(len(S.NAMES)), S.encoding(S.NAMES), "statistic"),
                      period=lambda nc: axis_var(nc, "period", np.arange(7), S.encoding(S.PERIODS),
                                                 "period: 0 the Oct-Mar season, 1-6 the months Oct-Mar"))

        def fill(var):
            for k, n in enumerate(S.NAMES):
                var[k] = as_f32(v[n]).reshape(7, nlat, nlon).transpose(0, 2, 1)  # -> (period, lon, lat)

        write("azcot_xy_wcs", out_dir, ("stat", "period", "lon", "lat"),
              dict(stat=len(S.NAMES), period=7, lat=nlat, lon=nlon), coords,
              global_attrs(S.STATS, False, xy_extra), fill)
        del v

    if "azcot_xy_daily_wcs" in only:
        names = [s.name for s in S.DAILY_STATS]
        coords.update(stat=lambda nc: axis_var(nc, "stat", np.arange(len(names)), S.encoding(names), "statistic"),
                      day=lambda nc: axis_var(nc, "day", np.arange(182), S.encoding(S.DAYS),
                                              "calendar day of the Oct-Mar season (no Feb 29)"))

        def fill(var):
            for k, n in enumerate(names):
                var[k] = as_f32(daily_stat(src, n)).reshape(182, nlat, nlon).transpose(0, 2, 1)  # -> (day, lon, lat)
                print(f"    {n}", flush=True)

        write("azcot_xy_daily_wcs", out_dir, ("stat", "day", "lon", "lat"),
              dict(stat=len(names), day=182, lat=nlat, lon=nlon), coords,
              global_attrs(S.DAILY_STATS, True, xy_extra), fill)


def _ll(nc, name, values, units, long_name):
    var = nc.createVariable(name, "f8", (name,))
    var[:] = values
    var.units = units
    var.long_name = long_name


def build_community(out_dir, only):
    places = pd.read_csv(HERE / "communities_ak.csv", keep_default_na=False)
    src_info = json.loads((HERE / "communities_ak.source.json").read_text())
    st = xr.open_dataset(PREP / "azcot_surface_type.nc").surface_type.load()
    sd_valid = xr.open_dataset(PREP / "azcot_sd_climatology_monthly.nc").sd_mean.sel(month=1).notnull().load()
    pts, cells = community_points(st, sd_valid, places)
    L = len(places)
    print(f"community: {L} places; median distance to cell {cells.cell_km.median():.1f} km "
          f"(max {cells.cell_km.max():.1f}); to snow-depth cell {cells.sd_cell_km.median():.1f} km "
          f"(max {cells.sd_cell_km.max():.1f})", flush=True)
    src = Source(pts)
    extra = dict(
        places_source=(f"SNAP API place list ({src_info['source_url']}), snapshot {src_info['snapshot_date']}, "
                       f"sha256 {src_info['sha256']}; {src_info['rule']}: {src_info['kept']} of "
                       f"{src_info['alaska_places']} Alaska places (the rest lie south of the AZCOT grid)"),
        cell_selection=("each place reads the nearest ERA5 0.25 degree cell with surface_type land, and for snow "
                        "depth (sd_*, verdict_T3*) the nearest ERA5-Land 0.1 degree cell with data"),
        location_cells=json.dumps({int(r.location): [r.cell_lat, r.cell_lon, r.cell_km, r.sd_cell_lat, r.sd_cell_lon,
                                                     r.sd_cell_km] for r in cells.itertuples()}),
        location_cells_columns=json.dumps(["cell_lat", "cell_lon", "cell_km", "sd_cell_lat", "sd_cell_lon",
                                           "sd_cell_km"]),
    )
    loc = lambda nc: axis_var(nc, "location", np.arange(L), S.encoding(list(places.id)),  # noqa: E731
                              "SNAP API place id")

    if "azcot_community_wcs" in only:
        v = monthly_stats(src)
        coords = dict(location=loc,
                      stat=lambda nc: axis_var(nc, "stat", np.arange(len(S.NAMES)), S.encoding(S.NAMES), "statistic"),
                      period=lambda nc: axis_var(nc, "period", np.arange(7), S.encoding(S.PERIODS),
                                                 "period: 0 the Oct-Mar season, 1-6 the months Oct-Mar"))
        arr = np.stack([as_f32(v[n]) for n in S.NAMES])  # (stat, 7, P)

        def fill(var):
            var[:] = np.transpose(arr, (2, 0, 1))

        write("azcot_community_wcs", out_dir, ("location", "stat", "period"),
              dict(location=L, stat=len(S.NAMES), period=7), coords, global_attrs(S.STATS, False, extra), fill)
        cells.to_csv(out_dir / "azcot_community_wcs" / "azcot_community_cells.csv", index=False)

    if "azcot_community_daily_wcs" in only:
        names = [s.name for s in S.DAILY_STATS]
        coords = dict(location=loc,
                      stat=lambda nc: axis_var(nc, "stat", np.arange(len(names)), S.encoding(names), "statistic"),
                      day=lambda nc: axis_var(nc, "day", np.arange(182), S.encoding(S.DAYS),
                                              "calendar day of the Oct-Mar season (no Feb 29)"))
        arr = np.stack([as_f32(daily_stat(src, n)) for n in names])  # (stat, 182, P)

        def fill(var):
            var[:] = np.transpose(arr, (2, 0, 1))

        write("azcot_community_daily_wcs", out_dir, ("location", "stat", "day"),
              dict(location=L, stat=len(names), day=182), coords, global_attrs(S.DAILY_STATS, True, extra), fill)
        cells.to_csv(out_dir / "azcot_community_daily_wcs" / "azcot_community_cells.csv", index=False)


def stats_catalogue(path):
    rows = [dict(stat=s.name, monthly_index=k, daily_index=(S.DAILY_STATS.index(s) if s.daily else ""),
                 units=s.units, periods="season" if s.season_only else "season, months", in_daily=s.daily,
                 group=s.group, definition=s.definition) for k, s in enumerate(S.STATS)]
    pd.DataFrame(rows).to_csv(path, index=False)


def rewrite_recipes(out_dir, only):
    for cid in only:
        path = out_dir / cid / f"{cid}.nc"
        with netCDF4.Dataset(path) as nc:
            dims = nc["value"].dimensions
            shape = [nc.dimensions[n].size for n in dims]
        tile_str, _, _ = tiling(shape, list(dims))
        (out_dir / cid / "ingest.json").write_text(json.dumps(recipe(cid, dims, tile_str), indent=2) + "\n")
        print(f"  rewrote {out_dir / cid / 'ingest.json'} (input {STORAGE}/{cid}/{cid}.nc)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="+", choices=COVERAGES, default=COVERAGES)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--lat-rows", help="test: build the xy coverages on grid rows a:b only")
    ap.add_argument("--recipes-only", action="store_true",
                    help="only rewrite each ingest.json from the existing coverage files (e.g. after changing STORAGE)")
    a = ap.parse_args()
    out = Path(a.out)
    if a.recipes_only:
        return rewrite_recipes(out, a.only)
    out.mkdir(parents=True, exist_ok=True)
    rows = slice(*map(int, a.lat_rows.split(":"))) if a.lat_rows else None
    stats_catalogue(HERE / "stats.csv")
    if {"azcot_community_wcs", "azcot_community_daily_wcs"} & set(a.only):
        build_community(out, a.only)
    if {"azcot_xy_wcs", "azcot_xy_daily_wcs"} & set(a.only):
        build_xy(out, a.only, rows)


if __name__ == "__main__":
    main()
