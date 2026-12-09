"""Higgsfield 캐릭터 시트 도구 (v0.5.9, 스킬 hf-character-sheet).

  python hfsheet.py requests <폴더> [--names 이름,이름] [--todo] [--fix 이름=문구 ...] [--ref 이름=job_id|경로|none ...]
        작품의 캐릭터 시트를 Higgsfield generate_image_batch 요청으로 만든다 → media/hf_sheets.json
        (나노바나나 3 · 16:9 · 2k · thinking high · 범용 템플릿 + 배치 검사 문구 · 기준 이미지 첨부)
  python hfsheet.py save <폴더> <이름> <job_id> <결과 URL> [--credits 2] [--balance-after N]
        결과를 media/images/<이름>.png로 저장 (이전 판은 takes/<이름>_takeN.png), job_id 기록, 크레딧 기록
  python hfsheet.py ids <폴더> <이름> <job_id>       이미 있는 시트의 Higgsfield job_id 등록 (기준 이미지로 재사용)
  python hfsheet.py prompt --desc "인물 설명" [--outfit-from-text] [--no-reference]
        작품 밖에서 쓰는 단독 프롬프트 출력
  python hfsheet.py qc                                 검수 항목 출력

기준 이미지는 Higgsfield에서 만든 이미지면 job_id를 medias에 그대로 넣고(업로드 불필요),
아니면 media_upload → PUT → media_confirm으로 올린 media_id를 넣는다 (hf_sheets.json의 uploads 목록).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import media

QC = [
    "정확히 3칸: ① 머리 뺀 정면 전신 ② 뒷모습 전신 ③ 얼굴·상반신 클로즈업 — 옆모습·두 번째 뒷모습·흐린 복제 인물 없음",
    "세 칸 폭이 같다 (각 1/3) — 클로즈업 칸이 넓어지거나 빈 띠·색 다른 띠가 생기지 않음",
    "①의 머리 자리는 비어 있되 목 절단·상처 같은 표현 없음, ①②는 같은 크기·같은 바닥선·같은 어깨선",
    "③은 피사체 오른쪽으로 약 20도 돌린 3/4 얼굴, 두 눈이 카메라를 봄, 무표정, 머리 윗부분까지 다 들어옴 — 완전 정면이면 재생성",
    "배경은 이음매 없는 #808080 중성 회색, 칸마다 밝기 같음, 림 라이트·색 조명 없음",
    "칸 사이에 떠 있는 손·부채·소품 없음, 글자·라벨·로고 없음, 입에 문 물건 없음",
    "얼굴·나이·머리·체형·의상·색이 기준 이미지와 같음 (변형 시트는 의상만 설명대로 바뀜), 실사(일러스트·선화 아님)",
]
PRICE = {"nano_banana_3": 0.75, "nano_banana_pro": 2.0}  # 16:9 2k 견적 (2026-12-09). 생성 전 estimate_image_cost로 다시 확인


def unit_price() -> float:
    return PRICE.get(media.CHARACTER_SHEET_PARAMS["model"], 2.0)


RETAKE_LIMIT = 2  # 같은 시트 재생성 2회까지. 같은 실패가 되풀이되면 기준 이미지를 바꾸고 사용자에게 알린다


def _ids_path(out: Path) -> Path:
    return out / "media" / "images" / "hf_ids.json"


def load_ids(out: Path) -> dict:
    p = _ids_path(out)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_ids(out: Path, ids: dict) -> None:
    p = _ids_path(out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(ids, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _kv(items: list[str] | None) -> dict:
    res = {}
    for it in items or []:
        k, _, v = it.partition("=")
        if not v:
            raise SystemExit(f"'이름=값' 형식이 아닙니다: {it}")
        res[k.strip()] = v.strip()
    return res


def _text_only_prompt(out: Path, name: str) -> str:
    from elements import fixed_text, references, variant_text
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    for n, kind, el, v in references(sl):
        if n == name:
            return media.character_sheet_prompt(fixed_text(el, kind), variant_text(v, kind), has_reference=False)
    raise SystemExit(f"샷 리스트에 없는 시트: {name}")


def build_requests(out: Path, names: set[str] | None, todo_only: bool, fixes: dict, refs: dict) -> dict:
    import credits
    credits.plan(out, "images")  # 전체 목록을 다시 만든다 (only=를 쓰면 작업 목록이 그 이름만 남게 덮어써진다)
    jobs = json.loads((out / "media" / "mcp_jobs" / "images.json").read_text(encoding="utf-8"))["jobs"]
    jobs = [j for j in jobs if j["route"] == "reference_image" and j["name"].startswith("sheet_")
            and (names is None or j["name"] in names)]
    if todo_only:
        jobs = [j for j in jobs if j["status"] == "todo"]
    ids = load_ids(out)
    reqs, uploads = [], []
    for i, j in enumerate(jobs):
        params = {**media.CHARACTER_SHEET_PARAMS, "use_unlim": False, "prompt": j["prompt"]}
        if fixes.get(j["name"]):
            params["prompt"] += "\n\nRETAKE FIX: " + fixes[j["name"]]
        ref = refs.get(j["name"])
        if ref == "none":  # 기준 이미지 없이 설명만으로 (외형을 새로 정할 때 — 기존 시트를 따라가면 안 될 때)
            ref = None
            params["prompt"] = _text_only_prompt(out, j["name"]) + (
                "\n\nRETAKE FIX: " + fixes[j["name"]] if fixes.get(j["name"]) else "")
        elif ref is None and j["reference_images"]:
            ref = j["reference_images"][0]
        medias = []
        if ref:
            stem = Path(ref).stem
            jid = ref if "/" not in ref and "." not in ref else ids.get(stem)
            if jid:
                medias.append({"role": "image_references", "value": jid})
            else:
                uploads.append({"index": i, "name": j["name"], "file": ref})
        if medias:
            params["medias"] = medias
        reqs.append({"index": i, "name": j["name"], "reference": ref, "params": params})
    return {"requests": reqs, "uploads": uploads}


def cmd_requests(a) -> None:
    out = Path(a.folder)
    names = set(a.names.split(",")) if a.names else None
    data = build_requests(out, names, a.todo, _kv(a.fix), _kv(a.ref))
    p = out / "media" / "hf_sheets.json"
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    n = len(data["requests"])
    print(f"캐릭터 시트 요청 {n}건 → {p} (generate_image_batch는 12건씩, 견적 약 {n * unit_price():g} 크레딧, {media.CHARACTER_SHEET_PARAMS['model']})")
    for r in data["requests"]:
        m = r["params"].get("medias")
        print(f"  [{r['index']}] {r['name']}  기준: {m[0]['value'] if m else (r['reference'] or '없음 — 텍스트 설명 기준')}")
    if data["uploads"]:
        print("업로드가 필요한 기준 이미지 (media_upload → PUT → media_confirm 후 medias에 media_id):")
        for u in data["uploads"]:
            print(f"  [{u['index']}] {u['name']} ← {u['file']}")


def cmd_save(a) -> None:
    out = Path(a.folder)
    imgs = out / "media" / "images"
    takes = imgs / "takes"
    takes.mkdir(parents=True, exist_ok=True)
    target = imgs / f"{a.name}.png"
    if target.exists():
        n = 1
        while (takes / f"{a.name}_take{n}.png").exists():
            n += 1
        shutil.copy2(target, takes / f"{a.name}_take{n}.png")
        print(f"이전 판 보관: takes/{a.name}_take{n}.png")
    tmp = target.with_suffix(".png.part")
    subprocess.run(["curl", "-sSfL", "-o", str(tmp), a.url], check=True)
    tmp.replace(target)
    ids = load_ids(out)
    ids[a.name] = a.job_id
    save_ids(out, ids)
    print(f"저장: {target}")
    cmd = [sys.executable, "credits.py", "record", str(out), "higgsfield", a.name, str(a.credits if a.credits is not None else unit_price()), "--job-id", a.job_id]
    if a.balance_after is not None:
        cmd += ["--balance-after", str(a.balance_after)]
    subprocess.run(cmd, check=True, cwd=Path(__file__).parent)


def cmd_ids(a) -> None:
    out = Path(a.folder)
    ids = load_ids(out)
    ids[a.name] = a.job_id
    save_ids(out, ids)
    print(f"등록: {a.name} → {a.job_id}")


def cmd_prompt(a) -> None:
    print(media.character_sheet_prompt(a.desc, "", has_reference=not a.no_reference, outfit_from_text=a.outfit_from_text))


def main() -> None:
    ap = argparse.ArgumentParser(description="Higgsfield 캐릭터 시트")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("requests")
    r.add_argument("folder")
    r.add_argument("--names")
    r.add_argument("--todo", action="store_true", help="아직 없는 시트만")
    r.add_argument("--fix", action="append", help="이름=재생성 보완 문구")
    r.add_argument("--ref", action="append", help="이름=job_id 또는 파일 경로 (기준 이미지 바꾸기), 이름=none (설명만으로)")
    s = sub.add_parser("save")
    s.add_argument("folder")
    s.add_argument("name")
    s.add_argument("job_id")
    s.add_argument("url")
    s.add_argument("--credits", type=float, default=None, help="기본: 시트 모델 단가")
    s.add_argument("--balance-after", type=float)
    i = sub.add_parser("ids")
    i.add_argument("folder")
    i.add_argument("name")
    i.add_argument("job_id")
    p = sub.add_parser("prompt")
    p.add_argument("--desc", required=True)
    p.add_argument("--outfit-from-text", action="store_true")
    p.add_argument("--no-reference", action="store_true")
    sub.add_parser("qc")
    a = ap.parse_args()
    if a.cmd == "qc":
        print("캐릭터 시트 검수 (하나라도 어기면 재생성, 시트당 최대 %d회)" % RETAKE_LIMIT)
        for n, q in enumerate(QC, 1):
            print(f"{n}. {q}")
        return
    {"requests": cmd_requests, "save": cmd_save, "ids": cmd_ids, "prompt": cmd_prompt}[a.cmd](a)


if __name__ == "__main__":
    main()
