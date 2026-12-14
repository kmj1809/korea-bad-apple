# Bad Apple!! — 대한민국 위성지도 버전

**Bad Apple!!** 그림자 PV의 모든 프레임을 **대한민국의 실제 위성사진**으로 다시 그리는 프로젝트입니다.
프레임의 **검은 부분은 바다·호수·강**, **흰 부분은 육지**로, 대한민국 해안선 중에서 모양이 가장 비슷한 곳을 찾아
쿼드트리 격자로 이어 붙입니다. ("Bad Apple!! but every frame is real satellite imagery of Vietnam" 영상과 같은 방식)

`--region north` 를 붙이면 같은 방식으로 **북한 버전**도 만들 수 있습니다. ([아래](#북한-버전) 참고)

![preview](docs/preview.jpg)

## 어떻게 동작하나

```
WorldCover 토지피복(10 m) ──► 물/육지 마스크 (z11 메르카토르, 약 62 m/px)
통계청 시군구 경계 ─────────► 지명 라벨, 영토 판정(북한·일본 땅 제외)
  (북한 버전: geoBoundaries 시·군 경계 → 중국·러시아·대한민국 땅 제외)
                                  │
                                  ▼
          해안·호수·강을 4~24 km 크기 4:3 창으로 훑기 (약 44만 개, 180° 회전 포함)
          → 창마다 물/육지 모양을 32x24 비트 디스크립터로 저장
                                  │
Bad Apple!! 프레임 ─► 쿼드트리 분할 (1x1 → 2x2 → … → 16x16)
                      칸마다: 거의 단색이면 먼바다/밝은 육지,
                              아니면 해밍 거리가 가장 작은 실제 장소 선택
                              정확도가 기준보다 낮으면 4등분해서 다시 찾기
                                  │
                                  ▼
          EOX Sentinel-2 cloudless 타일 내려받기 → 칸마다 잘라 붙이기
          → 마스크 기반 색보정(육지 밝게 / 물 어둡게) → HUD → 1920x1080 MP4
```

- **매칭**: 거친 16x12 디스크립터로 후보 384개를 추린 뒤 32x24(768 bit)로 정밀 비교합니다. `numpy.bitwise_count` 로 계산해서 별도 인덱스 라이브러리가 필요 없습니다.
- **깜빡임 줄이기**: 직전 프레임과 같은 칸이면, 점수 차이가 1.2%p 이내일 때 같은 장소를 유지합니다.
- **중복 방지**: 한 프레임 안에서 같은 장소를 두 번 쓰지 않습니다.
- **색보정**: 한국 육지는 대부분 짙은 숲이라 바다와 밝기 차이가 작습니다. 그래서 매칭에 쓴 물/육지 마스크로 육지는 밝게, 물은 어둡게 보정합니다 (`--grade 0` 이면 위성사진 원본 색).
- **HUD**: 원본 프레임, 위성 마스크 비교(빨강/하늘색 = 어긋난 곳), 지도 위 현재 장소, 정확도, 누적 장소 수, 시군구/시도 수, 이동 거리.

## 왜 파이썬인가

매칭은 numpy 비트 연산, 이미지 처리는 OpenCV, 지리 데이터는 rasterio, 인코딩은 ffmpeg가 맡습니다.
무거운 계산은 전부 C로 구현된 라이브러리 안에서 돌기 때문에 파이썬으로도 충분히 빠르고(12코어 기준 매칭 약 7분),
지리 데이터(GeoTIFF/GeoJSON) 생태계가 가장 잘 갖춰져 있어서 다른 언어를 쓸 이유가 없었습니다.

## 설치

Python 3.10 이상이 필요합니다. ffmpeg는 시스템에 없으면 `imageio-ffmpeg` 에 들어 있는 것을 씁니다.

```bash
pip install -r requirements.txt
```

한글 폰트가 필요합니다. Windows(맑은 고딕), macOS(Apple SD 산돌고딕 Neo), Linux(나눔고딕/Noto Sans CJK)는 자동으로 찾고,
없으면 `--font 경로` 로 지정하세요.

## 사용법

원본 **Bad Apple!! PV 영상(480x360, 30fps)과 음원은 이 저장소에 포함되어 있지 않습니다.** 직접 준비해서 경로를 넘겨주세요.

```bash
# 한 번에
python -m badapple_korea all --video badapple.mp4 --audio badapple.m4a

# 단계별
python -m badapple_korea prepare                 # WorldCover + 시군구 경계 → data/geo/   (약 1분)
python -m badapple_korea library                 # 해안 패치 라이브러리 → data/library.npz (수 초)
python -m badapple_korea frames --video badapple.mp4   # → data/frames.npy
python -m badapple_korea match                   # 쿼드트리 매칭 → data/plan.npz (12코어 약 7분)
python -m badapple_korea render --audio badapple.m4a   # 타일 다운로드(약 2.5만 개, 255 MB, 15분) + 렌더링(5분) → data/out/bad_apple_korea.mp4

# 미리보기
python -m badapple_korea still --frame 2000 --out preview.png
python -m badapple_korea render --start 1950 --end 2250 --audio badapple.m4a --out test.mp4
```

### 칸 크기를 바꾼 버전 따로 만들기

`--plan` 으로 매칭 결과 파일을 따로 두면 기존 결과를 덮어쓰지 않습니다. 예: 최대 8x8 칸 버전 (칸이 더 크고 지명이 잘 보이는 대신 윤곽은 덜 정밀함)

```bash
python -m badapple_korea match  --max-depth 3 --plan data/plan_8x8.npz
python -m badapple_korea render --plan data/plan_8x8.npz --audio badapple.m4a --out data/out/bad_apple_korea_8x8.mp4
```

### 북한 버전

모든 명령에 `--region north` 를 붙이면 북한 해안·호수·강으로 만듭니다. 중간 산출물(`geo`, `library.npz`, `plan.npz`)은
`data/north/` 에 따로 저장되므로 대한민국 버전 결과를 덮어쓰지 않고, 프레임(`data/frames.npy`)과 위성 타일 캐시(`data/tiles`)는 같이 씁니다.

```bash
# 한 번에
python -m badapple_korea all --region north --video badapple.mp4 --audio badapple.m4a

# 대한민국 버전을 이미 만들었다면 frames 단계는 건너뛰어도 됨
python -m badapple_korea prepare --region north   # WorldCover 9장 + 북한 시·군 경계 → data/north/geo/
python -m badapple_korea library --region north   # → data/north/library.npz (약 26만 개)
python -m badapple_korea match   --region north   # → data/north/plan.npz
python -m badapple_korea render  --region north --audio badapple.m4a   # → data/out/bad_apple_north_korea.mp4
```

- **행정구역**: geoBoundaries 의 북한 시·군 179개(ADM2)와 도 11개(ADM1)를 쓰고, 이름은 북한식 한글 표기로 바꿉니다
  ([`nk_names.py`](badapple_korea/nk_names.py), 예: 평북 룡천군, 함남 신포시 앞바다). 평양·남포·라선은 도 이름 없이 씁니다.
  원자료가 2019년 기준이라 그 뒤의 개편은 반영되지 않았습니다.
- **영토 판정**: 북한 시·군 경계 밖의 땅(중국, 러시아, 대한민국·서해5도)이 섞인 창은 쓰지 않습니다.
  그래서 압록강·두만강 국경 쪽 강변은 대부분 빠지고, 해안·대동강·청천강·저수지 위주로 고릅니다.
- 해안선이 대한민국보다 단순해서 후보 장소 수는 60% 정도입니다.

### 주요 옵션

| 옵션 | 설명 |
|---|---|
| `--region south/north` | 대한민국(기본) / 북한 |
| `--year 2016…2024` | Sentinel-2 cloudless 연도 (기본 2024). 라이선스 참고 |
| `--grade 0~1` | 물/육지 색보정 세기 (기본 0.75, 0 = 원본 색) |
| `--max-depth N` | 쿼드트리 최대 깊이 (기본 4 → 16x16 칸, 3 → 8x8 칸) |
| `--plan 경로` | 매칭 결과 파일 (기본 `data/plan.npz`) |
| `--no-rotate` | 180° 돌린 장소를 쓰지 않음 (모든 칸이 북쪽 위) |
| `--wetland-as-water` | 습지(일부 갯벌)도 물로 취급 (`prepare` 다시 실행 필요: `data/geo` 삭제) |
| `--workers N` | 프로세스 수 (기본 CPU-1) |
| `--crf N` | x264 화질 (기본 18 → 약 630 MB. 위성사진은 압축이 잘 안 되니 용량을 줄이려면 23~26) |

매칭 기준(깊이별 허용 정확도, 후보 수 등)은 [`badapple_korea/config.py`](badapple_korea/config.py) 의 `MatchConfig` 에 있습니다.

## 데이터 출처와 라이선스

| 데이터 | 출처 | 라이선스 |
|---|---|---|
| 위성사진 | [Sentinel-2 cloudless](https://s2maps.eu) by EOX IT Services GmbH (Contains modified Copernicus Sentinel data) | 2016년판 CC BY 4.0, **2018년 이후판 CC BY-NC-SA 4.0 (비상업)** |
| 물/육지 | [ESA WorldCover 2021 v200](https://esa-worldcover.org) | CC BY 4.0 |
| 행정구역 | 통계청 SGIS 2018 시군구 경계 ([southkorea-maps](https://github.com/southkorea/southkorea-maps)) | 공공누리 제1유형 |
| 행정구역 (북한) | [geoBoundaries](https://www.geoboundaries.org) PRK ADM1/ADM2 (원자료: OCHA ROAP, WFP) | CC BY 3.0 IGO |
| 원곡·원본 PV | Bad Apple!! feat. nomico (Alstroemeria Records), 그림자 PV: Anira / 원작: ZUN | 저장소에 포함하지 않음 |

결과 영상을 수익화하는 등 **상업적으로 쓰려면 `--year 2016`** 을 쓰거나 EOX의 상업 라이선스를 확인하세요.
이 저장소의 **코드만** MIT 라이선스입니다.
