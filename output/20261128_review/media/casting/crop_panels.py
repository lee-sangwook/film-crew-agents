"""캐릭터 시트 패널 크롭 (2026-12-06 시트 점검 PD 결정 ①).
전신 패널은 목 윗선(얼굴 삭제 박스 아래) + 여유 18px에서 잘라 회색 패치를 포함하지 않는다.
결과: media/casting/panels/<이름>__face.png, __front/__34/__side.png(목 아래), __back.png(머리 포함, 얼굴 없음)
사용: python3 media/casting/crop_panels.py  (프로젝트 폴더에서)"""
import json, os
from PIL import Image
D = os.path.dirname(os.path.abspath(__file__))
IMG = os.path.join(D, "..", "images")
OUT = os.path.join(D, "panels"); os.makedirs(OUT, exist_ok=True)
SPEC = json.load(open(os.path.join(D, "panels.json")))
for name, s in SPEC.items():
    im = Image.open(os.path.join(IMG, s["file"]))
    W, H = im.size
    for i, box in enumerate(s.get("face", [])):
        im.crop(tuple(box)).save(os.path.join(OUT, f"{name}__face{'' if i == 0 else i+1}.png"))
    for view, (x0, x1, neck) in s.get("body", {}).items():
        im.crop((x0, neck + 18, x1, s.get("body_bottom", {}).get(view, H))).save(os.path.join(OUT, f"{name}__{view}.png"))
    if "back" in s:
        im.crop(tuple(s["back"])).save(os.path.join(OUT, f"{name}__back.png"))
    print(name, "ok")
