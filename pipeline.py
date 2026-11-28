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

    # ---------- 단계
    def meeting(self) -> None:
        todo = []
        for ph in PHASES:
            target = "06_샷리스트.json" if ph.key == "visual" else (ph.deliverable[1] if ph.deliverable else None)
            if not target or not (self.out / target).exists():
                todo.append(ph.key)
        if not todo:
            print("  회의 산출물이 모두 있습니다.")
            return
        brief = self.brief or (self.out / "회의록.md").read_text(encoding="utf-8").split("## 프로젝트 개요\n", 1)[-1][:2000]
        print(f"  진행할 회의 단계: {', '.join(todo)}")
        CrewMeeting(brief, self.out, dry_run=self.dry_run).run(only=todo)
        media.export(self.out, self.shotlist)

    def images(self) -> None:
        r = self.gen("images", "images")
        if r["failed"]:
            self.note(f"이미지 실패 {len(r['failed'])}건: {', '.join(r['failed'][:8])}")

    def qc(self) -> None:
        only = None
        for rnd in range(1, self.max_qc_rounds + 1):
            print(f"  검수 {rnd}회차" + (f" (재생성한 {len(only)}장만)" if only else ""))
            media.review(self.out, self.shotlist, only=only)
            media.consistency(self.out, self.shotlist, only=only)
            items = json.loads((self.out / "media" / "review.json").read_text(encoding="utf-8"))
            retakes = {x["name"] for x in items if x["verdict"] == "retake"}
            if not retakes:
                print("  모든 이미지가 검수를 통과했습니다.")
                return
            if rnd == self.max_qc_rounds:
                self.note(f"검수 {rnd}회 후에도 재생성 판정 {len(retakes)}장이 남았습니다: {', '.join(sorted(retakes)[:8])} "
                          "(07_콘티검수.md, 08_엘리먼트일관성.md 확인)")
                return
            self.gen("qc", "images", retake_only=True)
            only = retakes

    def video_general(self) -> None:
        r = self.gen("video_general", "video", tier="general")
        if r["failed"]:
            self.note(f"일반 컷 영상 실패 {len(r['failed'])}건: {', '.join(r['failed'][:8])}")

    def video_qc(self) -> None:
        if not media.shutil.which("ffmpeg"):
            self.note("ffmpeg가 없어 영상 프레임 검사를 건너뜁니다.")
            return
        general = {s["shot_id"] for s in self.shotlist["shots"] if s["tier"] == "general"}
        rv = self.out / "media" / "review.json"
        rv.write_text("[]", encoding="utf-8")  # 이번 검사 결과만 남기기
        n = media.consistency(self.out, self.shotlist, include_video=True, only=general, frames_only=True)
        if n:
            self.gen("video_qc", "video", tier="general", retake_only=True)

    def video_key(self) -> None:
        r = self.gen("video_key", "video", tier="key")
        if r["manual"]:
            self.note(f"핵심 컷 {len(r['manual'])}개는 웹 수동 생성 대상입니다: media/export/manual/가이드.md 참고 → "
                      "`python media.py import ... --from <다운로드폴더>` 후 `--redo assemble`")
        if r["failed"]:
            self.note(f"핵심 컷 영상 실패 {len(r['failed'])}건: {', '.join(r['failed'][:8])}")

    def voice(self) -> None:
        r = self.gen("voice", "voice")
        if r["failed"]:
            self.note(f"음성 실패 {len(r['failed'])}건")

    def assemble(self) -> None:
        media.assemble(self.out, self.shotlist)
        post.edl(self.out)

    def rights_check(self) -> None:
        if self.dry_run:
            return
        d = qc.compliance(self.out)
        self._compliance_gate(d, "대본·엘리먼트 단계")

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
        if self.dry_run:
            return
        d = qc.final_review(self.out)
        if d and any(n["action"] == "regenerate" for n in d["notes"]):
            self.note("최종 컷 검수에서 재생성 제안이 있습니다 — 13_최종컷검수.md 확인 후 "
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
        self._compliance_gate(qc.compliance(self.out), "완성본")

    def deliver(self) -> None:
        dlv.deliver(self.out)

    def report(self) -> None:
        pdbudget.report(self.out, self.shotlist, self.budget)

    # ---------- PD 크레딧 검토
    def pd_checkpoint(self, stage: str) -> bool:
        """False를 돌려주면 파이프라인을 멈춘다."""
        if self.pd_mode == "off":
            return True
        upcoming = [s for s in STAGES[STAGES.index(stage):] if s in pdbudget.STAGE_WHAT]
        print(f"\n\033[35m▶ PD 크레딧 검토 ({STAGE_KO[stage]} 직전)\033[0m")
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
                if st in PD_CHECKPOINTS and not self.pd_checkpoint(st):
                    self.save()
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
        rc = self.out / "media" / "rough_cut.mp4"
        if rc.exists():
            print(f"러프컷: {rc}")


def main() -> None:
    ap = argparse.ArgumentParser(description="기획부터 러프컷까지 자동 파이프라인")
    ap.add_argument("brief", nargs="?", help="프로젝트 개요 (새로 시작할 때)")
    ap.add_argument("--brief-file")
    ap.add_argument("--out", required=True, help="결과 폴더 (같은 폴더로 다시 실행하면 이어서 진행)")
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
    out = Path(a.out)
    if not brief and not (out / "회의록.md").exists():
        raise SystemExit("새 프로젝트는 개요가 필요합니다.")
    Pipeline(out, brief, a.budget, a.yes, a.workers, a.max_qc_rounds, a.dry_run, a.pd).run(
        a.stop_after, [x for x in a.redo.split(",") if x])


if __name__ == "__main__":
    main()
