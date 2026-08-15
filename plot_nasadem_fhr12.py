#!/usr/bin/env python3
"""fhr12 3km(d01) vs 1km(d02, NASADEM terrain) — 10m wind speed over terrain."""
import numpy as np, math
import netCDF4 as nc
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

def read(path):
    ds=nc.Dataset(path)
    u=ds.variables["U10"][0]; v=ds.variables["V10"][0]
    spd=np.sqrt(u**2+v**2)
    hgt=ds.variables["HGT"][0]
    lat=ds.variables["XLAT"][0]; lon=ds.variables["XLONG"][0]
    t2=ds.variables["T2"][0]-273.15
    ds.close()
    return spd,hgt,lat,lon,t2

s1,h1,la1,lo1,t1=read("v2_nasadem/wrfout_d01_fhr12")
s2,h2,la2,lo2,t2=read("v2_nasadem/wrfout_d02_fhr12")
print(f"d01 3km {s1.shape} wind {s1.min():.1f}-{s1.max():.1f} hgt max {h1.max():.0f}")
print(f"d02 1km {s2.shape} wind {s2.min():.1f}-{s2.max():.1f} hgt max {h2.max():.0f}")

aspect=1/math.cos(math.radians(44.2))
smax=max(np.percentile(s1,99),np.percentile(s2,99))
fig,ax=plt.subplots(1,2,figsize=(14,8.2),constrained_layout=True)
for a,(s,h,la,lo,ttl) in zip(ax,[
    (s1,h1,la1,lo1,f"WRF 3-km parent (d01)\n10 m wind, fhr12  |  max {s1.max():.1f} m/s"),
    (s2,h2,la2,lo2,f"WRF 1-km nest (d02) NASADEM terrain\n10 m wind, fhr12  |  max {s2.max():.1f} m/s")]):
    pm=a.pcolormesh(lo,la,s,cmap="viridis",vmin=0,vmax=smax,shading="auto")
    a.contour(lo,la,h,levels=[200,400,600,800,1000,1200],colors="white",linewidths=0.4,alpha=0.6)
    a.set_title(ttl,fontsize=12); a.set_xlabel("Longitude"); a.set_aspect(aspect)
# common window = nest footprint
lo_lo,lo_hi=lo2.min(),lo2.max(); la_lo,la_hi=la2[0,:].max(),la2[-1,:].min()
for a in ax: a.set_xlim(lo_lo,lo_hi); a.set_ylim(la_lo,la_hi)
ax[0].set_ylabel("Latitude")
cb=fig.colorbar(pm,ax=ax,orientation="horizontal",fraction=0.045,pad=0.03); cb.set_label("10 m wind speed (m/s)")
fig.suptitle("Lake Champlain WRF fhr12: 3-km vs 1-km NASADEM-terrain nest (white = terrain contours)",fontsize=13,y=1.04)
out="champlain_wrf_nasadem_3km_vs_1km_fhr12.png"
fig.savefig(out,dpi=125,bbox_inches="tight",facecolor="white")
print("SAVED",out)
