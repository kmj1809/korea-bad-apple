"""원본 Bad Apple!! 영상을 흑백 프레임 배열(npy)로 풀어 둔다."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from . import config as C

FRAMES_PATH = C.DATA / "frames.npy"
FRAMES_META = C.DATA / "frames.json"
FW, FH = 480, 360


def ffmpeg_exe() -> str:
    import shutil

    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def probe_fps(video: Path) -> float:
    out = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(video)], capture_output=True, text=True,
                         encoding="utf-8", errors="replace").stderr
    import re

    m = re.search(r"(\d+(?:\.\d+)?) fps", out)
    return float(m.group(1)) if m else 30.0


def run(video: str):
    video = Path(video)
    fps = probe_fps(video)
    print(f"[frames] {video.name} 디코딩 중 ({fps} fps) …", flush=True)
    cmd = [ffmpeg_exe(), "-v", "error", "-i", str(video), "-vf", f"scale={FW}:{FH}:flags=area",
           "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, FH, FW)
    np.save(FRAMES_PATH, frames)
    with open(FRAMES_META, "w") as f:
        json.dump({"fps": fps, "count": int(len(frames)), "source": str(video)}, f)
    print(f"[frames] {len(frames)}개 프레임 저장 → {FRAMES_PATH}", flush=True)


def load():
    meta = json.load(open(FRAMES_META))
    return np.load(FRAMES_PATH, mmap_mode="r"), meta
