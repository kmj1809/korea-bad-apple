"""프로젝트 전역 설정값.

대부분의 값은 CLI 옵션으로 덮어쓸 수 있지만, 여기 모아두면 한눈에 보기 쉽다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


# ---------------------------------------------------------------------------
# 지역 (대한민국 / 북한)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Region:
    key: str
    country: str                 # HUD 지도 제목
    subtitle: str                # HUD 부제
    bbox_lon: tuple              # 마스크 격자가 덮는 경위도 상자
    bbox_lat: tuple
    worldcover_tiles: tuple      # 3°x3° WorldCover 타일 (남서쪽 모서리 이름)
    map_bounds: tuple            # HUD 지도 범위 (lon0, lon1, lat0, lat1)
    map_lat: float               # HUD 지도 가로 축척 기준 위도
    admin_label: str             # HUD 통계 이름 (시군구 / 시·군)
    prov_label: str              # HUD 통계 이름 (시도 / 도·직할시)
    out_name: str                # 결과 영상 파일 이름(확장자 제외)
    data_dir: Path               # 지역별 중간 산출물(geo, library, plan) 위치
    boundary_credit: str


REGIONS = {
    "south": Region(
        key="south", country="대한민국", subtitle="대한민국 위성지도 버전",
        # 대한민국 전체(독도 포함)
        bbox_lon=(124.0, 132.0), bbox_lat=(33.0, 39.0),
        worldcover_tiles=("N33E123", "N33E126", "N33E129", "N36E123", "N36E126", "N36E129"),
        map_bounds=(124.5, 131.95, 33.05, 38.7), map_lat=36.0,
        admin_label="시군구", prov_label="시도", out_name="bad_apple_korea",
        data_dir=DATA,  # 예전 경로 그대로 (data/geo, data/library.npz, data/plan.npz)
        boundary_credit="경계: 통계청 SGIS (공공누리 1유형)",
    ),
    "north": Region(
        key="north", country="북한", subtitle="북한 위성지도 버전",
        # 북한 전체 + 압록강·두만강 건너편까지 (국경 밖 땅을 가려내려면 그쪽 물/육지도 필요)
        bbox_lon=(124.0, 131.0), bbox_lat=(37.4, 43.1),
        worldcover_tiles=("N36E123", "N36E126", "N36E129", "N39E123", "N39E126", "N39E129",
                          "N42E123", "N42E126", "N42E129"),
        map_bounds=(124.1, 130.8, 37.55, 43.05), map_lat=40.0,
        admin_label="시·군", prov_label="도·직할시", out_name="bad_apple_north_korea",
        data_dir=DATA / "north",
        boundary_credit="경계: geoBoundaries / OCHA ROAP·WFP (CC BY 3.0 IGO)",
    ),
}

# 지역은 환경 변수로 정한다. 그래야 Windows/macOS 에서 spawn 으로 뜨는 작업 프로세스도
# 같은 지역 설정을 import 시점에 그대로 받는다. (__main__ 의 --region 이 이 값을 설정)
REGION = REGIONS[os.environ.get("BADAPPLE_REGION", "south")]
RDATA = REGION.data_dir

# ---------------------------------------------------------------------------
# 지리 범위 / 격자
# ---------------------------------------------------------------------------
BBOX_LON = REGION.bbox_lon
BBOX_LAT = REGION.bbox_lat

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
WORLDCOVER_TILES = list(REGION.worldcover_tiles)

BOUNDARY_URL = (
    "https://raw.githubusercontent.com/southkorea/southkorea-maps/master/"
    "kostat/2018/json/skorea-municipalities-2018-geo.json"
)

# 북한 시·군(ADM2, 179개)과 도(ADM1) 경계. OCHA ROAP/WFP 자료를 geoBoundaries 가 정리한 것.
# 저장소에는 Git LFS 로 들어 있어서 media.githubusercontent.com 으로 받아야 한다.
NK_BOUNDARY_URL = (
    "https://media.githubusercontent.com/media/wmgeolab/geoBoundaries/main/releaseData/gbOpen/PRK/"
    "{adm}/geoBoundaries-PRK-{adm}.geojson"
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
