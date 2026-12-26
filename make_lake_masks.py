#!/usr/bin/env python
"""Build champlain_sst_masks.npz, the masks that fix_lake_sst.py uses.

land       MUR's own land mask (mask == 2), on the SST file's grid
champlain  SST-grid cells whose nearest WRF water cell belongs to Lake Champlain
ch_d01, ch_d02   the Lake Champlain water cells of each WRF domain

You only need this if the SST grid or the WRF domains change. It needs scipy and
netCDF4, the geogrid output for both domains, and a MUR v4.1 file that includes the
"mask" variable, such as a subset from the NOAA CoastWatch ERDDAP dataset jplMURSST41.
The SST file covers the first 669 columns of the 41.38-46.98 N, 76.74-70.05 W subset.

Lake Champlain is not one connected water body on these grids, so the narrow southern
reach and Missisquoi Bay are added with hand-drawn boxes. For another lake, replace the
reference point and the boxes.

Usage: make_lake_masks.py MUR.nc geo_em.d01.nc geo_em.d02.nc OUT.npz
"""
import sys

import netCDF4
import numpy as np
from scipy.ndimage import label
from scipy.spatial import cKDTree

# SST file grid
LAT = 41.380001068 + 0.009998321533 * np.arange(561)
LON = -76.739997864 + 0.0099945068 * np.arange(669)
COS_LAT = 0.72           # shrinks longitude so that distances are about equal
MAX_DISTANCE = 0.08      # degrees; farther than this is not the lake
REEF = (44.5551, -73.3292)  # Colchester Reef, inside the main lake


def in_boxes(lat, lon):
    """Parts of the lake that the WRF grids cut off from the main body."""
    # Lake George lies just west of the southern reach and must stay out.
    south = ((lat > 43.74) & (lat < 44.03) & (lon > -73.47) & (lon < -73.33)
             & ~((lat < 43.82) & (lon < -73.42)))
    south_bay = (lat > 43.53) & (lat < 43.60) & (lon > -73.47) & (lon < -73.40)
    missisquoi = (lat > 44.95) & (lat < 45.095) & (lon > -73.26) & (lon < -73.05)
    return south | south_bay | missisquoi


def lake_cells(geo_em):
    """Return (lat, lon, water, lake) for one WRF domain."""
    with netCDF4.Dataset(geo_em) as g:
        lat, lon, landmask = (np.ma.filled(g[k][0]).astype(float)
                              for k in ("XLAT_M", "XLONG_M", "LANDMASK"))
    water = landmask == 0
    bodies, _ = label(water, np.ones((3, 3)))
    d2 = np.where(water, (lat - REEF[0]) ** 2 + (lon - REEF[1]) ** 2, np.inf)
    main_body = bodies == bodies.ravel()[d2.argmin()]
    return lat, lon, water, main_body | (water & in_boxes(lat, lon))


def main(mur, geo_d01, geo_d02, out):
    with netCDF4.Dataset(mur) as m:
        land = np.ma.filled(m["mask"][0], 0)[:, :LON.size] == 2
    if land.shape != (LAT.size, LON.size):
        raise SystemExit(f"MUR subset is {land.shape}, expected {(LAT.size, LON.size)}")

    points, is_lake, domains = [], [], {}
    for name, path in (("ch_d01", geo_d01), ("ch_d02", geo_d02)):
        lat, lon, water, lake = lake_cells(path)
        domains[name] = lake
        points.append(np.c_[lat[water], lon[water] * COS_LAT])
        is_lake.append(lake[water])
    lat, lon = np.meshgrid(LAT, LON, indexing="ij")
    distance, nearest = cKDTree(np.vstack(points)).query(np.c_[lat.ravel(), lon.ravel() * COS_LAT])
    champlain = (np.concatenate(is_lake)[nearest] & (distance < MAX_DISTANCE)).reshape(lat.shape)

    np.savez_compressed(out, land=land, champlain=champlain, **domains)
    print(f"{out}: {land.sum()} land cells, {champlain.sum()} Lake Champlain cells")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
