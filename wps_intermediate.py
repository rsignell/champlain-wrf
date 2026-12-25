#!/usr/bin/env python
"""Write WPS intermediate-format files from dynamical.org HRRR pressure_level Zarr.

WPS intermediate format (WRF/WPS docs, "Writing Meteorological Data to the
Intermediate Format"): Fortran-sequential, BIG-ENDIAN records. For each 2D slab:

  Record 1: IFV (int) = version = 5
  Record 2 (version 5):
      HDATE (char*24), XFCST (float), MAP_SOURCE (char*32),
      FIELD (char*9), UNITS (char*25), DESC (char*46),
      XLVL (float), NX (int), NY (int), IPROJ (int)
  Record 3: STARTLOC (char*8), STARTLAT (float), STARTLON (float),
      DELTALAT/DELTALON or DX/DY (floats), XLONC (float),
      TRUELAT1/TRUELAT2 (floats), EARTH_RADIUS (float)   [layout depends on IPROJ]
  Record 4: IS_WIND_GRID_REL (logical)
  Record 5: SLAB (real*4 array, NX*NY)

Each Fortran-sequential record is framed by 4-byte big-endian length markers
before and after the payload.

This writer targets IPROJ=3 (Lambert conformal), matching HRRR's grid.
"""
import struct
import numpy as np

IFV = 5  # intermediate format version
BE = ">"  # big-endian


class WPSIntermediateWriter:
    def __init__(self, path):
        self.f = open(path, "wb")

    def close(self):
        self.f.close()

    def _rec(self, payload: bytes):
        """Write one Fortran-sequential record with 4-byte BE length framing."""
        n = len(payload)
        self.f.write(struct.pack(BE + "i", n))
        self.f.write(payload)
        self.f.write(struct.pack(BE + "i", n))

    @staticmethod
    def _fstr(s: str, width: int) -> bytes:
        b = s.encode("ascii")[:width]
        return b + b" " * (width - len(b))

    def write_slab(
        self,
        hdate: str,        # "YYYY-MM-DD_HH:00:00" (will be padded to 24)
        xfcst: float,      # forecast hour
        field: str,
        units: str,
        desc: str,
        xlvl: float,       # level in Pa (pressure) or 200100 for surface/soil
        slab: np.ndarray,  # (ny, nx) float32, C-order; we write Fortran-appropriate
        # projection (Lambert conformal, IPROJ=3):
        startlat: float,
        startlon: float,
        dx_m: float,       # grid spacing in meters
        dy_m: float,
        xlonc: float,      # center longitude (standard longitude)
        truelat1: float,
        truelat2: float,
        earth_radius_km: float = 6371.229,
        map_source: str = "dynamical.org HRRR",
        is_wind_earth_rel: bool = False,
        startloc: str = "SWCORNER",
    ):
        ny, nx = slab.shape
        iproj = 3  # Lambert conformal (WPS PROJ_LC). NOTE: WPS uses 3 for LC, 1 is Mercator.

        # Record 1: version
        self._rec(struct.pack(BE + "i", IFV))

        # Record 2: metadata
        p = b""
        p += self._fstr(hdate, 24)
        p += struct.pack(BE + "f", xfcst)
        p += self._fstr(map_source, 32)
        p += self._fstr(field, 9)
        p += self._fstr(units, 25)
        p += self._fstr(desc, 46)
        p += struct.pack(BE + "f", xlvl)
        p += struct.pack(BE + "i", nx)
        p += struct.pack(BE + "i", ny)
        p += struct.pack(BE + "i", iproj)
        self._rec(p)

        # Record 3: projection (Lambert: STARTLOC, STARTLAT, STARTLON, DX, DY, XLONC, TRUELAT1, TRUELAT2, EARTH_RADIUS)
        p = b""
        p += self._fstr(startloc, 8)
        p += struct.pack(BE + "f", startlat)
        p += struct.pack(BE + "f", startlon)
        # WPS wants DX/DY in KILOMETERS here; metgrid multiplies them by 1000.
        p += struct.pack(BE + "f", dx_m / 1000.0)
        p += struct.pack(BE + "f", dy_m / 1000.0)
        p += struct.pack(BE + "f", xlonc)
        p += struct.pack(BE + "f", truelat1)
        p += struct.pack(BE + "f", truelat2)
        p += struct.pack(BE + "f", earth_radius_km)
        self._rec(p)

        # Record 4: WPS reads this logical as is_wind_grid_rel, the opposite sense.
        self._rec(struct.pack(BE + "i", 0 if is_wind_earth_rel else 1))

        # Record 5: the slab. WPS reads slab(nx,ny) in Fortran order, so x must vary
        # fastest. A C-order (ny,nx) array already has x fastest: do NOT transpose.
        data = np.ascontiguousarray(slab, dtype=">f4")
        self._rec(data.tobytes())
