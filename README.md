# mechdog-ppe-guard

MechDog 비전 카메라로 **안전보호구 착용 여부**를 판정하고 MechDog 눈 색으로 알려줍니다.

| MechDog 눈 | 조건 |
|---|---|
| 🟢 초록 | 안전모 + 형광조끼 + **검정** 안전화 모두 착용, 다른 장비 없음 |
| 🔴 빨강 | 셋 중 하나라도 없음 / 흰 신발(일반 신발) / 필요 없는 장비(주황 장갑, 마스크, 고글, 귀마개 등) 착용 |
| ⚫ 꺼짐 | 사람 안 보임 |

재학습(fine-tuning) 없이 **공개 PPE 모델(SH17 YOLOv8) + 현장 조건에 맞춘 규칙**으로 판정합니다.

```
 ESP32-S3 비전 카메라 ──USB(160x120 화면)──▶  PC: guard.py  ──USB(MicroPython REPL)──▶  MechDog 눈 LED
   (firmware/PPECam)                        YOLO 검출 + 색 규칙                       (보드 파일은 안 바꿈)
```
판정은 **PC 에서** 합니다. 카메라는 화면을 보내고 노출만 조절합니다.

---

## 준비물
- Hiwonder MechDog (ESP32, MicroPython 기본 펌웨어) — USB 연결 (예: COM7)
- MechDog ESP32-S3 비전 모듈 (GC2145 센서) — USB 연결 (예: COM8)
- Windows PC, Python 3.12

## 설치
```
git clone https://github.com/jang20050/mechdog-ppe-guard
cd mechdog-ppe-guard
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python download_models.py
```
> Windows **스마트 앱 컨트롤**이 켜져 있으면 최신 torch(2.9+)의 DLL 이 차단됩니다 → 위처럼 2.5.1 사용.

## 카메라 펌웨어
비전 모듈에 USB 화면 송출 펌웨어가 있어야 합니다 → [`firmware/README.md`](firmware/README.md)
(올리기 전에 원래 펌웨어 백업 방법도 거기 있습니다)

## 실행
```
.venv\Scripts\python guard.py --cam COM8 --dog COM7
```
카메라 화면만 보려면: `set CAM_PORT=COM8` 후 `.venv\Scripts\python viewer.py`
```
```
- 연결하면 MechDog 에서 돌던 `main.py` 를 멈추고 PC 가 눈 색을 바꿉니다. 종료(q)하면 보드를 소프트 리셋 → 원래 `main.py` 로 돌아갑니다.
- MechDog 없이 화면만: `guard.py --no-dog`

### 판정 창 키
| 키 | 기능 |
|---|---|
| `m` | 색 마스크 겹쳐 보기 (청록=형광조끼, 분홍=주황 장갑, 파랑=어두움, 노랑=흰색) |
| `1` / `2` | 지금 화면을 '초록이어야 함' / '빨강이어야 함' 으로 저장 → `eval.py` 채점에 포함 |
| `s` | 화면 저장 |
| `q` | 종료 |

---

## 판정 방법

| 항목 | 방법 |
|---|---|
| 사람 | SH17 `person` 중 **머리(head/helmet/face)가 위쪽에 있는 것만** (옷걸이 마네킹 제외) |
| 안전모 | SH17 `helmet` |
| 형광조끼 | SH17 `safety-vest` **또는** 몸통(사람 박스 위 15~70%)의 형광 노랑 비율 |
| 안전화 | 발 띠(사람 박스 아래 10%)에서 바닥보다 확실히 **어두운** 픽셀 → 검정 안전화 / 확실히 **흰** 픽셀 → 일반 신발 |
| 주황 장갑 | 사람 박스 양손 위치의 **진한 주황** 픽셀 수 (모델 손 검출은 불안정해서 위치 고정 영역 사용) + SH17 `gloves` 0.5 이상 |
| 기타 장비 | SH17 `glasses`, `face-mask`, `ear-mufs`, `face-guard`, `medical-suit`, `safety-suit` |
| 흔들림 방지 | 좌우 반전 추론을 합쳐 놓침 줄임, 최근 6장 중 4장 이상 OK 일 때만 초록 |

### 카메라 노출 (중요)
기본 노출에서는 화면이 과노출되어 형광조끼가 거의 흰색으로, 피부·갈색 벽이 주황 장갑과 비슷하게 찍혔습니다.
`config.json` 의 `camera` 로 **자동노출 목표 34 / 채도 76** 을 적용해서 해결했습니다 (GC2145 레지스터, 기본값 64 / 48).

| 노출 / 채도 | 규칙 정답률 (18장) | 비고 |
|---|---|---|
| 64 / 48 (기본) | 15/18 | 장갑 구분 불가 |
| 44 / 64 | 18/18 | 장갑 구분 애매 |
| **34 / 76** | **18/18** | 조끼·장갑·안전화 모두 여유 있게 구분 |

측정값 (34 / 76):

| 항목 | 착용 | 미착용 | 기준 |
|---|---|---|---|
| 몸통 형광 노랑 비율 | 0.20~0.27 | 0.03~0.04 | 0.12 |
| 발 띠 어두운 비율 | 검정 0.20~0.22 | 흰 신발 0.05~0.07 | 0.10 |
| 양손 진한 주황 픽셀 (합) | 49~58 | 최대 26 | 36 |

---

## 다른 로봇 / 다른 장소에서 쓸 때 (꼭 읽기)
기준값은 **한 환경에서 측정한 값**입니다 (모니터에 띄운 3D 장면을 카메라로 촬영, 160×120).
조명·카메라 위치·거리·실제 사람·장비 색이 바뀌면 **다시 측정**해야 합니다.

1. **장면별 자동 촬영** — 안내대로 장면을 맞추고 SPACE (노출 3단계 × 3장씩 저장)
   ```
   .venv\Scripts\python capture_session.py
   ```
   장면: 3종 착용 / +장갑 / 조끼 없음 / 안전모 없음 / 흰 신발 / 아무것도 없음 → `captures/session/<노출>/`
2. **채점** — `config.json` 의 `camera_profile` 폴더 + `captures/ok`, `captures/ng`
   ```
   .venv\Scripts\python eval.py
   ```
3. 틀리면 `usecase.py` 의 `DEFAULT_COLORS` 기준값을 조정 (각 값 옆 주석에 측정 근거)
4. 노출을 바꾸면 `config.json` 의 `camera` 와 `camera_profile` 을 같이 바꾸기

`captures/session/` 에는 개발 때 찍은 기준 장면 54장이 들어 있습니다 (eval 18/18 재현용).

### 여러 모델 비교
```
.venv\Scripts\python download_models.py --all
.venv\Scripts\python compare.py
```
4개 공개 PPE 모델을 같은 화면에 나란히 보여줍니다. 개발 때는 SH17 yolo8 이 가장 나았습니다.

---

## 알려진 한계
- 160×120 저해상도 → 사람이 화면에 **머리부터 발까지** 들어와야 하고, 1~2 m 이내 권장
- 장갑을 **한 손에만** 낀 경우는 검증 데이터가 없음
- 규칙 기준값은 같은 데이터로 맞추고 채점했음 → 새 환경에서는 재측정 필요
- `firmware/PPECam` 은 아직 실기 검증 전 (firmware/README.md 참고)
- 노출/채도 레지스터는 GC2145 기준

## 파일
| 파일 | 역할 |
|---|---|
| `guard.py` | 실시간 판정 + MechDog 눈 색 |
| `usecase.py` | 색 규칙, 좌우 반전 추론, 기준값 |
| `ppe_rules.py` | 모델 클래스 → 공통 카테고리 매핑 |
| `cam_com8.py` | 카메라 USB 수신 (자동 재연결, 레지스터 설정) |
| `mechdog_led.py` | MechDog 눈 LED (raw REPL, `Hiwonder_IIC.I2CSonar.setRGB`) |
| `capture_session.py` | 장면 × 노출 자동 촬영 |
| `eval.py` | 저장 장면 채점 |
| `compare.py` | 공개 모델 비교 |
| `viewer.py` | 카메라 화면 보기 |
| `download_models.py` | 공개 모델 가중치 받기 |
| `imgio.py` | 한글 경로에서도 되는 이미지 저장/읽기 |
| `config.json` | 포트, 모델, 신뢰도 기준, 카메라 노출 |
| `firmware/PPECam` | 카메라 펌웨어 소스 |

## 라이선스
- 이 저장소 코드: AGPL-3.0 (Ultralytics YOLO 가 AGPL-3.0)
- 모델 가중치는 포함하지 않음 — `download_models.py` 가 각 원본에서 받습니다. 각 모델/데이터셋의 라이선스를 따르세요.
  - SH17: https://github.com/ahmadmughees/SH17dataset
