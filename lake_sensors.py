#!/usr/bin/env python
"""Work out the Lake Champlain temperature offset from water temperature sensors.

The offset is the average, over the sensors, of (mean reading in the 24 hours before the
run starts) minus (SST file value at the nearest water cell of the lake). It uses no
reading from after the start, so it works the same way for a real forecast.

Readings come from the USGS Water Data API and NOAA's National Data Buoy Center (NDBC).
Both report in UTC. The buoys are usually out of the water in winter; the offset is
refused when fewer than MIN_SENSORS are reporting.
"""
import gzip
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import numpy as np

# network, station, name, latitude, longitude
SENSORS = (
    ("USGS", "04295000", "Rouses Point", 44.9963, -73.3598),
    ("USGS", "04294500", "Burlington", 44.4762, -73.2216),
    ("NDBC", "45178", "buoy off Valcour Island", 44.603, -73.394),
    ("NDBC", "45221", "north lake buoy", 44.756, -73.355),
)
WINDOW_HOURS = 24
MIN_SENSORS = 3          # of 4, so that at least one offshore buoy is always included
MIN_HOURS_REPORTED = 12  # distinct hours a sensor must report in the window
MAX_DISTANCE = 0.05      # degrees from a sensor to the SST cell it is compared with
PLAUSIBLE = (-1.0, 35.0)  # C; also drops the NDBC missing value, 999

USGS_URL = "https://api.waterdata.usgs.gov/ogcapi/v1/collections/continuous/items"
NDBC_URL = "https://www.ndbc.noaa.gov/data"
REALTIME_DAYS = 44       # NDBC keeps 45 days in its realtime files


def download(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def parse_usgs(raw):
    """Return [(UTC time, C)] from a USGS continuous-values response."""
    reply = json.loads(raw)
    if any(link.get("rel") == "next" for link in reply.get("links", [])):
        raise ValueError("USGS returned only part of the readings")
    readings = []
    for feature in reply["features"]:
        p = feature["properties"]
        if p["value"] is not None:
            if p["unit_of_measure"] != "degC":
                raise ValueError(f"USGS unit is {p['unit_of_measure']}, expected degC")
            time = datetime.fromisoformat(p["time"]).astimezone(timezone.utc)
            readings.append((time.replace(tzinfo=None), float(p["value"])))
    return readings


def parse_ndbc(raw):
    """Return [(UTC time, C)] from an NDBC standard meteorological file."""
    lines = raw.decode().splitlines()
    column = lines[0].split().index("WTMP")
    readings = []
    for line in lines[1:]:
        fields = line.split()
        if not line.startswith("#") and len(fields) > column and fields[column] != "MM":
            readings.append((datetime(*map(int, fields[:5])), float(fields[column])))
    return readings


def fetch_usgs(station, begin, end):
    query = urllib.parse.urlencode({
        "f": "json", "monitoring_location_id": f"USGS-{station}", "parameter_code": "00010",
        "time": f"{begin:%Y-%m-%dT%H:%M:%SZ}/{end:%Y-%m-%dT%H:%M:%SZ}", "limit": 1000})
    return parse_usgs(download(f"{USGS_URL}?{query}"))


def fetch_ndbc(station, begin, end):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if now - begin < timedelta(days=REALTIME_DAYS):
        return parse_ndbc(download(f"{NDBC_URL}/realtime2/{station}.txt"))
    readings = []
    for year, month in sorted({(begin.year, begin.month), (end.year, end.month)}):
        # Monthly files for the current year, then one file per year.
        folder = datetime(year, month, 1).strftime("%b")
        try:
            raw = download(f"{NDBC_URL}/stdmet/{folder}/{station}{'123456789abc'[month - 1]}{year}.txt.gz")
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            raw = download(f"{NDBC_URL}/historical/stdmet/{station}h{year}.txt.gz")
        readings += parse_ndbc(gzip.decompress(raw))
    return readings


FETCH = {"USGS": fetch_usgs, "NDBC": fetch_ndbc}


def sensor_mean(readings, begin, end):
    """Return the mean of the plausible readings in [begin, end]."""
    used = [(t, v) for t, v in readings if begin <= t <= end and PLAUSIBLE[0] < v < PLAUSIBLE[1]]
    hours = len({t.replace(minute=0, second=0) for t, _ in used})
    if hours < MIN_HOURS_REPORTED:
        raise ValueError(f"readings in only {hours} different hours")
    return float(np.mean([v for _, v in used]))


def nearest_cell_value(sst, cells, lat, lon, at_lat, at_lon):
    """Return SST in C at the cell in `cells` nearest to a point."""
    d2 = (lat[:, None] - at_lat) ** 2 + ((lon[None, :] - at_lon) * np.cos(np.radians(at_lat))) ** 2
    d2 = np.where(cells, d2, np.inf)
    if d2.min() > MAX_DISTANCE ** 2:
        raise ValueError("no satellite water cell close enough")
    return float(sst.flat[d2.argmin()]) - 273.15


def offset_from_sensors(sst, cells, lat, lon, start, sensors=SENSORS, fetch=FETCH):
    """Return the offset in K for a run that starts at `start` (naive UTC).

    sst holds the uncorrected field in K. cells marks the lake's valid water cells.
    lat and lon are the grid's 1-D coordinates.
    """
    begin = start - timedelta(hours=WINDOW_HOURS)
    print(f"Sensor means, {begin:%Y-%m-%d %H:%M} to {start:%Y-%m-%d %H:%M} UTC:")
    gaps = []
    for network, station, name, at_lat, at_lon in sensors:
        label = f"  {network} {station} ({name})"
        try:
            satellite = nearest_cell_value(sst, cells, lat, lon, at_lat, at_lon)
            measured = sensor_mean(fetch[network](station, begin, start), begin, start)
        except (OSError, ValueError) as error:  # OSError covers network and HTTP errors
            print(f"{label}: not used, {error}")
            continue
        gaps.append(measured - satellite)
        print(f"{label}: measured {measured:.2f} C, satellite {satellite:.2f} C, gap {gaps[-1]:+.2f}")
    if len(gaps) < MIN_SENSORS:
        raise SystemExit(f"Only {len(gaps)} of {len(sensors)} sensors can be used and {MIN_SENSORS} "
                         "are needed. Set --offset by hand to go on.")
    offset = float(np.mean(gaps))
    print(f"Offset {offset:+.2f} K, the average of {len(gaps)} gaps "
          f"that range from {min(gaps):+.2f} to {max(gaps):+.2f}.")
    return offset
