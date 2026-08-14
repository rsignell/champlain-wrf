#!/usr/bin/env python
"""Fetch HRRR wrfprs t0 soil records via byte-range, decode, write WPS SOIL intermediate.

Emits SOILT### and SOILM### slabs (### = depth in cm, zero-padded 3) matching the
Vtable.RAP soil naming (SOILM000, SOILM001, SOILM004, SOILM010, SOILM030, SOILM060,
SOILM100, SOILM160, SOILM300 and the SOILT equivalents). metgrid's ST/SM sections
assemble these into the layered ST/SM (NUM_METGRID_SOIL_LEVELS=9) that real.exe needs.

Grid MUST match the atmosphere intermediate (same HRRR native Lambert subset window).
We decode the full-CONUS soil slab with gribberish, then subset with the SAME y/x
index window used by build_atmos_intermediate.py, and flip rows so row0=south.
"""
import sys, os, io
import numpy as np
import requests
import gribberish
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wps_intermediate import WPSIntermediateWriter

DATE = "20260715"
HOUR = "00"
URL = f"https://noaa-hrrr-bdp-pds.s3.amazonaws.com/hrrr.{DATE}/conus/hrrr.t{HOUR}z.wrfprsf00.grib2"
HDATE = "2026-07-15_00:00:00"
OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/SOIL:2026-07-15_00"

# MUST match build_atmos_intermediate.py subset (recomputed identically below).
LON_MIN, LON_MAX = -78.0, -68.5
LAT_MIN, LAT_MAX = 40.0, 48.5
TRUELAT1 = TRUELAT2 = 38.5
STAND_LON = -97.5
DX = DY = 3000.0
R_KM = 6371.229

# depth(m) -> cm-tag
DEPTHS = [(0.0, "000"), (0.01, "001"), (0.04, "004"), (0.1, "010"),
          (0.3, "030"), (0.6, "060"), (1.0, "100"), (1.6, "160"), (3.0, "300")]


def get_idx():
    r = requests.get(URL + ".idx", timeout=60)
    r.raise_for_status()
    lines = [ln for ln in r.text.splitlines() if ln.strip()]
    recs = []
    for ln in lines:
        parts = ln.split(":")
        recs.append({"num": int(parts[0]), "start": int(parts[1]),
                     "var": parts[3], "lev": parts[4]})
    # attach end offset = next record start
    for i, rc in enumerate(recs):
        rc["end"] = recs[i + 1]["start"] - 1 if i + 1 < len(recs) else None
    return recs


def fetch_range(start, end):
    hdr = {"Range": f"bytes={start}-{end}" if end else f"bytes={start}-"}
    r = requests.get(URL, headers=hdr, timeout=120)
    r.raise_for_status()
    return r.content


def main():
    recs = get_idx()
    # index target soil records by (var, depth-string)
    want = {}
    for d_m, tag in DEPTHS:
        lev_str = f"{d_m if d_m != int(d_m) else int(d_m)}"  # matches ".idx" '0-0','0.01-0.01'
        want[("TSOIL", tag)] = None
        want[("SOILW", tag)] = None
    # match by parsing lev like "0.04-0.04 m below ground"
    def depth_tag(lev):
        try:
            d = float(lev.split("-")[0])
        except Exception:
            return None
        for dm, tg in DEPTHS:
            if abs(dm - d) < 1e-6:
                return tg
        return None

    picked = []
    for rc in recs:
        if rc["var"] in ("TSOIL", "SOILW"):
            tg = depth_tag(rc["lev"])
            if tg is not None:
                picked.append((rc["var"], tg, rc["start"], rc["end"]))
    print(f"picked {len(picked)} soil records", flush=True)

    # We need the subset index window. Recompute from a decoded grid's lat/lon.
    # Decode the first picked record to get grid geometry.
    first = picked[0]
    raw = fetch_range(first[2], first[3])
    msg = gribberish.parse_grib_message(raw, 0)
    gs = msg.metadata.grid_shape
    lat_flat, lon_flat = msg.metadata.latlng()
    # Raw HRRR GRIB is row0=SOUTH. Dynamical Zarr (used for the atmosphere) is
    # row0=NORTH and is an exact row-flip of the same 1059x1799 grid. Flip the GRIB
    # to row0=NORTH so this script uses the IDENTICAL orientation + index window as
    # build_atmos_intermediate.py; the shared emit() then applies the same [::-1]
    # flip to row0=south for WPS. This guarantees soil and atmosphere align exactly.
    lats = np.asarray(lat_flat).reshape(gs)[::-1, :]
    lons = np.asarray(lon_flat).reshape(gs)[::-1, :]
    lons = np.where(lons > 180, lons - 360, lons)
    m = (lats >= LAT_MIN) & (lats <= LAT_MAX) & (lons >= LON_MIN) & (lons <= LON_MAX)
    ys, xs = np.where(m)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    print(f"soil subset y[{y0}:{y1}] x[{x0}:{x1}] -> ny={y1-y0} nx={x1-x0}", flush=True)
    slat = lats[y0:y1, x0:x1]
    slon = lons[y0:y1, x0:x1]
    startlat = float(slat[-1, 0]); startlon = float(slon[-1, 0])
    print(f"soil SWCORNER lat={startlat:.4f} lon={startlon:.4f}", flush=True)

    w = WPSIntermediateWriter(OUT)

    def emit(field, units, desc, arr2d):
        slab = np.ascontiguousarray(arr2d[::-1, :].astype(np.float32))
        w.write_slab(hdate=HDATE, xfcst=0.0, field=field, units=units, desc=desc,
                     xlvl=200100.0, slab=slab, startlat=startlat, startlon=startlon,
                     dx_m=DX, dy_m=DY, xlonc=STAND_LON, truelat1=TRUELAT1,
                     truelat2=TRUELAT2, earth_radius_km=R_KM,
                     map_source="HRRR wrfprs soil")

    for var, tag, start, end in picked:
        raw = fetch_range(start, end)
        msg = gribberish.parse_grib_message(raw, 0)
        # flip raw GRIB (row0=south) to row0=north to match dynamical orientation
        full = np.asarray(msg.data()).reshape(msg.metadata.grid_shape)[::-1, :]
        sub = full[y0:y1, x0:x1]
        if var == "TSOIL":
            emit(f"SOILT{tag}", "K", f"Soil Temp {tag} cm", sub)
        else:
            emit(f"SOILM{tag}", "fraction", f"Soil Moist {tag} cm", sub)
    w.close()
    print(f"DONE wrote {OUT} ({os.path.getsize(OUT)} bytes)", flush=True)


if __name__ == "__main__":
    main()
