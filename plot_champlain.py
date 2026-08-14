#!/usr/bin/env python
"""Quick sanity plot of the WRF Champlain forecast at forecast hour 12.
2m temperature (degC) filled + 10m wind barbs, over the model's lon/lat grid.
"""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from netCDF4 import Dataset

FN = "/home/ubuntu/.openclaw/tmp/wrfout/wrfout_d01_2026-07-15_12:00:00"
OUT = "/home/ubuntu/.openclaw/tmp/champlain_wrf_fhr12.png"

nc = Dataset(FN)
# WRF fields: T2 (K), U10/V10 (m/s), XLONG/XLAT (deg). Time index 0 (single frame file).
t2 = nc.variables["T2"][0] - 273.15   # degC
u10 = nc.variables["U10"][0]
v10 = nc.variables["V10"][0]
lon = nc.variables["XLONG"][0]
lat = nc.variables["XLAT"][0]
times = b"".join(nc.variables["Times"][0]).decode() if "Times" in nc.variables else "fhr12"
nc.close()

wspd = np.sqrt(u10**2 + v10**2)
print(f"grid {t2.shape}  T2 range {t2.min():.1f}..{t2.max():.1f} degC  "
      f"wind {wspd.min():.1f}..{wspd.max():.1f} m/s  valid={times}", flush=True)

fig, ax = plt.subplots(figsize=(9, 9))
cf = ax.contourf(lon, lat, t2, levels=np.arange(np.floor(t2.min()), np.ceil(t2.max())+1, 1),
                 cmap="RdYlBu_r")
cb = fig.colorbar(cf, ax=ax, shrink=0.8, pad=0.02)
cb.set_label("2 m Temperature (°C)")

# thin the barbs so they're readable
s = max(1, t2.shape[0] // 28)
ax.barbs(lon[::s, ::s], lat[::s, ::s], u10[::s, ::s], v10[::s, ::s],
         length=5, linewidth=0.5, color="k", alpha=0.7)

# Lake Champlain approx marker (44.5N, -73.3W)
ax.plot(-73.3, 44.5, marker="*", ms=16, mfc="cyan", mec="k", mew=1.0, zorder=5)
ax.annotate("Lake Champlain", (-73.3, 44.5), textcoords="offset points",
            xytext=(8, 8), fontsize=9, fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.2", fc="white", alpha=0.7))

ax.set_xlabel("Longitude")
ax.set_ylabel("Latitude")
ax.set_title(f"WRF Champlain forecast — 2 m temp + 10 m wind\nvalid {times} (init 2026-07-15_00, f+12h)")
ax.set_aspect("auto")
fig.tight_layout()
fig.savefig(OUT, dpi=120)
print(f"WROTE {OUT}", flush=True)
