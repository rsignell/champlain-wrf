#!/usr/bin/env python
"""Correct lake temperature in a WPS SST intermediate file before metgrid reads it.

1. Shoreline fix. The SST files hold 271.35 K (-1.8 C) wherever the MUR satellite
   product has land, and metgrid blends that into near-shore water. Land and fill
   cells take the value of the nearest valid water cell instead.
2. Lake offset. Add one number to the target lake only, to remove the satellite's bias.
   lake_sensors.py works it out from the Lake Champlain sensors, using the 24 hours
   before the run starts. --offset sets it by hand instead.
3. Valid times. Write one file per hour, all holding the same corrected field, so
   the lake stays constant through the run when sst_update = 1.

The masks file must be on the same grid as the SST file. It holds two boolean
(ny, nx) arrays: "land", and the target lake ("champlain" unless --lake says otherwise).
make_lake_masks.py builds it.

Example, the July 22 2026 run:
    python fix_lake_sst.py SST:2026-07-22_12 sst/ --start 2026-07-22_12 --hours 12
"""
import argparse
import struct
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from lake_sensors import offset_from_sensors

FILL = np.float32(271.35)  # land fill in the SST files, K
FREEZING = 273.15
TIME_FORMAT = "%Y-%m-%d_%H"
DEFAULT_MASKS = Path(__file__).with_name("champlain_sst_masks.npz")


def read_records(path):
    """Return the payloads of a big-endian Fortran-sequential file."""
    raw = Path(path).read_bytes()
    records, pos = [], 0
    while pos < len(raw):
        (n,) = struct.unpack(">i", raw[pos:pos + 4])
        records.append(raw[pos + 4:pos + 4 + n])
        if raw[pos + 4 + n:pos + 8 + n] != raw[pos:pos + 4]:
            raise ValueError(f"{path}: damaged record at byte {pos}")
        pos += n + 8
    return records


def write_records(path, records):
    with open(path, "wb") as f:
        for payload in records:
            marker = struct.pack(">i", len(payload))
            f.write(marker + payload + marker)


def read_sst(path):
    """Return (records, sst), with sst as a (ny, nx) float32 array in K."""
    records = read_records(path)
    if len(records) != 5:
        raise ValueError(f"{path}: expected one field (5 records), found {len(records)}")
    field = records[1][60:69].decode().strip()
    if field != "SST":
        raise ValueError(f"{path}: expected SST, found {field}")
    nx, ny = struct.unpack(">ii", records[1][144:152])
    return records, np.frombuffer(records[4], ">f4").astype("f4").reshape(ny, nx)


def grid_coordinates(records, shape):
    """Return the 1-D (lat, lon) of a regular latitude-longitude SST file."""
    (iproj,) = struct.unpack(">i", records[1][152:156])
    if iproj != 0:
        raise ValueError(f"expected a latitude-longitude grid (IPROJ 0), found IPROJ {iproj}")
    lat0, lon0, dlat, dlon = struct.unpack(">4f", records[2][8:24])
    return lat0 + dlat * np.arange(shape[0]), lon0 + dlon * np.arange(shape[1])


def valid_water(sst, land):
    return ~(land | (sst == FILL)) & np.isfinite(sst)


def fill_nearest(a, valid):
    """Fill invalid cells from the nearest valid cell, measured in grid cells."""
    if not valid.any():
        raise ValueError("no valid water cells to fill from")
    ny, nx = a.shape
    rows, cols, far = np.arange(ny)[:, None], np.arange(nx), 10**6
    # Nearest valid row above and below, within each column.
    up = np.maximum.accumulate(np.where(valid, rows, -far), axis=0)
    down = np.minimum.accumulate(np.where(valid, rows, far)[::-1], axis=0)[::-1]
    nearest_row = np.where(rows - up <= down - rows, up, down)
    dy2 = np.minimum(rows - up, down - rows).astype(float) ** 2
    out = a.copy()
    for j in range(ny):
        bad = np.where(~valid[j])[0]
        if bad.size:
            c = np.argmin((bad[:, None] - cols) ** 2 + dy2[j], axis=1)
            out[j, bad] = a[nearest_row[j, c], c]
    return out


def correct_sst(sst, land, lake, offset):
    """Return SST with land filled from nearest water and offset K added to the lake."""
    if not sst.shape == land.shape == lake.shape:
        raise ValueError(f"grids differ: SST {sst.shape}, land {land.shape}, lake {lake.shape}")
    if not lake.any():
        raise ValueError("the lake mask is empty")
    out = fill_nearest(sst, valid_water(sst, land))
    out[lake] += offset
    if not out.min() > FREEZING:
        raise ValueError(f"coldest corrected cell is {out.min() - FREEZING:.2f} C")
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("infile", help="WPS intermediate file with one SST field")
    p.add_argument("outdir", type=Path, help="folder for the corrected SST:<time> files")
    p.add_argument("--offset", type=float,
                   help="K to add to the lake, instead of using the sensors (0 for the shoreline fix only)")
    p.add_argument("--start", required=True, help="first valid time, YYYY-MM-DD_HH")
    p.add_argument("--hours", type=int, default=12, help="forecast length; writes hours + 1 files")
    p.add_argument("--masks", default=DEFAULT_MASKS, help="masks .npz (default: %(default)s)")
    p.add_argument("--lake", default="champlain", help="name of the lake array in the masks file")
    args = p.parse_args()

    start = datetime.strptime(args.start, TIME_FORMAT)
    records, sst = read_sst(args.infile)
    with np.load(args.masks) as masks:
        land, lake = masks["land"], masks[args.lake]
    offset = args.offset
    if offset is None:
        if args.lake != "champlain":
            p.error("the sensors are for Lake Champlain; set --offset for another lake")
        lat, lon = grid_coordinates(records, sst.shape)
        offset = offset_from_sensors(sst, lake & valid_water(sst, land), lat, lon, start)
    out = correct_sst(sst, land, lake, offset)
    records[4] = out.astype(">f4").tobytes()

    args.outdir.mkdir(parents=True, exist_ok=True)
    for hour in range(args.hours + 1):
        valid_time = (start + timedelta(hours=hour)).strftime(TIME_FORMAT)
        path = args.outdir / f"SST:{valid_time}"
        if path.exists() and path.samefile(args.infile):
            raise SystemExit(f"{path} is the input file; choose another output folder")
        records[1] = f"{valid_time}:00:00".ljust(24).encode() + records[1][24:]
        write_records(path, records)
    c = out[lake] - FREEZING
    print(f"Wrote {args.hours + 1} files to {args.outdir}. "
          f"{args.lake}: {c.min():.2f} to {c.max():.2f} C, mean {c.mean():.2f} C.")


if __name__ == "__main__":
    main()
