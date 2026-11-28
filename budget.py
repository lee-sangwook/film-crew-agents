"""PD의 크레딧 지출 관리.

- metrics():   지금까지의 지출과 효율 지표 (완성 1초당 비용, 재생성률, 실패율, 서비스별·단계별 지출)
- pd_review(): 비싼 단계 직전에 PD가 견적과 지표를 보고 진행/조정/보류를 결정하고 절감안을 낸다
- apply_changes(): PD 절감안을 샷 리스트에 반영 (원본은 백업)
- report():    최종 크레딧 효율 리포트 (10_크레딧리포트.md)
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import media
from roles import profile_text

STAGE_WHAT = {"images": ("images", None), "voice": ("voice", None), "video_general": ("video", "general"),
              "video_key": ("video", "key"), "sound": ("sound", None)}

PD_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["proceed", "proceed_with_changes", "pause"],
                     "description": "proceed=그대로 진행, proceed_with_changes=절감안 반영 후 진행, pause=사람 판단 필요"},
        "summary": {"type": "string", "description": "판단 근거 요약 (한국어, 3~5문장)"},
        "changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "shot_id": {"type": "string"},
                    "action": {"type": "string",
                               "enum": ["downgrade_to_general", "upgrade_to_key", "shorten", "keep_as_still"]},
                    "new_duration_sec": {"type": "integer", "description": "shorten일 때 새 길이, 그 외 0"},
                    "reason": {"type": "string"},
                    "saving_usd": {"type": "number", "description": "예상 절감액 (upgrade면 음수)"},
                },
                "required": ["shot_id", "action", "new_duration_sec", "reason", "saving_usd"],
                "additionalProperties": False,
            },
        },
        "max_qc_rounds": {"type": "integer", "description": "남은 검수 재생성 권장 횟수 (0~3)"},
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["decision", "summary", "changes", "max_qc_rounds", "warnings"],
    "additionalProperties": False,
}


# ---------------------------------------------------------------- 지표
def metrics(out_dir: Path, shotlist: dict, budget: float) -> dict:
    lg = media.ledger(out_dir)
    mpath = out_dir / "media" / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8")) if mpath.exists() else []
    ok = [m for m in manifest if "error" not in m]
    failed = [m for m in manifest if "error" in m]
    counts: dict[str, int] = {}
    for m in ok:  # 같은 컷 번호라도 이미지·영상·음성은 따로 센다
        key = f"{Path(m.get('file', '')).parent.name}/{m['name']}"
        counts[key] = counts.get(key, 0) + 1
    regenerated = {k: v - 1 for k, v in counts.items() if v > 1}
    by_stage, by_provider = {}, {}
    for e in lg["entries"]:
        by_stage[e["what"]] = by_stage.get(e["what"], 0) + e["usd"]
        for k, v in e.get("by_provider", {}).items():
            by_provider[k] = by_provider.get(k, 0) + v
    shots = shotlist["shots"]
    final_sec = sum(s["duration_sec"] for s in shots)
    video_done = [s for s in shots if media._find_any(out_dir / "media" / "video", s["shot_id"])]
    done_sec = sum(s["duration_sec"] for s in video_done)
    key = [s for s in shots if s["tier"] == "key" and not s.get("skip_video")]
    rv = out_dir / "media" / "review.json"
    review = json.loads(rv.read_text(encoding="utf-8")) if rv.exists() else []
    return {
        "spent_usd": round(lg["spent_usd"], 2),
        "budget_usd": budget,
        "remaining_usd": round(budget - lg["spent_usd"], 2),
        "by_stage_usd": {k: round(v, 2) for k, v in by_stage.items()},
        "by_provider_usd": {k: round(v, 2) for k, v in by_provider.items()},
        "generated_ok": len(ok),
        "failed": len(failed),
        "failure_rate": round(len(failed) / max(1, len(ok) + len(failed)), 3),
        "regenerated_items": len(regenerated),
        "regeneration_rate": round(sum(regenerated.values()) / max(1, len(ok)), 3),
        "most_regenerated": sorted(regenerated.items(), key=lambda x: -x[1])[:5],
        "open_retakes": [x["name"] for x in review if x.get("verdict") == "retake"][:20],
        "shots": len(shots),
        "final_seconds": final_sec,
        "video_seconds_done": done_sec,
        "cost_per_final_second_usd": round(lg["spent_usd"] / max(1, done_sec), 3) if done_sec else None,
        "key_shots": len(key),
        "key_ratio": round(len(key) / max(1, len(shots)), 2),
        "still_shots": sum(1 for s in shots if s.get("skip_video")),
    }


def remaining_plan(out_dir: Path, shotlist: dict, stages: list[str]) -> dict[str, float]:
    plan = {}
    for st in stages:
        if st not in STAGE_WHAT:
            continue
        what, tier = STAGE_WHAT[st]
        if what == "sound":
            import sound
            plan[st] = sound.plan_cost(out_dir) if sound.load_plan(out_dir) else 0.0
            continue
        r = media.generate(out_dir, shotlist, what, tier, None, plan_only=True)
        plan[st] = round(r.get("planned_usd", 0.0), 2)
    return plan


def _shot_table(shotlist: dict) -> str:
    rows = ["shot_id | 씬 | 등급 | 길이 | 감정 | 설명 | 배정 서비스 | 단가(USD/초) | 정지화면"]
    for s in shotlist["shots"]:
        pname = media.video_provider_for(s)
        rows.append(f"{s['shot_id']} | {s['scene']} | {s['tier']} | {s['duration_sec']} | {s.get('emotion', '')} | "
                    f"{s['summary']} | {pname} | {media.PROVIDERS[pname].get('usd_per_second', 0)} | "
                    f"{'예' if s.get('skip_video') else ''}")
    return "\n".join(rows)


# ---------------------------------------------------------------- PD 검토
def pd_review(out_dir: Path, shotlist: dict, checkpoint: str, budget: float, upcoming: list[str],
              dry_run: bool = False) -> dict:
    m = metrics(out_dir, shotlist, budget)
    plan = remaining_plan(out_dir, shotlist, upcoming)
    if dry_run:
        data = {"decision": "proceed", "summary": "모의 실행: 예산 안에서 진행 가능.", "changes": [],
                "max_qc_rounds": 2, "warnings": []}
    else:
        import anthropic
        prompt = (
            f"[크레딧 지출 검토]\n당신은 이 프로젝트의 PD입니다. 아래는 당신의 역할 프로필입니다.\n\n{profile_text('pd')}\n\n"
            f"지금은 '{checkpoint}' 단계 직전입니다. 지출 현황, 남은 단계 견적, 샷 목록을 보고 판단하세요.\n\n"
            f"## 지출·효율 지표\n{json.dumps(m, ensure_ascii=False, indent=1)}\n\n"
            f"## 남은 단계 예상 비용 (USD)\n{json.dumps(plan, ensure_ascii=False)}\n"
            f"남은 단계 합계 {sum(plan.values()):.2f} / 남은 예산 {m['remaining_usd']:.2f}\n\n"
            f"## 샷 목록\n{_shot_table(shotlist)}\n\n"
            "판단 원칙:\n"
            "- 남은 예산으로 남은 단계를 끝낼 수 없으면 절감안을 내고, 절감해도 안 되면 pause.\n"
            "- 예산 안이어도 낭비가 보이면 절감안을 낸다: 감정 비중이 낮은 핵심 컷은 일반 컷으로(downgrade_to_general), "
            "필요 이상 긴 컷은 줄이고(shorten), 설정·전환 컷처럼 움직임이 꼭 필요 없는 컷은 콘티 정지 화면으로(keep_as_still).\n"
            "- 첫 3초, 감정의 정점, 마지막 컷은 품질을 지킨다. 필요하면 upgrade_to_key도 제안할 수 있다.\n"
            "- 재생성률이 높거나 같은 컷이 반복 재생성되면 warnings에 원인(프롬프트·엘리먼트 정의)과 조치를 쓰고, "
            "검수 통과가 안 된 상태로 영상 단계에 들어가려 하면 pause를 고려한다.\n"
            "- 실패율이 높으면 서비스·설정 문제를 warnings에 쓴다.\n"
            "- 변경이 없으면 changes는 빈 배열, decision은 proceed."
        )
        client = anthropic.Anthropic()
        resp = client.beta.messages.create(
            model="claude-opus-5-5", max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": PD_SCHEMA}},
            messages=[{"role": "user", "content": prompt}],
        )
        if resp.stop_reason != "end_turn":
            data = {"decision": "pause", "summary": f"PD 검토가 완료되지 않았습니다 (stop_reason={resp.stop_reason}).",
                    "changes": [], "max_qc_rounds": 1, "warnings": []}
        else:
            data = json.loads(next(b.text for b in resp.content if b.type == "text"))
    _write_review(out_dir, checkpoint, m, plan, data)
    return data


def _write_review(out_dir: Path, checkpoint: str, m: dict, plan: dict, d: dict) -> None:
    p = out_dir / "09_PD_크레딧검토.md"
    label = {"proceed": "✅ 진행", "proceed_with_changes": "✂️ 절감안 반영 후 진행", "pause": "⏸ 보류 (사람 판단 필요)"}
    lines = [] if p.exists() else ["# PD 크레딧 지출 검토", ""]
    lines += [f"## {datetime.now():%Y-%m-%d %H:%M} · {checkpoint} 직전 — {label[d['decision']]}", "",
              f"- 지출 {m['spent_usd']:.2f} / 예산 {m['budget_usd']:.2f}달러 (남은 예산 {m['remaining_usd']:.2f})",
              f"- 남은 단계 견적: " + ", ".join(f"{k} {v:.2f}" for k, v in plan.items()) + f" (합계 {sum(plan.values()):.2f})",
              f"- 재생성률 {m['regeneration_rate']:.0%} · 실패율 {m['failure_rate']:.0%} · 핵심 컷 {m['key_shots']}개 "
              f"({m['key_ratio']:.0%}) · 정지화면 {m['still_shots']}컷", "", d["summary"], ""]
    if d["changes"]:
        lines += ["| 컷 | 조치 | 새 길이 | 절감(USD) | 이유 |", "|---|---|---|---|---|"]
        for c in d["changes"]:
            lines.append(f"| {c['shot_id']} | {c['action']} | {c['new_duration_sec'] or ''} | {c['saving_usd']:.2f} | {c['reason']} |")
        lines.append(f"\n예상 절감 합계: {sum(c['saving_usd'] for c in d['changes']):.2f}달러")
    for w in d["warnings"]:
        lines.append(f"- ⚠️ {w}")
    lines.append("")
    with p.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def apply_changes(out_dir: Path, changes: list[dict]) -> int:
    path = out_dir / "06_샷리스트.json"
    sl = json.loads(path.read_text(encoding="utf-8"))
    backup = out_dir / f"06_샷리스트.backup-{datetime.now():%Y%m%d_%H%M%S}.json"
    backup.write_text(json.dumps(sl, ensure_ascii=False, indent=2), encoding="utf-8")
    by_id = {s["shot_id"]: s for s in sl["shots"]}
    n = 0
    for c in changes:
        s = by_id.get(c["shot_id"])
        if not s:
            continue
        a = c["action"]
        if a == "downgrade_to_general":
            s["tier"] = "general"
        elif a == "upgrade_to_key":
            s["tier"] = "key"
        elif a == "shorten" and 0 < c["new_duration_sec"] < s["duration_sec"]:
            s["duration_sec"] = c["new_duration_sec"]
        elif a == "keep_as_still":
            s["skip_video"] = True
        else:
            continue
        s.setdefault("pd_notes", []).append(f"{a}: {c['reason']}")
        n += 1
    path.write_text(json.dumps(sl, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  PD 절감안 {n}건 반영 (원본 백업: {backup.name})")
    return n


# ---------------------------------------------------------------- 최종 리포트
def report(out_dir: Path, shotlist: dict, budget: float) -> Path:
    m = metrics(out_dir, shotlist, budget)
    lg = media.ledger(out_dir)
    lines = ["# 크레딧 효율 리포트", "", f"작성: {datetime.now():%Y-%m-%d %H:%M}", "",
             "| 지표 | 값 |", "|---|---|",
             f"| 누적 예상 지출 | {m['spent_usd']:.2f}달러 (약 {m['spent_usd'] * 1400:,.0f}원) / 예산 {budget:.2f} |",
             f"| 완성 길이 (샷 합계) | {m['final_seconds']}초 · 영상 완료 {m['video_seconds_done']}초 · 정지화면 {m['still_shots']}컷 |",
             f"| 완성 1초당 비용 | {m['cost_per_final_second_usd'] if m['cost_per_final_second_usd'] is not None else '-'} 달러 |",
             f"| 생성 성공 / 실패 | {m['generated_ok']} / {m['failed']} (실패율 {m['failure_rate']:.0%}) |",
             f"| 재생성 | {m['regenerated_items']}개 항목, 재생성률 {m['regeneration_rate']:.0%} |",
             f"| 핵심 컷 비중 | {m['key_shots']}개 ({m['key_ratio']:.0%}) |", "",
             "## 단계별 지출", *[f"- {k}: {v:.2f}달러" for k, v in m["by_stage_usd"].items()], "",
             "## 서비스별 지출", *[f"- {k}: {v:.2f}달러" for k, v in m["by_provider_usd"].items()], ""]
    if m["most_regenerated"]:
        lines += ["## 재생성이 많았던 항목 (다음 작품에서 엘리먼트·프롬프트 정의를 먼저 보강할 곳)",
                  *[f"- {k}: {v}회" for k, v in m["most_regenerated"]], ""]
    lines += ["## 지출 기록", "| 시각 | 단계 | 건수 | 실패 | 재생성 | USD |", "|---|---|---|---|---|---|"]
    for e in lg["entries"]:
        lines.append(f"| {e['at']} | {e['what']} | {e['n']} | {e.get('failed', 0)} | {'예' if e.get('retake') else ''} | {e['usd']:.2f} |")
    p = out_dir / "10_크레딧리포트.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"크레딧 리포트: {p}")
    return p


# ---------------------------------------------------------------- CLI (구독 버전에서 PD 서브에이전트가 쓰는 용도)
def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="PD 크레딧 지출 관리")
    ap.add_argument("command", choices=["metrics", "review", "apply", "report"])
    ap.add_argument("out_dir")
    ap.add_argument("--budget", type=float, default=media.CONFIG.get("pipeline", {}).get("budget_usd", 30))
    ap.add_argument("--stage", default="video_general", choices=list(STAGE_WHAT), help="review/metrics: 직전 단계")
    ap.add_argument("--changes", help="apply: PD 절감안 JSON 파일 (PD_SCHEMA의 changes 배열 또는 전체 응답)")
    a = ap.parse_args()
    out = Path(a.out_dir)
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    order = list(STAGE_WHAT)
    upcoming = order[order.index(a.stage):]
    if a.command == "metrics":
        print(json.dumps({"metrics": metrics(out, sl, a.budget), "remaining_plan_usd": remaining_plan(out, sl, upcoming),
                          "shots": _shot_table(sl)}, ensure_ascii=False, indent=1))
    elif a.command == "review":
        d = pd_review(out, sl, a.stage, a.budget, upcoming)
        print(json.dumps(d, ensure_ascii=False, indent=1))
    elif a.command == "apply":
        data = json.loads(Path(a.changes).read_text(encoding="utf-8"))
        apply_changes(out, data["changes"] if isinstance(data, dict) else data)
    else:
        report(out, sl, a.budget)


if __name__ == "__main__":
    main()
