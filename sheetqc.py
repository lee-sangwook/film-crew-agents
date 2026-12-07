"""캐릭터 시트 정밀 검수 (v0.4.3) — 축소본 눈검사 대신 패널 단위·원본 해상도로 본다.

사용:
  python sheetqc.py <프로젝트 폴더>            # media/casting/panels.json 기준 검수 → media/casting/qc/
  python sheetqc.py <프로젝트 폴더> --only Priya

panels.json (인물별):
  {"<이름>": {"file": "sheet_X.png",               # media/images/ 안의 시트
             "face_source": "faced/X.png",          # (선택) 얼굴이 남은 원본 — 측면 얼굴 방향 판정용
             "face": [[x0,y0,x1,y1], ...],          # 얼굴 클로즈업 패널
             "body": {"front": [x0,x1,neck_y], "34": [...], "side": [...]},
             "body_bottom": {"side": y},            # (선택) 패널 아래가 가려진 경우
             "back": [x0,y0,x1,y1]}}

하는 일:
  1. 측면 방향 자동 판정 — 얼굴 쪽(피부가 머리 어느 쪽에 몰렸나)과 신발 앞코 쪽(신발 덩어리가 발목 기준 어느 쪽으로 뻗었나)을 비교.
     다르면 FAIL. 판정이 애매하면 CHECK(사람이 qc/side_<이름>.png를 본다).
  2. 검수용 확대 이미지 — 측면 머리·발 나란히(side_<이름>.png), 패널별 손 영역 확대(hands_<이름>.png).
  3. qc/report.md·report.json — 인물별 결과표. 부서 검수(캐스팅·미술·생성 기술)는 축소 시트가 아니라 이 확대 이미지를 보고 판정한다.
"""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw

def bg_row(reg):
    return np.median(np.concatenate([reg[:, :12], reg[:, -12:]], 1), axis=1)

def fg_mask(reg, thr=45):
    return np.abs(reg - bg_row(reg)[:, None, :]).sum(2) > thr

def face_direction(img, x0, x1, neck):
    """머리 영역에서 피부 픽셀 무게중심이 머리 전체 무게중심보다 어느 쪽에 있는지. +1 오른쪽, -1 왼쪽, 0 애매."""
    reg = np.asarray(img.convert("RGB").crop((x0, 0, x1, neck))).astype(float)
    fg = fg_mask(reg)
    if fg.sum() < 200:
        return 0, 0.0
    hsv = np.asarray(img.convert("RGB").crop((x0, 0, x1, neck)).convert("HSV")).astype(float)
    h, s, v = hsv[..., 0] * 360 / 255, hsv[..., 1] / 255, hsv[..., 2] / 255
    skin = fg & (h < 45) & (s > 0.15) & (s < 0.75) & (v > 0.2)
    if skin.sum() < 100:
        return 0, 0.0
    xs = np.arange(reg.shape[1])[None, :]
    cx_all = (fg * xs).sum() / fg.sum()
    cx_skin = (skin * xs).sum() / skin.sum()
    width = max(1, np.ptp(np.where(fg.any(0))[0]))
    off = (cx_skin - cx_all) / width
    return (1 if off > 0.04 else -1 if off < -0.04 else 0), round(float(off), 3)

def toe_direction(img, x0, x1, bottom):
    """신발 덩어리 무게중심이 발목(신발 바로 위 다리) 중심보다 어느 쪽으로 뻗었는지."""
    reg = np.asarray(img.convert("RGB").crop((x0, max(0, bottom - 420), x1, bottom))).astype(float)
    fg = fg_mask(reg)
    rows = np.where(fg.sum(1) > 3)[0]
    if len(rows) < 30:
        return 0, 0.0
    last = rows[-1]
    widths = np.array([np.ptp(np.where(fg[y])[0]) if fg[y].sum() > 3 else 0 for y in range(reg.shape[0])])
    # 신발: 맨 아래에서 위로, 폭이 다리 폭의 1.3배 이상인 구간
    leg_w = np.median(widths[max(0, last - 400):max(1, last - 200)][widths[max(0, last - 400):max(1, last - 200)] > 0]) if (widths[max(0, last - 400):max(1, last - 200)] > 0).any() else widths.max() / 2
    shoe_rows = [y for y in range(last, max(0, last - 200), -1) if widths[y] > 1.3 * leg_w]
    if len(shoe_rows) < 5:
        return 0, 0.0
    top = min(shoe_rows)
    ankle = range(max(0, top - 40), max(1, top - 10))
    ac = [np.where(fg[y])[0] for y in ankle if fg[y].sum() > 3]
    if not ac:
        return 0, 0.0
    ankle_cx = np.mean([(c[0] + c[-1]) / 2 for c in ac])
    shoe = fg[top:last + 1]
    xs = np.arange(reg.shape[1])[None, :]
    shoe_cx = (shoe * xs).sum() / max(1, shoe.sum())
    off = (shoe_cx - ankle_cx) / max(1, leg_w)
    return (1 if off > 0.12 else -1 if off < -0.12 else 0), round(float(off), 3)

def zoom(img, box, w):
    c = img.crop(box)
    return c.resize((w, max(1, int(c.size[1] * w / c.size[0]))))

def main():
    out = sys.argv[1]
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
    cdir = os.path.join(out, "media", "casting")
    spec = json.load(open(os.path.join(cdir, "panels.json")))
    qdir = os.path.join(cdir, "qc"); os.makedirs(qdir, exist_ok=True)
    report = {}
    for name, s in spec.items():
        if only and name not in only:
            continue
        sheet = Image.open(os.path.join(out, "media", "images", s["file"])).convert("RGB")
        faced = Image.open(os.path.join(cdir, s["face_source"])).convert("RGB") if s.get("face_source") else sheet
        W, H = sheet.size
        r = {}
        if "side" in s.get("body", {}):
            x0, x1, neck = s["body"]["side"]
            bottom = s.get("body_bottom", {}).get("side", H)
            fd, fo = face_direction(faced, x0, x1, neck)
            td, to = toe_direction(sheet, x0, x1, bottom) if bottom == H else (0, 0.0)
            if bottom != H:
                verdict = "N/A(발이 가려짐)"
            elif fd == 0 or td == 0:
                verdict = "CHECK"
            else:
                verdict = "PASS" if fd == td else "FAIL"
            r["side_direction"] = {"face": fd, "face_off": fo, "toe": td, "toe_off": to, "verdict": verdict}
            head = zoom(faced, (x0, 0, x1, neck + 60), 360)
            feet = zoom(sheet, (x0, max(0, bottom - 360), x1, bottom), 360)
            board = Image.new("RGB", (740, max(head.size[1], feet.size[1]) + 34), (30, 30, 30))
            board.paste(head, (0, 34)); board.paste(feet, (380, 34))
            ImageDraw.Draw(board).text((6, 8), f"{name} side: face {'R' if fd>0 else 'L' if fd<0 else '?'} / toe {'R' if td>0 else 'L' if td<0 else '?'} -> {verdict}", fill=(255, 220, 0))
            board.save(os.path.join(qdir, f"side_{name}.png"))
        # 손 영역 확대: 전신 패널의 목 아래 40~62% 높이(손이 오는 구간)를 원본 해상도로
        tiles = []
        for view, (x0, x1, neck) in s.get("body", {}).items():
            bottom = s.get("body_bottom", {}).get(view, H)
            y0 = int(neck + (bottom - neck) * 0.33); y1 = int(neck + (bottom - neck) * 0.62)
            tiles.append((view, sheet.crop((x0, y0, x1, y1))))
        if tiles:
            tw = sum(t.size[0] for _, t in tiles) + 10 * len(tiles); th = max(t.size[1] for _, t in tiles) + 30
            hb = Image.new("RGB", (tw, th), (30, 30, 30)); x = 0
            for view, t in tiles:
                hb.paste(t, (x, 30)); ImageDraw.Draw(hb).text((x + 4, 8), f"{name} {view} hands", fill=(255, 220, 0)); x += t.size[0] + 10
            hb.save(os.path.join(qdir, f"hands_{name}.png"))
        report[name] = r
    json.dump(report, open(os.path.join(qdir, "report.json"), "w"), ensure_ascii=False, indent=1)
    lines = ["# 캐릭터 시트 정밀 검수 (sheetqc.py)", "", "| 인물 | 측면 얼굴 | 측면 앞코 | 판정 |", "|---|---|---|---|"]
    for n, r in report.items():
        sd = r.get("side_direction")
        if sd:
            lines.append(f"| {n} | {sd['face']:+d} ({sd['face_off']}) | {sd['toe']:+d} ({sd['toe_off']}) | {sd['verdict']} |")
    lines += ["", "+1 = 오른쪽, -1 = 왼쪽, 0 = 판정 못 함. FAIL·CHECK는 qc/side_<이름>.png를 사람이 확인한다.",
              "손·소품은 qc/hands_<이름>.png(원본 해상도)로 본다. 축소한 시트 전체로 판정하지 않는다."]
    open(os.path.join(qdir, "report.md"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    sys.exit(1 if any(r.get("side_direction", {}).get("verdict") == "FAIL" for r in report.values()) else 0)

if __name__ == "__main__":
    main()
