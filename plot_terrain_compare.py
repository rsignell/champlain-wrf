#!/usr/bin/env python3
"""HRRR 3-km terrain vs WRF geogrid domains (3-km parent d01, 1-km nest d02)."""
import math
import numpy as np
import xarray as xr
import netCDF4 as nc
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BBOX = [-74.6, 43.0, -72.2, 45.4]  # WRF nest footprint

# ---- WRF geogrid terrain ----
def read_geo(path):
    ds = nc.Dataset(path)
    h = ds.variables["HGT_M"][0]
    lu = ds.variables["LU_INDEX"][0]
    lat = ds.variables["XLAT_M"][0]
    lon = ds.variables["XLONG_M"][0]
    dx = ds.DX
    ds.close()
    return h, lat, lon, dx, lu

d01_h, d01_lat, d01_lon, d01_dx, _ = read_geo("geo_em.d01.nc")
d02_h, d02_lat, d02_lon, d02_dx, d02_lu = read_geo("geo_em.d02.nc")
print(f"d01 (parent) {d01_h.shape} dx={d01_dx:.0f}m  elev {d01_h.min():.0f}-{d01_h.max():.0f}m")
print(f"d02 (nest)   {d02_h.shape} dx={d02_dx:.0f}m  elev {d02_h.min():.0f}-{d02_h.max():.0f}m")

# ---- HRRR 3-km terrain from saved GRIB (parent workspace) ----
hrrr = xr.open_dataset("../hrrr_hgt_sfc.grib2", engine="cfgrib",
                       backend_kwargs={"indexpath": ""})
orog = hrrr["orog"]
hlat = hrrr["latitude"].values
hlon = hrrr["longitude"].values
hlon180 = np.where(hlon > 180, hlon - 360, hlon)
mask = ((hlon180 >= BBOX[0]) & (hlon180 <= BBOX[2]) &
        (hlat >= BBOX[1]) & (hlat <= BBOX[3]))
ys, xs = np.where(mask)
y0, y1, x0, x1 = ys.min(), ys.max()+1, xs.min(), xs.max()+1
hrrr_h = orog.values[y0:y1, x0:x1]
hrrr_lat = hlat[y0:y1, x0:x1]
hrrr_lon = hlon180[y0:y1, x0:x1]
print(f"HRRR subset {hrrr_h.shape}  elev {hrrr_h.min():.0f}-{hrrr_h.max():.0f}m")

vmin, vmax = 0, max(hrrr_h.max(), d02_h.max())
cmap = "terrain"
aspect = 1/math.cos(math.radians(44.2))

fig, axes = plt.subplots(1, 2, figsize=(13, 8.5), constrained_layout=True)

# HRRR 3-km
ax = axes[0]
pm = ax.pcolormesh(hrrr_lon, hrrr_lat, hrrr_h, cmap=cmap, vmin=vmin, vmax=vmax, shading="auto")
ax.set_title(f"HRRR 3-km terrain\n(HGT:surface, {hrrr_h.shape[1]}×{hrrr_h.shape[0]} cells)", fontsize=12)

# WRF 1-km nest
ax = axes[1]
ax.pcolormesh(d02_lon, d02_lat, d02_h, cmap=cmap, vmin=vmin, vmax=vmax, shading="auto")
ax.set_title(f"WRF 1-km nest terrain (geogrid HGT_M)\n{d02_h.shape[1]}×{d02_h.shape[0]} cells, topo_gmted2010_30s", fontsize=12)

# common window BOTH grids fully cover (nest is Lambert-curved at N/S edges)
lon_lo = max(BBOX[0], d02_lon.min(), hrrr_lon.min())
lon_hi = min(BBOX[2], d02_lon.max(), hrrr_lon.max())
lat_lo = max(BBOX[1], d02_lat[0, :].max(), hrrr_lat.min())
lat_hi = min(BBOX[3], d02_lat[-1, :].min(), hrrr_lat.max())
for ax in axes:
    ax.set_xlim(lon_lo, lon_hi); ax.set_ylim(lat_lo, lat_hi)
    ax.set_xlabel("Longitude"); ax.set_aspect(aspect)
axes[0].set_ylabel("Latitude")

cb = fig.colorbar(pm, ax=axes, orientation="horizontal", fraction=0.045, pad=0.04)
cb.set_label("Elevation (m)")
fig.suptitle("Lake Champlain orographic forcing: HRRR 3-km vs WRF 1-km domain terrain",
             fontsize=14, y=1.03)
fig.savefig("hrrr_vs_wrf1km_terrain.png", dpi=130, bbox_inches="tight", facecolor="white")
print("SAVED hrrr_vs_wrf1km_terrain.png")
