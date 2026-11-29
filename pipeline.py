"""원클릭 자동 파이프라인: 회의(1~6단계) → 기준 이미지·콘티 → 검수 루프 → 영상 → 영상 검수 → 핵심 컷 → 음성 → 러프컷.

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
    # 기획·프리프로덕션
    "meeting", "rights_check",
    # 프로덕션 (이미지 → 검수 → 음성 → 애니매틱 → 영상)
    "images", "qc", "voice", "animatic", "video_general", "video_qc", "video_key", "sound",
    # 포스트프로덕션
    "assemble", "master",
    # QC
    "final_review", "tech_qc", "compliance",
    # 배급
    "deliver", "report",
]
PD_CHECKPOINTS = ["images", "video_general", "video_key", "sound"]  # 이 단계 직전에 PD가 크레딧 지출을 검토
STAGE_KO = {
    "meeting": "제작 회의 (1~6단계)", "images": "기준 이미지·콘티 생성", "qc": "콘티 검수·일관성 루프",
    "video_general": "일반 컷 영상", "video_qc": "영상 프레임 일관성 검사·재생성", "video_key": "핵심 컷 영상",
    "voice": "대사 음성", "assemble": "러프컷 편집", "report": "PD 크레딧 효율 리포트",
    "rights_check": "권리·정책 사전 점검 (대본·엘리먼트)", "animatic": "애니매틱 (콘티+음성)", "sound": "사운드 트랙 (음악·배경음·효과음)",
    "master": "마스터링 (사운드 믹스·자막·음량)", "final_review": "최종 컷 검수", "tech_qc": "기술 QC",
    "compliance": "컴플라이언스 (완성본)", "deliver": "배급 패키지",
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
        try:
            import board
            board.export(self.out, None, None, changed_only=True)
            n = sum(len(b) for b in json.loads((self.out / "board_sync" / "batches.json").read_text(encoding="utf-8"))["batches"])
        except Exception as e:  # 보드 준비 실패가 제작을 막지 않게
            return f"\n\n(보드 동기화 준비 실패: {e})"
        if not n:
            return ""
        return (f"\n\n## 제작 보드 자동 업데이트 (먼저)\n바뀐 문서 {n}건: `{self.out}/board_sync/batches.json`의 묶음마다 ArtifactData batch로 "
                f"보드에 쓰고 `python board.py sent {self.out}`. 보드에서 사람이 고친 문서는 덮어쓰지 않는다(production-meeting 스킬 참고).")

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

    def mcp_stage(self, stage: str) -> None:
        import credits
        credits.plan(self.out, stage)
        todo = credits.pending(self.out, stage)
        if not todo:
            print(f"  {stage}: MCP 생성 작업이 모두 끝났습니다.")
            return
        st = credits.status(self.out)
        self.handoff(f"MCP 생성 — {STAGE_KO.get(stage, stage)} {len(todo)}건", f"""
작업 목록: `media/mcp_jobs/{stage}.json` (남은 것: `python credits.py pending {self.out} --stage {stage}`)
현재 크레딧: {json.dumps(st, ensure_ascii=False)}

순서 (mcp-production 스킬 — 작업마다 service 필드의 서비스를 쓴다):
1. 잔액 확인 → `python credits.py balance {self.out} <서비스> <잔액>`
   higgsfield: `balance` · kling: `query_membership_and_credits` · runway: `whoami`의 credits.total
2. 견적 → 단계 합계로 `python credits.py check {self.out} <서비스> <최대 단가> --stage-total <합계>`
   higgsfield: estimate_*_cost · runway: credit_policy.json의 price_table · kling: price_table 실측값(없으면 첫 1건만 시험 승인)
   exit 2(⛔)면 멈추고 알림, exit 3(✋)이면 합계를 보여 주고 사용자 승인 후 진행
3. 생성 (start_image는 각 서비스 업로드 도구로 올림). 유료 구매·충전·플랜 변경은 절대 하지 않는다.
4. 결과를 `target`으로 내려받고 잔액을 다시 확인해
   `python credits.py record {self.out} <서비스> <name> <실제 차감> --balance-after <잔액> --job-id <id>`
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
그다음 `/production-meeting`으로 다음 단계를 진행해 결과 폴더 `{self.out}`에 저장하세요: {', '.join(todo)}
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

    def images(self) -> None:
        if self.mcp:
            return self.mcp_stage("images")
        r = self.gen("images", "images")
        if r["failed"]:
            self.note(f"이미지 실패 {len(r['failed'])}건: {', '.join(r['failed'][:8])}")

    def _flagged(self) -> tuple[list[str], list[str]]:
        """review.json에서 (Claude 결정이 필요한 재생성 후보, 결정이 끝난 재생성 대상)."""
        import llm
        rv = self.out / "media" / "review.json"
        items = json.loads(rv.read_text(encoding="utf-8")) if rv.exists() else []
        need_claude = llm.route("review", "qc", "pd", self.out) == "claude"
        retake = [x for x in items if x.get("verdict") == "retake"]
        flagged = [x["name"] for x in retake if need_claude and x.get("by") in ("minimax", "gemini")]
        confirmed = [x["name"] for x in retake if x["name"] not in flagged]
        return flagged, confirmed

    def _decide_retakes(self, what: str) -> list[str]:
        """1차 검수(MiniMax·Gemini)의 재생성 후보를 Claude가 확정한다. 확정된 재생성 대상 목록을 돌려준다."""
        flagged, confirmed = self._flagged()
        if not flagged:
            return confirmed
        if self.session:
            self.handoff(f"{what} 재생성 결정 — 후보 {len(flagged)}개 (세션 Claude, 핵심 결정)", f"""
1차 검수(MiniMax, 영상은 Gemini)가 끝났습니다 (`07_콘티검수.md`, `08_엘리먼트일관성.md`). 통과 판정은 그대로 두고, 재생성 후보만 결정합니다.
후보: {', '.join(flagged)}
1. 후보 이미지(media/images/<이름>.* 또는 media/frames/<이름>_a|b|c.jpg)와 기준 이미지(sheet_/loc_/prop_)를 Read로 보고
   `media/review.json`의 해당 항목에 최종 판정을 씁니다: 재생성이 꼭 필요하면 verdict "retake"(prompt_fix 보완),
   사소하면 verdict "pass". 결정한 항목에는 "by": "claude"를 넣습니다.
2. 재생성은 크레딧을 쓰므로 영상으로 만들었을 때 실제로 문제가 될 때만 retake로 확정합니다.""")
        media.review(self.out, self.shotlist, only=set(flagged), kind="review")
        return self._flagged()[1]

    def qc(self) -> None:
        import llm
        rv = self.out / "media" / "review.json"
        for rnd in range(1, self.max_qc_rounds + 2):
            if not rv.exists() or not (self.out / "07_콘티검수.md").exists():
                try:  # 1차 검수 (PD 배분: MiniMax — 세션 모드에서도 자동으로 돈다)
                    media.review(self.out, self.shotlist)
                    media.consistency(self.out, self.shotlist)
                except llm.NeedsClaude:
                    self.handoff("콘티 검수·엘리먼트 일관성 (세션 Claude)", f"""
1. `media/images/`의 기준 이미지(sheet_/loc_/prop_)와 콘티(S..)를 직접 보고 검수합니다 (media.py의 REVIEW_SCHEMA·CONSISTENCY_SCHEMA 기준,
   역할별 qc 체크리스트는 roles.py). 엘리먼트 북(06_엘리먼트북.md)의 고정 요소·변형과 비교합니다.
2. `07_콘티검수.md`, `08_엘리먼트일관성.md`를 쓰고 `media/review.json`에 [{{name, verdict: pass|retake, issues, prompt_fix, by: "claude"}}]를 저장합니다.""")
            else:  # 다시 만든(review.json에서 지운) 이미지만 1차 재검수
                names = {x["name"] for x in json.loads(rv.read_text(encoding="utf-8"))}
                imgs = {f.stem for f in (self.out / "media" / "images").glob("*.*")}
                missing = imgs - names
                if missing:
                    try:
                        media.review(self.out, self.shotlist, only=missing)
                        media.consistency(self.out, self.shotlist, only=missing)
                    except llm.NeedsClaude:
                        self.handoff("재생성 이미지 검수 (세션 Claude)", f"다시 만든 이미지 {', '.join(sorted(missing))}를 보고 "
                                     "media/review.json에 판정(by: claude)을 추가합니다.")
            retakes = self._decide_retakes("콘티")
            if not retakes:
                print("  모든 이미지가 검수를 통과했습니다.")
                return
            if rnd > self.max_qc_rounds:
                self.note(f"검수 {self.max_qc_rounds}회 후에도 재생성 대상 {len(retakes)}장이 남았습니다: {', '.join(retakes[:8])} "
                          "(07_콘티검수.md, 08_엘리먼트일관성.md 확인)")
                return
            if self.session:
                self.handoff(f"콘티 재생성 {len(retakes)}장 (MCP, 크레딧 확인)", f"""
확정된 재생성 대상: {', '.join(retakes)} (media/review.json의 prompt_fix 반영)
mcp-production 스킬대로 크레딧 확인·승인 후 다시 생성해 같은 이름으로 저장하고, review.json에서 해당 항목을 지운 뒤 다시 실행하면
그 이미지들만 MiniMax가 다시 1차 검수합니다. 재생성은 최대 {self.max_qc_rounds}회.""")
            self.gen("qc", "images", retake_only=True)
            media.review(self.out, self.shotlist, only=set(retakes))  # 다시 만든 것만 1차 재검수
            media.consistency(self.out, self.shotlist, only=set(retakes))

    def video_general(self) -> None:
        if self.mcp:
            return self.mcp_stage("video_general")
        r = self.gen("video_general", "video", tier="general")
        if r["failed"]:
            self.note(f"일반 컷 영상 실패 {len(r['failed'])}건: {', '.join(r['failed'][:8])}")

    def video_qc(self) -> None:
        import llm
        if not media.shutil.which("ffmpeg"):
            self.note("ffmpeg가 없어 영상 프레임 검사를 건너뜁니다.")
            return
        vids = sorted((self.out / "media" / "video").glob("*.mp4")) if (self.out / "media" / "video").exists() else []
        if not vids:
            return
        general = {s["shot_id"] for s in self.shotlist["shots"] if s["tier"] == "general"}
        rep08 = self.out / "08_엘리먼트일관성.md"
        if not (rep08.exists() and rep08.stat().st_mtime >= max(v.stat().st_mtime for v in vids)):
            rv = self.out / "media" / "review.json"
            rv.write_text("[]", encoding="utf-8")  # 이번 검사 결과만 남기기
            try:  # 1차: 영상 일관성 (Gemini 영상 전체 · 안 되면 MiniMax 프레임)
                media.consistency(self.out, self.shotlist, include_video=True, only=general, frames_only=True)
            except llm.NeedsClaude:
                for v in vids:
                    media._video_frames(self.out, v.stem)
                self.handoff("영상 프레임 일관성 검사 (세션 Claude)", """
`media/frames/<shot>_a|b|c.jpg`(시작·중간·끝 프레임)를 기준 이미지(media/images/sheet_·loc_·prop_)와 비교해
인물 얼굴·헤어·의상, 장소, 소품이 같은지 확인하고 `08_엘리먼트일관성.md`를 갱신합니다.
불일치 컷은 MCP로 다시 생성(크레딧 확인)하거나, 사용자에게 보여 주고 그대로 둘지 묻습니다.""")
        retakes = self._decide_retakes("일반 컷 영상")
        if not retakes:
            return
        if self.session:
            self.handoff(f"일반 컷 영상 재생성 {len(retakes)}컷 (MCP, 크레딧 확인)", f"""
확정된 재생성 대상: {', '.join(retakes)} — mcp-production 스킬대로 크레딧 확인·승인 후 다시 생성하고
media/review.json에서 해당 항목을 지운 뒤 다시 실행합니다. 그대로 두기로 하면 verdict를 "accepted"로 바꿉니다.""")
        self.gen("video_qc", "video", tier="general", retake_only=True)

    def video_key(self) -> None:
        if self.mcp:
            return self.mcp_stage("video_key")
        r = self.gen("video_key", "video", tier="key")
        if r["manual"]:
            self.note(f"핵심 컷 {len(r['manual'])}개는 웹 수동 생성 대상입니다: media/export/manual/가이드.md 참고 → "
                      "`python media.py import ... --from <다운로드폴더>` 후 `--redo assemble`")
        if r["failed"]:
            self.note(f"핵심 컷 영상 실패 {len(r['failed'])}건: {', '.join(r['failed'][:8])}")

    def voice(self) -> None:
        if self.mcp:
            return self.mcp_stage("voice")
        r = self.gen("voice", "voice")
        if r["failed"]:
            self.note(f"음성 실패 {len(r['failed'])}건")

    def assemble(self) -> None:
        media.assemble(self.out, self.shotlist)
        post.edl(self.out)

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
        if not self.yes and "video_general" in self.approve:
            print("  애니매틱을 확인하세요 (media/animatic.mp4). 이야기 흐름·컷 길이가 괜찮으면 영상 단계로 넘어갑니다.")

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
        if d and any(n["action"] == "regenerate" for n in d["notes"]):
            self.note("최종 컷 검수에서 재생성 결정이 있습니다 — 13_최종컷검수.md 확인 후 "
                      "`python media.py generate <폴더> --what video --retake-only` → `--redo assemble`")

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
        p = pdbudget.report(self.out, self.shotlist, self.budget)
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
        if stage == "images" and d.get("max_qc_rounds") is not None:
            self.max_qc_rounds = max(0, min(self.max_qc_rounds, d["max_qc_rounds"])) if d["max_qc_rounds"] else self.max_qc_rounds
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
        for st in redo:
            self.state["done"].pop(st, None)
        for st in STAGES:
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
    ap.add_argument("--max-qc-rounds", type=int, default=PCFG.get("max_qc_rounds", 2))
    ap.add_argument("--stop-after", choices=STAGES)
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
