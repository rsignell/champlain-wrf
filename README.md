# Champlain WRF — Hybrid Cloud-Data Forecast

A **WRF** (Weather Research and Forecasting) forecast for a **Lake Champlain** domain,
built from a **hybrid cloud-data pipeline**:

- **Atmosphere** — [dynamical.org](https://dynamical.org) HRRR `pressure_level` Zarr
  (virtual dataset), read directly, hourly `t0..t12`.
- **Soil** — HRRR `wrfprs` GRIB2 via HTTP **byte-range** (9-level TSOIL/SOILW at `t0`,
  replicated to all times for the land-surface model).

WPS intermediates are assembled **directly from cloud data** — no `ungrib`, no local
GRIB downloads — then fed to `metgrid` → `real.exe` → `wrf.exe`.

## Result

✅ A clean, numerically stable **12-hour forecast** (`wrf: SUCCESS COMPLETE WRF`), 13
hourly `wrfout` frames, genuine lateral boundary conditions, zero CFL warnings.

- **Init:** `2026-07-15_00:00 UTC`  ·  **Length:** 12 h (hourly output)
- **Domain run:** `d01`, Lambert conformal, **dx = dy = 3 km**, 160 × 190
  (a 1 km nest `d02`, 3:1 ratio, is configured in the geometry but was **not** run —
  see *Resolution* below).

### fhr12 sanity plot

![2m temperature + 10m wind, valid 2026-07-15 12Z](champlain_wrf_fhr12.png)

2 m temperature 18–29 °C (realistic warm July midday), coherent light W/NW 10 m winds
(0–8 m/s), terrain-following gradients over the Adirondacks and Green Mountains, no
numerical artifacts.

## Resolution note

The **run we completed is 3 km** (parent domain `d01`). The namelist configures a 1 km
nest (`d02`, `parent_grid_ratio = 3`) and `geo_em.d02.nc` exists, but the forecast was
executed single-domain (`max_dom = 1`) to validate the full hybrid pipeline end-to-end.
A true **1 km** forecast means `max_dom = 2` and re-running `real.exe` + `wrf.exe` with
the nest active — a straightforward follow-up.

## Output data

The 13 `wrfout_d01` frames (~602 MB total) are on S3:

```
s3://esip-openclaw/champlain-wrf/wrfout_d01_2026-07-15_HH:00:00   (HH = 00..12)
```

## Pipeline

```
dynamical.org atmosphere (t0..t12, 13 hourly WPS intermediates)
        +  wrfprs soil via byte-range (t0, replicated to all 13 times)
   → metgrid  (NUM_METGRID_SOIL_LEVELS = 9 at every time)
   → real.exe → wrfinput_d01 (43.9 MB) + wrfbdy_d01 (57.8 MB)
   → mpirun -np 8 ./wrf.exe
   → 13 × wrfout_d01_2026-07-15_HH:00:00
```

WRF `4.7.1`, built via **Spack** (MPICH) on an x86_64 EC2 box.

## Files

| File | Purpose |
|---|---|
| `build_atmos_intermediate.py` | Build a WPS atmosphere intermediate `DYN:<valid>` from the dynamical.org HRRR pressure-level Zarr. Args: `OUTPATH [LEAD_HOURS]`. |
| `build_soil_intermediate.py` | Build a WPS soil intermediate `SOIL:<valid>` from HRRR `wrfprs` GRIB2 via byte-range. |
| `wps_intermediate.py` | Minimal WPS intermediate binary-format writer (IPROJ=3 Lambert). |
| `test_wps_roundtrip.py` | Round-trip test for the WPS intermediate writer. |
| `inspect_dyn_hrrr.py`, `inspect_prs_group.py` | dynamical.org dataset inspection helpers. |
| `plot_terrain_compare.py`, `plot_champlain.py` | Terrain comparison + forecast-frame plotting. |
| `LESSONS_LEARNED.md` | Full writeup: pipeline, 6 bugs+fixes, operational lessons. |

See **[LESSONS_LEARNED.md](LESSONS_LEARNED.md)** for the detailed bug/fix log (grid
orientation, IPROJ=3, PSFC pass, soil-at-every-time for the LSM, mpirun launch, and
stream-and-delete disk discipline).

## Reproducing

Geometry files (`geo_em.d01.nc`, `geo_em.d02.nc`) are produced by WPS `geogrid` and are
not committed here (regenerable). WRF/WPS are built with Spack (`wrf@4.7.1`).
