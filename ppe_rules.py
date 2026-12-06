"""모델별 클래스 → 공통 카테고리 매핑 + 착용 판정 규칙

공통 카테고리
  person  : 사람
  helmet / vest / boots          : 필수 3종 (착용)
  no_helmet / no_vest / no_boots : 필수 3종 미착용이 명시적으로 검출됨
  extra   : 필요 없는 장비 (장갑, 고글/안경, 마스크, 귀마개, 보호면, 방호복 ...)
  None    : 판정에 안 씀 (얼굴, 손, 발, 공구 등)

판정: 필수 3종이 모두 보이고 extra 가 하나도 없으면 OK(초록), 아니면 NG(빨강).
사람이 안 보이면 NONE.
"""
import re

REQUIRED = ("helmet", "vest", "boots")

# 이름 정규화(소문자, -/공백→_) 후 매칭
_CANON = {
    "person": "person", "worker": "person",
    "helmet": "helmet", "hard_hat": "helmet", "hardhat": "helmet",
    "vest": "vest", "safety_vest": "vest",
    "boots": "boots", "shoes": "boots", "safety_shoe": "boots",
    "no_helmet": "no_helmet", "no_hardhat": "no_helmet",
    "no_vest": "no_vest", "no_safety_vest": "no_vest",
    "no_boots": "no_boots", "no_shoes": "no_boots",
    "gloves": "extra", "glove": "extra",
    "goggles": "extra", "glasses": "extra", "glass": "extra",
    "mask": "extra", "face_mask": "extra",
    "ear_mufs": "extra", "ear_protection": "extra",
    "face_guard": "extra", "medical_suit": "extra", "safety_suit": "extra",
}

KO = {"helmet": "안전모", "vest": "형광조끼", "boots": "안전화", "extra": "불필요 장비"}


def canon(name):
    n = re.sub(r"[\s\-]+", "_", name.strip().lower())
    return _CANON.get(n)


def judge(dets, conf=None):
    """dets: [(canon_cat, raw_name, conf, xyxy), ...]
    conf: 카테고리별 최소 신뢰도 dict (없으면 0.35)
    → dict(state='OK'|'NG'|'NONE', have={helmet,vest,boots: bool}, extras=[raw names], reasons=[...])
    """
    th = {"default": 0.35}
    th.update(conf or {})
    ok = [d for d in dets if d[0] and d[2] >= th.get(d[0], th["default"])]
    cats = {d[0] for d in ok}
    have = {k: (k in cats) for k in REQUIRED}
    extras = sorted({d[1] for d in ok if d[0] == "extra"})
    person = bool(cats - {None})   # 사람 또는 장비가 하나라도 보이면 사람 있다고 봄
    if not person:
        return {"state": "NONE", "have": have, "extras": [], "reasons": ["사람 안 보임"]}
    reasons = [KO[k] + " 없음" for k in REQUIRED if not have[k]]
    reasons += ["%s 미착용 검출" % KO[k[3:]] for k in ("no_helmet", "no_vest", "no_boots") if k in cats]
    if extras:
        reasons.append("불필요: " + ", ".join(extras))
    state = "OK" if not reasons else "NG"
    return {"state": state, "have": have, "extras": extras, "reasons": reasons}
