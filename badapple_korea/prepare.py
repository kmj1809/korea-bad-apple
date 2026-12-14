"""1단계: 지리 데이터 준비.

* ESA WorldCover 2021 (10 m 토지피복도) 로 물/육지 마스크를 z11 메르카토르 격자에 만든다.
* 행정구역 경계를 같은 격자에 래스터화해서 지명 라벨과 영토 판정에 쓴다.
  - 대한민국: 통계청 2018 시군구 경계
  - 북한: geoBoundaries(OCHA ROAP/WFP) 시·군 경계

결과물 (대한민국 data/geo/, 북한 data/north/geo/):
    water.npy   uint8  물 비율 0..255
    bright.npy  uint8  밝은 육지(농경지·시가지·나지) 비율 0..255
    muni.npy    uint16 시군구 번호 (0 = 해당 지역 육지 아님)
    seamuni.npy uint16 바다까지 넓힌 시군구 번호 (1/8 해상도, 약 500 m)
    labels.json        번호 → {"name": "전남 신안군", "prov": "전남"}
    outline.json       HUD 지도용 단순화된 시도 경계(경위도)
"""
from __future__ import annotations

import json
import re
import urllib.request

import cv2
import numpy as np

from . import config as C
from .geo import MaskGrid, px2lon, py2lat

GEO = C.RDATA / "geo"
RAW = C.DATA / "raw"


def log(*a):
    print("[prepare]", *a, flush=True)


# ---------------------------------------------------------------------------
# WorldCover → 물 비율 / 밝은 육지 비율
# ---------------------------------------------------------------------------
def build_landcover(grid: MaskGrid, wetland_as_water: bool = False):
    import rasterio  # 무거우므로 여기서 import

    water = np.zeros((grid.H, grid.W), np.float32)
    bright = np.zeros((grid.H, grid.W), np.float32)
    covered = np.zeros((grid.H, grid.W), bool)

    gx_all = np.arange(grid.W)
    gy_all = np.arange(grid.H)
    lon_all = px2lon(gx_all + grid.X0 + 0.5, grid.z)
    lat_all = py2lat(gy_all + grid.Y0 + 0.5, grid.z)

    water_classes = [80, 0] + ([90, 95] if wetland_as_water else [])
    for tile in C.WORLDCOVER_TILES:
        url = C.WORLDCOVER_URL.format(tile=tile)
        log(f"WorldCover {tile} 읽는 중 (overview 1/4) …")
        with rasterio.open(url, OVERVIEW_LEVEL=1) as ds:
            a = ds.read(1)
            left, bottom, right, top = ds.bounds
        n = a.shape[0]
        # 1/4 overview(≈33 m) → 1/2 로 한 번 더 평균해서 약 66 m 로 맞춘다
        w_src = np.isin(a, water_classes).astype(np.float32)
        b_src = np.isin(a, [40, 50, 60]).astype(np.float32)
        del a
        half = n // 2
        w_src = cv2.resize(w_src, (half, half), interpolation=cv2.INTER_AREA)
        b_src = cv2.resize(b_src, (half, half), interpolation=cv2.INTER_AREA)
        ppd = half / (right - left)  # pixels per degree

        xs = np.where((lon_all >= left) & (lon_all < right))[0]
        ys = np.where((lat_all > bottom) & (lat_all <= top))[0]
        if len(xs) == 0 or len(ys) == 0:
            continue
        mapx = ((lon_all[xs] - left) * ppd - 0.5).astype(np.float32)
        mapy = ((top - lat_all[ys]) * ppd - 0.5).astype(np.float32)
        mx, my = np.meshgrid(mapx, mapy)
        sl = (slice(ys[0], ys[-1] + 1), slice(xs[0], xs[-1] + 1))
        water[sl] = cv2.remap(w_src, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        bright[sl] = cv2.remap(b_src, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        covered[sl] = True
        del mx, my, w_src, b_src

    water[~covered] = 1.0  # 데이터가 없는 곳은 먼바다
    return (water * 255 + 0.5).astype(np.uint8), (bright * 255 + 0.5).astype(np.uint8)


# ---------------------------------------------------------------------------
# 시군구 경계
# ---------------------------------------------------------------------------
_CITY_GU = re.compile(r"^(.+?시)(.+구)$")


def _label_for(props) -> tuple[str, str]:
    code = str(props["code"])
    prov = C.PROVINCES.get(code[:2], "")
    name = props["name"]
    if code[:2] == "29":
        return "세종", prov
    m = _CITY_GU.match(name)
    if m and not code.startswith(("1", "2")):  # 도 소속 시의 일반구는 시로 합친다
        name = m.group(1)
    return f"{prov} {name}", prov


def _download(url: str, name: str):
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / name
    if not path.exists():
        log(f"{name} 내려받는 중 …")
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(path)
    with open(path, encoding="utf-8") as f:
        return json.load(f)["features"]


def _polys(geom):
    return geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]


def _fill(arr: np.ndarray, grid: MaskGrid, geom, value: int):
    """GeoJSON (Multi)Polygon 을 격자에 채운다. 구멍(안쪽 고리)은 0 으로 되돌린다."""
    for poly in _polys(geom):
        rings = []
        for ring in poly:
            r = np.asarray(ring, np.float64)
            gx, gy = grid.from_lonlat(r[:, 0], r[:, 1])
            rings.append(np.stack([gx * 16, gy * 16], 1).round().astype(np.int32))
        cv2.fillPoly(arr, [rings[0]], int(value), lineType=cv2.LINE_8, shift=4)
        if len(rings) > 1:
            cv2.fillPoly(arr, rings[1:], 0, lineType=cv2.LINE_8, shift=4)


def south_units(grid: MaskGrid):
    """통계청 시군구 → [(라벨, 시도, geometry)]"""
    feats = _download(C.BOUNDARY_URL, "skorea-municipalities-2018-geo.json")
    return [(*_label_for(f["properties"]), f["geometry"]) for f in feats]


def north_units(grid: MaskGrid):
    """geoBoundaries 북한 시·군(ADM2) → [(라벨, 도, geometry)]

    ADM2 에는 소속 도가 없어서, ADM1(도) 경계를 같은 격자에 그린 뒤
    시·군마다 가장 많이 겹치는 도를 고른다.
    """
    from . import nk_names

    adm1 = _download(C.NK_BOUNDARY_URL.format(adm="ADM1"), "geoBoundaries-PRK-ADM1.geojson")
    adm2 = _download(C.NK_BOUNDARY_URL.format(adm="ADM2"), "geoBoundaries-PRK-ADM2.geojson")
    p1 = np.zeros((grid.H, grid.W), np.uint8)
    for k, f in enumerate(adm1, 1):
        _fill(p1, grid, f["geometry"], k)
    p2 = np.zeros((grid.H, grid.W), np.uint16)
    for k, f in enumerate(adm2, 1):
        _fill(p2, grid, f["geometry"], k)
    m = p2 > 0
    nb = len(adm1) + 1
    counts = np.bincount(p2[m].astype(np.int64) * nb + p1[m], minlength=(len(adm2) + 1) * nb)
    counts = counts.reshape(len(adm2) + 1, nb)
    del p1, p2, m

    units = []
    for k, f in enumerate(adm2, 1):
        c = counts[k, 1:]
        # 겹치는 도가 없으면 nk_names.FALLBACK_ADM1 에서 찾는다
        a1 = adm1[int(c.argmax())]["properties"]["shapeName"] if c.max() > 0 else ""
        label, prov = nk_names.label_for(f["properties"]["shapeName"], a1)
        units.append((label, prov, f["geometry"]))
    unknown = sorted({u[0] for u in units if not u[1]})
    if unknown:
        log(f"경고: 소속 도를 찾지 못한 시·군 {unknown}")
    return units


def build_admin(grid: MaskGrid, units):
    names: list[str] = [""]
    provs: list[str] = [""]
    index: dict[str, int] = {}
    muni = np.zeros((grid.H, grid.W), np.uint16)
    outline = {}

    for label, prov, geom in units:
        if label not in index:
            index[label] = len(names)
            names.append(label)
            provs.append(prov)
        _fill(muni, grid, geom, index[label])
        # HUD 용 외곽선 (시도 단위로 모은다, 충분히 단순화)
        for poly in _polys(geom):
            outer = np.asarray(poly[0], np.float32)
            if len(outer) >= 4:
                simp = cv2.approxPolyDP(outer.reshape(-1, 1, 2), 0.004, True).reshape(-1, 2)
                if len(simp) >= 3:
                    outline.setdefault(prov, []).append(simp.round(4).tolist())
    return muni, names, provs, outline


def build_sea_labels(muni: np.ndarray, factor: int = 8, km: float = 30.0):
    """바다 쪽으로 시군구 번호를 넓혀서 '○○ 앞바다' 라벨과 영해 판정에 쓴다."""
    h, w = muni.shape
    small = cv2.resize(muni, (w // factor, h // factor), interpolation=cv2.INTER_NEAREST)
    iters = int(km * 1000 / (62 * factor))
    kernel = np.ones((3, 3), np.uint8)
    for _ in range(iters):
        grown = cv2.dilate(small, kernel)
        small = np.where(small == 0, grown, small)
    return small


def run(wetland_as_water: bool = False):
    GEO.mkdir(parents=True, exist_ok=True)
    grid = MaskGrid()
    log(f"지역: {C.REGION.country} → {GEO}")
    log(f"격자 z{grid.z}: {grid.W} x {grid.H} px")

    if not (GEO / "water.npy").exists():
        water, bright = build_landcover(grid, wetland_as_water)
        np.save(GEO / "water.npy", water)
        np.save(GEO / "bright.npy", bright)
        log(f"물 비율 저장 (평균 {water.mean() / 255:.2f})")
    else:
        log("water.npy 이미 있음, 건너뜀")

    if not (GEO / "muni.npy").exists():
        units = north_units(grid) if C.REGION.key == "north" else south_units(grid)
        muni, names, provs, outline = build_admin(grid, units)
        np.save(GEO / "muni.npy", muni)
        np.save(GEO / "seamuni.npy", build_sea_labels(muni))
        with open(GEO / "labels.json", "w", encoding="utf-8") as f:
            json.dump({"names": names, "provs": provs}, f, ensure_ascii=False)
        with open(GEO / "outline.json", "w", encoding="utf-8") as f:
            json.dump(outline, f)
        log(f"{C.REGION.admin_label} {len(names) - 1}개, {C.REGION.prov_label} {len(set(provs) - {''})}개 래스터화 완료")
    else:
        log("muni.npy 이미 있음, 건너뜀")
