# Champlain WRF — Hybrid Cloud-Data Forecast

A **WRF** (Weather Research and Forecasting) forecast for a **Lake Champlain** domain,
built from a **hybrid cloud-data pipeline**:

- **Atmosphere** — [dynamical.org](https://dynamical.org) HRRR `pressure_level` Zarr
  (virtual dataset), read directly, hourly `t0..t12`.
- **Soil** — HRRR `wrfprs` GRIB2 via HTTP **byte-range** (9-level TSOIL/SOILW at `t0`,
  replicated to all times for the land-surface model).

WPS intermediates are assembled **directly from cloud data** — no `ungrib`, no local
GRIB downloads — then fed to `metgrid` → `real.exe` → `wrf.exe`.

## Status (December 2026): input bugs fixed, earlier results superseded

**Do not use the July 15 results or the over-lake wind conclusions below as evidence
about WRF.** `wps_intermediate.py` had three bugs, so WRF never saw the real HRRR fields:

| Bug | Effect | Fix |
|---|---|---|
| Each slab was transposed | WPS read scrambled values | Write the `(ny, nx)` array as is |
| `DX`/`DY` written in meters; WPS expects km | The whole domain fell inside one HRRR cell, so start fields were nearly uniform | Divide by 1000 |
| Wind flag inverted | HRRR winds were not rotated from its grid to WRF's, a 15° direction error here | Flag the winds as grid-relative |

The old round-trip test missed all three. It now reads the file the way WPS does. With the
fixes, the start-time `met_em` input matches standard `ungrib` output from the raw HRRR
GRIB (RMS wind difference 0.0002 m/s).

The bad input was confirmed in both July 15 runs and the July 21 18Z run. The other sweep
runs used the same writer but have not been checked. The "falsified hypotheses" and the
"forcing source" verdict in [HANDOFF.md](HANDOFF.md) and
[LESSONS_LEARNED.md](LESSONS_LEARNED.md) were reached with this input and need retesting.

### Results with corrected input

Mean absolute error in hourly 10 m wind speed (m/s):

| Case | Site | WRF 1 km | WRF 3 km | HRRR |
|---|---|---|---|---|
| July 21 18Z, 13 hours | Colchester Reef | 2.1 | 2.0 | 1.3 |
| July 22 12Z, 14:00-23:00 UTC | Colchester Reef | 2.3 | 2.7 | 4.8 |
| July 22 12Z, 14:00-23:00 UTC | Buoy 45178 | 1.3 | 2.3 | 4.3 |
| July 22 12Z, 14:00-23:00 UTC | Buoy 45221 | 2.3 | 2.3 | 4.0 |

![July 22 wind speed at three lake sites](wind_speed_2026-07-22_12Z.png)

- **July 21:** the over-lake wind collapse is gone, but HRRR was already good and WRF did worse.
- **July 22:** HRRR was far too weak and WRF was much closer. All WRF input came from the
  HRRR 12Z forecast, so this is a forecast test. Direction did not improve.
- Most of the July 22 gain is already there at 3 km. Whether it comes from the corrected
  lake temperature or the rest of the WRF setup has not been separated.
- The two runs differ in setup: July 21 used two-way nesting and the uncorrected satellite lake
  temperature. July 22 used one-way nesting (`feedback = 0`) and the corrected lake.
- This is two cases, and July 22 was picked because HRRR did badly.
- Buoy winds are scaled from 1 m to 10 m by 1.27 and reef winds from 35 m by 0.896, assuming a log profile.

### Before you run or score anything

- **Lake temperature.** The MUR satellite field was 4-7 °C too cold on Lake Champlain in July
  2026, and its -1.8 °C land fill leaks into shoreline cells. The July 22 run filled land from the
  nearest water and added 5.7 °C to match four lake sensors.
  See [Correcting the lake temperature](#correcting-the-lake-temperature).
- **Station time.** The FEMC Colchester Reef file is in local clock time, not UTC: add 4 hours in
  summer. Scores in HANDOFF.md read it as UTC, so they are wrong.
- **Station direction.** The 2026 reef directions look about 20° off. Use buoys 45178 and 45221.
- **Run time.** A 12-hour, two-domain forecast takes about 3.9 hours on a `c7i.4xlarge`.

Corrected output is under `s3://esip-openclaw/champlain-wrf/`, in `v4_fixed_forcing/` (July 21)
and `v5_lake_fix/` (July 22).

## Correcting the lake temperature

`fix_lake_sst.py` corrects a WPS `SST:<time>` file before `metgrid` reads it. It fills land
from the nearest water, adds an offset to Lake Champlain only, and writes the same field for
every hour of the run. For July 22:

```bash
python fix_lake_sst.py SST:2026-07-22_12 sst/ --start 2026-07-22_12 --hours 12
```

The offset comes from four sensors. For each one, the script downloads the 24 hours of water
temperatures before `--start` and subtracts the satellite value at the nearest lake cell. The
offset is the average of those gaps. For July 22 it is 5.7 °C:

| Sensor | Measured (°C) | Satellite (°C) | Gap |
|---|---|---|---|
| USGS 04295000, Rouses Point | 21.32 | 14.47 | 6.85 |
| USGS 04294500, Burlington | 21.73 | 15.29 | 6.44 |
| NDBC 45178, off Valcour Island | 19.67 | 15.18 | 4.49 |
| NDBC 45221, north lake | 19.90 | 14.87 | 5.03 |

Then link the output files into the `metgrid` folder and add `'SST'` to `fg_name` in
`namelist.wps`. In `namelist.input`, set `sst_update = 1`,
`auxinput4_inname = "wrflowinp_d<domain>"` and `auxinput4_interval_m = 60, 60`. The
namelists in this repo are from July 15 and do not have these settings.

- **At least three sensors must be reporting**, or the script stops. The buoys come out for the
  winter, so in those months set the number yourself with `--offset`.
- **One offset does not fit the whole lake.** On July 22 the four sites were still off by about
  1 °C (RMS) afterwards. No sensor checks the southern lake.
- **The July 22 run set 5.7 by hand**, from readings taken during the forecast. The 24 hours
  before the start give the same number.
- **The code that builds the `SST:<time>` files from MUR is not in this repo.**

## Original result (July 15, made with the faulty input)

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

## v2 — 1 km nest with high-resolution NASADEM terrain (terrain is valid, winds used the faulty input)

The original run (above) was 3 km single-domain. **v2 activates the 1 km nest (`d02`,
`max_dom = 2`) and replaces the default GMTED2010 (~900 m) terrain with high-resolution
NASADEM (~30 m).**

### Terrain source & method

- **NASADEM** (void-filled SRTM, EGM96 geoid, 1 arc-sec ≈ 30 m) via the **Microsoft
  Planetary Computer** STAC API, read with **`odc-stac`**.
- Key insight: `odc.stac.load` mosaics **and** regrids all 20 source tiles onto **one
  aligned grid in a single call** — eliminating the tile-boundary seams and per-tile
  block offsets that plagued a hand-rolled mosaic of raw COGs.
- **Block-averaging, not point-sampling:** the ~30 m field is block-mean-reduced
  (`.coarsen(3).mean()`) to ~90 m, then geogrid's `average_gcell` block-averages that to
  the 1 km nest cells. Grid-cell-mean elevation end to end — the physically correct
  aggregation for a mesoscale model.
- The WPS geogrid binary tile + `index` are written **by hand** (big-endian int16,
  S→N/W→E) — no `convert_geotiff`/GDAL CLI.

### Terrain verification (d02, 1 km nest)

| Terrain source | max (m) | mean (m) | std (m) | vs GMTED |
|---|---|---|---|---|
| GMTED2010 900 m (default) | 1344 | 361.6 | 205.5 | — |
| **NASADEM ~30 m (block-avg)** | **1347** | 360.2 | 205.8 | mean −1.4, **std 4.6** |

The NASADEM nest matches GMTED's statistical envelope (Adirondack peaks preserved —
raw NASADEM resolves Mt. Marcy at 1604 m) while adding fine drainage detail
(ruggedness ×1.03). The tiny −1.4 m mean bias is EGM96 resampling, **not** a datum
error. Crucially the field is **seamless** — no degree-line seams, no checkerboard
offsets, no voids (verified vs the buggy hand-mosaic which had std 255 m / ±900 m spikes).

![GMTED vs NASADEM d02 terrain](terrain_gmted_vs_nasadem.png)

### v2 result

✅ Clean 12-hour **2-domain** forecast (`wrf: SUCCESS COMPLETE WRF`), 13 hourly frames
per domain, zero CFL warnings. `real.exe` was fed re-run **`metgrid`** output so the new
terrain propagates through `met_em` (real reads terrain from `met_em`, **not** `geo_em`
directly — a subtle but critical step).

![fhr12 3km vs 1km NASADEM nest](champlain_wrf_nasadem_3km_vs_1km_fhr12.png)

### v2 output data

```
s3://esip-openclaw/champlain-wrf/v2_nasadem/wrfout_d01_2026-07-15_HH:00:00       (3 km, HH=00..12)
s3://esip-openclaw/champlain-wrf/v2_nasadem/1km/wrfout_d02_2026-07-15_HH:00:00   (1 km, HH=00..12)
```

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
| `test_wps_roundtrip.py` | Test that reads the writer's output the way WPS does. |
| `fix_lake_sst.py` | Correct the lake temperature in a WPS `SST:<time>` file: shoreline fix, lake offset, held for the whole run. |
| `lake_sensors.py` | Work out the lake offset from USGS and NDBC water temperatures. |
| `champlain_sst_masks.npz` | Land and Lake Champlain masks used by `fix_lake_sst.py`. |
| `make_lake_masks.py` | Rebuild the masks if the SST grid or WRF domains change. |
| `test_fix_lake_sst.py` | Test for the lake temperature correction. |
| `inspect_dyn_hrrr.py`, `inspect_prs_group.py` | dynamical.org dataset inspection helpers. |
| `plot_terrain_compare.py`, `plot_champlain.py` | Terrain comparison + forecast-frame plotting. |
| `build_nasadem_geog.py` | **v2:** build a seamless WPS geogrid topo dataset from NASADEM via Planetary Computer + `odc-stac` (single-grid mosaic, block-average). |
| `query_nasadem.py` | List NASADEM STAC items covering the domain bbox. |
| `highres_phase2.sh` | **v2:** patch `GEOGRID.TBL` + `geog_data_res`, run `geogrid`, verify d02 terrain. |
| `highres_phase3.sh` | **v2:** re-run `metgrid` (new geo_em) → `real.exe` → `wrf.exe` (12 h, 2 domains), verify HGT propagation. |
| `compare_terrain_3dep.py` | **v2:** GMTED-vs-new terrain stats + seam/ruggedness diagnostic plot. |
| `plot_nasadem_fhr12.py` | **v2:** fhr12 3 km vs 1 km NASADEM-nest 10 m wind + terrain plot. |
| `plot_wind_compare.py` | **v2:** fhr12 3 km vs 1 km side-by-side — 10 m wind **speed (color) + vectors (quiver)**. Reads wrfout **directly from S3** via `s3fs` + `h5netcdf`/xarray (no local download). |
| `stream_upload_wrfout.sh` | **v2:** stream wrfout box→S3 in batches (stream-and-delete for a cramped local disk). |
| `LESSONS_LEARNED.md` | Full writeup: pipeline, bugs+fixes, operational lessons. |

See **[LESSONS_LEARNED.md](LESSONS_LEARNED.md)** for the detailed bug/fix log (grid
orientation, IPROJ=3, PSFC pass, soil-at-every-time for the LSM, mpirun launch, and
stream-and-delete disk discipline).

## Reproducing

Geometry files (`geo_em.d01.nc`, `geo_em.d02.nc`) are produced by WPS `geogrid` and are
not committed here (regenerable). WRF/WPS are built with Spack (`wrf@4.7.1`).

### End-to-end recipe (v2, 1 km NASADEM nest)

On an x86_64 EC2 box with WRF/WPS `4.7.1` (Spack, MPICH) and a Python env with
`odc-stac pystac-client planetary-computer rioxarray xarray netCDF4`:

```bash
# 1. Build the high-res terrain geogrid dataset from NASADEM (seamless, block-averaged)
#    -> writes ~/geog/WPS_GEOG/topo_nasadem_90m/{<tile>,index}
python build_nasadem_geog.py            # see query_nasadem.py to list STAC items first

# 2. Point geogrid at it, run geogrid, verify d02 terrain (expect HGT_M max ~1347 m)
bash highres_phase2.sh                  # patches GEOGRID.TBL topo + geog_data_res='nasadem_90m'

# 3. IMPORTANT: real.exe reads terrain from met_em, NOT geo_em. Re-run metgrid with the
#    new geo_em, then real -> wrf (12 h, max_dom=2). Verifies HGT propagates geo_em ->
#    met_em -> wrfinput (all should read max ~1347 m).
bash highres_phase3.sh                  # metgrid -> real.exe -> mpirun -np 8 ./wrf.exe
```

Key namelist settings for the 1 km run: `max_dom = 2`, `e_we = 160,232`,
`e_sn = 190,289`, `parent_grid_ratio = 1,3`, `run_hours = 12`.
metgrid uses `fg_name = 'DYN','SOIL'` intermediates (13 each) — **not** `FILE:` — so the
raw HRRR GRIB is **not** needed for a terrain-only re-run.

### Uploading output to S3

The **local OpenClaw box has ~3 GB free**; a full 12 h × 2-domain run is ~2.6 GB, so do
**not** stage it all locally. Two working patterns:

```bash
# a) push results straight off the compute box, stream-and-delete one frame at a time
bash stream_upload_wrfout.sh            # scp one wrfout -> aws s3 cp -> rm -> repeat
```

Output layout on S3:

```
s3://esip-openclaw/champlain-wrf/v2_nasadem/wrfout_d01_2026-07-15_HH:00:00       # 3 km, HH=00..12
s3://esip-openclaw/champlain-wrf/v2_nasadem/1km/wrfout_d02_2026-07-15_HH:00:00   # 1 km, HH=00..12
```

### Reading / plotting output directly from S3 (no download)

wrfout is NetCDF4/HDF5, so it can be opened **in place on S3** with `s3fs` + the
`h5netcdf` xarray backend — the reproducible way to analyze results without ever
filling the local disk (see `plot_wind_compare.py`):

```python
import s3fs, xarray as xr
fs = s3fs.S3FileSystem(anon=False)
with fs.open("esip-openclaw/champlain-wrf/v2_nasadem/1km/"
             "wrfout_d02_2026-07-15_12:00:00", "rb") as f:
    ds = xr.open_dataset(f, engine="h5netcdf")   # needs: pip install s3fs h5py h5netcdf
    spd = (ds.U10**2 + ds.V10**2)**0.5
```

HDF5 does many small random range-reads, so a first open over S3 takes ~1–2 min per
156 MB nest frame — slow but zero local footprint.
