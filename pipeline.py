"""원클릭 자동 파이프라인 — 5구간: ① 기획 → ② 이미지 → ③ 영상 → ④ 사운드·편집 → ⑤ QC·납품.

이미지·영상은 큐레이션 루프(curate.py)로 만든다: 작은 묶음 생성 → 기술 검사(자동) → 1차 QC → Claude 결정 → 재생성/통과.
기준 이미지가 통과해야 콘티를, 영상 파일럿이 통과해야 나머지 컷을 만든다. 컷당 최대 시도 횟수를 넘으면 사람에게 넘긴다.

  python pipeline.py "프로젝트 개요" --out output/내작품 --budget 30
  python pipeline.py --out output/내작품                  # 중단된 곳부터 이어서
  python pipeline.py --out output/내작품 --yes            # 승인 질문 없이 끝까지 (예산 상한은 그대로 적용)
  python pipeline.py --out output/내작품 --stop-after qc  # 콘티 검수까지만
  python pipeline.py --out output/내작품 --redo video_general

- 단계마다 완료 기록(pipeline_state.json)을 남겨, 다시 실행하면 끝난 단계는 건너뜁니다.
  생성도 이미 만든 파일은 건너뛰므로 중간에 끊겨도 비용이 두 번 들지 않습니다.
- 예산(--budget, 기본값은 media_config.json)은 누적 예상 지출 기준이며, 넘을 것 같으면 그 단계 전에 멈춥니다.
- 영상 단계 전에는 기본으로 승인을 묻습니다 (media_config.json의 pipeline.approve_before). --yes면 묻지 않습니다.
- 실패한 컷은 기록만 하고 다음 단계로 넘어갑니다. 마지막 요약에서 확인하세요.
- 이미지·일반 컷 영상·핵심 컷 영상 직전마다 PD가 지출 현황과 남은 견적을 검토해 진행/절감안/보류를 결정합니다
  (09_PD_크레딧검토.md). 마지막에 10_크레딧리포트.md를 씁니다. --pd auto|advise|off.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

import budget as pdbudget
import deliver as dlv
import media
import post
import qc
from crew import PHASES, CrewMeeting

STAGES = [
    # ① 기획
    "meeting", "rights_check",
    # v0.5.19 검수 게이트: 시나리오 Google 문서 확정 → 화별 3×3 스토리보드 확인 (크레딧 쓰는 제작 전)
    "review_gate",
    # ② 이미지 (기준 이미지 → 콘티, 큐레이션 루프) · 음성 · 애니매틱 → 애니매틱 리뷰(영상 크레딧 전 컷 길이 확정)
    "images", "voice", "animatic", "animatic_review",
    # ③ 영상 (파일럿 → 묶음, 큐레이션 루프)
    "video_general", "video_key", "key_takes",
    # ④ 편집·색·사운드: 편집안 → 컬러 매칭 → 러프컷 → 사운드(실제 타임라인 기준) → 스파팅 → 마스터
    "edit_plan", "grade", "assemble", "sound", "spotting", "master",
    # ⑤ QC·납품
    "final_review", "tech_qc", "compliance", "deliver", "report",
]
SECTIONS = {"meeting": "① 기획", "images": "② 이미지", "video_general": "③ 영상", "edit_plan": "④ 편집·색·사운드",
            "final_review": "⑤ QC·납품"}
OLD_STAGES = {"qc": "images", "video_qc": "video_general"}  # 예전 단계 이름 (--redo·--stop-after 호환)
PD_CHECKPOINTS = ["images", "video_general", "video_key", "sound"]  # 이 단계 직전에 PD가 크레딧 지출을 검토
STAGE_KO = {
    "meeting": "제작 회의 (1~6단계)", "images": "이미지 — 기준 이미지 → 콘티 (큐레이션 루프)",
    "video_general": "일반 컷 영상 (파일럿 → 묶음, 큐레이션 루프)", "video_key": "핵심 컷 영상 (파일럿 → 묶음, 큐레이션 루프)",
    "voice": "대사 음성", "assemble": "러프컷 편집 (편집안·컬러 매칭 적용)", "report": "PD 크레딧 효율 리포트",
    "animatic_review": "애니매틱 리뷰 (감독·편집감독, 영상 전 컷 길이 확정)", "edit_plan": "편집안 (편집감독: 쓸 구간·전환·J/L컷)",
    "grade": "컬러 매칭 (씬별 기준 컷에 맞춤)", "spotting": "사운드 스파팅 (효과음 프레임 싱크)",
    "rights_check": "권리·정책 사전 점검 (대본·엘리먼트)", "animatic": "애니매틱 (콘티+음성)", "sound": "사운드 트랙 (음악·배경음·효과음)",
    "master": "마스터링 (사운드 믹스·자막·음량)", "final_review": "최종 컷 검수", "tech_qc": "기술 QC",
    "compliance": "컴플라이언스 (완성본)", "deliver": "배급 패키지",
    "key_takes": "핵심 컷 멀티 테이크 (추가 생성·선택, 설정에서 켤 때만)",
    "review_gate": "검수 게이트 (시나리오 Google 문서 확정 · 3×3 스토리보드 확인)",
}
PCFG = media.CONFIG.get("pipeline", {})


class StopPipeline(RuntimeError):
    pass


class Handoff(StopPipeline):
    """세션 안의 Claude(구독)나 MCP 생성이 해야 할 일이 남아 파이프라인을 잠시 멈춘다.
    할 일을 media/handoff.md에 쓰고, 끝난 뒤 같은 명령으로 다시 실행하면 이어서 진행한다."""


def load_policy(out: Path) -> dict:
    import credits
    return credits.policy(out)


class Pipeline:
    def __init__(self, out: Path, brief: str | None, budget: float, yes: bool, workers: int,
                 max_qc_rounds: int, dry_run: bool, pd_mode: str = "advise"):
        self.pd_mode = pd_mode
        self.out, self.brief, self.budget, self.yes = out, brief, budget, yes
        self.workers, self.max_qc_rounds, self.dry_run = workers, max_qc_rounds, dry_run
        self.state_path = out / "pipeline_state.json"
        self.state = json.loads(self.state_path.read_text(encoding="utf-8")) if self.state_path.exists() else {
            "done": {}, "notes": []}
        self.approve = set(PCFG.get("approve_before", []))
        pol = load_policy(out)
        # 구독 모드: Anthropic API 키 없이 세션 안의 Claude가 판단 단계를 맡는다
        self.session = pol.get("claude_mode", "session") == "session" or not os.environ.get("ANTHROPIC_API_KEY")
        # MCP 모드: 생성은 세션의 Claude가 MCP 도구(Higgsfield 등)로, 크레딧 관리(credits.py)를 거쳐 한다
        self.mcp = pol.get("generation_mode") == "mcp"
        if self.session:
            os.environ["FILMCREW_SESSION"] = "1"
        # 큐레이션 루프의 컷당 최대 시도: media_config.json의 curation.max_attempts, --max-qc-rounds N을 주면 N + 1
        media.CONFIG.setdefault("curation", {})
        if max_qc_rounds is not None:
            media.CONFIG["curation"]["max_attempts"] = max_qc_rounds + 1

    # ---------- 공통
    def save(self) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")

    def note(self, text: str) -> None:
        print(f"  ※ {text}")
        self.state["notes"].append({"at": datetime.now().isoformat(timespec="seconds"), "text": text})

    @property
    def shotlist(self) -> dict:
        return json.loads((self.out / "06_샷리스트.json").read_text(encoding="utf-8"))

    def gen(self, stage: str, what: str, **kw) -> dict:
        yes = self.yes or stage not in self.approve
        return media.generate(self.out, self.shotlist, what, kw.pop("tier", None), None, kw.pop("retake_only", False),
                              assume_yes=yes, budget=self.budget, workers=self.workers, **kw)

    def board_prep(self) -> str:
        """멈출 때마다 제작 보드에 올릴 '바뀐 문서'를 준비한다 (실제 쓰기는 세션 Claude가 ArtifactData로)."""
        if self.dry_run:
            return ""
        pj = self.out / "project.json"
        if pj.exists() and json.loads(pj.read_text(encoding="utf-8")).get("sample_of"):
            return ""  # v0.5.14 화 단위 샘플 폴더는 제작 보드와 동기화하지 않는다
        try:
            import board
            board.export(self.out, None, None, changed_only=True)
            n = sum(len(b) for b in json.loads((self.out / "board_sync" / "batches.json").read_text(encoding="utf-8"))["batches"])
        except Exception as e:  # 보드 준비 실패가 제작을 막지 않게
            return f"\n\n(보드 동기화 준비 실패: {e})"
        if not n:
            return ""
        return (f"\n\n## 제작 보드 자동 업데이트 (먼저)\n바뀐 문서 {n}건: `{self.out}/board_sync/batches.json`의 묶음마다 ArtifactData batch로 "
                f"보드에 쓰고 `python board.py sent {self.out}`. 보드에서 사람이 고친 문서는 덮어쓰지 않는다(story-factory 스킬의 board.md).")

    def handoff(self, title: str, body: str) -> None:
        p = self.out / "media" / "handoff.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"# 할 일: {title}\n\n{body.strip()}{self.board_prep()}\n\n끝나면 다시 실행: `python pipeline.py --out {self.out}`\n",
                     encoding="utf-8")
        raise Handoff(f"{title} → {p}")

    def newer(self, a: str, b: str) -> bool:
        """a 파일이 있고 b 파일보다 나중에 만들어졌는가 (b가 없으면 a만 있으면 됨)."""
        pa, pb = self.out / a, self.out / b
        return pa.exists() and (not pb.exists() or pa.stat().st_mtime >= pb.stat().st_mtime)

    def mcp_stage(self, stage: str, only: set[str] | None = None, fixes: dict[str, str] | None = None) -> None:
        import credits
        credits.plan(self.out, stage, only=only, fixes=fixes)
        todo = credits.pending(self.out, stage)
        if not todo:
            print(f"  {stage}: MCP 생성 작업이 모두 끝났습니다.")
            return
        import antigravity  # v0.4.6 이 PC에서 켜져 있으면 Kling 작업은 Antigravity가 (다른 PC에서는 예전처럼 세션 Claude가)
        ag, todo = antigravity.split_jobs(todo)
        ag_note = ""
        if ag:
            tp = antigravity.kling_task(self.out, stage, ag)
            ag_note = (f"\n\n**Kling {len(ag)}건({', '.join(j['name'] for j in ag)})은 Antigravity가 맡습니다** — "
                       f"Antigravity에서 `/kling-generate` (지시서 `{tp.relative_to(self.out).as_posix()}`). 이 작업들은 여기서 만들지 않습니다.")
            if not todo:
                self.handoff(f"Antigravity — Kling 생성 {STAGE_KO.get(stage, stage)} {len(ag)}건", f"""
이 PC에서는 Kling 생성을 Antigravity가 맡습니다 (`python antigravity.py status`).
1. Antigravity에서 이 저장소를 열고 `/kling-generate` 를 실행합니다. 지시서: `{tp.relative_to(self.out).as_posix()}`
2. Antigravity가 영상을 `media/video/<컷>.mp4`에 저장하고 크레딧을 `credits.py record`로 기록하면, 여기서 다시 실행합니다.
   다시 실행하면 기술 검사 → 1차 QC로 이어집니다.
(이 PC에서 Antigravity를 쓰지 않으려면 `python antigravity.py disable` 후 다시 실행 — 세션 Claude가 Kling MCP로 만듭니다)""")
        st = credits.status(self.out)
        self.handoff(f"MCP 생성 — {STAGE_KO.get(stage, stage)} {len(todo)}건", f"""
작업 목록: `media/mcp_jobs/{stage}.json` (남은 것: `python credits.py pending {self.out} --stage {stage}`){ag_note}
현재 크레딧: {json.dumps(st, ensure_ascii=False)}

순서 (story-factory 스킬의 production.md — 작업마다 service 필드의 서비스를 쓴다):
1. 잔액 확인 → `python credits.py balance {self.out} <서비스> <잔액>`
   higgsfield: `balance` · kling: `query_membership_and_credits` · runway: `whoami`의 credits.total
2. 견적 → 단계 합계로 `python credits.py check {self.out} <서비스> <최대 단가> --stage-total <합계>`
   higgsfield: estimate_*_cost · runway: credit_policy.json의 price_table · kling: price_table 실측값(없으면 첫 1건만 시험 승인)
   exit 2(⛔)면 멈추고 알림, exit 3(✋)이면 합계를 보여 주고 사용자 승인 후 진행
3. 생성. start_image(첫 프레임)·reference_images(통과한 기준 이미지)는 각 서비스 업로드 도구로 올려 참조로 넣는다.
   prompt에는 재생성 보완 문구(attempt_fix)가 이미 붙어 있다. 유료 구매·충전·플랜 변경은 절대 하지 않는다.
4. 결과를 `target`으로 내려받고 잔액을 다시 확인해
   `python credits.py record {self.out} <서비스> <name> <실제 차감> --balance-after <잔액> --job-id <id>`
5. 다시 실행하면 이 묶음을 자동으로 기술 검사 → 1차 QC 합니다. 결과를 눈으로 보고 판단하지 말고 루프에 맡깁니다.
""")

    # ---------- 단계
    def meeting(self) -> None:
        todo = []
        for ph in PHASES:
            target = "06_샷리스트.json" if ph.key == "visual" else (ph.deliverable[1] if ph.deliverable else None)
            if not target or not (self.out / target).exists():
                todo.append(ph.key)
        if not todo:
            print("  회의 산출물이 모두 있습니다.")
            if not (self.out / "media" / "export").exists():
                media.export(self.out, self.shotlist)
            self._crosscheck_script()
            return
        if self.session:
            self.handoff("제작 회의 진행", f"""
먼저 PD가 LLM 배분을 정합니다: `python llm.py plan {self.out}` (모드 save/balanced/quality, 결과 media/pd/llm_plan.json)
그다음 story-factory 마스터의 meeting.md 절차로 다음 단계를 진행해 결과 폴더 `{self.out}`에 저장하세요: {', '.join(todo)}
발언·문서마다 `python llm.py route`로 담당을 확인하고, minimax면 `python llm.py turn …`, claude면 crew-* 서브에이전트로 받습니다.
(6단계까지 끝나면 06_샷리스트.json, 06_엘리먼트북.md, 06_사운드플랜.json이 있어야 합니다)""")
        brief = self.brief or (self.out / "회의록.md").read_text(encoding="utf-8").split("## 프로젝트 개요\n", 1)[-1][:2000]
        print(f"  진행할 회의 단계: {', '.join(todo)}")
        CrewMeeting(brief, self.out, dry_run=self.dry_run).run(only=todo)
        media.export(self.out, self.shotlist)
        self._crosscheck_script()

    def _crosscheck_script(self) -> None:
        """시나리오 최종고에 Codex 2차 의견 (의견만, 반영은 PD). 쓸 수 없으면 건너뜀."""
        if self.dry_run or not (self.out / "04_시나리오.md").exists() or \
                self.newer("04_시나리오_교차검수.md", "04_시나리오.md"):
            return
        import crosscheck
        try:
            d = crosscheck.script(self.out)
        except crosscheck.CodexUnavailable as e:
            print(f"  (Codex 시나리오 교차 검수 건너뜀: {e})")
            return
        hi = [i for i in d["issues"] if i["severity"] == "high"]
        if hi:
            self.note(f"시나리오 교차 검수(Codex) high {len(hi)}건 — 04_시나리오_교차검수.md를 PD가 검토해 반영 여부 결정")

    def _crosscheck_compliance(self, where: str) -> None:
        """컴플라이언스 판정에 Codex 2차 의견. 판정은 바꾸지 않고, 더 엄격한 의견이면 PD 확인을 남긴다."""
        if self.dry_run or not (self.out / "12_컴플라이언스.md").exists() or \
                self.newer("media/qc/crosscheck_compliance.json", "12_컴플라이언스.md"):
            return
        import crosscheck
        try:
            d = crosscheck.compliance(self.out)
        except crosscheck.CodexUnavailable as e:
            print(f"  (Codex 컴플라이언스 교차 검수 건너뜀: {e})")
            return
        if d["stricter"] or any(i["severity"] == "high" for i in d["missed"]):
            self.note(f"컴플라이언스 교차 검수(Codex, {where}): {d['verdict']} — 1차 판정({d['first_verdict']})보다 엄격하거나 "
                      f"high 위험을 추가 지적 → 12_컴플라이언스.md 아래 절을 PD가 확인")

    # ---------- 이미지·영상: 큐레이션 루프 (curate.py)
    def images(self) -> None:
        self.curate_stage("images")

    def video_general(self) -> None:
        self.curate_stage("video_general")

    def video_key(self) -> None:
        self.curate_stage("video_key")

    def curate_stage(self, stage: str) -> None:
        """웨이브(묶음)마다 생성 → ① 기술 검사 → ② 1차 QC → ③ Claude 결정 → ④ 재생성/통과를 반복하고,
        씬이 다 모이면 시퀀스 검수(컷 연결·화면 방향·씬 구성)를 한다. 시퀀스에서 나온 재생성도 같은 루프로 돌아간다."""
        import curate
        if stage == "video_general":
            return self._run_waves("video_general")
        stages = ["images"] if stage == "images" else ["video_general", "video_key"]  # 영상 시퀀스는 일반·핵심 컷이 다 모인 뒤
        for _ in range(curate.cfg()["max_attempts"] + 1):
            for stg in stages:
                self._run_waves(stg)
            if not self._sequence_pass(stage):
                return
        self.note(f"{STAGE_KO[stage]}: 시퀀스 검수 반복 상한 — 16_시퀀스검수.md 확인")

    def _run_waves(self, stage: str) -> None:
        import curate
        track = curate.track_of(stage)
        shots = {s["shot_id"]: s for s in self.shotlist["shots"]}
        all_waves = curate.waves(self.out, stage)
        for i, (wid, names) in enumerate(all_waves):
            ws = curate.wave_state(self.out, track, names)
            if len(ws["done"]) + len(ws["escalated"]) < len(names):
                print(f"  ◆ {STAGE_KO[stage].split(' (')[0]} — {wid} ({len(names)}개 · 웨이브 {i + 1}/{len(all_waves)})")
                self._curate_wave(stage, track, names, shots)
            curate.report(self.out)
            esc = curate.wave_state(self.out, track, names)["escalated"]
            if not esc:
                continue
            if i == 0:  # 게이트: 기준 이미지·파일럿이 정리되지 않으면 나머지에 크레딧을 쓰지 않는다
                raise StopPipeline(
                    f"{wid}에서 {len(esc)}개가 최대 시도({curate.cfg()['max_attempts']}회) 후에도 통과하지 못했습니다: {', '.join(esc)}. "
                    "15_큐레이션현황.md의 사유를 보고 06_샷리스트.json의 엘리먼트 정의·프롬프트를 고친 뒤 "
                    "`python curate.py reset <폴더> <이름>`으로 다시 시도하거나, 그대로 쓰려면 `python curate.py accept <폴더> <이름>`.")
            self.note(f"{STAGE_KO[stage]} {wid}: 에스컬레이션 {len(esc)}개 ({', '.join(esc[:6])}) — 마지막 결과를 그대로 두고 진행. "
                      "15_큐레이션현황.md 확인")

    def _sequence_pass(self, stage: str) -> bool:
        """씬 단위 시퀀스 검수. 재생성할 컷이 확정되면 True (루프를 한 번 더 돈다)."""
        import curate
        import llm
        import sequence
        track = curate.track_of(stage)
        try:
            cands = sequence.run(self.out, track)
        except sequence.NeedsSceneReview as e:
            rows = "\n".join(f"- 씬 {t['scene']}: {', '.join(t['shots'])} → `{t['cache']}` (sig: {t['sig']})" for t in e.todo)
            self.handoff(f"시퀀스 검수 — {'콘티' if track == 'images' else '영상'} {len(e.todo)}씬 (세션 Claude)", f"""
씬마다 컷을 순서대로 보고 컷 연결을 점검합니다 (sequence.py의 CHECKLIST·SEQUENCE_SCHEMA).
""" + ("콘티: media/images/<컷>.*" if track == "images" else
       "영상: media/frames/<컷>_a.jpg(시작)·_c.jpg(끝) — `python -c \"import media;from pathlib import Path;media._video_frames(Path('<폴더>'),'<컷>')\"`로 추출") + f"""
화면 방향은 06_샷리스트.json의 blocking(의도)과 비교합니다: 180도 축, 인물 좌우 위치, 시선 매칭, 이동 방향,
동작 연결, 점프컷, 씬 구성(설정 컷·샷 크기 흐름·리액션), 조명·의상·시간대 연속성, 컷 길이.
결과를 아래 파일에 SEQUENCE_SCHEMA 형식 + "sig"(아래 값 그대로) + "_by": "claude"로 저장합니다:
{rows}""")
        if not cands:
            return False
        print(f"  ◇ 시퀀스 검수: 재생성 후보 {len(cands)}개 ({', '.join(cands)})")
        for n, c in cands.items():
            curate.reopen(self.out, track, n, c["fix"], c["issues"], c["by"])
        need_claude = llm.route("review", "qc", "pd", self.out) == "claude"
        names = list(cands)
        res = curate.settle(self.out, track, names, decided_by_claude=not need_claude)
        if res["undecided"]:
            self._curate_decide(stage if stage == "images" else "video_key", track, res["undecided"])
            res = curate.settle(self.out, track, names, decided_by_claude=True)
        curate.report(self.out)
        if res["escalated"]:
            self.note(f"시퀀스 검수: 에스컬레이션 {len(res['escalated'])}개 ({', '.join(res['escalated'])}) — 16_시퀀스검수.md 확인")
        return bool(res["retake"])

    def _curate_wave(self, stage: str, track: str, names: list[str], shots: dict) -> None:
        import curate
        import llm
        need_claude = llm.route("review", "qc", "pd", self.out) == "claude"
        for _ in range(curate.cfg()["max_attempts"] * 4 + 4):  # 안전장치 (보통은 시도 횟수 상한에서 끝남)
            ws = curate.wave_state(self.out, track, names)
            if ws["missing"]:  # 생성 (MCP면 세션 Claude에게 넘기고 멈춤)
                self._curate_generate(stage, track, ws["missing"])
                ws = curate.wave_state(self.out, track, names)
                for n in ws["missing"]:  # 만들지 못한 것도 시도로 센다
                    curate.retake(self.out, track, n, "", "생성 실패", "generate")
                ws = curate.wave_state(self.out, track, names)
            if ws["unchecked"]:  # ① 기술 검사 (자동·무료)
                _, bad = curate.run_tech(self.out, track, ws["unchecked"], shots)
                if bad:
                    continue
                ws = curate.wave_state(self.out, track, names)
            if ws["unreviewed"]:  # ② 1차 QC
                self._curate_first_qc(stage, track, ws["unreviewed"])
            res = curate.settle(self.out, track, names, decided_by_claude=not need_claude)
            if res["undecided"]:  # ③ 핵심 결정 (Claude)
                self._curate_decide(stage, track, res["undecided"])
                res = curate.settle(self.out, track, names, decided_by_claude=True)
            if res["retake"]:
                print(f"    🔁 재생성 {len(res['retake'])}개: {', '.join(res['retake'])}")
            ws = curate.wave_state(self.out, track, names)
            if not (ws["missing"] or ws["unchecked"] or ws["unreviewed"] or ws["pending_decision"]):
                print(f"    ✓ 통과 {len(ws['done'])}" + (f" · 에스컬레이션 {len(ws['escalated'])}" if ws["escalated"] else ""))
                return
        self.note(f"{STAGE_KO[stage]}: 큐레이션 루프 안전장치에서 멈춤 — 15_큐레이션현황.md 확인")

    def _curate_generate(self, stage: str, track: str, names: list[str]) -> None:
        import curate
        fx = curate.fixes(self.out, track)
        if self.mcp:
            return self.mcp_stage(stage, only=set(names), fixes=fx)
        if stage == "images":
            r = self.gen("images", "images", only=set(names), extra_fixes=fx)
        else:
            r = self.gen(stage, "video", tier="general" if stage == "video_general" else "key", only=set(names), extra_fixes=fx)
            if r.get("manual"):
                self.handoff(f"웹 수동 생성 {len(r['manual'])}컷", f"""
`media/export/manual/가이드.md`대로 만든 뒤 `python media.py import {self.out} --from <다운로드폴더>`로 가져오고 다시 실행합니다.
대상: {', '.join(r['manual'])}""")
        if r["failed"]:
            self.note(f"{STAGE_KO[stage]} 생성 실패 {len(r['failed'])}건: {', '.join(r['failed'][:8])}")

    def _curate_first_qc(self, stage: str, track: str, names: list[str]) -> None:
        import curate
        import llm
        sl, only = self.shotlist, set(names)
        refs = {n for n, *_ in media.references(sl)}
        import antigravity
        if track == "video" and antigravity.active("video_qc"):  # v0.4.6 이 PC에서는 영상 1차 QC를 Antigravity가
            tp = antigravity.video_qc_task(self.out, stage, names)
            self.handoff(f"Antigravity — {STAGE_KO[stage]} 1차 QC {len(names)}컷", f"""
1. Antigravity에서 `/video-qc` 를 실행합니다. 지시서: `{tp.relative_to(self.out).as_posix()}` (프레임은 이미 media/frames/에 뽑아 둠)
2. Antigravity가 `{curate.review_path(self.out, track).relative_to(self.out).as_posix()}`에 컷별 판정(by: "antigravity")을 쓰면 여기서 다시 실행합니다.
   retake 판정은 크레딧이 드는 결정이라 다음 실행에서 Claude가 확정합니다.
(이 PC에서 Antigravity를 쓰지 않으려면 `python antigravity.py disable`)""")
        try:
            if track == "images":
                media.review(self.out, sl, only=only)
                if only - refs:  # 콘티는 기준 이미지와 엘리먼트별 일관성도
                    media.consistency(self.out, sl, only=only - refs)
            else:
                media.consistency(self.out, sl, include_video=True, only=only, frames_only=True)
        except llm.NeedsClaude:
            for n in names if track == "video" else []:
                media._video_frames(self.out, n)
            rf = curate.review_path(self.out, track).relative_to(self.out).as_posix()
            self.handoff(f"{STAGE_KO[stage]} 1차 QC {len(names)}개 (세션 Claude)", f"""
대상: {', '.join(names)}
""" + ("""콘티는 샷 리스트 의도·기준 이미지(sheet_/loc_/prop_)와, 기준 이미지는 06_엘리먼트북.md의 정의와 비교합니다
(media.py REVIEW_SCHEMA·CONSISTENCY_SCHEMA, 역할별 qc 체크리스트는 roles.py). 파일: media/images/<이름>.*""" if track == "images" else """
`media/frames/<컷>_a|b|c.jpg`(시작·중간·끝)를 기준 이미지와 비교해 얼굴·헤어·의상·장소·소품 일관성, 모핑·왜곡, 프롬프트의 동작이 보이는지 봅니다.""") + f"""
`{rf}`에 항목을 추가합니다: {{name, verdict: pass|retake, issues: [], prompt_fix: "영어 보완 문구", by: "claude"}}.
재생성은 크레딧을 쓰므로 실제로 문제가 될 때만 retake.""")
        # 영상: 1차 QC가 판정을 남기지 않은 컷(검사할 엘리먼트가 없음)은 기술 검사 통과로 본다.
        # 이미지: 판정이 빠진 것은 다음 루프에서 다시 검수한다 (빠뜨린 것을 통과로 치지 않음).
        if track == "images":
            return
        rv = curate._reviews(self.out, track)
        for n in names:
            if n not in rv:
                rv[n] = {"name": n, "verdict": "pass", "issues": ["1차 QC 대상 엘리먼트 없음 — 기술 검사만 통과"],
                         "prompt_fix": "", "by": "auto"}
        curate._write_reviews(self.out, track, rv)

    def _curate_decide(self, stage: str, track: str, names: list[str]) -> None:
        import curate
        rf = curate.review_path(self.out, track).relative_to(self.out).as_posix()
        if self.session:
            where = "media/images/<이름>.*와 기준 이미지(sheet_/loc_/prop_)" if track == "images" else \
                "media/frames/<컷>_a|b|c.jpg(또는 media/video/<컷>.mp4)와 기준 이미지"
            self.handoff(f"{STAGE_KO[stage]} 재생성 결정 — 후보 {len(names)}개 (세션 Claude, 핵심 결정)", f"""
1차 QC가 재생성 후보로 올린 것만 결정합니다: {', '.join(names)}
1. {where}를 Read로 보고 `{rf}`의 해당 항목을 확정합니다: 꼭 필요하면 verdict "retake"(prompt_fix 보완), 사소하면 "pass". 모두 "by": "claude".
2. 재생성은 크레딧을 씁니다. 같은 문제가 반복되면 prompt_fix보다 06_샷리스트.json의 엘리먼트 정의를 먼저 고칩니다.
3. 다시 실행하면 retake는 자동으로 rejected/로 옮겨지고 보완 문구를 붙여 다시 만들 작업이 생깁니다 (컷당 최대 {curate.cfg()['max_attempts']}회).""")
        sl, only = self.shotlist, set(names)
        if track == "images":
            media.review(self.out, sl, only=only, kind="review")
            return
        media.consistency(self.out, sl, include_video=True, only=only, frames_only=True, kind="review")
        rv = curate._reviews(self.out, track)  # Claude가 다시 지적하지 않은 후보는 통과
        for n in names:
            if n in rv and rv[n].get("by") in ("minimax", "gemini", "antigravity"):
                rv[n].update(verdict="pass", by="claude")
        curate._write_reviews(self.out, track, rv)

    def voice(self) -> None:
        if self.mcp:
            return self.mcp_stage("voice")
        r = self.gen("voice", "voice")
        if r["failed"]:
            self.note(f"음성 실패 {len(r['failed'])}건")

    def edit_plan(self) -> None:
        """편집감독의 편집안. 영상이 다시 만들어졌거나 최종 컷 검수 노트가 새로 생기면 다시 짠다."""
        import edit
        import llm
        pp = edit.plan_path(self.out)
        vids = list((self.out / "media" / "video").glob("*.mp4")) if (self.out / "media" / "video").exists() else []
        latest = max((v.stat().st_mtime for v in vids), default=0)
        fr = self.out / "media" / "qc" / "final_first.json"
        fresh = pp.exists() and pp.stat().st_mtime >= latest and not (fr.exists() and fr.stat().st_mtime > pp.stat().st_mtime)
        if fresh:
            edit.write_plan_doc(self.out)
            return
        try:
            d = edit.plan(self.out, dry_run=self.dry_run)
            print(f"  편집안: 컷 {len(d['cuts'])}개 ({d.get('_by')}) → 18_편집안.md")
        except llm.NeedsClaude:
            self.handoff("편집안 작성 (편집감독 crew-editor — 세션 Claude, 핵심 결정)", f"""
crew-editor에게 결과 폴더 `{self.out}`의 `media/edit/edit_input.md`(클립 길이·대사 길이·기본 편집안·최종 컷 검수 노트)와
`06_샷리스트.json`, 클립 프레임 `media/frames/<컷>_a|b|c.jpg`(시작·중간·끝)를 읽고 edit.py EDIT_SCHEMA 형식 JSON
(cuts[] — 모든 컷을 순서대로: shot_id, in_sec, out_sec, transition cut|dissolve|dip, transition_sec, audio_offset_sec, drop, reason /
start_fade_sec, end_fade_sec, rhythm_notes)만 돌려 달라고 합니다.
- 시작의 정지·모핑, 끝의 어색한 동작은 자르고, 대사가 잘리지 않게(필요 길이), 감정 컷은 여운을 남긴다.
- 전환은 기본 cut, dissolve는 시간 경과·회상, dip은 막이 바뀔 때만. 대화 장면은 J컷(audio_offset_sec 음수).
받은 JSON에 `"_by": "claude"`를 붙여 `media/edit/edit_plan.json`에 저장합니다 (다시 실행하면 18_편집안.md를 만들고 컬러 매칭·러프컷으로 넘어감).""")

    def grade(self) -> None:
        import grade as grade_mod
        grade_mod.match(self.out)
        self._colorscript("video")
        try:  # v0.4.5 품질 게이트 실측 (끝 0.5초 정지·흑레벨, 크레딧 없음)
            import cine
            g = cine.gates(self.out)
            if "FAIL" in (g["CHK-CLP-01"], g["CHK-COL-02"]):
                self.note("품질 게이트 실측 FAIL — 26_품질게이트.md (끝 정지 안 된 컷은 편집에서 끝을 잘라 쓰고, 흑레벨은 컬러 매칭 기준 확인)")
        except Exception as e:
            self.note(f"품질 게이트 실측 건너뜀: {e}")
        flags = grade_mod.flagged(self.out)
        if flags:
            self.note(f"컬러 매칭 한계 {len(flags)}컷 ({', '.join(flags[:6])}) — 20_컬러매칭.md. 기준 컷을 바꾸거나(`python grade.py ref`) "
                      "최종 컷 검수에서 재생성 여부를 정합니다")

    def assemble(self) -> None:
        media.assemble(self.out, self.shotlist)
        post.edl(self.out)

    def spotting(self) -> None:
        import sound as snd
        if snd.load_plan(self.out):
            snd.spot(self.out)

    def _run_compliance(self, where: str, after: str) -> None:
        """1차 점검은 MiniMax가 자동으로, 판정 확정(문제가 있거나 완성본일 때)은 Claude."""
        import llm
        if self.session and self.newer("12_컴플라이언스.md", after or "04_시나리오.md") and \
                (self.out / "media" / "deliver" / "disclosure.json").exists():
            txt = (self.out / "12_컴플라이언스.md").read_text(encoding="utf-8")
            if "배급 보류" in txt.splitlines()[0]:
                raise StopPipeline("컴플라이언스 보류: 12_컴플라이언스.md의 high 항목을 고친 뒤 다시 실행하세요.")
            self._crosscheck_compliance(where)
            return
        try:
            d = qc.compliance(self.out, confirm_always=bool(after))
        except llm.NeedsClaude:
            first = "media/qc/compliance_first_final.json" if after else "media/qc/compliance_first.json"
            has_first = (self.out / first).exists()
            self.handoff(f"컴플라이언스 판정 — {where} (세션 Claude, 핵심 결정)", (f"""
MiniMax 1차 점검 결과: `{first}` — 이를 검토해 판정을 확정합니다 (놓친 위험은 추가, 과한 지적은 정리).""" if has_first else """
시나리오(04), 엘리먼트 북, 샷 리스트""" + (", 완성본 프레임(media/final_frames 또는 콘티)" if after else "") + """를 보고 점검합니다.""") + """
점검 항목: 실존 인물 닮음, 상표·로고, 기존 작품 차용, 음악 권리, 민감 요소, 미성년자, 오해 소지, 플랫폼 정책 (qc.py COMPLIANCE_SCHEMA).
`12_컴플라이언스.md`(첫 줄에 ✅ 통과 / ⚠️ 수정 필요 / ⛔ 배급 보류)와
`media/deliver/disclosure.json`({disclosure_ko, disclosure_en, platform_labels:[{platform, setting}], rating_note})을 씁니다.
법률 자문이 아니라 위험 신호 점검임을 문서에 밝힙니다.
(다시 실행하면 Codex 교차 검수 의견이 12_컴플라이언스.md 아래에 자동으로 붙습니다 — 판정은 바뀌지 않음)""")
        self._compliance_gate(d, where)
        self._crosscheck_compliance(where)

    def rights_check(self) -> None:
        if self.dry_run:
            return
        self._run_compliance("대본·엘리먼트 단계", "")

    def review_gate(self) -> None:
        """v0.5.19 사용자 검수 게이트. 시나리오(Google 문서)를 사용자가 확정하고, 화마다 3×3 스토리보드로 흐름을 확인해야
        크레딧을 쓰는 제작(기준 이미지·콘티·영상)으로 넘어간다."""
        if self.dry_run:
            return
        import review_gate as rg
        probs = rg.gate_problems(self.out)
        if not probs:
            return
        o = self.out
        self.handoff("검수 게이트 — 시나리오 Google 문서 확정 · 3×3 스토리보드 확인", f"""
남은 검수: {'; '.join(probs)}

1. 시나리오 (확정 전이면)
   - `python review_gate.py scenario export {o}` → 검수본을 Google Drive `create_file`(title은 출력대로, textContent=검수본 전문,
     contentMimeType="text/markdown")로 Google 문서로 만들고 `python review_gate.py scenario link {o} <문서 id> --url <주소>` → 사용자에게 주소를 준다.
   - 사용자가 "시나리오 확정"이라고 하면 Drive `download_file_content`(fileId, exportMimeType="text/markdown") 내용을 파일로 저장해
     `python review_gate.py scenario pull {o} <파일>` → 바뀐 화가 있으면 사용자에게 요약을 보여 주고 → `python review_gate.py scenario confirm {o}`.
2. 화마다 3×3 스토리보드 (시나리오 확정 뒤)
   - `python review_gate.py storyboard plan {o} --episode N` → crew-director가 `media/storyboard/E0N_beats.json`의 9컷을 다듬는다
     (beat·shot·characters·location·image_prompt, `_by: "claude"`).
   - `python review_gate.py storyboard requests {o} --episode N` → 견적(nano_banana_3 9건) → `generate_image_batch` → `media/storyboard/E0N_pK.png`로 저장 → `credits.py record`.
   - `python review_gate.py storyboard tile {o} --episode N` → `E0N_storyboard.png`를 사용자에게 보여 준다.
     고칠 컷은 beats를 고쳐 그 컷만 다시 만들고 tile. 사용자가 흐름을 확인하면 `python review_gate.py storyboard approve {o} --episode N`.
확정·확인은 사용자 말이 있을 때만 기록한다.""")

    def _compliance_gate(self, d: dict | None, where: str) -> None:
        if not d:
            return
        if d["verdict"] == "block":
            raise StopPipeline(f"컴플라이언스 보류({where}): 12_컴플라이언스.md의 high 항목을 고친 뒤 다시 실행하세요.")
        if d["verdict"] == "needs_fix":
            self.note(f"컴플라이언스 수정 필요({where}) {len(d['issues'])}건 — 12_컴플라이언스.md")
            if not self.yes and input("  수정 필요 항목이 있습니다. 그대로 계속할까요? (y/N) ").strip().lower() != "y":
                raise StopPipeline("사용자가 컴플라이언스 수정 후 진행하기로 했습니다.")

    def animatic(self) -> None:
        media.assemble(self.out, self.shotlist, still_only=True, name="animatic.mp4")
        self._colorscript("images")
        self._cine_lint()
        if not self.yes and "video_general" in self.approve:
            print("  애니매틱을 확인하세요 (media/animatic.mp4). 이야기 흐름·컷 길이가 괜찮으면 영상 단계로 넘어갑니다.")

    def animatic_review(self) -> None:
        """감독·편집감독이 애니매틱으로 컷 길이·리듬·연기 지시를 확정한다 (영상 크레딧을 쓰기 전)."""
        import edit
        import llm
        try:
            d = edit.animatic_review(self.out, dry_run=self.dry_run)
        except llm.NeedsClaude:
            self.handoff("애니매틱 리뷰 (감독·편집감독 — 세션 Claude, 핵심 결정)", f"""
crew-director에게 결과 폴더 `{self.out}`의 `media/qc/animatic_timing.md`(컷 길이 vs 대사 길이, 씬별 평균 컷 길이),
`06_샷리스트.json`, 콘티 `media/images/<컷>.*`를 읽게 하고(편집감독 관점: 리듬·핵심 컷 앞 가속·여운), edit.py ANIMATIC_SCHEMA 형식 JSON
(rhythm, emotion_curve, changes[] — retime(new_duration_sec) | keep_as_still | revise_performance(new_performance, 영어), ready, blockers)만 받습니다.
'빠듯' 컷은 대사가 잘리므로 늘립니다. 바꿀 필요 없는 컷은 넣지 않습니다.
필요하면 crew-editor에게 같은 파일로 리듬 의견을 먼저 받아 crew-director에게 함께 넘깁니다.
받은 JSON에 `"_by": "claude"`를 붙여 `media/qc/animatic_review.json`에 저장합니다 (다시 실행하면 샷 리스트에 반영하고 애니매틱을 다시 만듭니다).""")
        if not d:
            return
        if self.newer("06_샷리스트.json", "media/animatic.mp4"):  # 길이·정지 화면이 바뀌었으면 애니매틱을 다시
            media.assemble(self.out, self.shotlist, still_only=True, name="animatic.mp4")
        if not d.get("ready", True) and not self.yes:
            raise StopPipeline("애니매틱 리뷰: 영상 생성 전에 고칠 점이 있습니다 — 17_애니매틱리뷰.md의 '먼저 고칠 것'. "
                               "고친 뒤 그대로 진행하려면 media/qc/animatic_review.json의 ready를 true로 바꾸고 다시 실행하세요.")

    def _cine_lint(self) -> None:
        """v0.4.5 Cinematique 샷 리스트 점검 (S1/S2 분리·1축 무빙·35mm 표기·룩 바이블, 크레딧 없음). 영상 크레딧을 쓰기 전에."""
        try:
            import cine
            r = cine.lint(self.out)
            if r["warnings"]:
                self.note(f"시네마틱 점검 {r['warnings']}건 — 25_시네마틱점검.md (다축 무빙·조명 불일치는 영상 생성 전에 샷 리스트에서)")
        except Exception as e:
            self.note(f"시네마틱 점검 건너뜀: {e}")
        try:  # v0.4.7 스토리 장치표 ↔ 샷 리스트 (복선·모티프가 컷으로 이어졌는지)
            import story
            r = story.check(self.out)
            if r["warnings"]:
                self.note(f"스토리 점검 {r['warnings']}건 — 27_스토리점검.md (심는·회수 씬의 컷 techniques에 ST 코드, 회수 없는 복선)")
        except Exception as e:
            self.note(f"스토리 점검 건너뜀: {e}")

    def _colorscript(self, source: str) -> None:
        """컬러 스크립트 스트립 (v0.4.0, 크레딧 없음). 실패해도 제작을 막지 않는다."""
        try:
            import colorscript
            colorscript.build(self.out, source)
        except Exception as e:
            self.note(f"컬러 스크립트 건너뜀: {e}")

    def key_takes(self) -> None:
        """핵심 컷 멀티 테이크 (v0.4.0). takes.key_takes가 2 이상일 때만. 추가 생성은 크레딧이 늘어나므로 사용자·PD 승인을 받는다."""
        import takes
        import llm
        if int(takes.CFG["key_takes"]) <= 1 and not takes.pending_select(self.out):
            return
        pl = takes.plan(self.out, quiet=True)
        todo = [r for r in pl["shots"] if r["extra"] > 0]
        if todo and (self.mcp or any(r["manual"] for r in todo)):
            self.handoff("핵심 컷 추가 테이크 (MCP·웹 생성 — 크레딧 추가, 사용자 승인 후)", f"""
대상: {', '.join(f"{r['shot_id']}(+{r['extra']})" for r in todo)}. 사용자에게 추가 크레딧(견적)을 보여 주고 승인을 받은 뒤
credits.py 절차대로 같은 프롬프트(`media/manifest.json` 또는 샷 리스트)로 만들어 `{self.out}/media/takes/<컷>/take2.mp4`, take3.mp4 … 로 저장합니다
(지금 영상은 take1로 먼저 복사: 없으면 `media/video/<컷>.mp4` → `media/takes/<컷>/take1.mp4`).
승인하지 않으면 media_config.json의 takes.key_takes를 1로 두고 다시 실행합니다.""")
        if todo:
            if not self.yes and input(f"  핵심 컷 추가 테이크 {sum(r['extra'] for r in todo)}건, 약 {pl['usd']:.2f}달러 — 진행할까요? (y/N) ").strip().lower() != "y":
                self.note("멀티 테이크: 추가 생성 보류 (takes.key_takes를 1로 하면 이 단계를 건너뜀)")
                return
            r = takes.generate(self.out, assume_yes=True, budget=self.budget, workers=self.workers)
            if r["failed"]:
                self.note(f"추가 테이크 실패 {len(r['failed'])}컷: {', '.join(r['failed'])}")
        if takes.pending_select(self.out):
            try:
                takes.select(self.out, dry_run=self.dry_run)
            except llm.NeedsClaude:
                self.handoff("핵심 컷 테이크 선택 (감독 crew-director — 세션 Claude)", f"""
crew-director에게 결과 폴더 `{self.out}`의 `06_샷리스트.json`(performance·emotion·start/end_frame·blocking)과
테이크 프레임 `media/takes/<컷>/frames/take<N>_a|b|c.jpg`(시작·중간·끝)를 읽게 하고 takes.py TAKE_SCHEMA 형식 JSON
(choices[] — shot_id, take, scores[테이크별 1~10], reason)만 받습니다. 기준: 연기·감정 → 동작 자연스러움(모핑) → 구도 → 앞뒤 컷 연결.
받은 JSON에 `"_by": "claude"`를 붙여 `media/takes/choice.json`으로 저장하고 `python takes.py apply {self.out} {self.out}/media/takes/choice.json`
(또는 컷마다 `python takes.py use {self.out} <컷> <번호>`).""")

    def sound(self) -> None:
        import sound as snd
        import llm
        if self.session and not snd.load_plan(self.out):
            try:
                snd.plan(self.out)  # PD 배분: MiniMax가 작성 (세션 모드에서도 자동)
            except llm.NeedsClaude:
                pass
        if self.session and not snd.load_plan(self.out):
            self.handoff("사운드 플랜 작성 (음향 감독 서브에이전트)", """
crew-sound에게 샷 리스트(06_샷리스트.json)와 비주얼·사운드 바이블을 주고, sound.py의 PLAN_SCHEMA 형식
(ambience, sfx, music_cues, silence, theme, mix_notes)으로 사운드 플랜을 받아 `06_사운드플랜.json`에 저장합니다.
`06_사운드플랜.md`는 그 JSON을 보고 사람이 읽기 쉽게 정리합니다. (`python sound.py plan`은 API 키가 필요하므로 쓰지 않습니다)""")
        if self.mcp:
            return self.mcp_stage("sound")
        if not snd.load_plan(self.out):
            snd.plan(self.out, dry_run=self.dry_run)
        r = snd.generate(self.out, assume_yes=self.yes or "sound" not in self.approve, budget=self.budget,
                         workers=self.workers)
        if r["manual"]:
            self.note(f"사운드 웹 수동 대상 {len(r['manual'])}건 ({', '.join(r['manual'][:6])}): "
                      "media/export/manual/sound_가이드.md → `python sound.py import <폴더> --from <다운로드>` → `--redo master`")
        if r["failed"]:
            self.note(f"사운드 생성 실패 {len(r['failed'])}건: {', '.join(r['failed'][:6])}")

    def master(self) -> None:
        post.master(self.out)

    def final_review(self) -> None:
        import llm
        if self.dry_run:
            return
        if self.session and self.newer("13_최종컷검수.md", "media/master.mp4"):
            return
        try:  # 1차 시사(Gemini 영상 전체 · 안 되면 MiniMax 프레임) → 재생성 제안이 있으면 Claude가 결정
            d = qc.final_review(self.out)
        except llm.NeedsClaude:
            has_first = (self.out / "media" / "qc" / "final_first.json").exists()
            self.handoff("최종 컷 검수 결정 (세션 Claude, 핵심 결정)", ("""
1차 시사 결과(MiniMax 또는 Gemini, `_by` 참고): `media/qc/final_first.json` (프레임: media/final_frames/). 재생성 제안(action: regenerate) 컷만
프레임을 Read로 보고 실제로 다시 만들지 결정합니다 — 불필요하면 action을 바꿉니다.""" if has_first else """
`python deliver.py --frames output/<작품>`으로 컷별 시작·끝 프레임을 뽑아 Read로 보고 흐름·리듬·컷 연결·첫 3초·엔딩·자막 가독성을 평가합니다.""") + """
결과를 `13_최종컷검수.md`(첫 줄 `# 최종 컷 검수 — N/10`)로 쓰고, 다시 만들 컷은 크레딧 견적과 함께 사용자에게 제안합니다.""")
        regen = [n for n in (d or {}).get("notes", []) if n["action"] == "regenerate"]
        if regen:  # 큐레이션 루프로 되돌린다 (재생성 작업은 다음 실행에서 크레딧 확인을 거쳐 만들어짐)
            import curate
            for n in regen:
                curate.retake(self.out, "video", n["shot_id"], n.get("prompt_fix", ""), "최종 컷 검수: " + n["detail"], d.get("_by", ""))
            curate.report(self.out)
            self.note(f"최종 컷 검수 재생성 {len(regen)}컷을 큐레이션 루프에 넣었습니다 ({', '.join(n['shot_id'] for n in regen)}) → "
                      "`python pipeline.py --redo video_general,video_key,edit_plan,grade,assemble,sound,spotting,master,final_review`")
        edits = [n for n in (d or {}).get("notes", []) if n["action"] in ("trim", "extend", "reorder")]
        if edits and not regen:
            self.note(f"최종 컷 검수 편집 노트 {len(edits)}건 ({', '.join(n['shot_id'] for n in edits)}) — 편집안으로 해결: "
                      "`python pipeline.py --redo edit_plan,grade,assemble,sound,spotting,master,final_review` (편집감독이 노트를 반영)")

    def tech_qc(self) -> None:
        st = qc.tech(self.out)
        if st == "fail":
            raise StopPipeline("기술 QC 실패: 11_기술QC.md의 ❌ 항목을 해결한 뒤 `--redo master`로 다시 실행하세요.")
        if st == "warn":
            self.note("기술 QC 경고 항목이 있습니다 — 11_기술QC.md")

    def compliance(self) -> None:
        if self.dry_run:
            return
        self._run_compliance("완성본", "media/master.mp4")

    def deliver(self) -> None:
        import llm
        try:  # 메타데이터·썸네일 선택·다국어 자막 (PD 배분: MiniMax)
            return dlv.deliver(self.out)
        except llm.NeedsClaude:
            pass
        if self.session and not (self.out / "media" / "deliver" / "metadata_draft.json").exists():
            dlv.thumb_candidates(self.out)
            self.handoff("배급 메타데이터 작성 (세션 PD)", """
`media/deliver/_thumb_candidates/*.jpg`를 보고 썸네일 프레임을 고르고, 최종 기획안·disclosure.json을 바탕으로
`media/deliver/metadata_draft.json`을 씁니다 (deliver.py PACK_SCHEMA: thumbnail_frames[후보 파일 이름, 확장자 없이], thumbnail_text,
title_ko, title_en, description_ko(AI 생성 고지 포함), tags, short_caption_ko, hashtags).""")
        dlv.deliver(self.out)

    def report(self) -> None:
        try:  # 에이전트 설계 지표 4종 (metrics.py) — 작품 끝 스냅샷
            import metrics
            metrics.snapshot(self.out, "파이프라인 끝")
            (self.out / "17_설계지표.md").write_text(metrics.report(self.out) + "\n", encoding="utf-8")
        except Exception as e:
            print(f"  (설계 지표 건너뜀: {e})")
        p = pdbudget.report(self.out, self.shotlist, self.budget)
        try:  # v0.4.0 작품이 끝날 때 모델 노트 후보 (library 추가는 사용자 승인 후 modelnotes.py add)
            import modelnotes
            modelnotes.candidates(self.out)
            self.note("모델 노트 후보: 24_모델노트후보.md — 여러 작품에 통할 것만 사용자 승인 후 library에 추가")
        except Exception as e:
            self.note(f"모델 노트 후보 건너뜀: {e}")
        import llm
        with p.open("a", encoding="utf-8") as f:
            f.write("\n## 기획 단계 LLM 배분 (PD)\n```\n" + llm.status(self.out) + "\n```\n")
        if self.mcp:
            import credits
            lg = credits.ledger(self.out)
            by: dict[str, float] = {}
            for e in lg["entries"]:
                by[e["service"]] = by.get(e["service"], 0) + e["credits"]
            add = ["", "## 구독 크레딧 사용 (MCP)", *[f"- {k}: {v:.1f} 크레딧" for k, v in by.items()],
                   f"- 현재 상태: {json.dumps(credits.status(self.out), ensure_ascii=False)}", "",
                   "| 시각 | 서비스 | 항목 | 크레딧 |", "|---|---|---|---|",
                   *[f"| {e['at']} | {e['service']} | {e['name']} | {e['credits']} |" for e in lg["entries"]]]
            with p.open("a", encoding="utf-8") as f:
                f.write("\n".join(add) + "\n")

    # ---------- PD 크레딧 검토
    def pd_checkpoint(self, stage: str) -> bool:
        """False를 돌려주면 파이프라인을 멈춘다."""
        if self.pd_mode == "off":
            return True
        upcoming = [s for s in STAGES[STAGES.index(stage):] if s in pdbudget.STAGE_WHAT]
        print(f"\n\033[35m▶ PD 크레딧 검토 ({STAGE_KO[stage]} 직전)\033[0m")
        if self.session and not self.dry_run:
            dp = self.out / "media" / "pd" / f"{stage}.json"
            if not dp.exists():
                if self.mcp and stage in ("images", "video_general", "video_key", "voice", "sound"):
                    import credits
                    credits.plan(self.out, stage)
                self.handoff(f"PD 크레딧 검토 — {STAGE_KO[stage]} 직전 (crew-pd)", f"""
1. 이번 단계에 쓰는 서비스의 잔액 확인 → `python credits.py balance {self.out} <서비스> <잔액>`, `python credits.py status {self.out}`
   (higgsfield `balance` · kling `query_membership_and_credits` · runway `whoami`)
2. 이번 단계 작업(`media/mcp_jobs/{stage}.json`)의 견적 합계를 구합니다 (higgsfield estimate_*_cost · runway·kling price_table, 생성은 하지 않음).
3. crew-pd에게 크레딧 현황·견적·샷 목록(`python budget.py metrics {self.out} --stage {stage if stage in pdbudget.STAGE_WHAT else 'video_general'}`)을 주고
   budget.py PD_SCHEMA 형식(decision, summary, changes[], max_qc_rounds, warnings)으로 판단을 받습니다. saving_usd 칸에는 절감 크레딧을 넣습니다.
4. 사용자에게 판단과 절감안을 보여 주고 확인을 받은 뒤 `media/pd/{stage}.json`에 저장합니다. (pause면 그대로 저장하면 파이프라인이 멈춥니다)""")
            d = json.loads(dp.read_text(encoding="utf-8"))
            d.setdefault("changes", []); d.setdefault("warnings", []); d.setdefault("summary", "")
        else:
            d = pdbudget.pd_review(self.out, self.shotlist, stage, self.budget, upcoming, dry_run=self.dry_run)
        label = {"proceed": "진행", "proceed_with_changes": "절감안 반영 후 진행", "pause": "보류"}[d["decision"]]
        print(f"  PD 판단: {label} — {d['summary']}")
        for w in d["warnings"]:
            print(f"  ⚠️ {w}")
        if stage == "images" and d.get("max_qc_rounds"):  # PD가 재생성 횟수를 줄이면 큐레이션 루프 상한도 줄인다
            cur = media.CONFIG["curation"].get("max_attempts", 3)
            media.CONFIG["curation"]["max_attempts"] = max(1, min(cur, int(d["max_qc_rounds"]) + 1))
        if d["changes"]:
            saving = sum(c["saving_usd"] for c in d["changes"])
            for c in d["changes"]:
                print(f"   - {c['shot_id']}: {c['action']}{' → ' + str(c['new_duration_sec']) + '초' if c['new_duration_sec'] else ''}"
                      f" (절감 {c['saving_usd']:.2f}) {c['reason']}")
            apply = self.pd_mode == "auto" or self.yes or \
                input(f"  PD 절감안 {len(d['changes'])}건(약 {saving:.2f}달러 절감)을 반영할까요? (y/N) ").strip().lower() == "y"
            if apply:
                pdbudget.apply_changes(self.out, d["changes"])
                self.note(f"{STAGE_KO[stage]} 직전 PD 절감안 {len(d['changes'])}건 반영 (약 {saving:.2f}달러)")
        if d["decision"] == "pause":
            self.note(f"PD가 {STAGE_KO[stage]} 직전에 보류했습니다: {d['summary']} (09_PD_크레딧검토.md 확인 후 "
                      "다시 실행하거나 --pd off)")
            return False
        return True

    # ---------- 실행
    def run(self, stop_after: str | None, redo: list[str]) -> None:
        stop_after = OLD_STAGES.get(stop_after, stop_after)
        old = self.out / "media" / "handoff.md"  # 지난 멈춤의 할 일은 이번 실행에서 다시 필요하면 새로 쓴다
        if old.exists():
            old.unlink()
        for st in redo:
            self.state["done"].pop(OLD_STAGES.get(st, st), None)
        if not self.dry_run and "review_gate" in self.state["done"]:
            import review_gate as rg  # 통과 뒤 시나리오가 바뀌면 다시 검수
            if rg.gate_problems(self.out):
                self.state["done"].pop("review_gate")
        for st in STAGES:
            if st in SECTIONS and st not in self.state["done"]:
                print(f"\n\033[1m━━ {SECTIONS[st]} ━━\033[0m")
            if st in self.state["done"]:
                print(f"✓ {STAGE_KO[st]} (완료됨, 건너뜀)")
            else:
                try:
                    if st in PD_CHECKPOINTS and not self.pd_checkpoint(st):
                        self.save()
                        return self.summary()
                except StopPipeline as e:
                    self.note(str(e))
                    self.save()
                    print(f"\n멈췄습니다: {e}")
                    return self.summary()
                print(f"\n\033[36m▶ {STAGE_KO[st]}\033[0m  (누적 예상 지출 {media.ledger(self.out)['spent_usd']:.2f} / "
                      f"상한 {self.budget:.2f}달러)")
                try:
                    getattr(self, st)()
                except StopPipeline as e:
                    self.note(str(e))
                    self.save()
                    print(f"\n멈췄습니다: {e}")
                    return self.summary()
                except media.BudgetExceeded as e:
                    self.note(str(e))
                    self.save()
                    print("\n예산 상한에 도달해 멈췄습니다. --budget을 올려 다시 실행하면 이어서 진행합니다.")
                    return self.summary()
                self.state["done"][st] = datetime.now().isoformat(timespec="seconds")
                self.save()
            if st == stop_after:
                break
        self.summary()

    def summary(self) -> None:
        lg = media.ledger(self.out)
        print("\n" + "=" * 60)
        print(f"완료 단계: {', '.join(STAGE_KO[s] for s in STAGES if s in self.state['done']) or '없음'}")
        print(f"누적 예상 지출: {lg['spent_usd']:.2f}달러 (약 {lg['spent_usd'] * 1400:,.0f}원) / 상한 {self.budget:.2f}")
        for n in self.state["notes"][-10:]:
            print(f"- {n['text']}")
        for name in ("09_PD_크레딧검토.md", "10_크레딧리포트.md", "11_기술QC.md", "12_컴플라이언스.md",
                     "13_최종컷검수.md", "14_배급패키지.md"):
            if (self.out / name).exists():
                print(f"{name}: {self.out / name}")
        bp = self.board_prep()
        if bp:
            print(bp.strip())
        rc = self.out / "media" / "rough_cut.mp4"
        if rc.exists():
            print(f"러프컷: {rc}")


def main() -> None:
    ap = argparse.ArgumentParser(description="기획부터 러프컷까지 자동 파이프라인")
    ap.add_argument("brief", nargs="?", help="프로젝트 개요 (새로 시작할 때)")
    ap.add_argument("--brief-file")
    ap.add_argument("--out", help="결과 폴더 (생략하면 현재 프로젝트: python projects.py current)")
    ap.add_argument("--budget", type=float, default=PCFG.get("budget_usd", 30), help="생성 누적 예상 지출 상한(USD)")
    ap.add_argument("--yes", action="store_true", help="영상 단계 전 승인 질문 생략")
    ap.add_argument("--workers", type=int, default=PCFG.get("workers", 4))
    ap.add_argument("--max-qc-rounds", type=int, default=None,
                    help="컷당 재생성 최대 횟수 (큐레이션 루프 시도 상한 = 이 값 + 1, 기본은 media_config.json curation.max_attempts)")
    ap.add_argument("--stop-after", choices=STAGES + list(OLD_STAGES))
    ap.add_argument("--redo", default="", help="다시 실행할 단계 (쉼표 구분)")
    ap.add_argument("--pd", choices=["advise", "auto", "off"], default=PCFG.get("pd_mode", "advise"),
                    help="PD 크레딧 검토: advise=절감안을 보여 주고 물어봄, auto=자동 반영, off=검토 안 함")
    ap.add_argument("--dry-run", action="store_true", help="회의만 모의 실행 (생성 단계는 --stop-after meeting과 함께 쓰세요)")
    a = ap.parse_args()
    brief = Path(a.brief_file).read_text(encoding="utf-8") if a.brief_file else a.brief
    import projects
    out = Path(a.out) if a.out else projects.current()
    if out is None:
        raise SystemExit("프로젝트를 먼저 정하세요: python projects.py new \"제목\" 또는 use <id>")
    if not brief and not (out / "회의록.md").exists():
        raise SystemExit("새 프로젝트는 개요가 필요합니다.")
    Pipeline(out, brief, a.budget, a.yes, a.workers, a.max_qc_rounds, a.dry_run, a.pd).run(
        a.stop_after, [x for x in a.redo.split(",") if x])


if __name__ == "__main__":
    main()
