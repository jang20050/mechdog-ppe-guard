"""장면별 x 카메라 노출별 자동 촬영 → 가장 잘 구분되는 노출/기준값 찾기용

화면 위 안내대로 장면을 맞추고 SPACE → 노출 설정 3가지로 각 3장씩 자동 저장
저장: captures/session/<설정이름>/<장면>_<번호>.png
키: SPACE = 이 장면 촬영,  n = 이 장면 건너뛰기,  q/ESC = 종료
실행: .venv\\Scripts\\python.exe capture_session.py
"""
import os
import time

import cv2

import imgio
import numpy as np

from cam_com8 import Com8Camera

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "captures", "session")

# (이름, AEC 목표 밝기 P1 0x13, 채도 P2 0xD1/D2)   기본값 = 64 / 48
SETTINGS = [("ae64_s48", 64, 48), ("ae44_s64", 44, 64), ("ae34_s76", 34, 76)]

# (파일 이름, 정답, 화면 안내)
SCENES = [
    ("ok_all3", "ok", "helmet + vest + BLACK safety shoes, NO gloves"),
    ("ng_gloves", "ng", "helmet + vest + black shoes + ORANGE GLOVES"),
    ("ng_novest", "ng", "helmet + black shoes, NO vest (no gloves)"),
    ("ng_nohelmet", "ng", "vest + black shoes, NO helmet (no gloves)"),
    ("ng_white", "ng", "helmet + vest + WHITE shoes (no gloves)"),
    ("ng_nothing", "ng", "nothing: white T-shirt, white shoes"),
]


def apply(cam, ae, sat):
    cam.set_reg(1, 0x13, ae)
    cam.set_reg(2, 0xD1, sat)
    cam.set_reg(2, 0xD2, sat)


def wait_frames(cam, k, timeout=6):
    """설정 바뀐 뒤 새 화면 k 장 (자동노출 안정 시간 포함)"""
    _, n0 = cam.read()
    t = time.time()
    while time.time() - t < timeout:
        img, n = cam.read()
        if n - n0 >= k:
            return img
        time.sleep(0.03)
    return cam.read()[0]


def main():
    cam = Com8Camera(os.environ.get("CAM_PORT", "COM8"))
    win = "capture session (COM8)"
    apply(cam, SETTINGS[0][1], SETTINGS[0][2])
    i = 0
    while i < len(SCENES):
        name, want, guide = SCENES[i]
        img, _ = cam.read()
        view = np.zeros((480, 640, 3), np.uint8) if img is None else \
            cv2.resize(img[:, :, ::-1], (640, 480), interpolation=cv2.INTER_LINEAR)
        cv2.rectangle(view, (0, 0), (640, 70), (0, 0, 0), -1)
        cv2.putText(view, f"[{i + 1}/{len(SCENES)}] {name}  (expected {want.upper()})", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2)
        cv2.putText(view, guide, (10, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
        cv2.putText(view, "SPACE = capture   n = skip   q = quit", (10, 470), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                    (0, 255, 0), 1)
        cv2.imshow(win, view)
        k = cv2.waitKey(30) & 0xFF
        if k in (ord("q"), 27):
            break
        if k == ord("n"):
            i += 1
            continue
        if k != ord(" "):
            continue
        for sname, ae, sat in SETTINGS:
            apply(cam, ae, sat)
            wait_frames(cam, 8)                     # 자동노출 안정
            d = os.path.join(OUT, sname)
            os.makedirs(d, exist_ok=True)
            for j in range(3):
                f = wait_frames(cam, 2)
                imgio.imwrite(os.path.join(d, f"{name}_{j}.png"), f[:, :, ::-1])
                cv2.imshow(win, cv2.resize(f[:, :, ::-1], (640, 480)))
                cv2.waitKey(1)
            print("saved", sname, name)
        apply(cam, SETTINGS[0][1], SETTINGS[0][2])
        wait_frames(cam, 6)
        i += 1
    cam.close()
    cv2.destroyAllWindows()
    print("done")


if __name__ == "__main__":
    main()
