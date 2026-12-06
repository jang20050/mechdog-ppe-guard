"""2단계: 공개 PPE 모델 기본 성능 비교 (COM8 실시간, 모델 4개 나란히)

키: s = 원본 화면 저장(captures/),  q/ESC = 종료
실행: .venv\\Scripts\\python.exe compare.py [모델파일 ...]
"""
import os
import sys
import time

import cv2

import imgio
import numpy as np
from ultralytics import YOLO

from cam_com8 import Com8Camera
from ppe_rules import canon, judge

HERE = os.path.dirname(os.path.abspath(__file__))
CAPTURES = os.path.join(HERE, "captures")
os.makedirs(CAPTURES, exist_ok=True)
DEFAULT = ["sh17_yolo8s.pt", "killuminati_construction.pt", "nexus3_6cls.pt", "thalos_construction.pt"]
IMGSZ = 320          # 160x120 원본을 2배로 키워 추론
TILE = (480, 360)

COLORS = {"helmet": (0, 200, 0), "vest": (0, 220, 220), "boots": (200, 120, 0),
          "extra": (0, 0, 255), "person": (180, 180, 180),
          "no_helmet": (0, 0, 160), "no_vest": (0, 0, 160), "no_boots": (0, 0, 160)}
STATE_COLOR = {"OK": (0, 200, 0), "NG": (0, 0, 230), "NONE": (120, 120, 120)}


def run(model, rgb):
    r = model.predict(rgb[:, :, ::-1], imgsz=IMGSZ, conf=0.25, verbose=False)[0]
    out = []
    for b in r.boxes:
        name = model.names[int(b.cls)]
        out.append((canon(name), name, float(b.conf), b.xyxy[0].tolist()))
    return out


def draw(rgb, dets, verdict, title, ms):
    sx, sy = TILE[0] / rgb.shape[1], TILE[1] / rgb.shape[0]
    img = cv2.resize(rgb[:, :, ::-1], TILE, interpolation=cv2.INTER_LINEAR)
    for cat, name, c, (x1, y1, x2, y2) in dets:
        col = COLORS.get(cat, (90, 90, 90))
        p1, p2 = (int(x1 * sx), int(y1 * sy)), (int(x2 * sx), int(y2 * sy))
        cv2.rectangle(img, p1, p2, col, 2)
        cv2.putText(img, f"{name} {c:.2f}", (p1[0], max(12, p1[1] - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1)
    col = STATE_COLOR[verdict["state"]]
    cv2.rectangle(img, (0, 0), (TILE[0], 44), (0, 0, 0), -1)
    cv2.putText(img, f"{title}  {ms:.0f}ms", (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    h = verdict["have"]
    flags = " ".join(f"{k[0].upper()}:{'O' if h[k] else 'X'}" for k in h)
    extra = (" +" + ",".join(verdict["extras"])) if verdict["extras"] else ""
    cv2.putText(img, f"{verdict['state']}  {flags}{extra}", (6, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2)
    cv2.rectangle(img, (0, 0), (TILE[0] - 1, TILE[1] - 1), col, 3)
    return img


def main():
    names = sys.argv[1:] or DEFAULT
    models = [(n, YOLO(os.path.join(HERE, "models", n))) for n in names]
    cam = Com8Camera(os.environ.get("CAM_PORT", "COM8"))
    win = "PPE model compare (COM8)"
    last, rgb = -1, None
    blank = np.zeros((TILE[1], TILE[0], 3), np.uint8)
    grid = None
    while True:
        new, n = cam.read()
        if new is not None and n != last:
            rgb, last = new, n
            tiles = []
            for name, m in models:
                t = time.time()
                dets = run(m, rgb)
                tiles.append(draw(rgb, dets, judge(dets), name.replace(".pt", ""), (time.time() - t) * 1000))
            while len(tiles) % 2:
                tiles.append(blank)
            rows = [np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)]
            grid = np.vstack(rows)
        if grid is None:
            grid = np.zeros((TILE[1], TILE[0] * 2, 3), np.uint8)
            cv2.putText(grid, "connecting COM8...", (10, 180), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 200, 255), 2)
        cv2.imshow(win, grid)
        k = cv2.waitKey(10) & 0xFF
        if k in (ord("q"), 27) or cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
            break
        if k == ord("s") and rgb is not None:
            p = os.path.join(CAPTURES, time.strftime("%Y%m%d_%H%M%S") + f"_{last}.png")
            imgio.imwrite(p, rgb[:, :, ::-1])
            print("saved", p)
    cam.close()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
