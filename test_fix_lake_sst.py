#!/usr/bin/env python
"""Test the lake temperature correction on small made-up data. Needs no network."""
import json
import struct
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from fix_lake_sst import FILL, correct_sst, fill_nearest, grid_coordinates, read_sst, write_records
from lake_sensors import nearest_cell_value, offset_from_sensors, parse_ndbc, parse_usgs, sensor_mean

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


START = datetime(2026, 7, 22, 12)


def hourly(value, first=-24, last=0):
    return [(START + timedelta(hours=h), value) for h in range(first, last + 1)]


def test_parsers():
    usgs = {"features": [
        {"properties": {"time": "2026-07-22T07:00:00-04:00", "value": "21.7", "unit_of_measure": "degC"}},
        {"properties": {"time": "2026-07-22T11:15:00+00:00", "value": None, "unit_of_measure": "degC"}}]}
    assert parse_usgs(json.dumps(usgs)) == [(datetime(2026, 7, 22, 11), 21.7)]
    # Monthly and realtime files have different columns and missing values.
    monthly = (b"#YY  MM DD hh mm ATMP  WTMP  DEWP\n#yr  mo dy hr mn degC  degC  degC\n"
               b"2026 07 01 00 20 21.4  20.5 999.0\n")
    realtime = (b"#YY  MM DD hh mm DEWP ATMP  WTMP\n#yr  mo dy hr mn degC degC  degC\n"
                b"2026 12 26 14 00 -3.1  3.3   9.0\n2026 12 26 13 50   MM  3.2    MM\n")
    assert parse_ndbc(monthly) == [(datetime(2026, 7, 1, 0, 20), 20.5)]
    assert parse_ndbc(realtime) == [(datetime(2026, 12, 26, 14), 9.0)]


def test_sensor_mean_uses_only_the_window():
    begin = START - timedelta(hours=24)
    readings = hourly(20.0) + hourly(30.0, 1, 12) + hourly(10.0, -40, -25) + [(START, 999.0)]
    assert sensor_mean(readings, begin, START) == 20.0
    try:
        sensor_mean(hourly(20.0, -5, 0), begin, START)
    except ValueError:
        pass
    else:
        raise AssertionError("a sensor with 6 hours of readings must be refused")


def test_offset_from_sensors():
    lat, lon = 44 + 0.01 * np.arange(30), -73.5 + 0.01 * np.arange(20)
    sst = np.full((30, 20), 285.15, "f4")
    sst[:, 10:] = 288.15  # 15 C water; 12 C cells are not in the lake
    cells = np.zeros(sst.shape, bool)
    cells[:, 10:] = True
    # On a non-lake cell, so it must be compared with the lake cell beside it.
    assert abs(nearest_cell_value(sst, cells, lat, lon, 44.1, -73.41) - 15) < 1e-4
    sensors = [("X", name, name, 44.1, -73.39) for name in "abcd"]
    temps = {"a": 19.0, "b": 20.0, "c": 24.0}

    def fetch(station, begin, end):
        if station not in temps:
            raise OSError("HTTP Error 404")
        return hourly(temps[station])

    offset = offset_from_sensors(sst, cells, lat, lon, START, sensors, {"X": fetch})
    assert abs(offset - 6.0) < 1e-4, offset
    del temps["c"]
    try:
        offset_from_sensors(sst, cells, lat, lon, START, sensors, {"X": fetch})
    except SystemExit:
        pass
    else:
        raise AssertionError("two sensors must not be enough")


def test_grid_coordinates():
    with tempfile.TemporaryDirectory() as tmp:
        write_sst(Path(tmp) / "in", make_case()[0])
        records, sst = read_sst(Path(tmp) / "in")
    lat, lon = grid_coordinates(records, sst.shape)
    assert np.allclose(lat[[0, -1]], (41.38, 41.43)) and np.allclose(lon[[0, -1]], (-76.74, -76.65))


if __name__ == "__main__":
    test_nearest_matches_brute_force()
    test_correction()
    test_command_writes_held_field()
    test_shipped_masks()
    test_parsers()
    test_sensor_mean_uses_only_the_window()
    test_offset_from_sensors()
    test_grid_coordinates()
    print("LAKE SST OK")
