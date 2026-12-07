"""컬러 스크립트 스트립 (v0.4.0, 미술감독·조명감독): 콘티(또는 영상 중간 프레임)를 컷 순서대로 이어 붙이고,
컷마다 실제 평균 색과 계획 색(샷 리스트 color_script의 씬 지배 색)을 견본으로 보여 준다. 생성 크레딧 없음 (ffmpeg만).

  python colorscript.py <폴더> [--source images|video]     → media/colorscript.png, 23_컬러스크립트.md

샷 리스트 palette(작품 팔레트, hex)와 color_script(씬별 지배 색·감정)는 6단계 회의에서 미술감독이 정한다.
씬마다 실제 평균 색이 계획 색에서 크게 벗어나면(색 차이 지표 > 60) 표에 표시한다 — 조명 문구·컬러 매칭 기준 컷을 다시 볼 곳.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import tempfile
from pathlib import Path

import grade
import media

TW, TH, SW = 192, 108, 22  # 썸네일, 견본 띠 높이
COLS = 8


def _hex(rgb) -> str:
    return "#%02X%02X%02X" % tuple(int(max(0, min(255, round(c)))) for c in rgb)


def _rgb(h: str) -> tuple[int, int, int] | None:
    h = (h or "").strip().lstrip("#")
    if len(h) != 6:
        return None
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None


def _dist(a, b) -> float:
    return round(math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b))), 1)


def _source(out: Path, sid: str, source: str) -> tuple[Path | None, float | None]:
    m = out / "media"
    if source == "video":
        v = media._find_any(m / "video", sid)
        if v:
            return v, (media._duration(v) or 2.0) / 2
    img = media._find(m / "images", sid)
    return img, None


def build(out: Path, source: str = "images") -> dict:
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    plan = {int(c["scene"]): c for c in sl.get("color_script", []) if "scene" in c}
    palette = [(p.get("name", ""), _rgb(p.get("hex", ""))) for p in sl.get("palette", [])]
    palette = [(n, c) for n, c in palette if c]
    rows, tiles = [], []
    tmp = Path(tempfile.mkdtemp(prefix="cs_", dir=out / "media"))
    for i, s in enumerate(sl["shots"]):
        src, t = _source(out, s["shot_id"], source)
        if not src:
            continue
        st = grade.stats(grade._frame_rgb(src, t))
        if not st:
            continue
        mean = st["mean"]
        want = _rgb(plan.get(int(s["scene"]), {}).get("hex", ""))
        near = min(palette, key=lambda p: _dist(p[1], mean)) if palette else None
        rows.append({"shot_id": s["shot_id"], "scene": s["scene"], "mean": _hex(mean), "luma": st["luma"],
                     "plan": _hex(want) if want else "", "delta": _dist(want, mean) if want else None,
                     "nearest": f"{near[0]} {_hex(near[1])}" if near else ""})
        tile = tmp / f"{len(tiles):03d}.png"
        sw_plan = (_hex(want) if want else _hex(mean)).replace("#", "0x")
        fc = (f"[0:v]scale={TW}:{TH}:force_original_aspect_ratio=decrease,pad={TW}:{TH}:(ow-iw)/2:(oh-ih)/2[t];"
              f"color=c={_hex(mean).replace('#', '0x')}:s={TW // 2}x{SW}[a];color=c={sw_plan}:s={TW - TW // 2}x{SW}[b];"
              f"[a][b]hstack[sw];[t][sw]vstack")
        cmd = ["ffmpeg", "-y", "-loglevel", "error"] + (["-ss", f"{t:.2f}"] if t is not None else []) + \
              ["-i", str(src), "-frames:v", "1", "-filter_complex", fc, "-frames:v", "1", str(tile)]
        subprocess.run(cmd, check=False)
        if tile.exists():
            tiles.append(tile)
    png = out / "media" / "colorscript.png"
    if tiles:
        n = len(tiles)
        rows_n = math.ceil(n / COLS)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "1", "-i", str(tmp / "%03d.png"),
                        "-vf", f"tile={min(COLS, n)}x{rows_n}:padding=4:color=0x202020", "-frames:v", "1", str(png)], check=False)
    for f in tmp.glob("*.png"):
        f.unlink()
    tmp.rmdir()
    res = {"rows": rows, "png": str(png.relative_to(out)) if png.exists() else ""}
    write_doc(out, sl, res, source)
    off = [r for r in rows if r["delta"] and r["delta"] > 60]
    print(f"컬러 스크립트: {len(rows)}컷 → {res['png'] or '(이미지 없음)'}, 23_컬러스크립트.md"
          + (f" · 계획 색에서 크게 벗어남 {len(off)}컷" if off else ""))
    return res


def write_doc(out: Path, sl: dict, res: dict, source: str) -> None:
    L = ["# 컬러 스크립트", "", f"스트립: `{res['png']}` (컷 아래 견본: 왼쪽 = 실제 평균 색, 오른쪽 = 씬 계획 색 · 소스 {source})", ""]
    if sl.get("palette"):
        L += ["## 작품 팔레트", "| 이름 | hex | 쓰임 |", "|---|---|---|",
              *[f"| {p.get('name', '')} | {p.get('hex', '')} | {p.get('use', '')} |" for p in sl["palette"]], ""]
    if sl.get("color_script"):
        L += ["## 씬별 계획", "| 씬 | 지배 색 | hex | 감정 |", "|---|---|---|---|",
              *[f"| {c.get('scene')} | {c.get('dominant', '')} | {c.get('hex', '')} | {c.get('mood', '')} |" for c in sl["color_script"]], ""]
    L += ["## 컷별 실제 색", "| 컷 | 씬 | 평균 색 | 밝기 | 계획 색 | 차이 | 가까운 팔레트 색 |", "|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        d = "" if r["delta"] is None else (f"⚠ {r['delta']}" if r["delta"] > 60 else str(r["delta"]))
        L.append(f"| {r['shot_id']} | {r['scene']} | {r['mean']} | {r['luma']:.0f} | {r['plan']} | {d} | {r['nearest']} |")
    (out / "23_컬러스크립트.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="컬러 스크립트 스트립")
    ap.add_argument("out_dir")
    ap.add_argument("--source", choices=["images", "video"], default="images")
    a = ap.parse_args()
    build(Path(a.out_dir), a.source)


if __name__ == "__main__":
    main()
