# Champlain WRF — Hybrid Cloud-Data Forecast: Lessons Learned

**Project:** Run a WRF (Weather Research and Forecasting) forecast for a Lake Champlain
domain (init `2026-07-15_00`, 3 km parent + 1 km nest) using a **hybrid data approach** —
atmosphere from the [dynamical.org](https://dynamical.org) HRRR `pressure_level` Zarr
(virtual dataset), and soil from HRRR `wrfprs` GRIB2 via HTTP byte-range. Assemble WPS
intermediates from cloud data (no `ungrib`), then run `metgrid` → `real.exe` → `wrf.exe`.

**Result:** ✅ A clean, stable **12-hour forecast** completed end-to-end
(`wrf: SUCCESS COMPLETE WRF`), 13 hourly `wrfout` frames, genuine lateral boundary
conditions, zero CFL/numerical-instability warnings.

---

## The pipeline that worked

```
dynamical.org atmosphere (t0..t12, 13 hourly WPS intermediates)
        +  wrfprs soil via byte-range (t0, replicated to all 13 times)
   → metgrid  (NUM_METGRID_SOIL_LEVELS = 9 at every time)
   → real.exe → wrfinput_d01 (43.9 MB) + wrfbdy_d01 (57.8 MB)
   → mpirun -np 8 ./wrf.exe
   → 13 × wrfout_d01_2026-07-15_HH:00:00
```

Instances: build/orchestration on an agent host; WPS/WRF compiled via **Spack**
(`wrf@4.7.1`, MPICH) on an x86_64 EC2 box.

---

## Bugs & fixes (these WILL recur if the scripts are reused)

### 1. Grid orientation: dynamical is north-up, raw GRIB is south-up
- dynamical.org Zarr has `GeoTransform` dy = −3000 → **row 0 = NORTH**.
- Raw HRRR GRIB2 decoded via `gribberish` has **row 0 = SOUTH**.
- They are exact flips: `np.allclose(DYN, GRIB[::-1])` is `True`.
- **Fix:** the soil decoder flips GRIB to north-up *first*, so both the atmosphere and
  soil scripts share one index window and the shared `emit()` does one final `[::-1]`
  flip to row-0-south for the WPS intermediate format. Keep them aligned.

### 2. WPS intermediate projection code: IPROJ = 3 for Lambert (not 1)
- In the WPS intermediate format, `IPROJ = 1` is **Mercator**, `IPROJ = 3` is
  **Lambert conformal**. Using 1 gave metgrid `ERROR: MAP_INIT Set true latitude 1`.
- **Fix:** `wps_intermediate.py` writes `iproj = 3` for the HRRR Lambert grid.

### 3. metgrid needs a surface-pressure pass (PSFC)
- metgrid fatals `Couldn't find PSFC ... ext_pkg_write_field` without surface fields.
- **Fix:** `build_atmos_intermediate.py` emits a surface pass at the WPS marker level
  `xlvl = 200100.0` (PSFC / SKINTEMP / 2 m T / 2 m RH / 10 m U,V / LANDSEA / SOILHGT).

### 4. `real.exe` namelist tuning
- `p_top_requested` 5000 → **10000** (5000 Pa sat at the data's top edge).
- `e_vert` 45 → **50** ("not enough eta levels to reach p_top").
- `sfcp_to_sfcp = .true.` to reconcile PSFC vs. terrain height.

### 5. Soil must be present at EVERY metgrid time, not just t0
- Noah / RUC LSM checks `num_st_levels_input >= 2` at **every** input time
  (`dyn_em/module_initialize_real.f90`, `CASE (LSMSCHEME, NOAHMPSCHEME)`, ~line 2848).
- Soil-at-t0-only → t1 met_em has `NUM_METGRID_SOIL_LEVELS = 0` → FATAL
  *"Not enough soil temperature data for Noah LSM scheme."*
- **Fix (cheap, standard):** replicate the single t0 SOIL intermediate to every time:
  `cp SOIL:..._00 SOIL:..._HH` for HH = 01..12, then re-run metgrid. Soil barely
  changes over a 12 h window and the LSM evolves it anyway.

### 6. `wrf.exe` is an MPI binary — launch it with mpirun
- The Spack-built `wrf.exe` links MPICH (`libmpi.so.12`). Running bare `./wrf.exe`
  starts a **single rank** — ~8× too slow on an 8-core box.
- **Fix:** `mpirun -np 8 ./wrf.exe` (detached via `at`). ~2 min wallclock per forecast
  hour vs. a serial crawl. Kill-and-relaunch parallel is safe *before* any `wrfout`
  frame is written.

---

## Operational lessons

- **Disk discipline (stream-and-delete).** The agent host had only 38 GB. Staging 13 ×
  117 MB atmosphere intermediates locally filled the disk to 100 % and killed the build
  mid-write. **Fix:** build one intermediate, `scp` it to the WRF box, `rm` the local
  copy immediately — local disk never holds more than one file at a time.
- **Compute where the data lands.** WPS/WRF run on the box; plotting was done by pulling
  a *single* frame to the agent host rather than the full 602 MB output set.
- **`bash` over SSH gotchas.** Parentheses inside `echo` strings and nested-quote
  heredocs break under the SSH shell. Prefer writing a script file to the box, then
  running it.

---

## Files in this directory

| File | Purpose |
|---|---|
| `build_atmos_intermediate.py` | Build a WPS atmosphere intermediate `DYN:<valid>` from dynamical.org HRRR pressure-level Zarr. Takes `OUTPATH [LEAD_HOURS]`; encodes valid time in `HDATE`. |
| `build_soil_intermediate.py` | Build a WPS soil intermediate `SOIL:<valid>` from HRRR `wrfprs` GRIB2 via byte-range (9-level TSOIL/SOILW). |
| `wps_intermediate.py` | Minimal writer for the WPS intermediate binary format (IPROJ=3 Lambert). |
| `test_wps_roundtrip.py` | Round-trip test for the WPS intermediate writer. |
| `inspect_dyn_hrrr.py`, `inspect_prs_group.py` | dynamical.org dataset inspection helpers. |
| `plot_terrain_compare.py` | Compare HRRR vs. WRF 1 km terrain. |

## v2 addendum: high-res NASADEM terrain + reading output from S3

The v2 run swapped the default GMTED2010 (~900 m) terrain for **NASADEM (~30 m)** and
turned on the 1 km nest. Two lessons stood out:

- **Seamless mosaics come from a single regridding call.** A hand-rolled mosaic of raw
  NASADEM/3DEP COGs produced tile-boundary seams and ±900 m block offsets (std 255 m vs
  GMTED). Loading via **`odc.stac.load`** (Microsoft Planetary Computer STAC) mosaics
  **and** regrids all tiles onto one aligned grid in a single call — seams gone, diff vs
  GMTED dropped to std 4.6 m. Aggregate by **block-average** (`.coarsen().mean()`), never
  point-sample, so grid-cell-mean elevation is preserved end to end (peaks survived:
  d02 HGT_M max 1347 m; raw NASADEM resolved Mt. Marcy at 1604 m).
- **`real.exe` reads terrain from `met_em`, not `geo_em`.** After rebuilding `geo_em`
  with new terrain you **must re-run `metgrid`** before `real`, or WRF silently uses the
  old terrain. metgrid here uses `fg_name='DYN','SOIL'` intermediates (not `FILE:`), so a
  terrain-only re-run needs neither raw GRIB nor re-`ungrib`.

### Reading wrfout directly from S3 (no download)

The OpenClaw box has only ~3 GB free, and a full run is ~2.6 GB — too big to stage
locally. wrfout is NetCDF4/HDF5, so open it **in place on S3** with `s3fs` + the
`h5netcdf` xarray backend (`pip install s3fs h5py h5netcdf`):

```python
import s3fs, xarray as xr
fs = s3fs.S3FileSystem(anon=False)
with fs.open("esip-openclaw/champlain-wrf/v2_nasadem/1km/"
             "wrfout_d02_2026-07-15_12:00:00", "rb") as f:
    ds = xr.open_dataset(f, engine="h5netcdf")
```

HDF5 issues many small random range-reads, so the first open of a 156 MB nest frame over
S3 takes ~1–2 min — slow, but **zero** local footprint. This is the preferred analysis
pattern; use `stream_upload_wrfout.sh` (stream-and-delete) only for the box→S3 push.

| File | Purpose |
|---|---|
| `build_nasadem_geog.py`, `query_nasadem.py` | NASADEM terrain via Planetary Computer + odc-stac. |
| `highres_phase2.sh`, `highres_phase3.sh` | geogrid patch; metgrid→real→wrf (2 domains). |
| `compare_terrain_3dep.py` | GMTED-vs-NASADEM terrain diagnostic. |
| `plot_nasadem_fhr12.py`, `plot_wind_compare.py` | fhr12 plots (terrain; wind speed+vectors, S3-direct). |
| `stream_upload_wrfout.sh` | Batched box→S3 stream-and-delete uploader. |

## The verdict

The hybrid approach — **soil from GRIB byte-range + atmosphere from a cloud Zarr virtual
dataset**, assembled directly into WPS intermediates without `ungrib` — produces a
physically sound WRF forecast. The 12 h Champlain run showed smooth, terrain-following
2 m temperature (18–29 °C, a realistic warm July midday), coherent light W/NW 10 m winds
(0–8 m/s), and no numerical artifacts.

---

## v3 addendum: the over-lake wind collapse — a debugging saga (SST fill-value bug)

**Symptom.** Validated d02 (1 km) 10 m wind at the Colchester Reef lake station against
obs for a strong-wind day (2026-07-21). Obs held a steady **12–16 m/s** southerly all
afternoon; WRF produced **~2–6 m/s** — a brutal −6 to −7 m/s bias. HRRR at the same 3 km
resolution nailed obs (bias ~−0.6 m/s). Both our d01 (3 km) and d02 (1 km) collapsed
*together*, ruling out a nesting/downscale problem.

**Root cause (found after four wrong turns): the ingested HRRR `SST` field is garbage
over small inland lakes.** Champlain water cells ranged **−4.3 °C to 21.7 °C in July** —
a fill/masked value bleeding in (~1,150 of 2,516 water cells were < 5 °C). At the station
the lake read a too-cool ~16 °C against ~20.5 °C air → **T2 − TSK = +4.5 °C, a strong
stable surface layer**. With `SST_UPDATE = 1` re-injecting that cool water every hour and
`SF_LAKE_PHYSICS = 0` (no lake model to correct it), the over-lake surface layer stayed
stably stratified, **decoupled from the 15 m/s flow aloft, and the 10 m wind died —
locally, over water only.** The surrounding land blew 15 m/s the whole time.

### The elimination chain (why the obvious suspects were all wrong)

Every "obvious" fix turned out to already match HRRR or already have been tried. That
pattern *was* the clue: if every setting already matches HRRR yet HRRR gets 12 m/s and we
get 3, the difference isn't in the settings — it's in the **data** we feed a shared knob.

- ❌ **Not the boundary data.** `real.exe` read `num_metgrid_levels = 40` (39 pressure +
  1 surface) cleanly; `wrfbdy_d01` carried HRRR's 1000 hPa wind (11.8 m/s). No
  vinterp/truncation/extrapolation warnings.
- ❌ **Not a metgrid off-by-one.** 40 = 39 + 1, reconciled in both `cycle.log` and
  `rsl.error.0000`.
- ❌ **Not the PBL / surface-layer scheme.** MYJ (`bl_pbl=2`) *and* MYNN (`bl_pbl=5`,
  matching HRRR) both collapsed the wind. Confirmed from physics attrs baked into old
  `wrfout` NetCDF headers (`:BL_PBL_PHYSICS`, `:SF_SFCLAY_PHYSICS`).
- ❌ **Not the vinterp knobs.** `FORCE_SFC_IN_VINTERP = 1`, `ZAP_CLOSE_LEVELS = 500`,
  `LOWEST_LEV_FROM_SFC = .false.` — we already use HRRR's *exact* values (source:
  `rapidrefresh.noaa.gov/hrrr/wrf.nl.txt`).
- ✅ **The lake surface temperature.** Confirmed by reading `SST`/`TSK`/`T2`/`LAKE_DEPTH`
  directly from `wrfinput_d02` at the station cell.

### The diagnostic that cracked it

Don't just sample the station cell — **compare it to the domain-max at every hour.** The
station cell (and its 7×7 neighborhood) sat dead at 2–6 m/s while `spd10.max()` over the
domain was 13–20 m/s *every hour*. A localized dead patch while the domain blows hard is
**not** a physics-scheme problem (that would kill wind everywhere) — it points straight at
the **surface at that location**. Reading `XLAND`/`LU_INDEX`/`HGT` showed the patch is
water (XLAND=2, LU=17, 28 m elevation = lake surface), correctly located 0.6 km from the
station. So: right place, water surface, dead wind → **lake surface state**, i.e. SST.

### The fix (mechanism test) — SST override

Override `SST`/`TSK` over all lake cells to a realistic July value and re-run:

- **Target temperature anchor:** USGS 04294500 Lake Champlain at Burlington read
  **22.7 °C at an 88 ft sensor** on 2026-07-21 → surface ~23–24 °C. Patched to **23.5 °C
  (296.65 K)**.
- **Patch every file the run reads, every timeslice:** `SST` + `TSK` in `wrfinput_d01`
  *and* `wrfinput_d02`, **and all 13 hourly `SST` slices in `wrflowinp_d01/d02`.**
  Because `SST_UPDATE = 1`, patching only `wrfinput` is not enough — the hourly
  `wrflowinp` update would overwrite the fix at t+1. This is the easy trap.
- **Verify the stability flips** before launching: station `T2 − TSK` went from **+4.5 °C
  (stable)** to **−3.0 °C (unstable/coupled)** — the physical precondition for the 15 m/s
  aloft to mix down.

### Operational gotchas hit during this arc

- **`wrf.exe` runs from `~/wrfrun`, not the per-cycle `~/cycles/<cycle>/run/` dir.** The
  launcher stages inputs into `~/wrfrun` first. Patching files in the cycle run dir has
  **zero effect** unless you also stage them into `~/wrfrun`. Worse: `~/wrfrun` can hold a
  **stale namelist from a previous cycle** (found it still set to `start_day=15` when
  testing a July 21 cycle). Always re-stage inputs **and** the correct `namelist.input`,
  and back up the prior state first.
- **wrfout variable list is stripped by `iofields`.** The uploaded `wrfout` frames have
  no 3D `U`/`V`/`PH` — you cannot read a vertical wind profile from them. Surface
  diagnostics `U10E`/`V10E`/`TKE_PBL` survive; full static/surface fields
  (`XLAND`/`LU_INDEX`/`ZNT`/`SST`/`LAKE_DEPTH`) live in `wrfinput`/`geo_em`, not the
  stripped output.
- **`s3fs`/`aiobotocore` version mismatch** on the analysis host makes `fs.ls()` throw.
  Sidestep by pulling frames with the **AWS CLI** to a temp dir and reading locally with
  `netCDF4` — don't fight the async stack.
- **Read physics from the source of truth.** The resolved physics for a `physics_suite`
  run shows as `-1` in the *input* namelist but is baked into `namelist.output`
  (uppercase keys) and into each `wrfout`'s NetCDF global attributes. Use those, not the
  input namelist, to know what actually ran.

### The productionized fix (the "right" version)

The SST override is a mechanism test. The durable fix is to stop feeding HRRR's broken
inland-lake SST altogether:

1. **Turn on the CLM lake model** (`sf_lake_physics = 1`) with a **correct
   `LAKE_DEPTH`** so the lake temperature evolves physically instead of being force-fed
   garbage SST. (`LAKE_DEPTH = 0` at the station + lake model off is why the depth-
   injection work — `inject_lakedepth.py`, `d02_lakedepth_optB_full.npy`,
   `write_real_depth.py` — never took effect; it was never wired into the live namelist.)
2. Or, if staying with `SST_UPDATE`, **clean the SST field at ingest** — mask HRRR's
   fill/garbage over inland water and substitute a real lake-surface analysis or
   climatology before building the metgrid intermediates.

### Meta-lesson

When a bias is **spatially localized** (one lake, one basin) rather than domain-wide,
stop tuning global physics/vinterp knobs and **interrogate the surface state at that
location** — land-use, mask, roughness, and especially water-surface temperature. And
check the box's own history: two prior experiments (`mynn_nowind_out`,
`baseline_myj_out`) already proved the PBL scheme wasn't it, which would have saved a
2.5 h re-run had they been read first.
