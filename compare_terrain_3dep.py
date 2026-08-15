import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from netCDF4 import Dataset

orig = Dataset("/tmp/geo_em.d02.ORIG.nc")
new  = Dataset("/home/ubuntu/.openclaw/workspace/champlain_wrf/v2_nasadem/geo_em.d02.nc")

ho = orig.variables["HGT_M"][0]
hn = new.variables["HGT_M"][0]
lat = new.variables["XLAT_M"][0]; lon = new.variables["XLONG_M"][0]
lsm = new.variables["LANDMASK"][0] if "LANDMASK" in new.variables else None

def stats(h, name):
    print(f"{name:12s} min {h.min():6.0f} max {h.max():6.0f} mean {h.mean():7.1f} "
          f"std {h.std():6.1f} p95 {np.percentile(h,95):6.0f} p99 {np.percentile(h,99):6.0f}")

print("=== d02 terrain: GMTED 900m (orig) vs USGS 3DEP 30m (new) ===")
stats(ho, "GMTED 900m")
stats(hn, "3DEP 30m")

# gradient magnitude = ruggedness proxy (finer terrain => stronger local slopes)
def rug(h):
    gy, gx = np.gradient(h)
    return np.sqrt(gx**2 + gy**2)
ro, rn = rug(ho), rug(hn)
print(f"\nRuggedness (|grad HGT|, m/cell): GMTED mean {ro.mean():.2f}  3DEP mean {rn.mean():.2f}  "
      f"-> {rn.mean()/ro.mean():.2f}x more small-scale relief")

diff = hn - ho
print(f"\nElevation diff (3DEP - GMTED): mean {diff.mean():+.1f}  std {diff.std():.1f}  "
      f"min {diff.min():+.0f}  max {diff.max():+.0f}")

# ---- plot: orig, new, diff, ruggedness diff ----
fig, ax = plt.subplots(2, 2, figsize=(13, 11))
ext = [lon.min(), lon.max(), lat.min(), lat.max()]
vmax = max(ho.max(), hn.max())
im0 = ax[0,0].imshow(ho, origin="lower", extent=ext, cmap="terrain", vmin=0, vmax=vmax, aspect="auto")
ax[0,0].set_title(f"OLD: GMTED 900m default\nmax {ho.max():.0f}m  std {ho.std():.0f}m"); plt.colorbar(im0, ax=ax[0,0], label="m")
im1 = ax[0,1].imshow(hn, origin="lower", extent=ext, cmap="terrain", vmin=0, vmax=vmax, aspect="auto")
ax[0,1].set_title(f"NEW: NASADEM ~90m (block-avg)\nmax {hn.max():.0f}m  std {hn.std():.0f}m"); plt.colorbar(im1, ax=ax[0,1], label="m")
dl = np.nanpercentile(np.abs(diff), 99)
im2 = ax[1,0].imshow(diff, origin="lower", extent=ext, cmap="RdBu_r", vmin=-dl, vmax=dl, aspect="auto")
ax[1,0].set_title(f"3DEP - GMTED (m)\nmean {diff.mean():+.1f}  std {diff.std():.0f}"); plt.colorbar(im2, ax=ax[1,0], label="m")
rd = rn - ro
rl = np.nanpercentile(np.abs(rd), 99)
im3 = ax[1,1].imshow(rd, origin="lower", extent=ext, cmap="PuOr_r", vmin=-rl, vmax=rl, aspect="auto")
ax[1,1].set_title(f"Ruggedness change (|grad| 3DEP - GMTED)\n+{100*(rn.mean()/ro.mean()-1):.0f}% mean relief"); plt.colorbar(im3, ax=ax[1,1], label="m/cell")
for a in ax.flat: a.set_xlabel("lon"); a.set_ylabel("lat")
plt.suptitle("Lake Champlain 1km nest (d02) terrain: GMTED 900m vs NASADEM ~90m (block-averaged)", fontsize=13)
plt.tight_layout()
out = "/home/ubuntu/.openclaw/workspace/champlain_wrf/terrain_gmted_vs_nasadem.png"
plt.savefig(out, dpi=110, bbox_inches="tight")
print("\nsaved", out)
