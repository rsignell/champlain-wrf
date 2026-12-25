#!/usr/bin/env python
"""Round-trip test for wps_intermediate.WPSIntermediateWriter.

Writes a small known slab, reads it back by parsing the Fortran-sequential
big-endian records, and asserts every metadata field + the slab values survive.
This validates byte layout WITHOUT needing WPS's rd_intermediate.exe (that
authoritative check happens on the WRF box before metgrid).
"""
import struct
import numpy as np
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from wps_intermediate import WPSIntermediateWriter

BE = ">"
TEST = "/tmp/TESTINT:2026-07-15_00"


def read_records(path):
    recs = []
    with open(path, "rb") as f:
        data = f.read()
    off = 0
    while off < len(data):
        (n,) = struct.unpack(BE + "i", data[off:off+4]); off += 4
        payload = data[off:off+n]; off += n
        (n2,) = struct.unpack(BE + "i", data[off:off+4]); off += 4
        assert n == n2, f"record framing mismatch {n} != {n2}"
        recs.append(payload)
    return recs


def main():
    ny, nx = 5, 7
    slab = (np.arange(ny * nx, dtype=np.float32).reshape(ny, nx)) * 1.5 + 250.0

    w = WPSIntermediateWriter(TEST)
    w.write_slab(
        hdate="2026-07-15_00:00:00", xfcst=0.0, field="TT", units="K",
        desc="Temperature", xlvl=85000.0, slab=slab,
        startlat=42.0, startlon=-75.5, dx_m=3000.0, dy_m=3000.0,
        xlonc=-73.4, truelat1=33.0, truelat2=45.0,
    )
    w.close()

    recs = read_records(TEST)
    # Expect 5 records per slab
    assert len(recs) == 5, f"expected 5 records, got {len(recs)}"

    # Record 1: version
    (ifv,) = struct.unpack(BE + "i", recs[0]); assert ifv == 5, ifv

    # Record 2: metadata
    p = recs[1]; o = 0
    hdate = p[o:o+24].decode().strip(); o += 24
    (xfcst,) = struct.unpack(BE + "f", p[o:o+4]); o += 4
    mapsrc = p[o:o+32].decode().strip(); o += 32
    field = p[o:o+9].decode().strip(); o += 9
    units = p[o:o+25].decode().strip(); o += 25
    desc = p[o:o+46].decode().strip(); o += 46
    (xlvl,) = struct.unpack(BE + "f", p[o:o+4]); o += 4
    (rnx,) = struct.unpack(BE + "i", p[o:o+4]); o += 4
    (rny,) = struct.unpack(BE + "i", p[o:o+4]); o += 4
    (iproj,) = struct.unpack(BE + "i", p[o:o+4]); o += 4
    assert hdate == "2026-07-15_00:00:00", hdate
    assert abs(xfcst) < 1e-6, xfcst
    assert field == "TT", field
    assert units == "K", units
    assert abs(xlvl - 85000.0) < 1e-3, xlvl
    assert rnx == nx and rny == ny, (rnx, rny)
    assert iproj == 3, iproj

    # Record 3: projection. metgrid reads DX/DY in km and multiplies by 1000.
    p = recs[2]
    startloc = p[:8].decode().strip()
    startlat, startlon, dx_km, dy_km, xlonc, tl1, tl2, r_km = struct.unpack(BE + "8f", p[8:])
    assert startloc == "SWCORNER", startloc
    assert (startlat, startlon) == (42.0, -75.5), (startlat, startlon)
    assert (dx_km, dy_km) == (3.0, 3.0), f"DX/DY must be km, got {(dx_km, dy_km)}"
    assert np.allclose((xlonc, tl1, tl2, r_km), (-73.4, 33.0, 45.0, 6371.229))

    # Record 4: WPS reads this as is_wind_grid_rel. HRRR winds are grid-relative.
    (grid_rel,) = struct.unpack(BE + "i", recs[3])
    assert grid_rel == 1, "HRRR winds must be flagged grid-relative"

    # Record 5: read it the way WPS does, into a Fortran-ordered slab(nx,ny).
    # Do not mirror the writer's own reshaping here, or an ordering bug cancels out.
    arr = np.frombuffer(recs[4], dtype=">f4").astype(np.float32)
    assert arr.size == nx * ny, arr.size
    back = arr.reshape((nx, ny), order="F").T  # slab(i,j) -> [j,i]
    assert np.allclose(back, slab), f"slab mismatch\n{back}\nvs\n{slab}"

    print("ROUND-TRIP OK: metadata + slab survived.")
    print(f"  field={field} units={units} xlvl={xlvl} nx={rnx} ny={rny} iproj={iproj}")
    print(f"  map_source='{mapsrc}' desc='{desc}'")
    print(f"  file size = {os.path.getsize(TEST)} bytes")
    os.remove(TEST)


if __name__ == "__main__":
    main()
