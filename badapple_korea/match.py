"""3단계: 프레임마다 쿼드트리로 칸을 나누고, 칸마다 모양이 가장 비슷한 실제 장소를 고른다.

* 칸이 거의 단색이면 → 먼바다(검정) 또는 밝은 육지(흰색) 패치
* 아니면 → 라이브러리 해안 패치 중 해밍 거리가 가장 작은 것
  (거친 16x12 디스크립터로 후보를 추린 뒤 32x24 로 정밀 비교)
* 정확도가 깊이별 기준보다 낮으면 4등분해서 다시 찾는다 (최대 16x16)
* 직전 프레임과 같은 칸이고 점수가 거의 같으면 같은 패치를 유지해 깜빡임을 줄인다

결과물: data/plan.npz
"""
from __future__ import annotations

import math
import time
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

from . import config as C
from .frames import load as load_frames
from .library import KIND_LAND, KIND_WATER, Library, coarse_from_frac, pack_bits

PLAN_PATH = C.RDATA / "plan.npz"
NBITS = C.DESC_W * C.DESC_H


def min_width_for_depth(depth: int, main_w: int = 1440) -> int:
    """z14 로 받았을 때 칸 크기의 75% 이상 해상도가 나오는 최소 패치 폭(z11 px)."""
    cell_w = main_w / (1 << depth)
    zoom_gain = 1 << (C.MAX_IMAGERY_ZOOM - C.MASK_ZOOM)
    return int(math.ceil(cell_w * 0.75 / zoom_gain))


class Matcher:
    def __init__(self, cfg: C.MatchConfig, lib: Library | None = None):
        self.cfg = cfg
        self.lib = lib or Library()
        L = self.lib
        if cfg.allow_rot180:
            self.mixed_idx = None
        else:
            self.mixed_idx = np.where((L.kind == 0) & (L.rot == 0))[0]
        self.prefix = [L.prefix_for_min_width(min_width_for_depth(d)) for d in range(cfg.max_depth + 1)]
        self.minw = [min_width_for_depth(d) for d in range(cfg.max_depth + 1)]
        self.rng = np.random.default_rng(cfg.seed)
        self.cache: dict = {}
        self.prev: dict = {}
        self.base = C.DESC_W << cfg.max_depth, C.DESC_H << cfg.max_depth

    # -- 검색 -------------------------------------------------------------
    def search(self, qf: np.ndarray, qc: np.ndarray, depth: int):
        key = (depth, qf.tobytes())
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        L = self.lib
        n = self.prefix[depth]
        if self.mixed_idx is not None:
            pool = self.mixed_idx[self.mixed_idx < n]
            cd = np.bitwise_count(L.coarse[pool] ^ qc).sum(1, dtype=np.int32)
        else:
            pool = None
            cd = np.bitwise_count(L.coarse[:n] ^ qc).sum(1, dtype=np.int32)
        k = min(self.cfg.topk, len(cd) - 1)
        cand = np.argpartition(cd, k)[:k]
        if pool is not None:
            cand = pool[cand]
        fd = np.bitwise_count(L.fine[cand] ^ qf).sum(1, dtype=np.int32)
        order = np.argsort(fd, kind="stable")[:32]
        res = (cand[order], 1.0 - fd[order] / NBITS)
        if len(self.cache) > 200000:
            self.cache.clear()
        self.cache[key] = res
        return res

    def score_of(self, entry: int, qf: np.ndarray) -> float:
        return 1.0 - int(np.bitwise_count(self.lib.fine[entry] ^ qf).sum()) / NBITS

    def pick_pure(self, kind: int, depth: int, cell, used: set) -> int:
        prev = self.prev.get(cell)
        L = self.lib
        if prev is not None and L.kind[prev] == kind and prev not in used and L.w[prev] >= self.minw[depth]:
            return prev
        pool = L.water_pool if kind == KIND_WATER else L.land_pool
        pool = pool[L.w[pool] >= self.minw[depth]]
        for _ in range(20):
            e = int(pool[self.rng.integers(len(pool))])
            if e not in used:
                return e
        return e

    # -- 한 프레임 ----------------------------------------------------------
    def solve(self, frame: np.ndarray):
        cfg = self.cfg
        F = cv2.resize(frame, self.base, interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        water = 1.0 - F  # 검정 = 물
        pyramid = []
        for d in range(cfg.max_depth + 1):
            n = 1 << d
            pyramid.append(cv2.resize(water, (C.DESC_W * n, C.DESC_H * n), interpolation=cv2.INTER_AREA))
        leaves: list[tuple] = []
        used: set = set()
        new_prev: dict = {}

        def visit(d, i, j):
            cell = (d, i, j)
            frac = pyramid[d][i * C.DESC_H:(i + 1) * C.DESC_H, j * C.DESC_W:(j + 1) * C.DESC_W]
            bits = frac > 0.5
            p = float(bits.mean())
            if p <= cfg.uniform_eps or p >= 1 - cfg.uniform_eps:
                kind = KIND_WATER if p >= 0.5 else KIND_LAND
                e = self.pick_pure(kind, d, cell, used)
                s = p if kind == KIND_WATER else 1 - p
                leaves.append((d, i, j, e, s))
                used.add(e)
                new_prev[cell] = e
                return
            qf = pack_bits(bits[None])[0]
            qc = pack_bits(coarse_from_frac(frac[None]))[0]
            cands, scores = self.search(qf, qc, d)
            best_e, best_s = -1, -1.0
            for e, s in zip(cands, scores):
                if int(e) not in used:
                    best_e, best_s = int(e), float(s)
                    break
            if best_e < 0:
                best_e, best_s = int(cands[0]), float(scores[0])
            prev = self.prev.get(cell)
            if prev is not None and prev not in used and self.lib.kind[prev] == 0:
                ps = self.score_of(prev, qf)
                if ps >= best_s - cfg.sticky_margin:
                    best_e, best_s = prev, ps
            if best_s >= cfg.accept[min(d, len(cfg.accept) - 1)] or d >= cfg.max_depth:
                leaves.append((d, i, j, best_e, best_s))
                used.add(best_e)
                new_prev[cell] = best_e
                return
            for di in (0, 1):
                for dj in (0, 1):
                    visit(d + 1, 2 * i + di, 2 * j + dj)

        visit(0, 0, 0)
        self.prev = new_prev
        return leaves


# ---------------------------------------------------------------------------
# 병렬 실행
# ---------------------------------------------------------------------------
def _worker(args):
    a, b, cfg = args
    frames, _ = load_frames()
    m = Matcher(cfg)
    out = []
    for t in range(a, b):
        out.append(m.solve(np.asarray(frames[t])))
    return a, out


def _haversine(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dl = np.radians(lon2 - lon1)
    h = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(h))


def compute_stats(lib: Library, leaves: np.ndarray, scores: np.ndarray, offsets: np.ndarray):
    nf = len(offsets) - 1
    match = np.zeros(nf, np.float32)
    places = np.zeros(nf, np.int32)
    munis = np.zeros(nf, np.int32)
    provs = np.zeros(nf, np.int32)
    highlight = np.zeros(nf, np.int32)
    km = np.zeros(nf, np.float32)
    seen_e, seen_m, seen_p = set(), set(), set()
    total = 0.0
    last = None
    for t in range(nf):
        L = leaves[offsets[t]:offsets[t + 1]]
        S = scores[offsets[t]:offsets[t + 1]]
        area = 1.0 / (4.0 ** L[:, 0])
        match[t] = float((area * S).sum() / area.sum())
        for e in L[:, 3]:
            e = int(e)
            # 같은 장소를 180° 돌린 것도 같은 장소로 센다
            seen_e.add((int(lib.gx[e]), int(lib.gy[e]), int(lib.w[e])))
            lab = int(lib.label[e])
            seen_m.add(lab)
            seen_p.add(lib.provs[lab])
        places[t], munis[t], provs[t] = len(seen_e), len(seen_m), len(seen_p)
        # 가장 큰 해안 칸(없으면 가장 큰 칸)을 대표 장소로
        key = (lib.kind[L[:, 3]] != 0) * 10 + L[:, 0] - S
        h = int(L[np.argmin(key), 3])
        highlight[t] = h
        if last is not None:
            total += float(_haversine(lib.lat[last], lib.lon[last], lib.lat[h], lib.lon[h]))
        last = h
        km[t] = total
    return dict(match=match, places=places, munis=munis, provs=provs, highlight=highlight, km=km)


def run(cfg: C.MatchConfig | None = None, workers: int = 0, start: int = 0, end: int | None = None):
    import os

    cfg = cfg or C.MatchConfig()
    frames, meta = load_frames()
    end = meta["count"] if end is None else min(end, meta["count"])
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    n = end - start
    chunk = max(30, math.ceil(n / (workers * 3)))
    jobs = [(a, min(a + chunk, end), cfg) for a in range(start, end, chunk)]
    print(f"[match] 프레임 {start}..{end} 를 {len(jobs)}개 묶음, 프로세스 {workers}개로 매칭 …", flush=True)
    t0 = time.time()
    results = {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for k, (a, out) in enumerate(ex.map(_worker, jobs)):
            results[a] = out
            done = sum(len(v) for v in results.values())
            el = time.time() - t0
            print(f"[match] {done}/{n} 프레임 ({el:.0f}s, 남은 시간 ~{el / done * (n - done):.0f}s)", flush=True)

    all_leaves = [lv for a in sorted(results) for lv in results[a]]
    offsets = np.zeros(len(all_leaves) + 1, np.int64)
    offsets[1:] = np.cumsum([len(x) for x in all_leaves])
    flat = np.array([x for lv in all_leaves for x in lv], np.float64)
    leaves = flat[:, :4].astype(np.int32)
    scores = flat[:, 4].astype(np.float32)
    lib = Library()
    stats = compute_stats(lib, leaves, scores, offsets)
    plan_path = cfg.plan_path or PLAN_PATH
    np.savez(plan_path, leaves=leaves, scores=scores, offsets=offsets, start=start, end=end, **stats)
    print(f"[match] 평균 정확도 {stats['match'].mean() * 100:.1f}%, 서로 다른 장소 {stats['places'][-1]}곳, "
          f"칸 {len(leaves)}개 → {plan_path}", flush=True)


def load_plan(path=None):
    z = np.load(path or PLAN_PATH)
    return {k: z[k] for k in z.files}
