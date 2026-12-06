"""실시간 착용 판정 → MechDog 눈 색  (SH17 yolo8 + 현장 색 규칙)

  초록 = 안전모 + 형광조끼 + 검정 안전화, 불필요 장비(주황 장갑 등) 없음
  빨강 = 하나라도 없음 / 흰 신발 / 불필요 장비 섞임
  꺼짐 = 사람 안 보임

키
  m = 색 마스크 겹쳐 보기 (청록=형광조끼, 분홍=주황장갑, 파랑=검정, 노랑=흰색)
  v = 조끼 입고 누르면 형광조끼 색 보정      o = 장갑 낀 손 보이고 누르면 장갑 색 보정
  r = 색 보정 초기화      s = 원본 화면 저장(captures/)      q/ESC = 종료
  1 = 지금 화면을 '초록이어야 함'으로 저장(captures/ok/)   2 = '빨강이어야 함'으로 저장(captures/ng/)
      → python eval.py 로 저장된 장면 전체 채점
실행: python guard.py [--cam COM8] [--dog COM7] [--no-dog]
"""
import collections
import json
import os
import time

import cv2

import imgio
import numpy as np
from ultralytics import YOLO

import usecase as uc
from cam_com8 import Com8Camera
from mechdog_led import GREEN, OFF, RED, MechDogLED
from ppe_rules import canon

HERE = os.path.dirname(os.path.abspath(__file__))
CAPTURES = os.path.join(HERE, "captures")
os.makedirs(CAPTURES, exist_ok=True)
CFG = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
SCALE = 4
LED = {"OK": GREEN, "NG": RED, "NONE": OFF}
SHOW = {"OK": ((0, 200, 0), "OK - GREEN"), "NG": ((0, 0, 230), "NG - RED"), "NONE": ((120, 120, 120), "NO PERSON")}
BODY = {"person", "head", "face", "ear", "hands", "foot", "shoes", "helmet", "safety-vest", "gloves"}
OVERLAY = {"vest": (255, 255, 0), "glove": (255, 0, 255), "dark": (255, 0, 0), "white": (0, 255, 255)}  # BGR


def th(cat):
    m = CFG["min_conf"]
    return m.get(cat, m["default"])


def analyze(model, colors, rgb):
    H, W = rgb.shape[:2]
    raw = uc.detect_flip(model, rgb, CFG["imgsz"], conf=0.2)
    raw = [d for d in raw if d[0] not in CFG["ignore_classes"]]
    M, hsv = colors.masks(rgb)
    items, reasons = [], []
    regions = {}

    # 판정 대상 = 머리(head/helmet/face)가 박스 위쪽에 있는 사람.  옷걸이 마네킹(머리 없음)이 사람으로
    # 잡히면 그 손 위치에 테이블 위 장갑이 걸리는 문제가 있었음. 머리 있는 사람이 없으면 신뢰도 1등만
    cand = [(c, uc.clip_box(b, rgb.shape)) for n, c, b in raw if n == "person" and c >= th("person")]
    cand = [(c, p) for c, p in cand if p]
    heads = [b for n, c, b in raw if n in ("head", "helmet", "face") and c >= 0.3]

    def has_head(p):
        x1, y1, x2, y2 = p
        return any(x1 <= (h[0] + h[2]) / 2 <= x2 and y1 - 5 <= (h[1] + h[3]) / 2 <= y1 + (y2 - y1) * 0.3
                   for h in heads)
    persons = [p for c, p in cand if has_head(p)] or [max(cand)[1]] if cand else []
    body_seen = any(n in BODY and c >= 0.3 for n, c, b in raw)
    if not persons and body_seen:
        persons = [[0, 0, W, H]]                       # 몸 일부만 보임 → 화면 전체를 사람 영역으로
    for p in persons:
        items.append((p, "person", (170, 170, 170)))

    # 안전모 (모델)
    helmet = False
    for n, c, b in raw:
        if canon(n) == "helmet" and c >= th("helmet"):
            helmet = True
            items.append((b, f"helmet {c:.2f}", (0, 200, 0)))

    # 형광조끼: 모델 OR 몸통 형광색
    vest, fluo = False, 0.0
    for n, c, b in raw:
        if canon(n) == "vest" and c >= th("vest"):
            vest = True
            items.append((b, f"vest {c:.2f}", (0, 220, 220)))
    for p in persons:
        tb = uc.clip_box(uc.torso_box(p), rgb.shape)
        if not tb:
            continue
        regions.setdefault("torso", tb)
        ratio, blob, ok = colors.vest(M, tb)
        fluo = max(fluo, ratio)
        vest |= ok
        items.append((tb, f"fluo {ratio:.0%}/{blob}px", (0, 220, 220) if ok else (110, 110, 110)))

    # 불필요 장비
    #  ① 주황 장갑: 사람 박스의 양손 위치(높이 42~62%, 좌우 바깥 30%)에서 진한 주황 픽셀 수
    #     (모델 손 검출은 0.2~0.3 으로 들쭉날쭉 + 맨손 피부가 주황빛 → 손 위치 고정 영역 + 진한 주황만)
    #  ② 모델이 확실하게(0.5+) 찾은 gloves,  ③ 기타 장비(안경, 마스크, 귀마개 ...)
    extras = set()
    for p in persons:
        if p == [0, 0, W, H]:
            continue
        gl = colors.glove_zones(M, p, rgb.shape)
        if gl["ok"]:
            extras.add("orange gloves")
        for side, zb in (("L", gl["zl"]), ("R", gl["zr"])):
            if zb:
                regions.setdefault("hand", zb)
                n_ = gl["n" + side]
                items.append((zb, f"{side} or{n_:.0f}", (0, 0, 255) if gl["ok"] else (150, 150, 150)))
    for n, c, b in raw:
        if n == "gloves" and c >= 0.5:
            extras.add("gloves")
            items.append((b, f"gloves {c:.2f}", (0, 0, 255)))
        elif canon(n) == "extra" and n != "gloves" and c >= th("extra"):
            extras.add(n)
            items.append((b, f"{n} {c:.2f}", (0, 0, 255)))

    # 안전화: 검정=안전화 / 흰색=일반 신발
    #   사람 박스 맨 아래 10% (발 띠): 바닥(중앙값)보다 확실히 어두운 픽셀 vs 확실히 흰 픽셀
    kinds = []
    for p in persons:
        if p == [0, 0, W, H]:
            continue
        fb = uc.clip_box(uc.feet_box(p, 0.10), rgb.shape)
        if fb:
            k, d, w = colors.shoe(hsv, fb)
            kinds.append(k)
            items.append((fb, f"feet {k or '?'} d{d} w{w}", (200, 120, 0) if k == "black" else (0, 0, 255)))
    boots = "black" in kinds

    seen = bool(persons)
    if not seen:
        return "NONE", ["사람 안 보임"], {}, items, M, regions
    if not helmet:
        reasons.append("안전모 없음")
    if not vest:
        reasons.append("형광조끼 없음")
    if not boots and kinds.count("white") >= kinds.count("black") and "white" in kinds:
        reasons.append("흰 신발(안전화 아님)")
    elif not boots:
        reasons.append("안전화 안 보임")
    if extras:
        reasons.append("불필요: " + ", ".join(sorted(extras)))
    facts = {"helmet": helmet, "vest": vest, "boots": boots, "extras": sorted(extras), "fluo": fluo}
    return ("OK" if not reasons else "NG"), reasons, facts, items, M, regions


def smooth(hist):
    c = collections.Counter(hist)
    if c["OK"] >= CFG["ok_frames_needed"]:
        return "OK"
    if c["NONE"] > len(hist) // 2:
        return "NONE"
    return "NG"


def render(rgb, state, reasons, facts, items, M, show_mask, msg):
    view = rgb[:, :, ::-1].copy()
    if show_mask:
        for k, col in OVERLAY.items():
            view[M[k] > 0] = (0.4 * view[M[k] > 0] + 0.6 * np.array(col)).astype(np.uint8)
    view = cv2.resize(view, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_LINEAR)
    for (x1, y1, x2, y2), txt, col in items:
        p1 = (int(x1 * SCALE), int(y1 * SCALE))
        cv2.rectangle(view, p1, (int(x2 * SCALE), int(y2 * SCALE)), col, 2)
        cv2.putText(view, txt, (p1[0] + 2, max(90, p1[1] + 14)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 2)
    col, label = SHOW[state]
    cv2.rectangle(view, (0, 0), (view.shape[1], 80), (0, 0, 0), -1)
    cv2.putText(view, label, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9, col, 3)
    if facts:
        o = lambda k: "O" if facts[k] else "X"
        t = f"helmet:{o('helmet')}  vest:{o('vest')}  boots:{o('boots')}"
        if facts["extras"]:
            t += "  extra:" + ",".join(facts["extras"])
        cv2.putText(view, t, (10, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
    cv2.putText(view, msg, (10, 72), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 220, 255), 1)
    cv2.rectangle(view, (0, 0), (view.shape[1] - 1, view.shape[0] - 1), col, 6)
    return view


def main():
    import argparse
    ap = argparse.ArgumentParser(description="MechDog 안전보호구 착용 판정")
    ap.add_argument("--cam", default=os.environ.get("CAM_PORT", CFG["cam_port"]), help="카메라 포트 (기본 config.json)")
    ap.add_argument("--dog", default=os.environ.get("DOG_PORT", CFG["dog_port"]), help="MechDog 포트 (기본 config.json)")
    ap.add_argument("--no-dog", action="store_true", help="MechDog 없이 화면만")
    args = ap.parse_args()
    model = YOLO(os.path.join(HERE, "models", CFG["models"][0]))
    colors = uc.ColorRules(CFG.get("colors"), os.path.join(HERE, "refs", "colors.json"))
    cam = Com8Camera(args.cam)
    camcfg = CFG.get("camera", {})                    # GC2145 노출/채도 (1206 펌웨어 필요)
    if "aec_target" in camcfg:
        cam.set_reg(1, 0x13, camcfg["aec_target"])
    if "saturation" in camcfg:
        cam.set_reg(2, 0xD1, camcfg["saturation"])
        cam.set_reg(2, 0xD2, camcfg["saturation"])
    dog = MechDogLED(args.dog)
    dog_ok = False
    if not args.no_dog:
        try:
            dog.set(OFF)
            dog_ok = True
        except Exception as e:
            print("MechDog 연결 실패(화면만 표시):", e)

    hist = collections.deque(maxlen=CFG["smooth_frames"])
    win = "PPE guard (COM8 -> COM7)"
    last, rgb, view, state, regions, hsv_last = -1, None, None, "NONE", {}, None
    show_mask, msg, last_reason = False, "m: color mask  v/o: calibrate vest/glove", ""
    while True:
        new, n = cam.read()
        if new is not None and n != last:
            rgb, last = new, n
            v, reasons, facts, items, M, regions = analyze(model, colors, rgb)
            hsv_last = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
            hist.append(v)
            ns = smooth(hist)
            reason = "; ".join(reasons) or "모두 착용"
            if ns != state or (ns == "NG" and reason != last_reason and v == "NG"):
                print(time.strftime("%H:%M:%S"), ns, "|", reason)
                last_reason = reason
            state = ns
            if dog_ok:
                try:
                    dog.set(LED[state])
                except Exception as e:
                    print("MechDog 오류:", e)
                    dog_ok = False
            view = render(rgb, state, reasons, facts, items, M, show_mask, msg)
        if view is None:
            view = np.zeros((480, 640, 3), np.uint8)
            cv2.putText(view, "connecting COM8...", (10, 240), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 200, 255), 2)
        cv2.imshow(win, view)
        k = cv2.waitKey(10) & 0xFF
        if k in (ord("q"), 27) or cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
            break
        if k == ord("m"):
            show_mask = not show_mask
        elif k == ord("v") and hsv_last is not None:
            ok = "torso" in regions and colors.calibrate("vest", hsv_last, regions["torso"])
            msg = "vest color calibrated" if ok else "vest calibrate failed (no person/torso or no colored px)"
            print(msg, colors.c["vest"]["ranges"])
        elif k == ord("o") and hsv_last is not None:
            ok = regions.get("hand") and colors.calibrate("glove", hsv_last, regions["hand"])
            msg = "glove color calibrated" if ok else "glove calibrate failed (no hand detected / no orange px)"
            print(msg, colors.c["glove"]["ranges"])
        elif k == ord("r"):
            colors.reset()
            msg = "colors reset to default"
        elif k in (ord("1"), ord("2")) and rgb is not None:
            sub = "ok" if k == ord("1") else "ng"
            d = os.path.join(CAPTURES, sub)
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, time.strftime("%Y%m%d_%H%M%S") + f"_{last}.png")
            imgio.imwrite(p, rgb[:, :, ::-1])
            msg = f"saved as {sub.upper()} expected: " + os.path.basename(p)
            print(msg)
        elif k == ord("s") and rgb is not None:
            p = os.path.join(CAPTURES, time.strftime("%Y%m%d_%H%M%S") + f"_{last}.png")
            imgio.imwrite(p, rgb[:, :, ::-1])
            msg = "saved " + os.path.basename(p)
            print("saved", p)
    cam.close()
    dog.close(restore=True)
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
