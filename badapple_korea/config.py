"""프로젝트 전역 설정값.

대부분의 값은 CLI 옵션으로 덮어쓸 수 있지만, 여기 모아두면 한눈에 보기 쉽다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# ---------------------------------------------------------------------------
# 지리 범위 / 격자
# ---------------------------------------------------------------------------
# 대한민국 전체(독도 포함)를 덮는 경위도 상자
BBOX_LON = (124.0, 132.0)
BBOX_LAT = (33.0, 39.0)

# 물/육지 마스크를 만드는 웹 메르카토르 줌 레벨 (z11 ≈ 위도 36°에서 픽셀당 62 m)
MASK_ZOOM = 11

# 위성 이미지를 받아올 최대 줌 (Sentinel-2 해상도 10 m → z14 ≈ 7.7 m/px 가 한계)
MAX_IMAGERY_ZOOM = 14

# ---------------------------------------------------------------------------
# 데이터 소스
# ---------------------------------------------------------------------------
WORLDCOVER_URL = (
    "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
    "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
)
WORLDCOVER_TILES = ["N33E123", "N33E126", "N33E129", "N36E123", "N36E126", "N36E129"]

BOUNDARY_URL = (
    "https://raw.githubusercontent.com/southkorea/southkorea-maps/master/"
    "kostat/2018/json/skorea-municipalities-2018-geo.json"
)

# EOX Sentinel-2 cloudless. 2016년판(레이어 "s2cloudless")만 CC BY 4.0이고,
# 2018년 이후 판은 CC BY-NC-SA 4.0 (비상업적 이용) 이다. README 참고.
IMAGERY_LAYERS = {
    "2016": "s2cloudless_3857",
    **{y: f"s2cloudless-{y}_3857" for y in ["2018", "2019", "2020", "2021", "2022", "2023", "2024"]},
}
IMAGERY_URL = "https://tiles.maps.eox.at/wmts/1.0.0/{layer}/default/g/{z}/{y}/{x}.jpg"
USER_AGENT = "badapple-korea/0.1 (+https://github.com/; hobby project)"

# ---------------------------------------------------------------------------
# 패치 라이브러리
# ---------------------------------------------------------------------------
# 후보 패치 너비(z11 픽셀). 높이는 4:3 비율로 0.75배. 32의 배수여야 한다.
PATCH_WIDTHS = [64, 96, 128, 192, 256, 384]   # ≈ 4, 6, 8, 12, 16, 24 km
DESC_W, DESC_H = 32, 24                         # 정밀 디스크립터 (768 bit)
COARSE_W, COARSE_H = 16, 12                     # 거친 디스크립터 (192 bit)

# ---------------------------------------------------------------------------
# 시도 코드 → 짧은 이름 (통계청 2018 코드 앞 두 자리)
# ---------------------------------------------------------------------------
PROVINCES = {
    "11": "서울", "21": "부산", "22": "대구", "23": "인천", "24": "광주",
    "25": "대전", "26": "울산", "29": "세종", "31": "경기", "32": "강원",
    "33": "충북", "34": "충남", "35": "전북", "36": "전남", "37": "경북",
    "38": "경남", "39": "제주",
}


@dataclass
class RenderConfig:
    width: int = 1920
    height: int = 1080
    main_w: int = 1440          # 왼쪽 위성 모자이크 영역 (4:3)
    fps: float = 30.0
    imagery_year: str = "2024"
    font_path: str | None = None
    crf: int = 18
    label_min_cell: int = 170   # 이보다 작은 셀에는 지명 라벨을 그리지 않는다
    grade: float = 0.75         # 물/육지 마스크 기반 색보정 세기 (0 = 원본 색)
    plan_path: str | None = None  # 매칭 결과 파일 (기본 data/plan.npz)


@dataclass
class MatchConfig:
    max_depth: int = 4                          # 0 → 1x1, 4 → 16x16
    # 깊이별 허용 정확도. 이보다 낮으면 셀을 4등분한다.
    accept: tuple = (0.988, 0.978, 0.966, 0.95, 0.0)
    uniform_eps: float = 0.004                  # 이 비율 이하로 섞이면 단색 셀
    topk: int = 384                             # 거친 검색 후보 수
    sticky_margin: float = 0.012                # 직전 프레임 패치 유지 허용 오차
    allow_rot180: bool = True
    seed: int = 1234
    plan_path: str | None = None                # 매칭 결과 파일 (기본 data/plan.npz)
    extra: dict = field(default_factory=dict)
