"""회의 루프 기준선 측정 (AGENT_DESIGN_PLAN PR 0 · PR 5 전후 비교용).

실제 LLM을 부르지 않고 crew.CrewMeeting을 모의 응답으로 돌려, 호출마다 누가·어떤 종류로 불렸고 입력이 얼마나 컸는지 센다.
모의 응답은 실제와 비슷한 길이(발언 600자, 결정 900자, 산출물 4000자)로 만들어 회의록이 실제처럼 불어나게 한다.

  python meeting_baseline.py                       샘플 1씬 작품으로 6단계 전체 + 비주얼 단계 따로
  python meeting_baseline.py --phases visual --json baseline.json
  python meeting_baseline.py --phases visual --scene-loop on --scenes 3     6단계 씬 루프(PR 1) 측정

토큰은 추정치다(문자 수 ÷ 1.6 — 한국어·영어 섞인 프롬프트의 대략값). 비교는 같은 방식으로 잰 값끼리만 의미가 있다.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

CHARS_PER_TOKEN = 1.6
MOCK_LEN = {"opening": 600, "discussion": 600, "moderator": 120, "decision": 900, "deliverable": 4000}

SAMPLE_BRIEF = ("[측정용 샘플] 비 오는 밤, 문틈으로 들려오는 통화 소리를 엿듣는 인물 한 명. 1씬, 6컷, 40초 숏폼. "
                "인물 1명·장소 1곳·소품 1개(반쯤 열린 문).")


def est_tokens(chars: int) -> int:
    return round(chars / CHARS_PER_TOKEN)


def sample_script(n: int) -> str:
    """n씬 샘플: 첫 씬과 마지막(정점) 씬만 인물·장소·조명이 바뀌고, 가운데 씬은 앞 씬과 같다."""
    lines = ["# 문틈"]
    for k in range(1, n + 1):
        if k == n and n > 1:
            lines += [f"S#{k}. 방 안 - 새벽", "정점. 문이 열린다. [소품:문=활짝 열림]", "지호: 다 들었어?", "미나: 응."]
        else:
            lines += [f"S#{k}. 복도 - 밤", "비가 창을 두드린다. [소품:문=반쯤 열림]", "미나: 누구랑 통화하는 거야."]
    return "\n".join(lines) + "\n"


def measure(phases: list[str], scene_loop_on: bool | None = None, scenes: int = 1) -> dict:
    import crew
    import scene_loop
    from roles import ROLES

    calls: list[dict] = []
    tmp = Path(tempfile.mkdtemp(prefix="baseline_"))
    try:
        (tmp / "04_시나리오.md").write_text(sample_script(scenes), encoding="utf-8")
        if scene_loop_on is not None:
            scene_loop.enabled = lambda: scene_loop_on
        m = crew.CrewMeeting(SAMPLE_BRIEF, tmp, dry_run=True)

        def fake_ops(self, role, prompt):
            dec = (self.out_dir / "00_결정사항.md").read_text(encoding="utf-8")[-6000:] if (self.out_dir / "00_결정사항.md").exists() else ""
            st = scene_loop.load(self.out_dir)
            tp = crew.turn_prompt(role, prompt, lead=scene_loop.is_lead(st, role))  # 실제 경로와 같게 (비주도는 창작 제안 절 없음)
            text = "## 프로젝트 개요\n" + self.brief[:3000] + ("\n\n## PD 결정 사항 (최근)\n" + dec if dec else "") + "\n\n" + tp
            ops = scene_loop.mock_ops(st, role)
            raw = json.dumps({"ops": ops, "note": "모의"}, ensure_ascii=False)
            calls.append({"phase": "visual", "role": role, "kind": "scene_" + scene_loop._kind(role) if st["phase"] == "scenes" else "scene_veto",
                          "in_chars": len(crew.SYSTEM_PROMPT) + len(text), "context_chars": len(text) - len(tp) + len(prompt),
                          "profile_chars": len(tp) - len(prompt), "out_chars": max(len(raw), 1500)})
            return ops, raw

        crew.CrewMeeting._ops_call = fake_ops

        def fake_speak(self, role, instruction, effort, max_tokens, kind="discussion"):
            prompt = crew.turn_prompt(role, instruction)
            ctx = self._context_block()
            n_in = len(crew.SYSTEM_PROMPT) + len(ctx) + len(prompt)
            out = f"({ROLES[role]['name']} 모의 {kind}) " + "가" * MOCK_LEN.get(kind, 600)
            if getattr(self, "stage", "") == "script" and kind == "deliverable":  # 4단계 시나리오는 샘플 씬 구조로 (씬 루프가 읽음)
                out = sample_script(scenes) + "가" * max(0, MOCK_LEN["deliverable"] - len(sample_script(scenes)))
            calls.append({"phase": getattr(self, "stage", ""), "role": role, "kind": kind,
                          "in_chars": n_in, "context_chars": len(ctx), "profile_chars": len(prompt) - len(instruction),
                          "out_chars": len(out)})
            self._last_llm = "mock"
            return out

        orig_moderate = crew.CrewMeeting._moderate

        def fake_moderate(self, phase, turns_left):
            ctx = self._context_block()
            calls.append({"phase": phase.key, "role": "pd", "kind": "moderator", "in_chars": len(crew.SYSTEM_PROMPT) + len(ctx) + 400,
                          "context_chars": len(ctx), "profile_chars": 0, "out_chars": MOCK_LEN["moderator"]})
            return orig_moderate(self, phase, turns_left)  # dry_run: 무작위 지명

        crew.CrewMeeting._speak = fake_speak
        crew.CrewMeeting._moderate = fake_moderate

        def fake_shotlist(self):
            ctx = self._context_block()
            calls.append({"phase": "visual", "role": "ad", "kind": "shotlist", "in_chars": len(crew.SYSTEM_PROMPT) + len(ctx) + 6000,
                          "context_chars": len(ctx), "profile_chars": 0, "out_chars": 12000})
            return {}

        crew.CrewMeeting.build_shotlist = fake_shotlist
        import sound
        sound.plan = lambda out, dry_run=False: {"music_cues": [], "ambience": [], "sfx": []}
        import random
        random.seed(7)  # 자유 토론 지명을 고정해 전후 비교가 같은 조건이 되게
        for ph in crew.PHASES:
            if ph.key in phases:
                m.run_phase(ph)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    def summarize(rows: list[dict]) -> dict:
        roles = Counter(r["role"] for r in rows)
        return {
            "calls": len(rows),
            "agents_called": len(roles),
            "calls_by_role": dict(roles.most_common()),
            "calls_by_kind": dict(Counter(r["kind"] for r in rows)),
            "input_chars": sum(r["in_chars"] for r in rows),
            "input_tokens_est": est_tokens(sum(r["in_chars"] for r in rows)),
            "output_tokens_est": est_tokens(sum(r["out_chars"] for r in rows)),
            "max_context_tokens_est": est_tokens(max((r["context_chars"] for r in rows), default=0)),
            "profile_tokens_est_per_call": est_tokens(sum(r["profile_chars"] for r in rows) / max(1, sum(1 for r in rows if r["profile_chars"]))),
        }

    by_phase = defaultdict(list)
    for r in calls:
        by_phase[r["phase"]].append(r)
    return {"brief": SAMPLE_BRIEF, "scenes": scenes, "scene_loop": scene_loop.enabled(), "chars_per_token": CHARS_PER_TOKEN, "mock_output_chars": MOCK_LEN,
            "total": summarize(calls), "by_phase": {k: summarize(v) for k, v in by_phase.items()}}


def report(d: dict) -> str:
    lines = ["| 단계 | 호출 | 불린 에이전트 | 입력 토큰(추정) | 출력 토큰(추정) | 최대 맥락(추정) |", "|---|---|---|---|---|---|"]
    for k, s in d["by_phase"].items():
        lines.append(f"| {k} | {s['calls']} | {s['agents_called']} | {s['input_tokens_est']:,} | {s['output_tokens_est']:,} | {s['max_context_tokens_est']:,} |")
    t = d["total"]
    lines.append(f"| **합계** | **{t['calls']}** | {t['agents_called']} | **{t['input_tokens_est']:,}** | {t['output_tokens_est']:,} | {t['max_context_tokens_est']:,} |")
    lines += ["", f"역할별 호출: {t['calls_by_role']}", f"종류별 호출: {t['calls_by_kind']}",
              f"발언 1회당 역할 프로필(추정): {t['profile_tokens_est_per_call']:,} 토큰"]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="회의 루프 기준선 측정 (모의 LLM)")
    ap.add_argument("--phases", default="concept,story,prepro,script,final,visual")
    ap.add_argument("--json", help="결과를 JSON으로 저장")
    ap.add_argument("--scene-loop", choices=["on", "off"], help="6단계 씬 루프 켜기·끄기 (기본: media_config.json)")
    ap.add_argument("--scenes", type=int, default=1, help="샘플 시나리오의 씬 수 (기본 1 — PR 0 기준선과 같은 조건)")
    a = ap.parse_args()
    d = measure(a.phases.split(","), None if a.scene_loop is None else a.scene_loop == "on", a.scenes)
    print(report(d))
    if a.json:
        Path(a.json).write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n저장: {a.json}")


if __name__ == "__main__":
    main()
