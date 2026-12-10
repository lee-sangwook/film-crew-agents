"""화 단위 샘플 제작 (v0.5.14).

작품 전체 파이프라인은 샷 리스트의 모든 화를 한꺼번에 만든다. 한 화만 먼저 영상으로 확인하고 싶을 때
작품 폴더 안 `media/samples/epNN/`에 그 화만 담은 작업 폴더를 만들고, 거기서 `pipeline.py`를 돌린다.
(원본 샷 리스트·문서는 건드리지 않는다. media/ 아래라 git에 올라가지 않고 제작 보드와도 동기화하지 않는다.)

  python sample.py make    <폴더> --episode 1 [--cut 15|19]   → <폴더>/media/samples/ep01
  python sample.py path    <폴더> --episode 1                 샘플 폴더 경로
  python sample.py harvest <폴더> --episode 1                 샘플에서 만든 콘티·영상·음성을 원본 media/로 복사(이미 있으면 건너뜀) + 크레딧 기록 합치기

- 샷 리스트: 그 화의 컷만, 편집판(--cut, 기본 15)에 맞는 컷만(`media.cut_shots`).
- 사운드 플랜: 그 화의 앰비언스·효과음·음악 큐·정적만.
- 캐릭터 시트·스타일 플레이트·캐스팅·Higgsfield 작업 id는 원본을 가리킨다(심볼릭 링크·복사).
- 진행 상태: 기획 회의·권리 확인만 끝난 상태로 시작.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import media

SKIP_TOP = {"06_샷리스트.json", "06_사운드플랜.json", "pipeline_state.json", "board_sync", "media", "회의록.jsonl"}
LINK_MEDIA = ["style", "casting", "luts"]  # 원본을 그대로 가리킬 media 하위 폴더


def sample_dir(out: Path, episode: int) -> Path:
    return out / "media" / "samples" / f"ep{episode:02d}"


def _ep(scene: str) -> str:
    return str(scene).split("-")[0]


def make(out: Path, episode: int, cut: str = "15") -> Path:
    out = out.resolve()
    sd = sample_dir(out, episode)
    sd.mkdir(parents=True, exist_ok=True)
    for p in out.iterdir():
        if p.name in SKIP_TOP or p.is_dir():
            continue
        shutil.copy2(p, sd / p.name)
    proj = json.loads((out / "project.json").read_text(encoding="utf-8"))
    proj.update({"id": f"{proj['id']}__ep{episode:02d}", "title": f"{proj['title']} — {episode}화 샘플",
                 "board_id": "", "sample_of": str(out), "episode": episode, "cut": cut})
    (sd / "project.json").write_text(json.dumps(proj, ensure_ascii=False, indent=2), encoding="utf-8")

    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    sl["shots"] = [s for s in media.cut_shots(sl, cut) if _ep(s["scene"]) == str(episode)]
    if not sl["shots"]:
        raise SystemExit(f"{episode}화 컷이 없습니다")
    ids = {s["shot_id"] for s in sl["shots"]}
    scenes = {s["scene"] for s in sl["shots"]}
    for kind, key, vkey in (("location", "locations", "variants"), ("prop", "props", "states")):
        used = {s.get("location") for s in sl["shots"]} if kind == "location" else {n for s in sl["shots"] for n in s.get("props", [])}
        keep = []
        for el in sl.get(key, []):  # 이 화에 나오는 장소·소품, 이 화 씬의 변형만 (기준 이미지 작업을 그 화 것만)
            if el["name"] not in used:
                continue
            vs = [v for v in el.get(vkey, []) if scenes & set(v.get("scenes", []))]
            if el.get(vkey):
                el[vkey] = vs or el[vkey][:1]
            keep.append(el)
        sl[key] = keep
    sl["color_script"] = [c for c in sl.get("color_script", []) if _ep(c.get("scene", "")) == str(episode)] or sl.get("color_script", [])
    (sd / "06_샷리스트.json").write_text(json.dumps(sl, ensure_ascii=False, indent=1), encoding="utf-8")

    sp = out / "06_사운드플랜.json"
    if sp.exists():
        plan = json.loads(sp.read_text(encoding="utf-8"))
        plan["ambience"] = [a for a in plan.get("ambience", []) if _ep(a.get("scene", "")) == str(episode)]
        plan["sfx"] = [x for x in plan.get("sfx", []) if x.get("shot_id") in ids]
        plan["music_cues"] = [m for m in plan.get("music_cues", []) if m.get("start_shot") in ids]
        scene_of = {s["shot_id"]: s["scene"] for s in sl["shots"]}
        for m in plan["music_cues"]:  # 끝 컷이 이 편집판에서 빠졌으면 시작 컷 씬의 마지막 컷으로
            if m.get("end_shot") not in ids:
                m["end_shot"] = [s["shot_id"] for s in sl["shots"] if s["scene"] == scene_of[m["start_shot"]]][-1]
        plan["silence"] = [x for x in plan.get("silence", []) if x.get("shot_id") in ids]
        (sd / "06_사운드플랜.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    state = json.loads((out / "pipeline_state.json").read_text(encoding="utf-8")) if (out / "pipeline_state.json").exists() else {}
    keep = {k: v for k, v in (state.get("done") or {}).items() if k in ("meeting", "rights_check")}
    if not (sd / "pipeline_state.json").exists():
        (sd / "pipeline_state.json").write_text(json.dumps({"done": keep, "notes": []}, ensure_ascii=False, indent=2), encoding="utf-8")

    m = sd / "media"
    (m / "images").mkdir(parents=True, exist_ok=True)
    for name in LINK_MEDIA:
        src = out / "media" / name
        if src.exists() and not (m / name).exists():
            (m / name).symlink_to(src, target_is_directory=True)
    src_img = out / "media" / "images"
    for p in src_img.iterdir():  # 캐릭터·장소 시트, 기준 이미지, 작업 id
        if p.is_file() and (p.name.startswith(("sheet_", "ref", "loc_")) or p.suffix == ".json") and not (m / "images" / p.name).exists():
            if p.suffix == ".json":
                shutil.copy2(p, m / "images" / p.name)
            else:
                (m / "images" / p.name).symlink_to(p)
    print(f"{episode}화 샘플: {len(sl['shots'])}컷 · {sum(s['duration_sec'] for s in sl['shots']):.1f}초 (편집판 {cut}) → {sd}")
    print(f"다음: python pipeline.py --out {sd}")
    return sd


def harvest(out: Path, episode: int) -> int:
    out = out.resolve()
    sd = sample_dir(out, episode)
    n = 0
    for sub in ("images", "video", "voice"):
        src = sd / "media" / sub
        if not src.exists():
            continue
        dst = out / "media" / sub
        dst.mkdir(parents=True, exist_ok=True)
        for p in src.iterdir():
            if p.is_symlink() or not p.is_file() or p.suffix == ".json":
                continue
            if not (dst / p.name).exists():
                shutil.copy2(p, dst / p.name)
                n += 1
    ids_s, ids_m = sd / "media" / "images" / "hf_ids.json", out / "media" / "images" / "hf_ids.json"
    if ids_s.exists():
        main = json.loads(ids_m.read_text(encoding="utf-8")) if ids_m.exists() else {}
        for k, v in json.loads(ids_s.read_text(encoding="utf-8")).items():
            main.setdefault(k, v)
        ids_m.write_text(json.dumps(main, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"원본 media/로 {n}개 복사 (이미 있던 파일은 그대로)")
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["make", "path", "harvest"])
    ap.add_argument("folder")
    ap.add_argument("--episode", type=int, required=True)
    ap.add_argument("--cut", choices=["15", "19"], default="15")
    a = ap.parse_args()
    out = Path(a.folder)
    if a.cmd == "make":
        make(out, a.episode, a.cut)
    elif a.cmd == "path":
        print(sample_dir(out.resolve(), a.episode))
    else:
        harvest(out, a.episode)


if __name__ == "__main__":
    main()
