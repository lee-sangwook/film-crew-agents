"""컬러 매칭 (v0.3.0, 조명감독·컬러리스트): 같은 씬의 컷을 기준 컷(hero frame)의 밝기·대비·색에 맞춘다.

  python grade.py match <폴더>             분석·보정값 계산 → media/grade/grade.json, 20_컬러매칭.md
  python grade.py ref   <폴더> <씬> <컷>   씬의 기준 컷을 직접 지정 (media/grade/refs.json) 후 다시 match

AI 영상은 컷마다(특히 모델이 다르면) 노출·색 틀어짐이 달라 붙였을 때 튄다. 컷마다 쓸 구간(편집안의 in/out)에서
프레임 3장을 작게 뽑아 채널별 평균·표준편차를 재고, 기준 컷에 맞추는 채널별 기울기·오프셋(lutrgb)을 만든다.
보정은 과하지 않게 상한을 두고(strength), 보정으로도 크게 벌어진 컷은 재생성 후보로 보고한다.
media.assemble이 컷을 렌더링할 때 이 필터를 적용한다. 추가 라이브러리 없이 ffmpeg만 쓴다.

기준 컷: refs.json 지정 > 씬의 첫 핵심 컷 > 씬에서 밝기가 중간인 컷 (튀는 컷을 기준으로 삼지 않기 위해)
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import media

CFG = {"enabled": True, "strength": 0.8, "max_gain": 1.25, "max_offset": 40, "flag_delta": 25,
       **media.CONFIG.get("edit", {}).get("grade", {})}
SIZE = (64, 36)


def _dir(out: Path) -> Path:
    d = out / "media" / "grade"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _frame_rgb(src: Path, t: float | None) -> list[tuple[int, int, int]]:
    cmd = ["ffmpeg", "-loglevel", "error"] + (["-ss", f"{t:.3f}"] if t is not None else []) + \
          ["-i", str(src), "-frames:v", "1", "-vf", f"scale={SIZE[0]}:{SIZE[1]}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    r = subprocess.run(cmd, capture_output=True)
    data = r.stdout
    n = len(data) // 3
    return [(data[3 * i], data[3 * i + 1], data[3 * i + 2]) for i in range(n)]


def stats(px: list[tuple[int, int, int]]) -> dict | None:
    if not px:
        return None
    n = len(px)
    mu = [sum(p[c] for p in px) / n for c in range(3)]
    sd = [math.sqrt(sum((p[c] - mu[c]) ** 2 for p in px) / n) for c in range(3)]
    luma = 0.2126 * mu[0] + 0.7152 * mu[1] + 0.0722 * mu[2]
    return {"mean": [round(x, 2) for x in mu], "std": [round(x, 2) for x in sd], "luma": round(luma, 2)}


def shot_stats(out: Path, c: dict) -> dict | None:
    """편집안의 쓸 구간에서 프레임 3장 (영상), 또는 콘티 이미지 한 장."""
    if c.get("vid"):
        times = [c["in_sec"] + c["dur"] * f for f in (0.2, 0.5, 0.8)]
        L = media._duration(c["vid"]) or 0
        px = [p for t in times for p in _frame_rgb(c["vid"], min(t, max(0.0, L - 0.1)))]
    elif c.get("img"):
        px = _frame_rgb(c["img"], None)
    else:
        return None
    return stats(px)


def distance(a: dict, b: dict) -> float:
    """색 차이 지표 (0 = 같음): 채널 평균 차 + 대비(표준편차) 차의 절반."""
    dm = math.sqrt(sum((x - y) ** 2 for x, y in zip(a["mean"], b["mean"])))
    ds = math.sqrt(sum((x - y) ** 2 for x, y in zip(a["std"], b["std"])))
    return round(dm + ds / 2, 1)


def correction(src: dict, ref: dict) -> tuple[list[float], list[float]]:
    s = CFG["strength"]
    ks, bs = [], []
    for c in range(3):
        k = ref["std"][c] / src["std"][c] if src["std"][c] > 1 else 1.0
        k = min(max(k, 1 / CFG["max_gain"]), CFG["max_gain"])
        b = ref["mean"][c] - k * src["mean"][c]
        b = min(max(b, -CFG["max_offset"]), CFG["max_offset"])
        ks.append(round(1 + s * (k - 1), 4))
        bs.append(round(s * b, 2))
    return ks, bs


def apply_stats(st: dict, ks: list[float], bs: list[float]) -> dict:
    mean = [min(255.0, max(0.0, st["mean"][c] * ks[c] + bs[c])) for c in range(3)]
    std = [st["std"][c] * ks[c] for c in range(3)]
    return {"mean": mean, "std": std, "luma": 0.2126 * mean[0] + 0.7152 * mean[1] + 0.0722 * mean[2]}


def lut_filter(ks: list[float], bs: list[float]) -> str:
    ch = "rgb"
    return "lutrgb=" + ":".join(f"{ch[c]}='clip(val*{ks[c]}+{bs[c]},0,255)'" for c in range(3))


def match(out: Path) -> dict:
    import edit
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    cuts, _ = edit.timeline_cuts(out, sl)
    m = out / "media"
    for c in cuts:
        c["vid"] = None if c["shot"].get("skip_video") else media._find_any(m / "video", c["shot_id"])
        c["img"] = media._find(m / "images", c["shot_id"])
        c["stats"] = shot_stats(out, c)
    refs_p = _dir(out) / "refs.json"
    manual = {int(k): v for k, v in json.loads(refs_p.read_text(encoding="utf-8")).items()} if refs_p.exists() else {}
    scenes: dict[int, list[dict]] = {}
    for c in cuts:
        if c["stats"]:
            scenes.setdefault(c["shot"]["scene"], []).append(c)
    result = {"refs": {}, "shots": {}, "config": CFG}
    for sc, cs in sorted(scenes.items()):
        ref = next((c for c in cs if c["shot_id"] == manual.get(sc)), None) \
            or next((c for c in cs if c["shot"]["tier"] == "key"), None) \
            or sorted(cs, key=lambda c: c["stats"]["luma"])[len(cs) // 2]
        result["refs"][str(sc)] = {"shot_id": ref["shot_id"], "how": "지정" if manual.get(sc) == ref["shot_id"]
                                   else ("핵심 컷" if ref["shot"]["tier"] == "key" else "밝기 중간 컷")}
        for c in cs:
            before = distance(c["stats"], ref["stats"])
            if c is ref:
                result["shots"][c["shot_id"]] = {"scene": sc, "ref": True, "before": 0, "after": 0, "filter": "", "stats": c["stats"]}
                continue
            ks, bs = correction(c["stats"], ref["stats"])
            after = distance(apply_stats(c["stats"], ks, bs), ref["stats"])
            small = before < 4  # 이미 거의 같으면 건드리지 않는다
            result["shots"][c["shot_id"]] = {
                "scene": sc, "ref": False, "before": before, "after": before if small else after,
                "gain": ks, "offset": bs, "filter": "" if small else lut_filter(ks, bs), "stats": c["stats"],
                "flag": (not small) and after > CFG["flag_delta"]}
    (_dir(out) / "grade.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    write_doc(out, result)
    n = sum(1 for v in result["shots"].values() if v["filter"])
    flags = [k for k, v in result["shots"].items() if v.get("flag")]
    print(f"컬러 매칭: 보정 {n}컷 · 씬 {len(result['refs'])}개" + (f" · 매칭 한계 {len(flags)}컷({', '.join(flags)})" if flags else "")
          + " → 20_컬러매칭.md")
    return result


def write_doc(out: Path, r: dict) -> None:
    lines = ["# 컬러 매칭", "", f"씬마다 기준 컷에 맞춤 (강도 {CFG['strength']}, 색 차이 지표 0 = 같음, {CFG['flag_delta']} 넘으면 매칭 한계)",
             "기준 컷을 바꾸려면 `python grade.py ref <폴더> <씬> <컷>` 후 `python pipeline.py --redo grade,assemble,sound,spotting,master`", ""]
    for sc, ref in r["refs"].items():
        lines += [f"## 씬 {sc} — 기준 {ref['shot_id']} ({ref['how']})", "| 컷 | 보정 전 | 보정 후 | 채널 기울기 (R,G,B) | 오프셋 | 판정 |",
                  "|---|---|---|---|---|---|"]
        for sid, v in r["shots"].items():
            if str(v["scene"]) != sc or v["ref"]:
                continue
            mark = "⚠ 재생성 후보 (색 차이가 보정 한계를 넘음)" if v.get("flag") else ("보정" if v["filter"] else "그대로")
            lines.append(f"| {sid} | {v['before']} | {v['after']:.1f} | {', '.join(map(str, v.get('gain', [])))} | "
                         f"{', '.join(map(str, v.get('offset', [])))} | {mark} |")
        lines.append("")
    (out / "20_컬러매칭.md").write_text("\n".join(lines), encoding="utf-8")


def filters(out: Path) -> dict[str, str]:
    """assemble용: shot_id → ffmpeg 필터. grade.json이 없거나 꺼져 있으면 빈 dict."""
    p = out / "media" / "grade" / "grade.json"
    if not CFG.get("enabled", True) or not p.exists():
        return {}
    return {k: v["filter"] for k, v in json.loads(p.read_text(encoding="utf-8"))["shots"].items() if v.get("filter")}


def flagged(out: Path) -> list[str]:
    p = out / "media" / "grade" / "grade.json"
    return [k for k, v in json.loads(p.read_text(encoding="utf-8"))["shots"].items() if v.get("flag")] if p.exists() else []


def main() -> None:
    ap = argparse.ArgumentParser(description="컬러 매칭")
    ap.add_argument("command", choices=["match", "ref"])
    ap.add_argument("out_dir")
    ap.add_argument("scene", nargs="?", type=int)
    ap.add_argument("shot_id", nargs="?")
    a = ap.parse_args()
    out = Path(a.out_dir)
    if a.command == "ref":
        if a.scene is None or not a.shot_id:
            raise SystemExit("사용법: python grade.py ref <폴더> <씬> <컷>")
        p = _dir(out) / "refs.json"
        refs = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        refs[str(a.scene)] = a.shot_id
        p.write_text(json.dumps(refs, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"씬 {a.scene} 기준 컷: {a.shot_id}")
    match(out)


if __name__ == "__main__":
    main()
