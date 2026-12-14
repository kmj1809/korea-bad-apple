"""2단계: 패치 라이브러리 만들기.

대한민국(또는 북한) 해안·호수·강을 여러 크기(약 4~24 km)의 4:3 창으로 훑어서,
각 창의 물/육지 모양을 비트 디스크립터로 저장한다. 프레임의 한 칸과 모양이
가장 비슷한 실제 장소를 찾을 때 이 디스크립터끼리 해밍 거리를 비교한다.

결과물: data/library.npz (북한: data/north/library.npz)
"""
from __future__ import annotations

import json

import cv2
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from . import config as C
from .geo import MaskGrid, meters_per_px

GEO = C.RDATA / "geo"
LIB_PATH = C.RDATA / "library.npz"

KIND_MIXED, KIND_WATER, KIND_LAND = 0, 1, 2


def log(*a):
    print("[library]", *a, flush=True)


def pack_bits(bits: np.ndarray) -> np.ndarray:
    """(n, h, w) bool → (n, h*w/64) uint64"""
    n = bits.shape[0]
    packed = np.packbits(bits.reshape(n, -1), axis=1)
    return np.ascontiguousarray(packed).view(np.uint64)


def coarse_from_frac(frac: np.ndarray) -> np.ndarray:
    """(n, 24, 32) 물 비율 → (n, 12, 16) bool"""
    n, h, w = frac.shape
    return frac.reshape(n, h // 2, 2, w // 2, 2).mean(axis=(2, 4)) > 0.5


def _integral(a: np.ndarray) -> np.ndarray:
    s = np.zeros((a.shape[0] + 1, a.shape[1] + 1), np.float64)
    s[1:, 1:] = a.astype(np.float64).cumsum(0).cumsum(1)
    return s


def _box(s: np.ndarray, ys, xs, h, w):
    return s[ys + h, xs + w] - s[ys, xs + w] - s[ys + h, xs] + s[ys, xs]


def foreign_land(grid: MaskGrid, water: np.ndarray, muni: np.ndarray) -> np.ndarray:
    """다른 나라 땅 (1.0) — 이런 땅이 섞인 창은 쓰지 않는다."""
    if C.REGION.key == "north":
        # 북한 시·군 경계 밖의 육지 = 중국, 러시아, 대한민국(서해5도 포함).
        # 경계선이 물/육지 마스크보다 거칠어서 경계 안쪽 땅이 외국으로 잡히지 않도록 약 200 m 넓힌다.
        inside = cv2.dilate((muni > 0).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        return ((water < 0.5) & (inside == 0)).astype(np.float32)
    # 대한민국: 북한, 쓰시마/규슈
    lon_c, _ = grid.to_lonlat(np.arange(grid.W) + 0.5, np.zeros(1))
    _, lat_c = grid.to_lonlat(np.zeros(1), np.arange(grid.H) + 0.5)
    north = (lat_c > 37.55)[:, None]
    japan = (lat_c < 35.1)[:, None] & (lon_c > 129.15)[None, :]
    return ((water < 0.5) & (muni == 0) & (north | japan)).astype(np.float32)


def run(max_per_scale: int = 70000, pure_per_scale: int = 2500, stride_div: int = 8, seed: int = 0):
    rng = np.random.default_rng(seed)
    grid = MaskGrid()
    water = np.load(GEO / "water.npy").astype(np.float32) / 255.0
    bright = np.load(GEO / "bright.npy").astype(np.float32) / 255.0
    muni = np.load(GEO / "muni.npy")
    seamuni = np.load(GEO / "seamuni.npy")
    labels = json.load(open(GEO / "labels.json", encoding="utf-8"))

    foreign = foreign_land(grid, water, muni)

    out = {k: [] for k in ["gx", "gy", "w", "kind", "rot", "label", "bright", "wfrac"]}
    fine_all, coarse_all = [], []

    for W in sorted(C.PATCH_WIDTHS, reverse=True):
        H = W * 3 // 4
        f = W // C.DESC_W
        hd, wd = grid.H // f, grid.W // f
        D = cv2.resize(water[: hd * f, : wd * f], (wd, hd), interpolation=cv2.INTER_AREA)
        B = cv2.resize(bright[: hd * f, : wd * f], (wd, hd), interpolation=cv2.INTER_AREA)
        F = cv2.resize(foreign[: hd * f, : wd * f], (wd, hd), interpolation=cv2.INTER_AREA)
        sD, sB, sF = _integral(D), _integral(B), _integral(F)

        s = max(1, C.DESC_W // stride_div)
        ys, xs = np.meshgrid(np.arange(0, hd - C.DESC_H + 1, s), np.arange(0, wd - C.DESC_W + 1, s), indexing="ij")
        ys, xs = ys.ravel(), xs.ravel()
        area = C.DESC_W * C.DESC_H
        wf = _box(sD, ys, xs, C.DESC_H, C.DESC_W) / area
        ff = _box(sF, ys, xs, C.DESC_H, C.DESC_W) / area
        bf = _box(sB, ys, xs, C.DESC_H, C.DESC_W) / area

        # 창 중심의 시군구(바다면 가장 가까운 시군구)
        cgx = (xs * f + W // 2).clip(0, grid.W - 1)
        cgy = (ys * f + H // 2).clip(0, grid.H - 1)
        lab = muni[cgy, cgx].astype(np.int32)
        sea_lab = seamuni[(cgy // 8).clip(0, seamuni.shape[0] - 1), (cgx // 8).clip(0, seamuni.shape[1] - 1)]
        lab = np.where(lab > 0, lab, sea_lab)
        ok = (ff < 0.002) & (lab > 0)

        mixed = np.where(ok & (wf > 0.03) & (wf < 0.97))[0]
        if len(mixed) > max_per_scale:
            mixed = rng.choice(mixed, max_per_scale, replace=False)
        pw = np.where(ok & (wf > 0.9995))[0]
        if len(pw) > pure_per_scale:
            pw = rng.choice(pw, pure_per_scale, replace=False)
        pl = np.where(ok & (wf < 0.0005) & (muni[cgy, cgx] > 0))[0]
        # 흰 칸에는 밝은 땅(농경지·도시)을 쓰고 싶으니 밝은 순으로 자른다
        pl = pl[np.argsort(-bf[pl])][:pure_per_scale]

        win = sliding_window_view(D, (C.DESC_H, C.DESC_W))
        for kind, idx in [(KIND_MIXED, mixed), (KIND_WATER, pw), (KIND_LAND, pl)]:
            rots = (0, 1) if kind == KIND_MIXED else (0,)
            for a in range(0, len(idx), 20000):
                sub = idx[a : a + 20000]
                frac = win[ys[sub], xs[sub]].astype(np.float32)  # (n,24,32)
                for rot in rots:
                    fr = frac[:, ::-1, ::-1] if rot else frac
                    fine_all.append(pack_bits(fr > 0.5))
                    coarse_all.append(pack_bits(coarse_from_frac(fr)))
                    out["gx"].append(xs[sub] * f)
                    out["gy"].append(ys[sub] * f)
                    out["w"].append(np.full(len(sub), W))
                    out["kind"].append(np.full(len(sub), kind))
                    out["rot"].append(np.full(len(sub), rot))
                    out["label"].append(lab[sub])
                    out["bright"].append(bf[sub])
                    out["wfrac"].append(wf[sub])
        log(f"폭 {W:3d}px (~{W * meters_per_px(C.REGION.map_lat, grid.z) / 1000:4.1f} km): 해안 {len(mixed):6d}, 바다 {len(pw):5d}, 육지 {len(pl):5d}")

    arrays = {k: np.concatenate(v) for k, v in out.items()}
    arrays["fine"] = np.concatenate(fine_all)
    arrays["coarse"] = np.concatenate(coarse_all)
    # 탐색 대상(해안 패치)을 앞에, 넓은 패치부터 정렬 → 깊이별 최소 폭 제한을 prefix 로 처리
    order = np.lexsort((-arrays["w"], arrays["kind"]))
    arrays = {k: v[order] for k, v in arrays.items()}

    gx = arrays["gx"] + arrays["w"] / 2
    gy = arrays["gy"] + arrays["w"] * 3 / 8
    lon, lat = grid.to_lonlat(gx, gy)
    arrays["lon"] = lon.astype(np.float32)
    arrays["lat"] = lat.astype(np.float32)
    arrays["km"] = (arrays["w"] * meters_per_px(C.REGION.map_lat, grid.z) / 1000).astype(np.float32)
    # 패치 중심이 바다인지 (라벨을 "○○ 앞바다" 로 쓰기 위해)
    cgx = gx.astype(np.int64).clip(0, grid.W - 1)
    cgy = gy.astype(np.int64).clip(0, grid.H - 1)
    arrays["sea"] = ((muni[cgy, cgx] == 0) & (water[cgy, cgx] > 0.5)).astype(np.uint8)
    for k, dt in [("gx", np.int32), ("gy", np.int32), ("w", np.int16), ("kind", np.uint8), ("rot", np.uint8),
                  ("label", np.uint16), ("bright", np.float16), ("wfrac", np.float16)]:
        arrays[k] = arrays[k].astype(dt)
    np.savez(LIB_PATH, **arrays, names=np.array(labels["names"]), provs=np.array(labels["provs"]))
    log(f"총 {len(arrays['kind'])}개 패치 저장 → {LIB_PATH}")


class Library:
    def __init__(self, path=LIB_PATH):
        z = np.load(path)
        for k in z.files:
            setattr(self, k, z[k])
        self.n = len(self.kind)
        self.n_mixed = int((self.kind == KIND_MIXED).sum())
        self.water_pool = np.where(self.kind == KIND_WATER)[0]
        self.land_pool = np.where(self.kind == KIND_LAND)[0]
        self.names = [str(x) for x in self.names]
        self.provs = [str(x) for x in self.provs]

    def place_name(self, i: int) -> str:
        name = self.names[int(self.label[i])]
        return f"{name} 앞바다" if self.sea[i] else name

    def prefix_for_min_width(self, min_w: int) -> int:
        """해안 패치 중 폭 ≥ min_w 인 것들의 개수 (앞쪽에 넓은 순으로 정렬돼 있음)."""
        wm = self.w[: self.n_mixed]
        return int((wm >= min_w).sum())

    def desc_bits(self, i: int) -> np.ndarray:
        """패치 i 의 정밀 디스크립터를 (24, 32) bool 로 복원 (회전 반영됨)."""
        b = np.unpackbits(self.fine[i].view(np.uint8))
        return b.reshape(C.DESC_H, C.DESC_W).astype(bool)
