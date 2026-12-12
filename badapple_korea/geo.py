"""웹 메르카토르(EPSG:3857) 좌표 변환 도우미."""
from __future__ import annotations

import math

import numpy as np

from .config import BBOX_LAT, BBOX_LON, MASK_ZOOM

TILE = 256


def world_px(z: int) -> int:
    return TILE << z


def lon2px(lon, z: int):
    return (np.asarray(lon, dtype=np.float64) + 180.0) / 360.0 * world_px(z)


def lat2py(lat, z: int):
    lat = np.radians(np.asarray(lat, dtype=np.float64))
    return (1.0 - np.log(np.tan(lat) + 1.0 / np.cos(lat)) / math.pi) / 2.0 * world_px(z)


def px2lon(px, z: int):
    return np.asarray(px, dtype=np.float64) / world_px(z) * 360.0 - 180.0


def py2lat(py, z: int):
    n = math.pi - 2.0 * math.pi * np.asarray(py, dtype=np.float64) / world_px(z)
    return np.degrees(np.arctan(np.sinh(n)))


def meters_per_px(lat: float, z: int) -> float:
    return 40075016.686 * math.cos(math.radians(lat)) / world_px(z)


class MaskGrid:
    """대한민국 범위를 덮는 z11 메르카토르 픽셀 격자.

    격자 좌표 (gx, gy) 는 전 세계 z11 픽셀 좌표에서 (X0, Y0) 를 뺀 값이다.
    """

    def __init__(self, z: int = MASK_ZOOM):
        self.z = z
        self.X0 = int(math.floor(float(lon2px(BBOX_LON[0], z))))
        self.Y0 = int(math.floor(float(lat2py(BBOX_LAT[1], z))))
        X1 = int(math.ceil(float(lon2px(BBOX_LON[1], z))))
        Y1 = int(math.ceil(float(lat2py(BBOX_LAT[0], z))))
        self.W = X1 - self.X0
        self.H = Y1 - self.Y0

    def to_lonlat(self, gx, gy):
        return px2lon(np.asarray(gx) + self.X0, self.z), py2lat(np.asarray(gy) + self.Y0, self.z)

    def from_lonlat(self, lon, lat):
        return lon2px(lon, self.z) - self.X0, lat2py(lat, self.z) - self.Y0
