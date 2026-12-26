#!/usr/bin/env python
"""Test the lake temperature correction on a small made-up SST file."""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from fix_lake_sst import FILL, correct_sst, fill_nearest, read_sst, write_records

HERE = Path(__file__).parent


def make_case():
    """A lake (columns 2-3) and other water (columns 7-8), separated by land."""
    sst = np.full((6, 10), FILL, "f4")
    lake = np.zeros(sst.shape, bool)
    lake[:, 2:4] = True
    other = np.zeros(sst.shape, bool)
    other[:, 7:9] = True
    sst[lake] = 288.0
    sst[other] = 290.0
    land = ~(lake | other)
    sst[0, 0] = 275.0  # land that does not hold the fill value
    sst[3, 2] = FILL   # lake cell that does
    return sst, land, lake, other


def write_sst(path, sst):
    ny, nx = sst.shape
    meta = (b"2026-07-22_12:00:00".ljust(24) + struct.pack(">f", 0) + b"MUR".ljust(32)
            + b"SST".ljust(9) + b"K".ljust(25) + b"Sea surface temperature".ljust(46)
            + struct.pack(">f3i", 200100.0, nx, ny, 0))
    projection = b"SWCORNER" + struct.pack(">5f", 41.38, -76.74, 0.01, 0.01, 6371.229)
    write_records(path, [struct.pack(">i", 5), meta, projection,
                         struct.pack(">i", 0), sst.astype(">f4").tobytes()])


def test_nearest_matches_brute_force():
    rng = np.random.default_rng(0)
    a = rng.random((15, 20)).astype("f4")
    valid = rng.random(a.shape) < 0.1
    out = fill_nearest(a, valid)
    points = np.argwhere(valid)
    for j, i in np.ndindex(a.shape):
        d2 = ((points - (j, i)) ** 2).sum(axis=1)
        nearest = points[d2 == d2.min()]  # ties may pick any of these
        assert out[j, i] in a[nearest[:, 0], nearest[:, 1]], (j, i)


def test_correction():
    sst, land, lake, other = make_case()
    out = correct_sst(sst, land, lake, 5.7)
    assert np.allclose(out[lake], 293.7)
    assert np.array_equal(out[other], sst[other]), "other water must not change"
    assert np.allclose(out[:, :2], 288.0), "land takes the uncorrected nearest water"
    assert np.allclose(out[:, 9], 290.0)


def test_command_writes_held_field():
    sst, land, lake, _ = make_case()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        write_sst(tmp / "in", sst)
        np.savez(tmp / "masks.npz", land=land, champlain=lake)
        subprocess.run([sys.executable, HERE / "fix_lake_sst.py", tmp / "in", tmp / "out",
                        "--offset", "5.7", "--start", "2026-07-22_12", "--hours", "12",
                        "--masks", tmp / "masks.npz"], check=True)
        before, _ = read_sst(tmp / "in")
        files = sorted((tmp / "out").iterdir())
        assert len(files) == 13
        assert files[0].name == "SST:2026-07-22_12" and files[-1].name == "SST:2026-07-23_00"
        for path in files:
            records, field = read_sst(path)
            assert records[1][:24].decode().strip() == path.name[4:] + ":00:00"
            assert records[1][24:] == before[1][24:] and records[2:4] == before[2:4]
            assert np.array_equal(field, correct_sst(sst, land, lake, 5.7))


def test_shipped_masks():
    with np.load(HERE / "champlain_sst_masks.npz") as m:
        land, lake = m["land"], m["champlain"]
    assert land.shape == lake.shape == (561, 669)
    assert land.sum() == 349520 and lake.sum() == 5220


if __name__ == "__main__":
    test_nearest_matches_brute_force()
    test_correction()
    test_command_writes_held_field()
    test_shipped_masks()
    print("LAKE SST OK")
