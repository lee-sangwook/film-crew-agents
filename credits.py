"""구독 크레딧 관리 (MCP 생성용). 유료 결제가 생기지 않게 지키는 장치.

세션 안의 Claude가 Higgsfield 같은 MCP 도구로 생성할 때, 매 생성 전후에 이 명령을 부른다.

  python credits.py status   <폴더>                                  # 정책·잔액·이번 작품 사용량·남은 한도
  python credits.py balance  <폴더> higgsfield 4595.84               # MCP balance 결과를 기록
  python credits.py plan     <폴더> --stage images|video_general|video_key|voice|sound
                                                                     # 생성할 작업 목록 → media/mcp_jobs/<stage>.json
  python credits.py check    <폴더> higgsfield 35 [--stage-total 120] # 이 생성(또는 단계 합계)이 허용되는지 (exit 0 허용 / 2 차단)
  python credits.py record   <폴더> higgsfield <이름> <크레딧> [--balance-after N] [--job-id ID]
  python credits.py pending  <폴더> --stage video_general            # 아직 파일이 없는 작업

차단 기준 (credit_policy.json):
- 잔액 − 이번 비용 < reserve_credits  → 차단 (구독 크레딧을 바닥내지 않는다 = 추가 구매가 필요해지지 않게)
- 이번 작품 누적 + 이번 비용 > project_cap_credits → 차단
- 작업 하나가 max_credits_per_job 초과 → 차단 (실수로 비싼 모델·긴 길이 선택 방지)
- 단계 합계가 approve_stage_over_credits 초과 → 사용자 승인 필요(exit 3)
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent


def policy(out: Path) -> dict:
    base = json.loads((ROOT / "credit_policy.json").read_text(encoding="utf-8"))
    local = out / "credit_policy.json"
    if local.exists():
        over = json.loads(local.read_text(encoding="utf-8"))
        for k, v in over.items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                for kk, vv in v.items():
                    base[k][kk] = {**base[k].get(kk, {}), **vv} if isinstance(vv, dict) else vv
            else:
                base[k] = v
    return base


def _ledger_path(out: Path) -> Path:
    p = out / "media" / "credits_ledger.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def ledger(out: Path) -> dict:
    p = _ledger_path(out)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"balances": {}, "entries": []}


def _save(out: Path, lg: dict) -> None:
    _ledger_path(out).write_text(json.dumps(lg, ensure_ascii=False, indent=2), encoding="utf-8")


def used(out: Path, service: str) -> float:
    return round(sum(e["credits"] for e in ledger(out)["entries"] if e["service"] == service), 2)


def status(out: Path) -> dict:
    pol, lg = policy(out), ledger(out)
    res = {}
    for name, s in pol["services"].items():
        if s.get("connection") != "mcp":
            res[name] = {"connection": s["connection"], "note": s.get("note", "")}
            continue
        bal = lg["balances"].get(name, {})
        u = used(out, name)
        res[name] = {
            "balance": bal.get("credits"), "balance_at": bal.get("at"),
            "reserve": s["reserve_credits"], "project_used": u, "project_cap": s["project_cap_credits"],
            "project_remaining": round(s["project_cap_credits"] - u, 2),
            "spendable_now": None if bal.get("credits") is None else
            round(min(bal["credits"] - s["reserve_credits"], s["project_cap_credits"] - u), 2),
        }
    return res


def check(out: Path, service: str, credits: float, stage_total: float | None = None) -> tuple[int, str]:
    pol = policy(out)
    s = pol["services"].get(service)
    if not s or s.get("connection") != "mcp":
        return 2, f"'{service}'는 MCP 생성 서비스로 등록되어 있지 않습니다."
    bal = ledger(out)["balances"].get(service, {}).get("credits")
    if bal is None:
        return 2, "잔액 기록이 없습니다. 먼저 MCP balance 도구로 잔액을 확인하고 `credits.py balance`로 기록하세요."
    total = stage_total if stage_total is not None else credits
    if credits > s["max_credits_per_job"]:
        return 2, (f"작업 하나에 {credits} 크레딧 — 상한 {s['max_credits_per_job']}을 넘습니다. "
                   "더 싼 모델·짧은 길이·낮은 해상도로 바꾸거나 사용자에게 상한 조정을 받으세요.")
    if bal - total < s["reserve_credits"]:
        return 2, (f"잔액 {bal} − {total} < 예비 {s['reserve_credits']}. 구독 크레딧 보호를 위해 중단합니다. "
                   "추가 구매를 제안하지 말고 사용자에게 알리세요.")
    u = used(out, service)
    if u + total > s["project_cap_credits"]:
        return 2, f"이번 작품 사용 {u} + {total} > 작품 한도 {s['project_cap_credits']}. 사용자 승인 없이 진행하지 마세요."
    if stage_total is not None and stage_total > s["approve_stage_over_credits"]:
        return 3, f"단계 합계 {stage_total} 크레딧 > 승인 기준 {s['approve_stage_over_credits']}. 사용자 승인을 받은 뒤 진행하세요."
    return 0, f"허용: {total} 크레딧 (잔액 {bal}, 작품 사용 {u}/{s['project_cap_credits']}, 예비 {s['reserve_credits']} 유지)"


def record(out: Path, service: str, name: str, credits: float, balance_after: float | None, job_id: str | None) -> None:
    lg = ledger(out)
    lg["entries"].append({"at": datetime.now().isoformat(timespec="seconds"), "service": service, "name": name,
                          "credits": credits, "job_id": job_id or ""})
    if balance_after is not None:
        lg["balances"][service] = {"credits": balance_after, "at": datetime.now().isoformat(timespec="seconds")}
    elif service in lg["balances"] and lg["balances"][service].get("credits") is not None:
        lg["balances"][service]["credits"] = round(lg["balances"][service]["credits"] - credits, 2)
    _save(out, lg)
    for p in (out / "media" / "mcp_jobs").glob("*.json") if (out / "media" / "mcp_jobs").exists() else []:
        jobs = json.loads(p.read_text(encoding="utf-8"))
        hit = False
        for j in jobs["jobs"]:
            if j["name"] == name and j["status"] != "done":
                j.update(status="done", credits=credits, job_id=job_id or "")
                hit = True
        if hit:
            p.write_text(json.dumps(jobs, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- 작업 목록
def _aspect() -> str:
    import media
    e = media.CONFIG.get("edit", {})
    w, h = e.get("width", 1280), e.get("height", 720)
    return "16:9" if w > h else "9:16" if h > w else "1:1"


def _fit(durs: list[int], want: int) -> int:
    if len(durs) == 2 and durs[1] - durs[0] > 4:  # 범위로 주어진 경우 (예: 3~15)
        return max(durs[0], min(durs[1], want))
    return min(durs, key=lambda d: (abs(d - want), d))  # 같은 거리면 짧은 쪽 (크레딧 절약)


def plan(out: Path, stage: str, only: set[str] | None = None, fixes: dict[str, str] | None = None) -> Path:
    """MCP 작업 목록. only: 이번 웨이브의 이름만(큐레이션 루프), fixes: 이름별 재생성 보완 문구(프롬프트 뒤에 붙음)."""
    import media
    from elements import references, shot_uses, variant_for
    pol = policy(out)
    R = pol["mcp_routing"]
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    ar = _aspect()
    jobs = []

    fixes = fixes or {}

    def add(kind_route: str, name: str, target: str, prompt: str, extra: dict | None = None, start_image: str | None = None,
            reference_images: list[str] | None = None):
        if only is not None and name not in only:
            return
        if fixes.get(name):
            prompt = f"{prompt} {fixes[name]}"
        r = R[kind_route]
        import modelnotes  # v0.4.0 생성 기술감독의 모델 노트 (승인된 prompt_suffix만)
        prompt = modelnotes.apply_prompt(prompt, r.get("model", ""))
        params = {"model": r["model"], **r.get("params", {}), **(extra or {})}
        if r["tool"] in ("generate_image", "generate_video"):
            params.setdefault("aspect_ratio", ar)
        jobs.append({"name": name, "route": kind_route, "service": r["service"], "tool": r["tool"], "params": params,
                     "prompt": prompt, "start_image": start_image, "reference_images": reference_images or [],
                     "attempt_fix": fixes.get(name, ""), "target": target,
                     "status": "done" if (out / target).exists() else "todo", "est_credits": None})

    if stage == "images":
        refs = references(sl)
        imgs, cast_dir = out / "media" / "images", out / "media" / "casting"
        primary = {}  # 인물별 첫 시트(기본 의상) — 변형·표정 시트의 얼굴 기준
        for name, kind, el, v in refs:  # 이미 만든(승인 대상) 시트가 있으면 그것, 없으면 첫 변형
            if kind == "character" and not (v or {}).get("_extra"):
                cur = primary.get(el["name"])
                if cur is None or (not media._find_any(imgs, cur) and media._find_any(imgs, name)):
                    primary[el["name"]] = name
        # v0.5.11 한 번 정한 기본 시트는 고정 — 목록 앞쪽 변형 시트가 나중에 만들어져도 기준이 그쪽으로 옮겨가지 않게
        pin_f = imgs / "primary_sheets.json"
        pinned = json.loads(pin_f.read_text(encoding="utf-8")) if pin_f.exists() else {}
        for who, name in list(primary.items()):
            if pinned.get(who) and media._find_any(imgs, pinned[who]):
                primary[who] = pinned[who]
            elif media._find_any(imgs, name):
                pinned[who] = name
        if pinned and imgs.exists():
            pin_f.write_text(json.dumps(pinned, ensure_ascii=False, indent=1), encoding="utf-8")
        for name, kind, el, v in refs:
            if kind != "character":
                add("reference_image", name, f"media/images/{name}.png", media.ref_prompt(sl, kind, el, v))
                continue
            base = primary.get(el["name"])
            base_f = media._find_any(imgs, base) if base and base != name else None
            if (v or {}).get("_expression"):
                add("reference_image", name, f"media/images/{name}.png", media.ref_prompt(sl, kind, el, v),
                    reference_images=[base_f.relative_to(out).as_posix()] if base_f else [])
                continue
            # v0.5.8 범용 캐릭터 시트 템플릿: 기준 이미지를 붙여 그대로 옮기게 한다.
            # 우선순위: media/casting/<시트이름>.* (의상까지) > 이미 있는 같은 시트(재생성) > 인물의 기본 시트 (얼굴만, 의상은 텍스트).
            # v0.5.9 media/casting/<인물>.*(얼굴 기준 사진)이 그 시트보다 새로우면 얼굴 사진이 먼저 — 얼굴을 바꿀 때.
            #   얼굴 사진으로 기본 시트를 새로 만들면 그 시트가 더 새로우므로 변형 시트는 다시 기본 시트를 따른다.
            cast_face = media._find_any(cast_dir, el["name"])
            own = media._find_any(imgs, name)

            def _stale(f):  # 얼굴 사진보다 오래된 시트
                return bool(cast_face and f and cast_face.stat().st_mtime > f.stat().st_mtime)
            full = media._find_any(cast_dir, name) or (own if own and not _stale(own) else None)
            face = None if full else (base_f if base_f and not _stale(base_f) else (cast_face or base_f))
            from elements import fixed_text, variant_text
            prompt = media.character_sheet_prompt(fixed_text(el, kind), variant_text(v, kind),
                                                  has_reference=bool(full or face), outfit_from_text=bool(face))
            ref = full or face
            add("reference_image", name, f"media/images/{name}.png", prompt,
                {k: v for k, v in media.CHARACTER_SHEET_PARAMS.items() if k != "model"}, reference_images=[ref.relative_to(out).as_posix()] if ref else [])
        for s in sl["shots"]:
            # 통과한 기준 이미지(인물 시트·장소·소품)를 참조로 넘겨 콘티의 일관성을 텍스트가 아니라 이미지로 잡는다
            use = []
            for name, kind, el, v in refs:
                f = media._find_any(out / "media" / "images", name)
                if f and shot_uses(s, kind, el["name"]) and variant_for(el, kind, s.get("scene"), s) is v:
                    use.append(f.relative_to(out).as_posix())
                elif f and v and v.get("_reverse") and shot_uses(s, kind, el["name"]) and \
                        "reverse" in (s.get("camera", "") + " " + s.get("blocking", "")).lower():
                    use.insert(0, f.relative_to(out).as_posix())  # 리버스 컷은 반대 방향 배경을 먼저 참조
            add("storyboard_image", s["shot_id"], f"media/images/{s['shot_id']}.png", media.build_prompt(sl, s, "image"),
                reference_images=use[:4])
    elif stage in ("video_general", "video_key"):
        tier = "general" if stage == "video_general" else "key"
        r = R[stage]
        for s in sl["shots"]:
            if s["tier"] != tier or s.get("skip_video"):
                continue
            first = f"media/images/{s['shot_id']}.png" if (out / "media" / "images" / f"{s['shot_id']}.png").exists() else None
            prompt = media._motion_prompt(sl, s) if first else media.build_prompt(sl, s, "video")
            add(stage, s["shot_id"], f"media/video/{s['shot_id']}.mp4", prompt,
                {"duration": _fit(r.get("durations", [5, 10]), s["duration_sec"])}, first)
    elif stage == "voice":
        import casting  # 음성 오디션으로 확정한 목소리(media/voices.json)가 있으면 함께 넘긴다
        pv = casting.project_voices(out)
        voices = {c["name"]: media.char_voice(c) + (f" (확정 목소리: {pv[c['name']]})" if pv.get(c["name"]) else "")
                  for c in sl.get("characters", [])}
        for s in sl["shots"]:
            for i, d in enumerate(s.get("dialogue", []), 1):
                add("voice", f"{s['shot_id']}_{i:02d}_{d['character']}", f"media/voice/{s['shot_id']}_{i:02d}_{d['character']}.mp3",
                    f"[한국어 대사 음성] 목소리: {voices.get(d['character'], '')} / 말투: {d.get('delivery', '')} / 대사: {d['line']}")
    elif stage == "sound":
        import sound
        for j in sound.jobs(out):
            add(j["kind"], j["name"], str(j["path_stem"].with_suffix(".mp3").relative_to(out)), j["prompt"],
                {"duration": round(j["seconds"])})
    else:
        raise SystemExit(f"알 수 없는 단계: {stage}")
    d = out / "media" / "mcp_jobs"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{stage}.json"
    p.write_text(json.dumps({"stage": stage, "created": datetime.now().isoformat(timespec="seconds"), "jobs": jobs},
                            ensure_ascii=False, indent=1), encoding="utf-8")
    todo = [j for j in jobs if j["status"] != "done"]
    print(f"{stage}: 작업 {len(jobs)}개 (남은 {len(todo)}) → {p}")
    return p


def pending(out: Path, stage: str) -> list[dict]:
    p = out / "media" / "mcp_jobs" / f"{stage}.json"
    if not p.exists():
        plan(out, stage)
    jobs = json.loads(p.read_text(encoding="utf-8"))["jobs"]
    return [j for j in jobs if not (out / j["target"]).exists()]


def main() -> None:
    ap = argparse.ArgumentParser(description="구독 크레딧 관리")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("status", "plan", "pending", "balance", "check", "record"):
        sp = sub.add_parser(c)
        sp.add_argument("out_dir")
        if c in ("plan", "pending"):
            sp.add_argument("--stage", required=True, choices=["images", "video_general", "video_key", "voice", "sound"])
        if c in ("balance", "check", "record"):
            sp.add_argument("service")
        if c == "balance":
            sp.add_argument("credits", type=float)
        if c == "check":
            sp.add_argument("credits", type=float)
            sp.add_argument("--stage-total", type=float)
        if c == "record":
            sp.add_argument("name")
            sp.add_argument("credits", type=float)
            sp.add_argument("--balance-after", type=float)
            sp.add_argument("--job-id")
    a = ap.parse_args()
    out = Path(a.out_dir)
    if a.cmd == "status":
        print(json.dumps(status(out), ensure_ascii=False, indent=1))
    elif a.cmd == "plan":
        plan(out, a.stage)
    elif a.cmd == "pending":
        js = pending(out, a.stage)
        print(json.dumps(js, ensure_ascii=False, indent=1))
        print(f"남은 작업 {len(js)}개", file=sys.stderr)
    elif a.cmd == "balance":
        lg = ledger(out)
        lg["balances"][a.service] = {"credits": a.credits, "at": datetime.now().isoformat(timespec="seconds")}
        _save(out, lg)
        print(f"{a.service} 잔액 {a.credits} 기록")
    elif a.cmd == "check":
        code, msg = check(out, a.service, a.credits, a.stage_total)
        print(("✅ " if code == 0 else "⛔ " if code == 2 else "✋ ") + msg)
        sys.exit(code)
    else:
        record(out, a.service, a.name, a.credits, a.balance_after, a.job_id)
        print(f"기록: {a.service} {a.name} {a.credits} 크레딧")


if __name__ == "__main__":
    main()
