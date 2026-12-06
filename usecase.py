"""Use-case 대응 레이어 — 이 현장의 장비 색 기준으로 판정 (재학습 없음)

현장 조건
  안전화 = 검정,  일반 신발(미착용) = 흰색
  안전장갑 = 주황 (불필요 장비)
  형광조끼 = 형광 노랑/연두 (흰 티 위에 착용)
카메라 = GC2145, config.json camera: aec_target 34 / saturation 76 (모니터 촬영 과노출 줄임)
  아래 기준값은 이 카메라 설정에서 측정한 값 (captures/session/ae34_s76)

1) 좌우 반전 추론(flip TTA): 원본 + 좌우반전 검출 합침
2) 색 규칙 (HSV, OpenCV H 0~180)
   vest  : 사람 박스 몸통(위 15%~70%)의 형광 노랑 비율
   glove : 사람 박스 양손 위치의 진한 주황 픽셀 수
   shoe  : 사람 박스 맨 아래 10%(발 띠)에서 바닥보다 어두운/흰 픽셀 비율
색 범위는 config.json 의 "colors" 로 덮어쓸 수 있음, 화면 보정값은 refs/colors.json
"""
import copy
import json
import os

import cv2
import numpy as np
import torch
import torchvision

DEFAULT_COLORS = {
    # 형광조끼: 몸통 노랑 비율  (측정 ae34_s76: 착용 0.20~0.27 / 미착용 0.03~0.04)
    "vest": {"ranges": [[[22, 55, 120], [48, 255, 255]]],
             "yellow_white": None,       # 과노출 화면용(G>=200 노란기 흰색). 노출 낮춘 지금은 끔
             "min_ratio": 0.12, "min_blob": 120},
    # 주황 장갑: 진한 주황(S150+, V120+)만 — 맨손 피부(덜 진함)·갈색 벽(어두움) 제외
    #   사람 박스 양손 위치 픽셀 수, 사람 크기 34x99 기준으로 환산
    #   측정 ae34_s76: 장갑 L24~29 / R25~27,  맨손 L7~17 / R1~8
    "glove": {"ranges": [[[0, 150, 120], [22, 255, 255]], [[172, 150, 120], [180, 255, 255]]],
              "zone_y": [0.42, 0.62], "zone_x": 0.30,
              "min_side_L": 22, "min_side_R": 20, "min_sum": 36},
    # 안전화: 발 띠(사람 박스 아래 10%)  어두움 = V < 바닥V*0.63,  흰색 = V >= 바닥V+40 & S<=60
    #   측정 ae34_s76 (띠 ≈ 408px): 검정 안전화 어두운 68~73·흰 0~3 / 흰 신발 어두운 16~24·흰 21~32
    "shoe_rel": {"dark_k": 0.63, "white_dv": 40, "white_s_max": 60},
    "shoe_strip": {"black_dark": 0.10, "white_white": 0.035, "white_dark_max": 0.08},
}

REF_PERSON_AREA = 34 * 99      # 손 위치 픽셀 수 환산 기준 (측정 때 사람 박스 크기)


# ---------------------------------------------------------------- 1) flip TTA
def detect_flip(model, rgb, imgsz, conf=0.2, iou=0.5):
    """[(raw_name, conf, [x1,y1,x2,y2]), ...]"""
    w = rgb.shape[1]
    bgr = np.ascontiguousarray(rgb[:, :, ::-1])
    res = model.predict([bgr, np.ascontiguousarray(bgr[:, ::-1])], imgsz=imgsz, conf=conf, verbose=False)
    boxes, scores, cls = [], [], []
    for k, r in enumerate(res):
        if not len(r.boxes):
            continue
        b = r.boxes.xyxy.clone()
        if k == 1:
            b[:, [0, 2]] = w - b[:, [2, 0]]
        boxes.append(b)
        scores.append(r.boxes.conf)
        cls.append(r.boxes.cls)
    if not boxes:
        return []
    boxes, scores, cls = torch.cat(boxes), torch.cat(scores), torch.cat(cls)
    keep = torchvision.ops.batched_nms(boxes, scores, cls.int(), iou)
    return [(model.names[int(cls[i])], float(scores[i]), boxes[i].tolist()) for i in keep]


# ---------------------------------------------------------------- 영역
def clip_box(box, shape, pad=0.0):
    h, w = shape[:2]
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    x1, x2 = max(0, int(x1 - bw * pad)), min(w, int(np.ceil(x2 + bw * pad)))
    y1, y2 = max(0, int(y1 - bh * pad)), min(h, int(np.ceil(y2 + bh * pad)))
    if x2 - x1 < 2 or y2 - y1 < 2:
        return None
    return [x1, y1, x2, y2]


def torso_box(pb):
    x1, y1, x2, y2 = pb
    h = y2 - y1
    return [x1, y1 + h * 0.15, x2, y1 + h * 0.70]


def feet_box(pb, frac=0.10):
    x1, y1, x2, y2 = pb
    h = y2 - y1
    return [x1, y2 - h * frac, x2, y2]


# ---------------------------------------------------------------- 2) 색 마스크
def mask(hsv, spec):
    m = np.zeros(hsv.shape[:2], np.uint8)
    for lo, hi in spec["ranges"]:
        m |= cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
    return m


def largest_blob(m):
    if not m.any():
        return 0
    n, _, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    return int(st[1:, cv2.CC_STAT_AREA].max()) if n > 1 else 0


def region_mask(full_mask, box):
    x1, y1, x2, y2 = box
    return full_mask[y1:y2, x1:x2]


class ColorRules:
    def __init__(self, cfg_colors, save_path):
        self.save_path = save_path
        self.c = copy.deepcopy(DEFAULT_COLORS)
        self.c.update(cfg_colors or {})
        if os.path.exists(save_path):
            self.c.update(json.load(open(save_path, encoding="utf-8")))

    def masks(self, rgb):
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        k = np.ones((2, 2), np.uint8)
        return {
            "vest": mask(hsv, self.c["vest"]) | self._yellow_white(rgb),
            "glove": mask(hsv, self.c["glove"]),
            "dark": cv2.inRange(hsv, np.array([0, 0, 0], np.uint8), np.array([180, 255, 90], np.uint8)),
            "white": cv2.inRange(hsv, np.array([0, 0, 215], np.uint8), np.array([180, 45, 255], np.uint8)),
        }, hsv

    def _yellow_white(self, rgb):
        yw = self.c["vest"].get("yellow_white")
        if not yw:
            return np.zeros(rgb.shape[:2], np.uint8)
        R, G, B = (rgb[:, :, i].astype(np.int16) for i in range(3))
        m = (G >= yw["min_g"]) & (G - B >= yw["min_gb"]) & (R - G >= yw["rg"][0]) & (R - G <= yw["rg"][1])
        return m.astype(np.uint8) * 255

    # ---- 판정
    def vest(self, M, box):
        """몸통 영역 비율로 판정 (blob 은 사람 박스 없을 때 참고용)"""
        r = region_mask(M["vest"], box)
        ratio = float(r.mean() / 255) if r.size else 0.0
        blob = largest_blob(r)
        return ratio, blob, ratio >= self.c["vest"]["min_ratio"]

    def glove(self, M, box):
        r = region_mask(M["glove"], box)
        ratio = float(r.mean() / 255) if r.size else 0.0
        return ratio, ratio >= 0.15

    def glove_zones(self, M, person, shape):
        """사람 박스 양손 위치 진한 주황 픽셀 수 (사람 크기로 환산)"""
        g = self.c["glove"]
        x1, y1, x2, y2 = person
        w, h = x2 - x1, y2 - y1
        ya, yb = y1 + h * g["zone_y"][0], y1 + h * g["zone_y"][1]
        zl = clip_box([x1 - w * 0.05, ya, x1 + w * g["zone_x"], yb], shape)
        zr = clip_box([x2 - w * g["zone_x"], ya, x2 + w * 0.05, yb], shape)
        k = REF_PERSON_AREA / max(1.0, w * h)
        cnt = lambda z: (float((region_mask(M["glove"], z) > 0).sum()) * k) if z else 0.0
        nl, nr = cnt(zl), cnt(zr)
        ok = nl >= g["min_side_L"] or nr >= g["min_side_R"] or nl + nr >= g["min_sum"]
        return {"ok": ok, "nL": nl, "nR": nr, "zl": zl, "zr": zr}

    def shoe(self, hsv, box):
        """발 띠 판정: ('black'|'white'|None, 어두운 px 수, 흰 px 수)"""
        x1, y1, x2, y2 = box
        h = hsv[y1:y2, x1:x2].astype(np.int16)
        if not h.size:
            return None, 0, 0
        r, t = self.c["shoe_rel"], self.c["shoe_strip"]
        fv = float(np.median(h[:, :, 2]))
        d = int((h[:, :, 2] < fv * r["dark_k"]).sum())
        w = int(((h[:, :, 2] >= fv + r["white_dv"]) & (h[:, :, 1] <= r["white_s_max"])).sum())
        n = h.shape[0] * h.shape[1]
        if d / n >= t["black_dark"]:
            return "black", d, w
        if w / n >= t["white_white"] and d / n <= t["white_dark_max"]:
            return "white", d, w
        return None, d, w

    # ---- 화면에서 색 보정 (해당 영역의 채도 높은 픽셀 분포로 범위 재설정)
    def calibrate(self, key, hsv, box):
        x1, y1, x2, y2 = box
        px = hsv[y1:y2, x1:x2].reshape(-1, 3).astype(int)
        if key == "vest":
            # 노랑·연두 쪽 밝은 픽셀만 (벽 V≈90, 피부 H≈19, 흰 티 S≈0 제외)
            sel = px[(px[:, 0] >= 21) & (px[:, 0] <= 50) & (px[:, 1] >= 15) & (px[:, 2] >= 150)]
        else:  # glove
            sel = px[((px[:, 0] <= 25) | (px[:, 0] >= 170)) & (px[:, 1] >= 110) & (px[:, 2] >= 80)]
        if len(sel) < 8:
            return False
        h = sel[:, 0].copy()
        if key == "glove":
            h[h >= 170] -= 180                    # 빨강 쪽 감싸기
        h_lo, h_hi = np.percentile(h, [5, 95])
        s_lo, v_lo = np.percentile(sel[:, 1], 10), np.percentile(sel[:, 2], 10)
        if key == "vest":
            lo = [max(21, int(h_lo) - 3), max(15, int(s_lo) - 10), max(150, int(v_lo) - 30)]
            hi = [min(50, int(h_hi) + 3), 255, 255]
        else:
            lo = [int(h_lo) - 4, max(100, int(s_lo) - 25), max(70, int(v_lo) - 30)]
            hi = [int(h_hi) + 4, 255, 255]
        ranges = [[[max(0, lo[0]), lo[1], lo[2]], [min(180, hi[0]), 255, 255]]]
        if lo[0] < 0:
            ranges.append([[180 + lo[0], lo[1], lo[2]], [180, 255, 255]])
        if key == "vest":                         # 기본 선명 범위는 유지하고 보정 범위를 추가
            ranges = [DEFAULT_COLORS["vest"]["ranges"][0]] + ranges
        self.c[key]["ranges"] = ranges
        self._save()
        return True

    def reset(self):
        self.c = copy.deepcopy(DEFAULT_COLORS)
        if os.path.exists(self.save_path):
            os.remove(self.save_path)

    def _save(self):
        os.makedirs(os.path.dirname(self.save_path), exist_ok=True)
        keep = {k: self.c[k] for k in ("vest", "glove")}
        json.dump(keep, open(self.save_path, "w", encoding="utf-8"), indent=2)
