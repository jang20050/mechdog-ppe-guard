"""한글 경로에서도 되는 이미지 읽기/쓰기 (cv2.imwrite/imread 는 '바탕 화면' 같은 경로에서 조용히 실패함)"""
import os

import cv2
import numpy as np


def imwrite(path, bgr):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ok, buf = cv2.imencode(os.path.splitext(path)[1] or ".png", np.ascontiguousarray(bgr))
    if not ok:
        raise IOError("이미지 인코딩 실패: " + path)
    with open(path, "wb") as f:
        f.write(buf.tobytes())
    return True


def imread(path):
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise IOError("이미지 읽기 실패: " + path)
    return img
