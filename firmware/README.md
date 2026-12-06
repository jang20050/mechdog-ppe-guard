# PPECam — 카메라 펌웨어 (ESP32-S3 비전 모듈)

> ⚠️ **아직 빌드·실기 검증 전인 소스입니다.** 개발 중에는 같은 USB 명령(`H`, `S`, `D`, `W`, `G`)을 가진
> 다른 펌웨어로 테스트했고, 이 파일은 그중 영상 송출·노출 조절 부분만 떼어 정리한 것입니다.
> 처음 올릴 때는 아래 순서대로 확인해 주세요.

## 하는 일
- 카메라 화면(160×120 RGB565)을 USB 시리얼로 보냄 (`S`)
- 센서 레지스터 읽기/쓰기 (`W`, `G`) → PC 에서 자동노출 목표 밝기·채도 조절
- 판정은 하지 않음 (PC `guard.py` 가 함)

USB 명령은 `PPECam.ino` 맨 위 주석 참고.

## 빌드·업로드 (arduino-cli, ESP32 Arduino 코어 2.0.17)
```
arduino-cli core install esp32:esp32@2.0.17
arduino-cli compile -b "esp32:esp32:esp32s3:PSRAM=opi,FlashSize=8M,PartitionScheme=default_8MB,FlashMode=qio" --output-dir build PPECam
arduino-cli upload -p COM8 -b "esp32:esp32:esp32s3:PSRAM=opi,FlashSize=8M,PartitionScheme=default_8MB,FlashMode=qio,UploadSpeed=115200" --input-dir build
```
- 비전 모듈 사양: ESP32-S3, PSRAM 8MB (OPI), Flash 8MB
- 이 보드의 USB-시리얼(CH340)에서는 업로드 속도 115200 만 안정적이었음

## 올리기 전에 원래 펌웨어 백업 (꼭)
```
python -m esptool --port COM8 --baud 460800 read-flash 0 0x800000 backup_8MB.bin
# 되돌리기
python -m esptool --port COM8 --baud 460800 write-flash 0 backup_8MB.bin
```
921600 에서는 CH340 이 데이터를 놓쳐서 460800 사용.

## 확인
```
python ../viewer.py          # 화면이 나오면 OK  (키 q 종료)
```
부팅 로그(115200)에 `camera PID 0x2145` (GC2145) 와 `PPECam ready` 가 나와야 함.

## 다른 카메라 센서
노출/채도 레지스터 번호(P1 0x13, P2 0xD1/0xD2)는 **GC2145 기준**입니다.
다른 센서(OV2640 등)면 `config.json` 의 `camera` 항목을 지워서 조절 없이 쓰고, `usecase.py` 기준값을 다시 측정하세요.
