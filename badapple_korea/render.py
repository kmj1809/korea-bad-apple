"""4단계: 매칭 결과(plan)를 1920x1080 영상으로 그린다.

왼쪽 1440x1080: 위성사진 모자이크 (칸마다 시군구 라벨)
오른쪽 480x1080: 원본 프레임, 마스크 비교, 지도(현재 칸 위치), 통계
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import config as C
from .frames import ffmpeg_exe
from .frames import load as load_frames
from .geo import MaskGrid
from .library import Library
from .match import load_plan
from .tiles import PatchRenderer, TileStore, tiles_for_patch, zoom_for

OUT_DIR = C.DATA / "out"

BG = (13, 16, 23)
FG = (236, 238, 242)
DIM = (140, 148, 160)
ACCENT = (230, 57, 70)
WATER_OK = (24, 36, 64)
LAND_OK = (226, 230, 236)
ERR_SAT_WATER = (230, 70, 70)    # 위성은 물인데 원본은 흰색
ERR_SAT_LAND = (70, 200, 230)    # 위성은 땅인데 원본은 검정

FONT_CANDIDATES = [
    "C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/malgun.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc", "/Library/Fonts/AppleGothic.ttf",
]


def find_font(path: str | None) -> str:
    for p in ([path] if path else []) + FONT_CANDIDATES:
        if p and Path(p).exists():
            return p
    raise SystemExit("한글 폰트를 찾지 못했습니다. --font 로 .ttf/.otf 경로를 지정하세요.")


class Fonts:
    def __init__(self, path):
        self.path = path
        self._c = {}

    def __call__(self, size):
        size = int(size)
        if size not in self._c:
            self._c[size] = ImageFont.truetype(self.path, size)
        return self._c[size]


# ---------------------------------------------------------------------------
class Composer:
    def __init__(self, rc: C.RenderConfig, lib: Library, plan: dict, frames, total_frames: int):
        self.rc = rc
        self.lib = lib
        self.plan = plan
        self.frames = frames
        self.total = total_frames
        self.patches = PatchRenderer(lib, TileStore(rc.imagery_year), grade=rc.grade)
        self.fonts = Fonts(find_font(rc.font_path))
        self.main_h = rc.height
        self.px = rc.main_w + 16           # 오른쪽 패널 안쪽 시작 x
        self.pw = rc.width - rc.main_w - 32
        self.n_munis = len(lib.names) - 1
        self.n_provs = len(set(lib.provs) - {""})
        self.region = C.REGION
        self._build_map()

    # -- 지도 ---------------------------------------------------------------
    def _build_map(self):
        outline = json.load(open(C.RDATA / "geo" / "outline.json", encoding="utf-8"))
        lon0, lon1, lat0, lat1 = C.REGION.map_bounds
        k = math.cos(math.radians(C.REGION.map_lat))
        box_w, box_h = self.pw, 400
        s = min(box_w / ((lon1 - lon0) * k), box_h / (lat1 - lat0))
        ox = (box_w - (lon1 - lon0) * k * s) / 2
        oy = (box_h - (lat1 - lat0) * s) / 2
        self.map_xy = lambda lon, lat: (ox + (np.asarray(lon) - lon0) * k * s, oy + (lat1 - np.asarray(lat)) * s)
        self.map_box = (self.px, 300, box_w, box_h)
        img = Image.new("RGB", (box_w, box_h), BG)
        d = ImageDraw.Draw(img)
        for polys in outline.values():
            for poly in polys:
                p = np.asarray(poly)
                x, y = self.map_xy(p[:, 0], p[:, 1])
                pts = list(zip(x.tolist(), y.tolist()))
                if len(pts) >= 3:
                    d.polygon(pts, fill=(46, 54, 68), outline=(84, 96, 116))
        self.map_base = np.asarray(img).copy()

    # -- 한 프레임 ------------------------------------------------------------
    def cell_rect(self, d, i, j):
        n = 1 << d
        x0 = round(j * self.rc.main_w / n)
        x1 = round((j + 1) * self.rc.main_w / n)
        y0 = round(i * self.main_h / n)
        y1 = round((i + 1) * self.main_h / n)
        return x0, y0, x1, y1

    def frame(self, t: int) -> np.ndarray:
        rc, L, P = self.rc, self.lib, self.plan
        a, b = P["offsets"][t], P["offsets"][t + 1]
        leaves = P["leaves"][a:b]
        canvas = np.empty((rc.height, rc.width, 3), np.uint8)
        canvas[:] = BG
        labels = []
        for d, i, j, e in leaves:
            x0, y0, x1, y1 = self.cell_rect(d, i, j)
            canvas[y0:y1, x0:x1] = self.patches.render(int(e), x1 - x0, y1 - y0)
            if x1 - x0 >= rc.label_min_cell:
                labels.append((x0, y0, x1 - x0, int(e)))
        # 칸 경계선
        for d, i, j, e in leaves:
            x0, y0, x1, y1 = self.cell_rect(d, i, j)
            cv2.rectangle(canvas, (x0, y0), (x1 - 1, y1 - 1), (0, 0, 0), 1)

        src = np.asarray(self.frames[t])
        self._panel_images(canvas, src, leaves)
        img = Image.fromarray(canvas)
        dr = ImageDraw.Draw(img)
        for x0, y0, w, e in labels:
            f = self.fonts(max(12, min(22, w // 13)))
            dr.text((x0 + 7, y0 + 5), L.place_name(e), font=f, fill=(255, 255, 255),
                    stroke_width=2, stroke_fill=(0, 0, 0))
        self._panel_text(dr, t, leaves)
        return np.asarray(img)

    def _panel_images(self, canvas, src, leaves):
        px, tw, th = self.px, 216, 162
        # 원본
        orig = cv2.resize(src, (tw, th), interpolation=cv2.INTER_AREA)
        canvas[100:100 + th, px:px + tw] = orig[:, :, None]
        # 마스크 비교: 선택된 패치들의 물/육지 모양 vs 원본
        sat = np.zeros((th, tw), bool)
        for d, i, j, e in leaves:
            n = 1 << d
            x0, x1 = round(j * tw / n), round((j + 1) * tw / n)
            y0, y1 = round(i * th / n), round((i + 1) * th / n)
            if x1 > x0 and y1 > y0:
                bits = self.lib.desc_bits(int(e)).astype(np.uint8)
                sat[y0:y1, x0:x1] = cv2.resize(bits, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST) > 0
        tgt = orig < 128
        cmp_ = np.empty((th, tw, 3), np.uint8)
        cmp_[sat & tgt] = WATER_OK
        cmp_[~sat & ~tgt] = LAND_OK
        cmp_[sat & ~tgt] = ERR_SAT_WATER
        cmp_[~sat & tgt] = ERR_SAT_LAND
        x2 = px + self.pw - tw
        canvas[100:100 + th, x2:x2 + tw] = cmp_
        cv2.rectangle(canvas, (px - 1, 99), (px + tw, 100 + th), (60, 68, 84), 1)
        cv2.rectangle(canvas, (x2 - 1, 99), (x2 + tw, 100 + th), (60, 68, 84), 1)
        # 지도
        mx, my, mw, mh = self.map_box
        m = self.map_base.copy()
        es = leaves[:, 3]
        xs, ys = self.map_xy(self.lib.lon[es], self.lib.lat[es])
        for x, y in zip(xs, ys):
            cv2.circle(m, (int(x), int(y)), 3, ACCENT, -1, cv2.LINE_AA)
        h = int(self.plan["highlight"][self._t])
        hx, hy = self.map_xy(self.lib.lon[h], self.lib.lat[h])
        cv2.circle(m, (int(hx), int(hy)), 9, (255, 255, 255), 2, cv2.LINE_AA)
        canvas[my:my + mh, mx:mx + mw] = m

    def _panel_text(self, dr: ImageDraw.ImageDraw, t: int, leaves):
        px, P, L = self.px, self.plan, self.lib
        f = self.fonts
        dr.text((px, 18), "BAD APPLE!!", font=f(30), fill=FG)
        dr.text((px, 56), self.region.subtitle, font=f(17), fill=DIM)
        dr.text((px, 78), "ORIGINAL", font=f(13), fill=DIM)
        dr.text((px + self.pw - 216, 78), "SATELLITE + MASK", font=f(13), fill=DIM)
        dr.text((px, 278), self.region.country, font=f(13), fill=DIM)

        h = int(P["highlight"][t])
        lat, lon = float(L.lat[h]), float(L.lon[h])
        y = 716
        dr.text((px, y), L.place_name(h), font=f(26), fill=FG)
        dr.text((px, y + 36), f"{lat:.3f}°N  {lon:.3f}°E   폭 ~{L.km[h]:.0f} km", font=f(16), fill=DIM)

        rows = [
            ("MATCH", f"{P['match'][t] * 100:.1f}%"),
            ("TILES", f"{len(leaves)}"),
            ("FRAME", f"{t + 1:,} / {self.total:,}"),
            ("PLACES", f"{int(P['places'][t]):,}"),
            (self.region.admin_label, f"{int(P['munis'][t])} / {self.n_munis}"),
            (self.region.prov_label, f"{int(P['provs'][t])} / {self.n_provs}"),
            ("이동 거리", f"{P['km'][t]:,.0f} km"),
        ]
        y = 790
        for i, (k, v) in enumerate(rows):
            cx = px + (i % 2) * (self.pw // 2)
            cy = y + (i // 2) * 52
            dr.text((cx, cy), k, font=f(13), fill=DIM)
            dr.text((cx, cy + 16), v, font=f(24), fill=ACCENT if k == "MATCH" else FG)
        yr = self.rc.imagery_year
        credit = (f"위성: Sentinel-2 cloudless {yr} by EOX (Copernicus Sentinel data {yr})\n"
                  f"물/육지: ESA WorldCover 2021 · {self.region.boundary_credit}\n"
                  "원곡: Bad Apple!! feat. nomico (Alstroemeria Records) · PV: Anira")
        dr.multiline_text((px, self.rc.height - 64), credit, font=f(11), fill=(110, 118, 130), spacing=5)

    def render(self, t: int) -> np.ndarray:
        self._t = t
        return self.frame(t)


# ---------------------------------------------------------------------------
def required_tiles(lib: Library, plan: dict, rc: C.RenderConfig, a: int, b: int):
    grid = MaskGrid()
    pairs = set()
    for t in range(a, b):
        for d, i, j, e in plan["leaves"][plan["offsets"][t]:plan["offsets"][t + 1]]:
            pairs.add((int(e), int(d)))
    keys = set()
    for e, d in pairs:
        cell_w = math.ceil(rc.main_w / (1 << d))
        z = zoom_for(int(lib.w[e]), cell_w)
        keys.update(tiles_for_patch(grid, int(lib.gx[e]), int(lib.gy[e]), int(lib.w[e]), z))
    return keys


def _encode_cmd(path: Path, rc: C.RenderConfig):
    return [ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{rc.width}x{rc.height}", "-r", str(rc.fps), "-i", "-",
            "-c:v", "libx264", "-preset", "medium", "-crf", str(rc.crf), "-pix_fmt", "yuv420p", str(path)]


def _render_chunk(args):
    a, b, rc, path, total = args
    lib = Library()
    plan = load_plan(rc.plan_path)
    frames, _ = load_frames()
    comp = Composer(rc, lib, plan, frames, total)
    proc = subprocess.Popen(_encode_cmd(path, rc), stdin=subprocess.PIPE)
    for t in range(a, b):
        proc.stdin.write(comp.render(t).tobytes())
    proc.stdin.close()
    proc.wait()
    return a, b


def run(rc: C.RenderConfig | None = None, workers: int = 0, out: str | None = None, audio: str | None = None,
        start: int | None = None, end: int | None = None, threads: int = 8):
    rc = rc or C.RenderConfig()
    lib = Library()
    plan = load_plan(rc.plan_path)
    _, meta = load_frames()
    rc.fps = meta["fps"]
    p0, p1 = int(plan["start"]), int(plan["end"])
    a = p0 if start is None else max(p0, start)
    b = p1 if end is None else min(p1, end)
    # plan 의 프레임 번호는 0 부터 시작한다고 가정
    if p0 != 0:
        raise SystemExit("render 는 0번 프레임부터 만든 plan 이 필요합니다 (match --start 0).")

    TileStore(rc.imagery_year).fetch(required_tiles(lib, plan, rc, a, b), threads=threads)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    n = b - a
    chunk = max(60, math.ceil(n / workers))
    jobs = []
    seg_prefix = Path(out).stem if out else C.REGION.out_name
    for k, s in enumerate(range(a, b, chunk)):
        jobs.append((s, min(s + chunk, b), rc, OUT_DIR / f"{seg_prefix}_seg_{k:03d}.mp4", meta["count"]))
    print(f"[render] 프레임 {a}..{b} 를 {len(jobs)}개 조각으로 렌더링 …", flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for s, e in ex.map(_render_chunk, jobs):
            print(f"[render] {s}..{e} 완료 ({time.time() - t0:.0f}s)", flush=True)

    out = Path(out) if out else OUT_DIR / f"{C.REGION.out_name}.mp4"
    lst = OUT_DIR / f"{out.stem}_segments.txt"
    lst.write_text("".join(f"file '{j[3].name}'\n" for j in jobs), encoding="utf-8")
    cmd = [ffmpeg_exe(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst)]
    if audio:
        cmd += ["-ss", f"{a / rc.fps:.3f}", "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k",
                "-shortest"]
    cmd += ["-c:v", "copy", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    for j in jobs:
        j[3].unlink(missing_ok=True)
    lst.unlink(missing_ok=True)
    print(f"[render] 완료 → {out} ({time.time() - t0:.0f}s)", flush=True)


def still(t: int, out: str, rc: C.RenderConfig | None = None):
    """한 프레임만 PNG 로 (미리보기/디버그용)."""
    rc = rc or C.RenderConfig()
    lib, plan = Library(), load_plan(rc.plan_path)
    frames, meta = load_frames()
    TileStore(rc.imagery_year).fetch(required_tiles(lib, plan, rc, t, t + 1))
    comp = Composer(rc, lib, plan, frames, meta["count"])
    Image.fromarray(comp.render(t)).save(out)
    print(f"[still] {out}")
