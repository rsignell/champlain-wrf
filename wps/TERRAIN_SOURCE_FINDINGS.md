# Terrain Source & Orographic Resolution — Findings (2026-08-15)

## Question
The 1 km nest (d02) was added to better resolve the topography and orographic
effects of the mountains around Lake Champlain (Adirondacks W, Green Mtns E).
Is it actually doing that?

## Finding: the 1 km grid is **data-limited**, not grid-limited

`namelist.wps` uses:

```
geog_data_res = 'default','default',
geog_data_path = '/home/ubuntu/geog/WPS_GEOG',
```

Both domains request `'default'` terrain. `geogrid.log` confirms:

```
Using default interpolator sequence for HGT_M.
Using default data source for HGT_M.
```

The **only** topography dataset installed in `WPS_GEOG` is:

```
topo_gmted2010_30s      # GMTED2010, 30 arc-sec ≈ 900 m
```

No `3s` (~90 m) / SRTM / higher-res topo is present. So:

| Domain | Grid spacing | Terrain source | Verdict |
|--------|-------------|----------------|---------|
| d01 | 3 km | 900 m (GMTED 30s) | data finer than grid — OK |
| d02 | **1 km** | **900 m (GMTED 30s)** | **terrain COARSER than grid — under-resolved** |

The 1 km nest is being fed elevation data coarser than its own cells. Ridge/
valley structure below ~1 km simply isn't in the input, so the extra grid
resolution is only partially "earning its keep" for orography.

### Supporting evidence
Terrain maxima from the geo_em files: d01 max 1315 m, d02 max 1344 m — only
+29 m sharper on the 1 km grid. A properly high-res terrain source would give
a substantially larger difference (sharper ridgelines, deeper valleys).

## Recommended fix (cheap, high-leverage)
1. Install a high-res topo dataset into `WPS_GEOG` (e.g. `topo_3s` ~90 m, or the
   USGS/SRTM 3s highres set from the WPS geog "highres" download).
2. Set the nest to use it:
   ```
   geog_data_res = 'gmted2010_30s','3s',
   ```
   (or `'default','3s+default'`), then re-run `geogrid.exe` for d02.
3. Re-run `real.exe` + `wrf.exe`. No WRF rebuild needed.

Only **d02** needs the finer data; d01 at 3 km is already fine at 900 m.

## What is NOT the fix
Expanding the 3 km parent (d01) does **not** improve orographic resolution in
the nest — d02's detail is set by d02's spacing + terrain source. The mountains
are already fully inside the d02 footprint (lon -74.94..-72.01, lat 42.56..45.15
covers both the Adirondacks and Green Mtns with buffer), so coverage is not the
problem. Data resolution is.

## Cost context (12 h nested 3 km + 1 km run)
- WRF integration: ~25 min wallclock on 8 ranks (~0.52 s/step, 2880 steps).
- End-to-end (WPS/real/metgrid + I/O): ~1 hr instance time.
- c7i.4xlarge on-demand ≈ $0.71/hr → **< $1 per full run** (~60-70% less on spot).
- The 3 km d01 is only ~15% of total cost — cheap insurance; keep it.

## Provenance
Recovered from production box `champlain-wrf-setup` (i-0917741319238da32,
c7i.2xlarge, us-west-2), `/home/ubuntu/wrfbuild/WPS/`. geogrid run 2026-08-13.
(The Graviton box i-01ba3e5ceadba9022 was a failed rebuild attempt with no WPS
data — not the production box.)
