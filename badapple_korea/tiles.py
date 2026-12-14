"""EOX Sentinel-2 cloudless 위성 타일을 내려받고, 패치 이미지를 잘라 붙인다."""
from __future__ import annotations

import math
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import requests

from . import config as C
from .geo import MaskGrid

TILE_DIR = C.DATA / "tiles"


def zoom_for(patch_w11: int, cell_w: int) -> int:
    """칸 크기를 채울 수 있는 가장 낮은 줌 (최대 z14)."""
    need = max(1.0, cell_w / patch_w11)
    return int(min(C.MAX_IMAGERY_ZOOM, C.MASK_ZOOM + max(0, math.ceil(math.log2(need)))))


def tiles_for_patch(grid: MaskGrid, gx: int, gy: int, w11: int, z: int):
    k = 1 << (z - grid.z)
    h11 = w11 * 3 // 4
    x0, y0 = (gx + grid.X0) * k, (gy + grid.Y0) * k
    x1, y1 = x0 + w11 * k, y0 + h11 * k
    return [(z, tx, ty) for ty in range(y0 // 256, (y1 - 1) // 256 + 1) for tx in range(x0 // 256, (x1 - 1) // 256 + 1)]


class TileStore:
    def __init__(self, year: str = "2024"):
        self.layer = C.IMAGERY_LAYERS[year]
        self.root = TILE_DIR / self.layer
        self._session = None

    def path(self, z, x, y) -> Path:
        return self.root / str(z) / str(x) / f"{y}.jpg"

    def _get(self, key):
        z, x, y = key
        p = self.path(z, x, y)
        if p.exists():
            return True
        if self._session is None:
            self._session = requests.Session()
            self._session.headers["User-Agent"] = C.USER_AGENT
        url = C.IMAGERY_URL.format(layer=self.layer, z=z, x=x, y=y)
        for attempt in range(5):
            try:
                r = self._session.get(url, timeout=30)
                if r.status_code == 200 and r.content:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    tmp = p.with_suffix(".part")
                    tmp.write_bytes(r.content)
                    tmp.replace(p)
                    return True
                if r.status_code == 404:
                    return False
            except requests.RequestException:
                pass
            time.sleep(1.5 * (attempt + 1))
        return False

    def fetch(self, keys, threads: int = 8):
        keys = sorted({k for k in keys if not self.path(*k).exists()})
        if not keys:
            print("[tiles] 필요한 타일이 모두 캐시에 있음", flush=True)
            return
        print(f"[tiles] 타일 {len(keys)}개 내려받는 중 ({self.layer}) …", flush=True)
        ok = 0
        t0 = time.time()
        with ThreadPoolExecutor(threads) as ex:
            for i, r in enumerate(ex.map(self._get, keys), 1):
                ok += bool(r)
                if i % 500 == 0 or i == len(keys):
                    print(f"[tiles] {i}/{len(keys)} ({time.time() - t0:.0f}s)", flush=True)
        if ok < len(keys):
            print(f"[tiles] 경고: {len(keys) - ok}개 타일을 받지 못함 (회색으로 채움)", flush=True)

    def read(self, z, x, y) -> np.ndarray:
        p = self.path(z, x, y)
        img = cv2.imread(str(p), cv2.IMREAD_COLOR) if p.exists() else None
        if img is None:
            img = np.full((256, 256, 3), 90, np.uint8)
        return img[:, :, ::-1]  # BGR → RGB


class PatchRenderer:
    """라이브러리 패치를 원하는 크기의 RGB 이미지로 만든다 (LRU 캐시)."""

    def __init__(self, lib, store: TileStore, cache_size: int = 1500, grade: float = 0.0):
        self.lib = lib
        self.store = store
        self.grid = MaskGrid()
        self.grade = grade
        self.water = np.load(C.RDATA / "geo" / "water.npy", mmap_mode="r") if grade > 0 else None
        self.crop_cache: OrderedDict = OrderedDict()
        self.tile_cache: OrderedDict = OrderedDict()
        self.cache_size = cache_size

    def _tile(self, key):
        t = self.tile_cache.get(key)
        if t is None:
            t = self.store.read(*key)
            self.tile_cache[key] = t
            if len(self.tile_cache) > 3000:
                self.tile_cache.popitem(last=False)
        else:
            self.tile_cache.move_to_end(key)
        return t

    def crop(self, e: int, z: int) -> np.ndarray:
        key = (e, z)
        c = self.crop_cache.get(key)
        if c is not None:
            self.crop_cache.move_to_end(key)
            return c
        L, g = self.lib, self.grid
        gx, gy, w11 = int(L.gx[e]), int(L.gy[e]), int(L.w[e])
        k = 1 << (z - g.z)
        x0, y0 = (gx + g.X0) * k, (gy + g.Y0) * k
        W, H = w11 * k, w11 * 3 // 4 * k
        tx0, ty0 = x0 // 256, y0 // 256
        tx1, ty1 = (x0 + W - 1) // 256, (y0 + H - 1) // 256
        canvas = np.empty(((ty1 - ty0 + 1) * 256, (tx1 - tx0 + 1) * 256, 3), np.uint8)
        for ty in range(ty0, ty1 + 1):
            for tx in range(tx0, tx1 + 1):
                canvas[(ty - ty0) * 256:(ty - ty0 + 1) * 256, (tx - tx0) * 256:(tx - tx0 + 1) * 256] = self._tile((z, tx, ty))
        ox, oy = x0 - tx0 * 256, y0 - ty0 * 256
        c = canvas[oy:oy + H, ox:ox + W]
        if self.grade > 0:
            c = self._apply_grade(c, gx, gy, w11)
        if L.rot[e]:
            c = c[::-1, ::-1]
        c = np.ascontiguousarray(c)
        self.crop_cache[key] = c
        if len(self.crop_cache) > self.cache_size:
            self.crop_cache.popitem(last=False)
        return c

    def _apply_grade(self, img: np.ndarray, gx: int, gy: int, w11: int) -> np.ndarray:
        """매칭에 쓴 물/육지 마스크로 육지는 밝게, 물은 어둡게 색보정한다.

        한국 육지는 대부분 짙은 숲이라 바다와 밝기 차이가 작아서, 보정 없이는
        Bad Apple 실루엣이 잘 안 읽힌다. (--grade 0 이면 원본 색 그대로)
        """
        H, W = img.shape[:2]
        h11 = w11 * 3 // 4
        m = np.asarray(self.water[gy:gy + h11, gx:gx + w11], np.float32) / 255.0
        m = cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR)
        k = max(3, (W // w11) | 1)
        m = cv2.GaussianBlur(m, (k, k), 0)[:, :, None]
        f = img.astype(np.float32) / 255.0
        land = np.power(f, 0.55) * 1.08 + 0.06        # 밝게
        gray = land.mean(axis=2, keepdims=True)
        land = gray + (land - gray) * 0.85             # 채도 살짝 낮춤
        water = f * 0.45                               # 어둡게
        graded = land * (1.0 - m) + water * m
        out = f * (1.0 - self.grade) + graded * self.grade
        return (np.clip(out, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)

    def render(self, e: int, w: int, h: int) -> np.ndarray:
        z = zoom_for(int(self.lib.w[e]), w)
        c = self.crop(e, z)
        interp = cv2.INTER_AREA if c.shape[1] >= w else cv2.INTER_CUBIC
        return cv2.resize(c, (w, h), interpolation=interp)
