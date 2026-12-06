"""공개 PPE 모델 가중치 내려받기 → models/

기본: SH17 yolo8s (guard.py 가 쓰는 모델)
  python download_models.py           # SH17 yolo8s 만
  python download_models.py --all     # compare.py 로 비교할 다른 공개 모델까지

가중치는 각 원본 저장소에서 직접 받음 (이 저장소에는 포함하지 않음 — 각 모델의 라이선스를 따를 것)
"""
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "models")

BASE = {
    # SH17 dataset (https://github.com/ahmadmughees/SH17dataset) 17 클래스: helmet, safety-vest, shoes, gloves ...
    "sh17_yolo8s.pt": "https://github.com/ahmadmughees/SH17dataset/releases/download/v1/yolo8s.pt",
}
EXTRA = {
    "sh17_yolo8m.pt": "https://github.com/ahmadmughees/SH17dataset/releases/download/v1/yolo8m.pt",
    "killuminati_construction.pt": "https://huggingface.co/killuminati1/construction-ppe-yolov8/resolve/main/best.pt",
    "nexus3_6cls.pt": "https://huggingface.co/Nexus3/yolov8n-ppe-detection-6classes/resolve/main/best.pt",
    "thalos_construction.pt": "https://huggingface.co/thalostech2025/thalos-construction-ppe-v1/resolve/main/construction_ppe_weights.pt",
}


def fetch(name, url):
    path = os.path.join(MODELS, name)
    if os.path.exists(path) and os.path.getsize(path) > 1_000_000:
        print("있음", name)
        return
    print("받는 중", name, "←", url)
    tmp = path + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "mechdog-ppe-guard"})
    with urllib.request.urlopen(req) as r, open(tmp, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
    os.replace(tmp, path)
    print("완료", name, f"{os.path.getsize(path) / 1e6:.1f} MB")


def main():
    os.makedirs(MODELS, exist_ok=True)
    todo = dict(BASE)
    if "--all" in sys.argv:
        todo.update(EXTRA)
    for name, url in todo.items():
        fetch(name, url)


if __name__ == "__main__":
    main()
