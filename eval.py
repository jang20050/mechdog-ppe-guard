"""저장된 장면 채점 (정답: 파일/폴더 이름의 ok / ng)
  captures/session/<camera_profile>/ok_*.png, ng_*.png   (capture_session.py 로 찍은 것)
  captures/ok/*.png, captures/ng/*.png                    (guard.py 에서 1 / 2 키로 저장한 것)
실행: python eval.py
"""
import glob
import os

from ultralytics import YOLO

import guard
import imgio
import usecase as uc

HERE = os.path.dirname(os.path.abspath(__file__))
model = YOLO(os.path.join(HERE, "models", guard.CFG["models"][0]))
colors = uc.ColorRules(guard.CFG.get("colors"), os.path.join(HERE, "refs", "colors.json"))
files = []
prof = guard.CFG.get("camera_profile")
if prof:
    for f in sorted(glob.glob(os.path.join(HERE, "captures", "session", prof, "*.png"))):
        files.append(("ok" if os.path.basename(f).startswith("ok") else "ng", f))
for want in ("ok", "ng"):
    files += [(want, f) for f in sorted(glob.glob(os.path.join(HERE, "captures", want, "*.png")))]
wrong = 0
for want, f in files:
    rgb = imgio.imread(f)[:, :, ::-1].copy()
    got, reasons, *_ = guard.analyze(model, colors, rgb)
    good = (got == "OK") == (want == "ok")
    wrong += not good
    print(f"{'PASS' if good else 'FAIL'}  want={want.upper():2s} got={got:4s}  {os.path.relpath(f, HERE)}  {'; '.join(reasons)}")
print(f"\n{len(files) - wrong}/{len(files)} 맞음")
