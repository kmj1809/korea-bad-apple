"""python -m badapple_korea <명령> …

명령:
    prepare   WorldCover 물/육지 마스크 + 행정구역 경계 준비
    library   해안 패치 라이브러리(디스크립터) 생성
    frames    원본 Bad Apple!! 영상을 프레임으로 풀기   (--video 필요)
    match     프레임마다 쿼드트리 + 패치 매칭
    render    위성 타일 다운로드 + 영상 렌더링         (--audio 권장)
    still     한 프레임만 PNG 로 렌더링                (--frame, --out)
    all       위 과정을 한 번에                         (--video, --audio)

지역:
    --region south   대한민국 (기본)
    --region north   북한     (중간 산출물은 data/north/ 에 따로 저장)
"""
from __future__ import annotations

import argparse
import os
import sys

REGION_CHOICES = ("south", "north")


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    # 지역은 config 를 import 하기 전에 정해야 한다 (작업 프로세스도 환경 변수로 물려받음)
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--region", choices=REGION_CHOICES, default=os.environ.get("BADAPPLE_REGION", "south"))
    os.environ["BADAPPLE_REGION"] = pre.parse_known_args(argv)[0].region
    from . import config as C

    ap = argparse.ArgumentParser(prog="python -m badapple_korea", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["prepare", "library", "frames", "match", "render", "still", "all"])
    ap.add_argument("--region", choices=REGION_CHOICES, default=C.REGION.key,
                    help="south = 대한민국 (기본), north = 북한")
    ap.add_argument("--video", help="원본 Bad Apple!! 영상 파일 (480x360 권장)")
    ap.add_argument("--audio", help="결과 영상에 넣을 음원 파일 (생략하면 무음)")
    ap.add_argument("--out", help="출력 파일 경로")
    ap.add_argument("--workers", type=int, default=0, help="프로세스 수 (기본: CPU-1)")
    ap.add_argument("--start", type=int, default=None, help="렌더링 시작 프레임")
    ap.add_argument("--end", type=int, default=None, help="렌더링 끝 프레임(미포함)")
    ap.add_argument("--frame", type=int, default=0, help="still 에서 그릴 프레임 번호")
    ap.add_argument("--year", default="2024", choices=sorted(C.IMAGERY_LAYERS), help="Sentinel-2 cloudless 연도")
    ap.add_argument("--font", help="한글 폰트 경로 (.ttf/.otf/.ttc)")
    ap.add_argument("--crf", type=int, default=18, help="x264 화질 (낮을수록 고화질)")
    ap.add_argument("--max-depth", type=int, default=4, help="쿼드트리 최대 깊이 (4 → 16x16 칸)")
    ap.add_argument("--no-rotate", action="store_true", help="180° 회전한 패치를 쓰지 않음 (모두 북쪽이 위)")
    ap.add_argument("--wetland-as-water", action="store_true", help="습지(갯벌 일부)를 물로 취급")
    ap.add_argument("--grade", type=float, default=0.75, help="물/육지 색보정 세기 0~1 (0 = 위성사진 원본 색)")
    ap.add_argument("--plan", help="매칭 결과 파일 경로 (기본 data/plan.npz, 북한 data/north/plan.npz). 설정별로 따로 두고 싶을 때")
    ap.add_argument("--threads", type=int, default=8, help="타일 다운로드 동시 연결 수")
    a = ap.parse_args(argv)

    mc = C.MatchConfig(max_depth=a.max_depth, allow_rot180=not a.no_rotate, plan_path=a.plan)
    if a.max_depth != 4:
        base = list(mc.accept[:-1])
        mc.accept = tuple((base + [base[-1]] * a.max_depth)[: a.max_depth] + [0.0])
    rc = C.RenderConfig(imagery_year=a.year, font_path=a.font, crf=a.crf, grade=a.grade, plan_path=a.plan)

    if a.command in ("prepare", "all"):
        from . import prepare
        prepare.run(wetland_as_water=a.wetland_as_water)
    if a.command in ("library", "all"):
        from . import library
        library.run()
    if a.command in ("frames", "all"):
        if not a.video:
            ap.error("--video 가 필요합니다")
        from . import frames
        frames.run(a.video)
    if a.command in ("match", "all"):
        from . import match
        match.run(mc, workers=a.workers)
    if a.command in ("render", "all"):
        from . import render
        render.run(rc, workers=a.workers, out=a.out, audio=a.audio, start=a.start, end=a.end, threads=a.threads)
    if a.command == "still":
        from . import render
        render.still(a.frame, a.out or f"frame_{a.frame:05d}.png", rc)


if __name__ == "__main__":
    main()
