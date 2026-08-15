# Data Assets (S3-hosted binaries)

Large NetCDF binaries are stored in S3, not git, and referenced here. The text
config (namelists, scripts, logs, docs) is the source of truth in this repo.

## Geogrid output (static domain / terrain files)

| File | S3 URI | Notes |
|------|--------|-------|
| `geo_em.d01.nc` | `s3://esip-openclaw/champlain-wrf/geo_em/geo_em.d01.nc` | 3 km parent, 189×159, terrain max 1315 m |
| `geo_em.d02.nc` | `s3://esip-openclaw/champlain-wrf/geo_em/geo_em.d02.nc` | 1 km nest, 288×231, terrain max 1344 m |

Regenerate: `geogrid.exe` with `wps/namelist.wps`.

## Model output (wrfout history files)

| Domain | S3 prefix | Frames |
|--------|-----------|--------|
| d01 (3 km) | `s3://esip-openclaw/champlain-wrf/wrfout_d01_2026-07-15_*` | 13 hourly, 00–12Z |
| d02 (1 km) | `s3://esip-openclaw/champlain-wrf/1km/wrfout_d02_2026-07-15_*` | 13 hourly, 00–12Z |

## Fetch example

```bash
aws s3 sync s3://esip-openclaw/champlain-wrf/geo_em/ ./geo_em/
aws s3 cp s3://esip-openclaw/champlain-wrf/1km/wrfout_d02_2026-07-15_12:00:00 .
```
