"""핵심 컷 멀티 테이크 (v0.4.0, 조연출·감독·PD): 핵심 컷을 여러 번 생성해 가장 좋은 테이크를 고른다.

  python takes.py plan   <폴더>                 테이크 계획·추가 크레딧 견적 (생성 안 함)
  python takes.py generate <폴더> [--yes] [--budget 30]   추가 테이크 생성 (크레딧 추가 소모 — 사용자·PD 승인 후)
  python takes.py select <폴더>                 테이크 비교·선택 (감독, PD 배분 kind=take_select) → 21_테이크선택.md
  python takes.py use    <폴더> <컷> <번호>      테이크 직접 지정 (사람의 판단이 우선)
  python takes.py apply  <폴더> <json 파일>      세션 Claude(crew-director)가 돌려준 TAKE_SCHEMA JSON 반영

설정 (media_config.json의 takes): key_takes(컷당 총 테이크 수, 1 = 끔), max_shots(테이크를 늘릴 핵심 컷 수 상한),
tier("key" 또는 "all"). 기본은 꺼져 있다 — 크레딧이 늘어나므로 PD 승인 대상.

테이크 파일: media/takes/<컷>/take1.mp4(처음 통과한 영상), take2.mp4 … 고른 테이크를 media/video/<컷>.mp4에 복사한다
(원본은 테이크 폴더에 그대로). 웹(수동) 서비스로 만들면 같은 이름으로 테이크 폴더에 넣고 select만 실행하면 된다.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import media

CFG = {"key_takes": 1, "max_shots": 4, "tier": "key", **media.CONFIG.get("takes", {})}

TAKE_SCHEMA = {
    "type": "object",
    "properties": {
        "choices": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "shot_id": {"type": "string"},
                    "take": {"type": "integer", "description": "고른 테이크 번호 (1부터)"},
                    "scores": {"type": "array", "items": {"type": "integer"}, "description": "테이크별 점수 1~10 (테이크 순서대로)"},
                    "reason": {"type": "string", "description": "연기·감정 전달, 동작의 자연스러움(모핑·정지), 구도(시작/끝 프레임), 앞뒤 컷 연결 기준"},
                },
                "required": ["shot_id", "take", "scores", "reason"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["choices"],
    "additionalProperties": False,
}


def _dir(out: Path, sid: str | None = None) -> Path:
    d = out / "media" / "takes" / (sid or "")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _shotlist(out: Path) -> dict:
    return json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))


def takes_of(out: Path, sid: str) -> list[Path]:
    d = out / "media" / "takes" / sid
    return sorted(d.glob("take*.mp4"), key=lambda p: int(p.stem[4:] or 0)) if d.exists() else []


def targets(out: Path, sl: dict | None = None) -> list[dict]:
    """테이크를 늘릴 컷: 핵심 컷(또는 전체), 정지 화면이 아닌 컷, 영상이 이미 있는 컷. 상한 max_shots."""
    sl = sl or _shotlist(out)
    vdir = out / "media" / "video"
    shots = [s for s in sl["shots"] if not s.get("skip_video") and (CFG["tier"] == "all" or s["tier"] == "key")
             and (media._find_any(vdir, s["shot_id"]) or takes_of(out, s["shot_id"]))]
    return shots[: int(CFG["max_shots"])]


def plan(out: Path, quiet: bool = False) -> dict:
    n = int(CFG["key_takes"])
    sl = _shotlist(out)
    rows, usd = [], 0.0
    if n > 1:
        for s in targets(out, sl):
            have = max(1, len(takes_of(out, s["shot_id"])))
            extra = max(0, n - have)
            p = media.PROVIDERS[media.video_provider_for(s)]
            secs = media._clip_seconds(p, s["duration_sec"])
            cost = extra * secs * p.get("usd_per_second", 0)
            usd += cost
            rows.append({"shot_id": s["shot_id"], "have": have, "extra": extra, "provider": media.video_provider_for(s),
                         "manual": p.get("api") == "manual", "usd": round(cost, 2)})
    res = {"takes_per_shot": n, "shots": rows, "usd": round(usd, 2)}
    if not quiet:
        if n <= 1:
            print("멀티 테이크 꺼짐 (media_config.json takes.key_takes = 1). 켜려면 2~3으로 — 크레딧이 늘어나므로 PD 승인 대상.")
        else:
            print(f"테이크 계획: 컷당 {n}테이크 · 대상 {len(rows)}컷 · 추가 {sum(r['extra'] for r in rows)}건 · 약 {usd:.2f}달러 (약 {usd * 1400:,.0f}원)")
            for r in rows:
                print(f"  {r['shot_id']}: 있음 {r['have']} → 추가 {r['extra']} ({r['provider']}{', 웹 수동' if r['manual'] else ''}) {r['usd']:.2f}달러")
    return res


def _seed_take1(out: Path, sid: str) -> None:
    """지금 쓰고 있는 영상을 take1로 보관 (처음 한 번)."""
    if takes_of(out, sid):
        return
    v = media._find_any(out / "media" / "video", sid)
    if v:
        shutil.copy2(v, _dir(out, sid) / "take1.mp4")


def generate(out: Path, assume_yes: bool = False, budget: float | None = None, workers: int = 2) -> dict:
    """추가 테이크 생성. media.generate로 같은 프롬프트를 다시 돌리고 결과를 테이크 폴더로 옮긴다 (예산·장부·매니페스트 공통)."""
    pl = plan(out)
    todo = [r for r in pl["shots"] if r["extra"] > 0]
    res = {"done": 0, "failed": [], "manual": [r["shot_id"] for r in todo if r["manual"]]}
    if not todo:
        return res
    if not assume_yes and input(f"추가 테이크 {sum(r['extra'] for r in todo)}건, 약 {pl['usd']:.2f}달러. 실행할까요? (y/N) ").strip().lower() != "y":
        print("취소했습니다.")
        return res
    sl = _shotlist(out)
    vdir = out / "media" / "video"
    for r in todo:
        sid = r["shot_id"]
        _seed_take1(out, sid)
        if r["manual"]:
            print(f"  {sid}: 웹(수동) 서비스 — 같은 프롬프트로 {r['extra']}개 더 만들어 media/takes/{sid}/take2.mp4 … 로 넣으세요")
            continue
        keep = _dir(out, sid) / "_current.mp4"
        cur = media._find_any(vdir, sid)
        if cur:
            shutil.copy2(cur, keep)
        for _ in range(r["extra"]):
            k = len(takes_of(out, sid)) + 1
            g = media.generate(out, sl, "video", None, None, assume_yes=True, budget=budget, workers=workers,
                               skip_existing=False, only={sid})
            new = media._find_any(vdir, sid)
            if g["done"] and new:
                shutil.move(str(new), _dir(out, sid) / f"take{k}.mp4")
                res["done"] += 1
            else:
                res["failed"].append(sid)
                break
        if keep.exists():  # 고르기 전까지는 원래 영상을 그대로 쓴다
            shutil.move(str(keep), vdir / f"{sid}.mp4")
    print(f"테이크 생성: {res['done']}건" + (f" · 실패 {len(res['failed'])}" if res["failed"] else "")
          + (f" · 웹 수동 {len(res['manual'])}컷" if res["manual"] else "") + " → 다음: python takes.py select")
    return res


def _frames(out: Path, sid: str, take: Path) -> list[Path]:
    L = media._duration(take) or 4.0
    d = out / "media" / "takes" / sid / "frames"
    d.mkdir(parents=True, exist_ok=True)
    res = []
    for tag, t in (("a", 0.3), ("b", L / 2), ("c", max(0.0, L - 0.3))):
        f = d / f"{take.stem}_{tag}.jpg"
        if not f.exists() or f.stat().st_mtime < take.stat().st_mtime:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(take), "-frames:v", "1",
                            "-vf", "scale=640:-2", str(f)], check=False)
        if f.exists():
            res.append(f)
    return res


def select_content(out: Path) -> list[dict]:
    from roles import profile_text
    sl = _shotlist(out)
    shots = {s["shot_id"]: s for s in sl["shots"]}
    content = [{"type": "text", "text": (
        "[테이크 선택] 당신은 감독입니다(조연출·편집감독 의견 반영). 핵심 컷마다 여러 테이크의 시작·중간·끝 프레임을 보고 가장 좋은 테이크를 고르세요.\n"
        "기준 순서: ① 연기·감정 전달(샷 리스트 performance·emotion) ② 동작의 자연스러움(모핑·손·얼굴 깨짐·정지) "
        "③ 구도(start_frame·end_frame) ④ 앞뒤 컷 연결(화면 방향 blocking). 테이크마다 1~10점.\n\n"
        f"{profile_text('director', include_qc=False)}")}]
    for sid in sorted(d.name for d in (out / "media" / "takes").iterdir() if d.is_dir()) if (out / "media" / "takes").exists() else []:
        tk = takes_of(out, sid)
        if len(tk) < 2:
            continue
        s = shots.get(sid, {})
        content.append({"type": "text", "text": f"## {sid} — {s.get('summary', '')} · 감정 {s.get('emotion', '')} · "
                                                f"연기 {s.get('performance', '')} · 시작 {s.get('start_frame', '')} · 끝 {s.get('end_frame', '')} · "
                                                f"방향 {s.get('blocking', '')}"})
        for t in tk:
            for f in _frames(out, sid, t):
                content += [{"type": "text", "text": f"{sid} {t.stem} {f.stem[-1]}"}, media._image_block(f)]
    return content


def apply(out: Path, data: dict) -> dict:
    vdir = out / "media" / "video"
    vdir.mkdir(parents=True, exist_ok=True)
    log = {"at": datetime.now().isoformat(timespec="seconds"), "by": data.get("_by", "?"), "choices": []}
    for c in data["choices"]:
        tk = takes_of(out, c["shot_id"])
        if not tk:
            continue
        k = min(max(1, int(c["take"])), len(tk))
        shutil.copy2(tk[k - 1], vdir / f"{c['shot_id']}.mp4")
        log["choices"].append({**c, "take": k, "file": str(tk[k - 1].relative_to(out))})
    (_dir(out) / "takes.json").write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    write_doc(out, log)
    return log


def write_doc(out: Path, log: dict) -> None:
    lines = ["# 테이크 선택", "", f"(판정: {log['by']}, {log['at']}) — 바꾸려면 `python takes.py use <폴더> <컷> <번호>` 후 "
             "`python pipeline.py --redo edit_plan,grade,assemble,sound,spotting,master`", "",
             "| 컷 | 고른 테이크 | 점수 | 이유 |", "|---|---|---|---|"]
    lines += [f"| {c['shot_id']} | take{c['take']} | {', '.join(map(str, c.get('scores', [])))} | {c.get('reason', '')} |" for c in log["choices"]]
    (out / "21_테이크선택.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def pending_select(out: Path) -> list[str]:
    """테이크가 2개 이상인데 아직 고르지 않았거나, 고른 뒤 테이크가 늘어난 컷."""
    root = out / "media" / "takes"
    if not root.exists():
        return []
    j = root / "takes.json"
    when = j.stat().st_mtime if j.exists() else 0
    return [d.name for d in sorted(root.iterdir()) if d.is_dir() and len(takes_of(out, d.name)) >= 2
            and max(t.stat().st_mtime for t in takes_of(out, d.name)) > when]


def select(out: Path, dry_run: bool = False) -> dict | None:
    """테이크 선택 (PD 배분 kind=take_select, 기본 Claude). 세션 모드에서 Claude 담당이면 llm.NeedsClaude."""
    if not pending_select(out):
        print("고를 테이크가 없습니다 (테이크 2개 이상인 컷 없음).")
        return None
    if dry_run:
        data = {"choices": [{"shot_id": s, "take": 1, "scores": [], "reason": "dry-run"} for s in pending_select(out)], "_by": "dry_run"}
    else:
        import llm
        data = llm.structured(select_content(out), TAKE_SCHEMA, "take_select", out, "takes", role="director", max_tokens=6000)
    log = apply(out, data)
    print(f"테이크 선택: {len(log['choices'])}컷 → 21_테이크선택.md")
    return log


def use(out: Path, sid: str, k: int) -> None:
    j = _dir(out) / "takes.json"
    prev = json.loads(j.read_text(encoding="utf-8")) if j.exists() else {"choices": []}
    choices = [c for c in prev.get("choices", []) if c["shot_id"] != sid]
    choices.append({"shot_id": sid, "take": k, "scores": [], "reason": "사람이 직접 지정"})
    apply(out, {"choices": choices, "_by": "사람"})
    print(f"{sid}: take{k} 사용")


def main() -> None:
    ap = argparse.ArgumentParser(description="핵심 컷 멀티 테이크")
    ap.add_argument("command", choices=["plan", "generate", "select", "use", "apply"])
    ap.add_argument("out_dir")
    ap.add_argument("shot_id", nargs="?")
    ap.add_argument("take", nargs="?", type=int)
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--budget", type=float)
    a = ap.parse_args()
    out = Path(a.out_dir)
    if a.command == "plan":
        plan(out)
    elif a.command == "generate":
        generate(out, a.yes, a.budget)
    elif a.command == "select":
        select(out)
    elif a.command == "apply":
        if not a.shot_id:
            raise SystemExit("사용법: python takes.py apply <폴더> <json 파일>")
        d = json.loads(Path(a.shot_id).read_text(encoding="utf-8"))
        d.setdefault("_by", "claude")
        print(f"테이크 선택 반영: {len(apply(out, d)['choices'])}컷 → 21_테이크선택.md")
    else:
        if not a.shot_id or not a.take:
            raise SystemExit("사용법: python takes.py use <폴더> <컷> <번호>")
        use(out, a.shot_id, a.take)


if __name__ == "__main__":
    main()
