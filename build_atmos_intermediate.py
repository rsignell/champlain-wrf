#!/usr/bin/env python
"""Build a WPS intermediate file for HRRR atmosphere from dynamical.org Zarr.

Writes one intermediate file 'DYN:YYYY-MM-DD_HH' on the HRRR native Lambert grid,
subset to a Champlain window (with generous margin so metgrid can interpolate the
parent 3km + nest 1km domains). Fields match METGRID.TBL.ARW / Vtable.RAP.hybrid
expectations for pressure-level init:

  3D (per pressure level, xlvl = level in Pa):
    TT (K), UU (m/s), VV (m/s), RH (%), GHT (m)
  We also emit PRESSURE (Pa) as a 3D field (metgrid uses it for pressure-level data).

Surface / single-level (xlvl = 200100.0 marker) come from a separate source; here we
focus on the 3D atmosphere. Surface fields (PSFC, T2, etc.) will be added if needed,
but real.exe primarily needs the 3D atmosphere + soil for a basic init; metgrid also
needs a couple of 2D masks. We include what dynamical provides.

Grid (from spatial_ref):
  Lambert conformal, truelat1=truelat2=38.5, stand_lon=-97.5, R=6371229 m, dx=dy=3000 m.
"""
import sys, os
import numpy as np
import dynamical_catalog as dc
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wps_intermediate import WPSIntermediateWriter

DATASET = "noaa-hrrr-forecast-48-hour-virtual"
INIT = np.datetime64("2026-07-15T00:00:00")

# Champlain window with margin (parent domain center 44.2,-73.4). Generous box so the
# 3km parent (160x190) + 1km nest fit inside with interpolation halo.
LON_MIN, LON_MAX = -78.0, -68.5
LAT_MIN, LAT_MAX = 40.0, 48.5

# HRRR native Lambert params (from dynamical spatial_ref)
TRUELAT1 = 38.5
TRUELAT2 = 38.5
STAND_LON = -97.5
DX = 3000.0
DY = 3000.0
R_KM = 6371.229

# Usage: build_atmos_intermediate.py OUTPATH [LEAD_HOURS]
# LEAD_HOURS selects the forecast lead time from the SAME init (2026-07-15_00).
# HDATE = valid time = INIT + LEAD_HOURS. Output name should encode the valid time.
OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/DYN:2026-07-15_00"
LEAD_HOURS = int(sys.argv[2]) if len(sys.argv) > 2 else 0
VALID = INIT + np.timedelta64(LEAD_HOURS, "h")
HDATE = np.datetime_as_string(VALID, unit="s").replace("T", "_")
LEAD_TD = np.timedelta64(LEAD_HOURS, "h")


def subset_indices(lat, lon):
    m = (lat >= LAT_MIN) & (lat <= LAT_MAX) & (lon >= LON_MIN) & (lon <= LON_MAX)
    ys, xs = np.where(m)
    return ys.min(), ys.max() + 1, xs.min(), xs.max() + 1


def main():
    print(f"lead_hours={LEAD_HOURS} valid={HDATE}", flush=True)
    ds = dc.open(DATASET, group="pressure_level", chunks=None)
    ds = ds.sel(init_time=INIT, lead_time=LEAD_TD)
    lat = ds["latitude"].values
    lon = ds["longitude"].values
    y0, y1, x0, x1 = subset_indices(lat, lon)
    print(f"subset y[{y0}:{y1}] x[{x0}:{x1}] -> ny={y1-y0} nx={x1-x0}", flush=True)
    sub = ds.isel(y=slice(y0, y1), x=slice(x0, x1))
    slat = lat[y0:y1, x0:x1]
    slon = lon[y0:y1, x0:x1]
    # SWCORNER = lower-left of the array as WPS expects (i=1,j=1). HRRR y increases
    # northward in this store? GeoTransform dy=-3000 => row 0 is NORTH. So the SW
    # corner is the LAST row, first col. WPS wants startloc=SWCORNER at (i=1,j=1)
    # meaning the first point written. We must write with j increasing northward,
    # so flip rows so row 0 becomes south.
    startlat = float(slat[-1, 0])
    startlon = float(slon[-1, 0])
    print(f"SWCORNER lat={startlat:.4f} lon={startlon:.4f}", flush=True)

    plevels = sub["pressure_level"].values  # hPa, 1000..50
    w = WPSIntermediateWriter(OUT)

    def emit(field, units, desc, arr2d, xlvl):
        # arr2d is (ny,nx) with row0=north; flip to row0=south for WPS
        slab = np.ascontiguousarray(arr2d[::-1, :].astype(np.float32))
        w.write_slab(
            hdate=HDATE, xfcst=0.0, field=field, units=units, desc=desc,
            xlvl=float(xlvl), slab=slab,
            startlat=startlat, startlon=startlon, dx_m=DX, dy_m=DY,
            xlonc=STAND_LON, truelat1=TRUELAT1, truelat2=TRUELAT2,
            earth_radius_km=R_KM, map_source="dynamical.org HRRR prs",
        )

    field_map = [
        ("temperature", "TT", "K", "Temperature", 273.15, 1.0),
        ("wind_u", "UU", "m s-1", "U", 0.0, 1.0),
        ("wind_v", "VV", "m s-1", "V", 0.0, 1.0),
        ("relative_humidity", "RH", "%", "Relative Humidity", 0.0, 1.0),
        ("geopotential_height", "GHT", "m", "Height", 0.0, 1.0),
    ]
    for varname, field, units, desc, add, mul in field_map:
        da = sub[varname]
        for k, p_hpa in enumerate(plevels):
            xlvl_pa = float(p_hpa) * 100.0
            arr = da.isel(pressure_level=k).values * mul + add
            emit(field, units, desc, arr, xlvl_pa)
        print(f"wrote {field} x{len(plevels)} levels", flush=True)

    # PRESSURE as 3D field (Pa) — constant per level across the grid
    ny, nx = slat.shape
    for k, p_hpa in enumerate(plevels):
        xlvl_pa = float(p_hpa) * 100.0
        arr = np.full((ny, nx), xlvl_pa, dtype=np.float32)
        emit("PRESSURE", "Pa", "Pressure", arr, xlvl_pa)
    print(f"wrote PRESSURE x{len(plevels)} levels", flush=True)

    # ---- Surface / single-level fields (xlvl = 200100.0 WPS marker) ----
    # metgrid REQUIRES PSFC to build PRES; SKINTEMP + 2D masks round out the init.
    dsr = dc.open(DATASET, group=None, chunks=None)
    dsr = dsr.sel(init_time=INIT, lead_time=LEAD_TD)
    dsr = dsr.isel(y=slice(y0, y1), x=slice(x0, x1))

    def emit_sfc(field, units, desc, arr2d):
        emit(field, units, desc, np.asarray(arr2d, dtype=np.float32), 200100.0)

    sfc_map = [
        ("pressure_surface", "PSFC", "Pa", "Surface Pressure", 0.0),
        ("temperature_surface", "SKINTEMP", "K", "Skin Temperature", 273.15),
        ("temperature_2m", "TT", "K", "2m Temperature", 273.15),
        ("relative_humidity_2m", "RH", "%", "2m Relative Humidity", 0.0),
        ("wind_u_10m", "UU", "m s-1", "10m U", 0.0),
        ("wind_v_10m", "VV", "m s-1", "10m V", 0.0),
        ("land_sea_mask_surface", "LANDSEA", "0/1 Flag", "Land/Sea flag", 0.0),
        ("geopotential_height_surface", "SOILHGT", "m", "Terrain height", 0.0),
    ]
    for varname, field, units, desc, add in sfc_map:
        if varname in dsr:
            arr = dsr[varname].values + add
            emit_sfc(field, units, desc, arr)
            print(f"wrote surface {field}", flush=True)
        else:
            print(f"MISSING surface {varname}", flush=True)

    w.close()
    print(f"DONE wrote {OUT} ({os.path.getsize(OUT)} bytes)", flush=True)


if __name__ == "__main__":
    main()
