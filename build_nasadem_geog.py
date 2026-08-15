#!/usr/bin/env python
"""
Build a SEAMLESS WPS geogrid binary topo dataset from NASADEM (~30 m, void-filled
SRTM) via Microsoft Planetary Computer STAC + odc-stac.

Fixes the earlier hand-mosaic seams by letting odc-stac mosaic+regrid all tiles onto
ONE aligned grid in a single call. Then BLOCK-AVERAGE (mean) to an intermediate grid
and report dx/dy truthfully so geogrid's average_gcell block-averages to the 1 km nest
(no point-sampling).
"""
import os, sys
import numpy as np
import planetary_computer as pc
import pystac_client
from odc.stac import load as odc_load

OUT = os.path.expanduser("~/geog/WPS_GEOG/topo_nasadem_90m")
os.makedirs(OUT, exist_ok=True)

# Domain buffer. Keep north edge <= 45.2 to avoid empty water rows (d02 tops ~45.15).
LON_MIN, LON_MAX = -75.15, -71.85
LAT_MIN, LAT_MAX =  42.40,  45.25
BBOX = [LON_MIN, LAT_MIN, LON_MAX, LAT_MAX]

# NASADEM native = 1 arc-sec (~30 m). Block-average by BLOCK to ~3 arc-sec (~90 m),
# 9x reduction; geogrid then average_gcell-averages 90m -> 1km cleanly.
NATIVE_DEG = 1.0/3600.0          # 1 arc-sec
BLOCK = 3                        # 30 m -> ~90 m block mean
OUT_DEG = NATIVE_DEG * BLOCK

cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1",
                                modifier=pc.sign_inplace)
items = list(cat.search(collections=["nasadem"], bbox=BBOX).items())
print(f"NASADEM items: {len(items)}", flush=True)

# odc-stac: single aligned mosaic on a regular lon/lat grid at NATIVE resolution.
# resolution negative-y handled by odc; we request EPSG:4326 native res.
print("odc load (mosaic+regrid onto one aligned grid) ...", flush=True)
ds = odc_load(
    items,
    bands=["elevation"],
    crs="EPSG:4326",
    resolution=NATIVE_DEG,          # native ~30 m, one common grid => NO seams
    bbox=BBOX,
    chunks={},                       # dask-backed, lazy
    resampling="bilinear",
    groupby="solar_day",
)
da = ds["elevation"].isel(time=0) if "time" in ds["elevation"].dims else ds["elevation"]
print("native mosaic shape", tuple(da.sizes.values()), flush=True)

# BLOCK-AVERAGE (mean) to ~90 m. boundary="trim" is fine now: single grid, one trim.
da90 = da.coarsen(longitude=BLOCK, latitude=BLOCK, boundary="trim").mean()
# odc may name dims x/y; handle both
xname = "longitude" if "longitude" in da90.dims else ("x" if "x" in da90.dims else list(da90.dims)[-1])
yname = "latitude"  if "latitude"  in da90.dims else ("y" if "y" in da90.dims else list(da90.dims)[0])
if xname not in ("longitude","x"):
    da90 = da.coarsen({d: BLOCK for d in da.dims}, boundary="trim").mean()
da90 = da90.load()
print("block-averaged ~90m shape", tuple(da90.sizes.values()), flush=True)

# extract coords + data
xs = da90[xname].values
ys = da90[yname].values
data = np.asarray(da90.values, dtype="float64")
fill = -9999.0
data = np.where(np.isfinite(data), data, fill)
# geogrid wants row 1 = southernmost; ensure south->north
if ys[0] > ys[-1]:
    data = data[::-1, :]
    known_lat = float(ys[-1])
else:
    known_lat = float(ys[0])
known_lon = float(xs.min())
ny, nx = data.shape
dx = abs(float(xs[1]-xs[0])); dy = abs(float(ys[1]-ys[0]))
valid = data[data!=fill]
print(f"nx={nx} ny={ny} dx={dx:.8f} dy={dy:.8f} known_lat={known_lat:.6f} "
      f"known_lon={known_lon:.6f} elev min={valid.min():.0f} max={valid.max():.0f}", flush=True)

# write geogrid binary: big-endian int16, row-major S->N, W->E (vectorized)
ints = np.round(data).astype(">i2")
fname = f"{1:05d}-{nx:05d}.{1:05d}-{ny:05d}"
with open(os.path.join(OUT, fname), "wb") as f:
    f.write(ints.tobytes(order="C"))
print("wrote tile", fname, "bytes", ints.size*2, flush=True)

index = f"""type=continuous
signed=yes
projection=regular_ll
dx={dx:.9f}
dy={dy:.9f}
known_x=1.0
known_y=1.0
known_lat={known_lat:.9f}
known_lon={known_lon:.9f}
wordsize=2
endian=big
tile_x={nx}
tile_y={ny}
tile_z=1
units="meters"
description="NASADEM (~90m block-mean from 1 arc-sec) via Planetary Computer + odc-stac"
missing_value={fill:.1f}
scale_factor=1.0
"""
open(os.path.join(OUT, "index"), "w").write(index)
print("=== index ===\n"+index, flush=True)
print("NASADEM_GEOG_OK", flush=True)
