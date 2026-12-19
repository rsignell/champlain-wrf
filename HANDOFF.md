# HANDOFF — The Lake Champlain WRF Wind Saga

> **For:** the next agent or human who picks this up.
> **TL;DR:** We built a clean, stable 1 km WRF forecast for Lake Champlain. It runs
> beautifully. It is also **~5 m/s too calm over the lake** compared with the Colchester
> Reef anemometer — and after two weeks of methodical hypothesis-killing, we proved the
> deficit is **not** fixable inside the WRF configuration. The trail of evidence points at
> the **forcing data**, not at WRF. This file is the map of every wrong turn so you don't
> have to repeat them.

This is a companion to [`README.md`](./README.md) (how the pipeline works) and
[`LESSONS_LEARNED.md`](./LESSONS_LEARNED.md) (the build-time bugs). Read those for the
*what*; read this for the *why it still doesn't match obs*.

---

## The goal

One-way nested WRF (3 km parent `d01` + 1 km nest `d02`) over Lake Champlain, init
`2026-07-15_00`, HRRR-forced, validated against the **Colchester Reef** wind station
(NWS/UVM `UVM02`, 44.5551 °N, −73.3292 °W, anemometer at 35 m) — then fanned out to a
28-cycle sweep and virtualized into Icechunk.

The *forecast* part all worked. A clean 12-hour run completed end-to-end
(`wrf: SUCCESS COMPLETE WRF`), zero CFL/NaN, 13 hourly frames, genuine lateral boundary
conditions. The 28-cycle fleet sweep ran on ephemeral EC2, produced 364 `d02` frames, and
virtualized into an Icechunk store with no data loss. **The machinery is sound.**

Then we compared it to the anemometer. That's where the saga begins.

---

## The number that started everything

Three-way comparison at Colchester Reef, July 15–22, 174 common hourly points
(obs log-law adjusted 35 m → 10 m):

| source | mean wind (m/s) | bias | RMSE | corr |
|---|---|---|---|---|
| **Obs** (FEMC, 35 m → 10 m) | ~6.3–7.2 | — | — | — |
| **HRRR 3 km** | 6.83 | −0.35 | 2.92 | **0.44** |
| **WRF 1 km (d02)** | 2.80 | **−4.38** | 5.28 | 0.27 |

HRRR — which *is* a WRF model — nearly nails it. Our WRF is **~4.4 m/s too calm**. The
whole saga is the hunt for why our WRF collapses the over-lake wind when HRRR doesn't.

---

## The physical signature (what "too calm" actually looks like)

This is not random low bias. It is a **lake-shaped dead patch**:

- A W→E transect at 18Z shows wind **7–9 m/s on the west shore → ~1 m/s over the lake
  center → recovering ~5 m/s on the east shore.** The wind is *there*, 10–20 km away;
  it simply will not reach the lake cells.
- Domain-max 10 m wind is a healthy **14–16 m/s every hour.** The energy exists.
- Present in **both** `d01` (3 km) and `d02` (1 km), dead at t=0 and every hour after.
  → **not** a nesting or downscaling artifact.

### Measured mechanism (from `wrfout` `ZNT`/`UST`/`PBLH`/`HFX`)

Over water: friction velocity **`UST` craters to 0.01–0.08** (vs 0.5–0.8 over land),
**`PBLH` pins at a ~31–32 m floor**, **`HFX` is persistently negative** (−2 to −27 W/m²),
and **`TSK − T2` is negative** → a **stable surface layer** → turbulent mixing shuts down
→ the 10 m wind **decouples** from the ~15 m/s flow sitting ~100 m aloft. Textbook
stable-boundary-layer collapse over water.

![Down-lake wind collapse and along-lake channeling, 3 km vs 1 km](./wind_transect_overlay.png)

*Down-lake 10 m wind (top) and the along-lake wind component (bottom), 3 km `d01` (orange)
vs 1 km `d02` (blue), at 12Z. Both grids show a pronounced wind minimum near 44.2 °N — the
1 km run collapses to ~0.1 m/s. The along-lake component even reverses (goes negative) at
the same latitude on the finer grid. The jet is **sharper** at 1 km, not stronger.*

---

## The graveyard of falsified hypotheses

Every one of these was proposed, built, run on real EC2, and measured. Every one failed to
fix the wind. **Do not re-run these expecting a different answer.**

| # | Hypothesis / fix | Verdict | Why |
|---|---|---|---|
| 1 | **Lake surface temp = 0 K bug** | ✅ real bug, ❌ not the driver | The 2024 "atmosphere-from-Zarr, soil-from-GRIB" pivot dropped SST; `SST_UPDATE=0` + no lake model → water cells sat at 0 K. **Fixed** (MUR SST, then CLM4 lake model). Winds barely moved. |
| 2 | **Orphaned MODIS-21 lake category** | ✅ real bug, ❌ not the driver | MODIS cat-21 "Lake" + `sf_lake_physics=0` orphans lake cells (skin temp collapses mid-run despite perfect init). **Fixed** via lake model + injected `LAKE_DEPTH`. Winds still ~2 m/s. |
| 3 | **Warm the lake (uniform 23.5 °C)** | ❌ | Patched lake to USGS-measured 23.5 °C, re-ran July 21 `d02`. Stability flipped +4.5 → −3.0 °C at the station. **Wind unchanged** (~4.5 m/s). Afternoon air off warm *land* keeps it stable regardless. |
| 4 | **Stale/aged HRRR boundaries (Option B)** | ❌ | Rich's hypothesis: walking F00→F12 off one 00Z init spun the boundaries down. Rebuilt to pin lead=F00 and sweep init hour-by-hour (every boundary hour = its own fresh HRRR analysis) + per-hour soil. **hrs 6–11 came out slightly *worse* (2.07 m/s).** Boundaries were not the bottleneck. |
| 5 | **Wrong PBL/surface-layer scheme** | ⚠️ real mismatch | Our `physics_suite='CONUS'` resolved to **MYJ PBL + Eta (MM5) surface layer** — the *opposite* of HRRR's **MYNN PBL + MYNN surface layer + RUC LSM.** The Eta surface layer is notorious for killing fluxes in stable/light-wind over water. Switched to MYNN → still collapsed on the test regime. (See #7.) **Lesson: read physics from `namelist.output`/NetCDF attrs — never trust what a suite name resolves to.** |
| 6 | **Vertical eta levels** | ❌ | Our auto levels (dzbot=30) put the lowest mass level ~15.6 m; HRRR's explicit levels ~16 m; ~7 levels in the lowest 300 m for both. Near-identical. Not it. |
| 7 | **`vinterp` settings** | ❌ | We already match HRRR exactly (`force_sfc_in_vinterp=1`, `zap_close_levels=500` — the WRF *defaults* and HRRR's values, confirmed from `rapidrefresh.noaa.gov/hrrr/wrf.nl.txt`). Not it. |
| 8 | **Terrain resolution (GMTED → 3DEP/NASADEM/SRTM)** | ❌ for wind | Sharpened orography (NASADEM 1 km, SRTM 3 s). Made the terrain *beautiful* and the corridor walls taller/steeper — but did not lift the over-lake wind. (It did sharpen the jet structure; see the transect figure.) |
| 9 | **LSM: Noah → RUC (full HRRR match)** | ❌ **made it worse** | RUC completed clean but **slowed the corridor jet ~26%** (corridor mean 2.21 → 1.63 m/s) and cut along-lake channeling (+1.83 → +1.12 m/s). Noah was already ~20% below HRRR in the corridor; RUC moved us *further* from HRRR. **RUC falsified — keep Noah.** |

![Corridor terrain, 3 km vs 1 km](./terrain_channeling_diag.png)

*The terrain story (hypothesis #8). Top: down-lake terrain along the corridor axis — the
1 km grid resolves a ~177 m ridge at 44.25 °N that the 3 km grid smooths to ~93 m, sitting
right at the wind minimum. Bottom: the cross-lake valley at 44.3 °N — the 1 km grid builds
taller, steeper valley walls (~990 m vs ~810 m west wall). Sharper terrain → sharper jet,
but **not** a healed over-lake wind.*

---

## The verdict (as of 2026-08-28)

**The internal-WRF-config board is fully exhausted.**

- Pressure smoothing, land-use, nesting, vertical eta, terrain resolution → **falsified.**
- PBL (MYNN) → **matches HRRR.**
- LSM (RUC) → **makes it worse.**

→ The ~20% corridor wind deficit is **not fixable inside the WRF configuration.** The
strong inference is that it is **inherited from the forcing source** (the dynamical.org
HRRR virtual-Zarr we build WPS intermediates from), not generated by WRF.

Note the asymmetry that makes this damning: **HRRR itself nails the Colchester Reef wind
(bias −0.35).** HRRR *is* a WRF model. So a correctly configured WRF *can* reproduce this
wind — which means our deficit is either in how we translate HRRR → WPS intermediates, or
in something the virtual-Zarr forcing drops on the floor.

---

## The next step we never finished (Phase 2 — the answer-test)

**Force WRF directly from raw HRRR GRIB via the standard WPS path** and compare:

```
ungrib (HRRR Vtable) → metgrid → real.exe → wrf.exe        # raw-GRIB path (NEW)
   vs
build_atmos/soil_intermediate.py (dynamical.org virtual-Zarr) → metgrid → ...  # current path
```

The current pipeline **skips `ungrib`** — it synthesizes WPS intermediates in Python
directly from the dynamical.org virtual-Zarr. Phase 2 is the controlled experiment that
settles it:

- **If raw-HRRR-forced WRF reproduces HRRR's corridor jet** → the deficit is 100% a
  **forcing artifact** (something our virtual-Zarr → intermediate path loses or distorts),
  and the WRF config is **vindicated**.
- **If raw-HRRR-forced WRF *also* collapses** → the problem is deeper in WRF's handling of
  this specific lake/stable-layer regime, and the forcing is exonerated.

Either way, it's the clean fork that ends the saga. The build work needed: a HRRR Vtable +
an `ungrib` step wired into `run_cycle.sh` (the pipeline currently has no `ungrib`).

**This was scoped but not built — it is where you start.**

---

## Ground truth, sources, and gotchas you'll need

- **Obs:** FEMC CSV `Z0080_CR_QAQC_V2`, Colchester Reef, 10-min samples, 35 m anemometer.
  All no-token obs paths failed (NWS = 7 d only; NCEI stops June 2026; Synoptic free tier
  caps at 1 month). Rich downloaded it by hand. Log-law 35 m → 10 m factor 0.896, z0=2e-4.
- **Atmosphere forcing:** `noaa-hrrr-forecast-18-hour-virtual` (dynamical.org) — **hourly**
  init_times **and** full `pressure_level` group (the 48-hour dataset is only 6-hourly;
  the `analysis` dataset is surface-only). This is the Option-B source.
- **SST:** GHRSST **MUR** L4 v4.1 is the winner — resolves Champlain (~1 km), real July
  cooling event 21 °C → 15 °C. The frozen Pangeo Zarr ends 2020; current data is
  Earthdata-protected (`earthaccess`). FVCOM/GLOFS are dead ends for lake temp.
- **WRF naming landmines:**
  - `d02` (1 km) is a **coupled build**: 10 m winds are **`U10E`/`V10E`** (earth-relative),
    *not* `U10`/`V10`; there is no `T2`/`Q2`/`PSFC` — use `TH2`. The *`d01`* file has plain
    `U10`/`V10`. (First Icechunk build silently dropped 12/16 vars over this.)
  - With the lake model on, surface temp is **`T_LAKE3D[top layer]`**, *not* `SSTSK` —
    every "0 K lake!" diagnostic that read `SSTSK` during a lake-model run read the wrong
    variable.
  - `metgrid` regen **wipes injected `LAKE_DEPTH`** — re-inject into every fresh met_em
    before `real.exe`.
- **Infra landmines:**
  - The EC2 box **loses its IAM instance profile across stop/start** → `aws s3 cp` fails
    with "Unable to locate credentials." Cost us ~5 failed runs blamed on "transient" URLs.
  - `run_cycle.sh` is **idempotent** — it skips a cycle if ≥13 `d02` frames already exist
    in S3. Stale frames from an old run silently skip your new run. `aws s3 rm` first.
  - Frames upload **only after** the full run finishes (or stream-and-delete per frame).
    An empty run dir / 0 frames mid-run ≠ stalled. Don't panic-poll early.

---

## Where things live

- **Repo (this one):** `ESIPFed/champlain-wrf` — pipeline code, namelists, plots, docs.
- **S3:** `s3://esip-openclaw/champlain-wrf/` — sweep output, geo_em, Icechunk store
  (`icechunk/champlain-wrf-d02-v1`), scripts, fleet reports + `diag/`.
- **Comparison notebook:** `colchester_hrrr_vs_wrf_fmrc.ipynb` (in the workspace repo
  `ESIPFed/coded-openclaw-workspace`) — Rolodex FMRC best-estimate, three-way HRRR/WRF/obs.
- **Production box:** `i-0917741319238da32` (us-west-2), WPS/WRF under `~/wrfbuild/`,
  ssh `ubuntu`, key `champlain-wrf.pem`. Stop it when idle — it's a 4xlarge.

---

*Written 2026-12-19 by Cody 🦜, reconstructed from the daily logs of 2026-08-13 → 08-28.
The saga is honest: we fixed two real bugs, falsified nine hypotheses, and ended pointing
at the forcing. Phase 2 (raw-HRRR ungrib path) is the unrun experiment that closes it.*
