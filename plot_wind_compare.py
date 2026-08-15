#!/usr/bin/env python3
"""fhr12 3km(d01) vs 1km(d02) wind: SPEED (color) + VECTORS (quiver).
Reads wrfout straight from S3 via s3fs + h5netcdf/xarray — no local copies."""
import numpy as np, math
import xarray as xr, s3fs
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

fs=s3fs.S3FileSystem(anon=False)
B="esip-openclaw/champlain-wrf/v2_nasadem"
def read(key):
    with fs.open(key,"rb") as f:
        ds=xr.open_dataset(f,engine="h5netcdf")
        u=ds["U10"].isel(Time=0).values; v=ds["V10"].isel(Time=0).values
        la=ds["XLAT"].isel(Time=0).values; lo=ds["XLONG"].isel(Time=0).values
        h=ds["HGT"].isel(Time=0).values
    return u,v,la,lo,h

u1,v1,la1,lo1,h1=read(f"{B}/wrfout_d01_2026-07-15_12:00:00")
u2,v2,la2,lo2,h2=read(f"{B}/1km/wrfout_d02_2026-07-15_12:00:00")
s1=np.hypot(u1,v1); s2=np.hypot(u2,v2)
print(f"d01 3km {s1.shape} wind {s1.min():.1f}-{s1.max():.1f}")
print(f"d02 1km {s2.shape} wind {s2.min():.1f}-{s2.max():.1f}")

aspect=1/math.cos(math.radians(44.2))
smax=max(s1.max(),s2.max())
lo_lo,lo_hi=lo2.min(),lo2.max(); la_lo,la_hi=la2[0,:].max(),la2[-1,:].min()

fig,ax=plt.subplots(1,2,figsize=(14.5,8.4),constrained_layout=True)
panels=[
 (ax[0],u1,v1,s1,la1,lo1,h1,4, f"WRF 3-km parent (d01)\n10 m wind, fhr12  |  max {s1.max():.1f} m/s"),
 (ax[1],u2,v2,s2,la2,lo2,h2,12,f"WRF 1-km nest (d02) NASADEM terrain\n10 m wind, fhr12  |  max {s2.max():.1f} m/s"),
]
qref=None
for a,u,v,s,la,lo,h,step,ttl in panels:
    pm=a.pcolormesh(lo,la,s,cmap="viridis",vmin=0,vmax=smax,shading="auto")
    a.contour(lo,la,h,levels=[200,400,600,800,1000,1200],colors="white",linewidths=0.35,alpha=0.5)
    q=a.quiver(lo[::step,::step],la[::step,::step],u[::step,::step],v[::step,::step],
               color="white",scale=160,width=0.0026,headwidth=3.4,headlength=4.0,alpha=0.95)
    qref=q
    a.set_xlim(lo_lo,lo_hi); a.set_ylim(la_lo,la_hi)
    a.set_xlabel("Longitude"); a.set_aspect(aspect); a.set_title(ttl,fontsize=12)
ax[0].set_ylabel("Latitude")
qk=ax[1].quiverkey(qref,0.86,-0.13,10,"10 m/s",labelpos="E",coordinates="axes",
                   color="black",fontproperties={"size":10})
qk.text.set_bbox(dict(boxstyle="round",fc="white",ec="0.5",alpha=0.9))
cb=fig.colorbar(pm,ax=ax,orientation="horizontal",fraction=0.045,pad=0.03)
cb.set_label("10 m wind speed (m/s)")
fig.suptitle("Lake Champlain WRF fhr12: 10 m wind speed (color) + vectors — 3 km vs 1 km NASADEM nest",
             fontsize=13,y=1.05)
out="champlain_wrf_wind_3km_vs_1km_fhr12.png"
fig.savefig(out,dpi=130,bbox_inches="tight",facecolor="white")
print("SAVED",out)
