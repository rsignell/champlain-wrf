#!/usr/bin/env python
"""Inspect dynamical.org HRRR virtual Zarr pressure_level group for the Champlain window.

Goal: confirm we can open the pressure_level group, subset to the smoke-test window
(Jul 15 2026 00-03z, Lake Champlain box), and see the exact coords/vars/units we need
to write WPS intermediate files.
"""
import numpy as np
import xarray as xr
import dynamical_catalog

DATASET = "noaa-hrrr-forecast-48-hour-virtual"

# Lake Champlain parent-domain window (generous, from state file plotting box + margin)
LON_MIN, LON_MAX = -75.5, -71.0
LAT_MIN, LAT_MAX = 42.0, 46.5

print("=== opening pressure_level group (no dask) ===")
dsp = dynamical_catalog.open(DATASET, group="pressure_level", chunks=None)
print("dims:", dict(dsp.sizes))
print("coords:", list(dsp.coords))
print("data_vars:", list(dsp.data_vars))
print()
print("=== pressure_level values ===")
if "pressure_level" in dsp.coords:
    print(dsp["pressure_level"].values)
print()
print("=== time coords (init_time / lead_time) ===")
for c in ("init_time", "lead_time", "time", "valid_time"):
    if c in dsp.coords:
        v = dsp[c]
        print(f"{c}: dtype={v.dtype} shape={v.shape} first={v.values.flat[0]} last={v.values.flat[-1]}")
print()
print("=== spatial coords ===")
for c in ("latitude", "longitude", "y", "x"):
    if c in dsp.coords:
        v = dsp[c]
        print(f"{c}: dtype={v.dtype} shape={v.shape} min={float(np.nanmin(v.values)):.3f} max={float(np.nanmax(v.values)):.3f}")
print()
print("=== one atmos var repr (temperature) ===")
if "temperature" in dsp:
    print(dsp["temperature"])
    print("attrs:", dict(dsp["temperature"].attrs))
