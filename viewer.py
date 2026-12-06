"""1단계: COM8 비전 카메라 실시간 보기

키:  s = 현재 화면 저장(captures/, 원본 160x120),  q / ESC = 종료
실행: python viewer.py
"""
import os
import time

import cv2

import imgio
import numpy as np

from cam_com8 import Com8Camera

HERE = os.path.dirname(os.path.abspath(__file__))
CAPTURES = os.path.join(HERE, "captures")
os.makedirs(CAPTURES, exist_ok=True)
WIN = "MechDog Vision (COM8)"
SCALE = 4

cam = Com8Camera(os.environ.get("CAM_PORT", "COM8"))
cv2.namedWindow(WIN)
last = -1
view = np.zeros((480, 640, 3), np.uint8)
rgb = None
while True:
    rgb_new, n = cam.read()
    if rgb_new is not None and n != last:
        rgb, last = rgb_new, n
        view = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), None, fx=SCALE, fy=SCALE,
                          interpolation=cv2.INTER_LINEAR)
        cv2.putText(view, f"{rgb.shape[1]}x{rgb.shape[0]}  {cam.fps:.1f} fps  #{n}", (10, 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    elif rgb is None:
        view[:] = 0
        cv2.putText(view, "connecting COM8... " + cam.error[:40], (10, 240),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 200, 255), 2)
    cv2.imshow(WIN, view)
    k = cv2.waitKey(30) & 0xFF
    if k in (ord("q"), 27) or cv2.getWindowProperty(WIN, cv2.WND_PROP_VISIBLE) < 1:
        break
    if k == ord("s") and rgb is not None:
        p = os.path.join(CAPTURES, time.strftime("%Y%m%d_%H%M%S") + f"_{last}.png")
        imgio.imwrite(p, cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        print("saved", p)
cam.close()
cv2.destroyAllWindows()
