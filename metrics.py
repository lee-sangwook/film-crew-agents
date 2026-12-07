"""에이전트 설계 성능 지표 4종 (AGENT_DESIGN_PLAN PR 5) — 작품 폴더의 기록에서 계산하고 media/metrics.json에 쌓는다.

  1. 렌더 전 차단률     6단계 잠금 직전 게이트(소리 대체·복합 동작 나누기·생성 차단)가 손댄 컷 / 설계된 컷. 우선순위 1·2 거부 건수도 함께
                        (Codex 교차 검수는 꺼져 있어 제외 — 결정 6)
  2. 유효 컷당 재생성    큐레이션 루프(media/curation.json)의 재생성 횟수 / 통과·그대로 쓰기로 확정된 컷 (이미지·영상 따로)
  3. 씬 확정당 호출     6단계 씬 루프 호출 수·입력/출력 토큰(추정: 글자 ÷ 1.6)·지연(실제 호출만) / 씬 수
  4. 사람 개입 사유     basic_break(기술 검사 실패·일관성 불일치·시퀀스 재생성·우선순위 1·2 거부·생성 차단·에스컬레이션)
                        vs taste(금지 기본값 human_review·사람이 accept로 그대로 쓰기) — 결정 12

  python metrics.py report <폴더>          지금 값 + 쌓인 스냅샷 + PR 0 기준선(design/baseline_pr0_all.json)과 비교
  python metrics.py snapshot <폴더> [메모]  지금 값을 media/metrics.json에 추가 (6단계 잠금·파이프라인 요약 때 자동)
  python metrics.py compare [--scenes N]   같은 샘플 씬으로 예전 6단계(기준선)와 지금(씬 루프)을 모의 비교 — PR 0 기준선과 같은 조건
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
CHARS_PER_TOKEN = 1.6


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _tok(chars: float) -> int:
    return round(chars / CHARS_PER_TOKEN)


def collect(out: Path) -> dict:
    st = _read(out / "media" / "scene_loop" / "state.json", {})
    cur = _read(out / "media" / "curation.json", {"items": {}})
    sl = _read(out / "06_샷리스트.json", {"shots": []})
    shots = sl.get("shots", [])

    # 1. 렌더 전 차단률
    g = st.get("gate", {})
    designed = len(st.get("shotlist", {}).get("shots", [])) or len(shots)
    touched = g.get("blocked", 0) + g.get("split", 0) + g.get("audio_replaced", 0)
    rej = st.get("rejected", [])
    prio = [r for r in rej if re.match(r"우선순위 [12]", r.get("reason", ""))]
    m1 = {"designed_shots": designed, "gate_touched": touched, "blocked": g.get("blocked", 0), "split": g.get("split", 0),
          "audio_replaced": g.get("audio_replaced", 0), "rate": round(touched / designed, 3) if designed else None,
          "priority_rejects": len(prio), "ownership_rejects": len(rej) - len(prio)}

    # 2. 유효 컷당 재생성
    m2 = {}
    for track in ("images", "video"):
        its = [it for it in cur.get("items", {}).values() if it.get("track") == track]
        ok = [it for it in its if it.get("status") in ("pass", "accepted")]
        regen = sum(max(0, it.get("attempt", 1) - 1) for it in its)
        m2[track] = {"items": len(its), "final_ok": len(ok), "regenerations": regen,
                     "per_valid_cut": round(regen / len(ok), 3) if ok else None}

    # 3. 씬 확정당 호출 수·토큰·지연
    calls = st.get("calls", [])
    scenes = len(st.get("scenes", [])) or None
    lat = [c["latency_sec"] for c in calls if c.get("latency_sec") is not None]
    m3 = {"scenes": scenes, "calls": len(calls),
          "calls_by_kind": {k: sum(1 for c in calls if c["kind"] == k) for k in ("core", "conditional", "lead", "veto")},
          "input_tokens_est": _tok(sum(c.get("in_chars", 0) for c in calls)),
          "output_tokens_est": _tok(sum(c.get("out_chars", 0) for c in calls)),
          "latency_sec": round(sum(lat), 1) if lat else None}
    if scenes:
        m3.update(calls_per_scene=round(len(calls) / scenes, 2), input_tokens_per_scene=round(m3["input_tokens_est"] / scenes),
                  latency_per_scene=round(m3["latency_sec"] / scenes, 1) if lat else None)

    # 4. 사람 개입 사유
    basic = {"tech_fail": 0, "consistency": 0, "sequence": 0, "priority_reject": len(prio),
             "gate_block": sum(1 for s in shots if s.get("gate_block")), "escalated": 0}
    taste = {"human_review": sum(1 for s in shots if s.get("human_review")), "accepted_by_user": 0}
    for it in cur.get("items", {}).values():
        if it.get("status") == "escalated":
            basic["escalated"] += 1
        for h in it.get("history", []):
            if h.get("event") == "retake":
                d = h.get("detail", "")
                if h.get("by") == "tech" or d.startswith("기술 검사"):
                    basic["tech_fail"] += 1
                elif d.startswith("시퀀스"):
                    basic["sequence"] += 1
                elif "일관성" in d:
                    basic["consistency"] += 1
            if h.get("event") == "accepted" and h.get("by") == "user":
                taste["accepted_by_user"] += 1
    nb, nt = sum(basic.values()), sum(taste.values())
    m4 = {"basic_break": basic, "taste": taste, "basic_break_total": nb, "taste_total": nt,
          "taste_share": round(nt / (nb + nt), 3) if nb + nt else None}
    return {"at": datetime.now().isoformat(timespec="seconds"), "pre_render_block": m1, "regen_per_valid_cut": m2,
            "per_scene": m3, "human_intervention": m4}


def snapshot(out: Path, note: str = "") -> dict:
    d = collect(out)
    d["note"] = note
    p = out / "media" / "metrics.json"
    hist = _read(p, {"snapshots": []})
    hist["snapshots"].append(d)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def _baseline() -> dict | None:
    b = _read(ROOT / "design" / "baseline_pr0_all.json", None)
    return (b or {}).get("by_phase", {}).get("visual")


def report(out: Path) -> str:
    d = collect(out)
    m1, m2, m3, m4 = d["pre_render_block"], d["regen_per_valid_cut"], d["per_scene"], d["human_intervention"]
    pct = lambda x: "-" if x is None else f"{x * 100:.0f}%"  # noqa: E731
    L = [f"# 에이전트 설계 지표 — {out.name}", "",
         "## 1. 렌더 전 차단률",
         f"설계 {m1['designed_shots']}컷 중 게이트가 손댄 컷 {m1['gate_touched']} ({pct(m1['rate'])}) — 생성 차단 {m1['blocked']} · 나눔 {m1['split']} · 소리 대체 {m1['audio_replaced']}",
         f"우선순위 1·2 거부 {m1['priority_rejects']}건 · 쓰기 권한 거부 {m1['ownership_rejects']}건", "",
         "## 2. 유효 컷당 재생성",
         *[f"- {k}: 재생성 {v['regenerations']}회 / 확정 {v['final_ok']}컷 = {v['per_valid_cut'] if v['per_valid_cut'] is not None else '-'}" for k, v in m2.items()], "",
         "## 3. 씬 확정당 호출 (6단계 씬 루프)",
         f"씬 {m3['scenes'] or '-'} · 호출 {m3['calls']} ({m3['calls_by_kind']}) · 씬당 {m3.get('calls_per_scene', '-')}회 · "
         f"입력 {m3['input_tokens_est']:,}(추정) · 씬당 {m3.get('input_tokens_per_scene', '-')} · 지연 {m3['latency_sec'] if m3['latency_sec'] is not None else '-(모의)'}초"]
    b = _baseline()
    if b and m3.get("scenes"):
        L.append(f"PR 0 기준선(6단계, 작품 전체 한 번에, 회의록 누적 포함): 호출 {b['calls']} · 입력 {b['input_tokens_est']:,}(추정) — "
                 "기준선은 회의록 누적분을 포함한 6단계 전체, 위 값은 씬 루프 호출만(PD 결정·바이블 2회 제외). 같은 조건 비교는 `metrics.py compare`.")
    L += ["", "## 4. 사람 개입 사유",
          f"basic_break {m4['basic_break_total']} {m4['basic_break']}",
          f"taste {m4['taste_total']} {m4['taste']} — 취향 비율 {pct(m4['taste_share'])}"]
    hist = _read(out / "media" / "metrics.json", {"snapshots": []})["snapshots"]
    if hist:
        L += ["", "## 쌓인 스냅샷", "| 시각 | 메모 | 차단률 | 영상 재생성/컷 | 씬당 호출 | 취향 비율 |", "|---|---|---|---|---|---|"]
        for h in hist[-10:]:
            L.append(f"| {h['at']} | {h.get('note', '')} | {pct(h['pre_render_block']['rate'])} | "
                     f"{h['regen_per_valid_cut']['video']['per_valid_cut'] if h['regen_per_valid_cut']['video']['per_valid_cut'] is not None else '-'} | "
                     f"{h['per_scene'].get('calls_per_scene', '-')} | {pct(h['human_intervention']['taste_share'])} |")
    return "\n".join(L)


def compare(scenes: int = 1) -> str:
    """같은 샘플 씬으로 예전 6단계(기준선)와 지금(씬 루프)을 모의 비교 + 게이트 샘플로 차단률."""
    import importlib
    import tempfile

    import meeting_baseline as mb
    rows = []
    for on in (False, True):
        importlib.reload(importlib.import_module("crew"))
        importlib.reload(importlib.import_module("scene_loop"))
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            d = mb.measure(["concept", "story", "prepro", "script", "final", "visual"], on, scenes)
        v = d["by_phase"]["visual"]
        rows.append(("씬 루프" if on else "기준선(예전 6단계)", v["calls"], v["input_tokens_est"], d["total"]["input_tokens_est"]))
    importlib.reload(importlib.import_module("scene_loop"))
    import scene_loop
    tmp = Path(tempfile.mkdtemp(prefix="metrics_"))
    (tmp / "04_시나리오.md").write_text("S#1. 복도 - 밤\n미나가 문 앞에 선다. [설명]\n미나: 누구야.\nS#2. 복도 - 밤\n미나가 전화기를 든다. [복합]\n미나: …\n",
                                        encoding="utf-8")
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        scene_loop.run_mock(tmp)
    g = collect(tmp)["pre_render_block"]
    b0 = rows[0]
    L = [f"## 같은 샘플({scenes}씬) 모의 비교 — 회의 6단계 전체 실행 중 6단계", "| | 6단계 호출 | 6단계 입력(추정) | 회의 전체 입력(추정) |", "|---|---|---|---|"]
    for name, c, t6, tt in rows:
        L.append(f"| {name} | {c} ({(c - b0[1]) / b0[1] * 100:+.0f}%) | {t6:,} ({(t6 - b0[2]) / b0[2] * 100:+.0f}%) | {tt:,} ({(tt - b0[3]) / b0[3] * 100:+.0f}%) |")
    L += ["", f"게이트 샘플(설명 인서트 1·복합 동작 1, 2씬): 설계 {g['designed_shots']}컷 중 {g['gate_touched']}컷 처리 "
              f"(소리 대체 {g['audio_replaced']} · 나눔 {g['split']} · 차단 {g['blocked']}) — 기준선(예전 방식)에는 이 게이트가 없어 0"]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description="에이전트 설계 지표 4종")
    ap.add_argument("cmd", choices=["report", "snapshot", "compare"])
    ap.add_argument("out", nargs="?")
    ap.add_argument("note", nargs="?", default="")
    ap.add_argument("--scenes", type=int, default=1)
    a = ap.parse_args()
    if a.cmd == "compare":
        print(compare(a.scenes))
    elif a.cmd == "snapshot":
        print(json.dumps(snapshot(Path(a.out), a.note), ensure_ascii=False, indent=1))
    else:
        print(report(Path(a.out)))


if __name__ == "__main__":
    main()
