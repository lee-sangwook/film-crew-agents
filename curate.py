"""큐레이션 루프 — 이미지·영상을 작은 묶음(웨이브)으로 만들고, 묶음마다 검사·검수·재생성을 돌린다.

    생성(웨이브) → ① 기술 검사(자동·무료) → ② 1차 QC(MiniMax) → ③ 핵심 결정(Claude) → ④ 재생성 또는 통과
                     └ 깨진 파일·비율·길이·검은 화면·멈춘 영상 → 바로 재생성 대상

웨이브
- 이미지: ① 기준 이미지(인물 시트·장소·소품) → 모두 통과해야 ② 콘티로 넘어간다(게이트). 콘티는 승인된 기준 이미지를 참조로 만든다.
- 영상: 파일럿(일반 컷 2개·핵심 컷 1개) → 통과하면 나머지를 묶음(기본 6컷)으로. 묶음마다 QC. 핵심 컷도 같은 루프를 거친다.

규칙
- 컷마다 시도 횟수를 센다. max_attempts(기본 3)를 넘으면 더 만들지 않고 '에스컬레이션' — 프롬프트·엘리먼트 정의부터 고치거나
  그대로 쓸지(accept) 사람이 정한다. 기준 이미지가 에스컬레이션되면 콘티로 넘어가지 않는다.
- 재생성할 파일은 media/rejected/<이름>__v<회차>.<확장자>로 옮겨 둔다(비교·되돌리기용). 재생성 프롬프트에는 누적된 보완 문구가 붙는다.
- 검수 판정은 트랙별로 따로: 이미지 media/review.json, 영상 media/review_video.json.

상태: media/curation.json · 현황 문서: 15_큐레이션현황.md

CLI
  python curate.py status <폴더>                      현황 (15_큐레이션현황.md도 갱신)
  python curate.py check <폴더> [--track images|video] 생성된 파일 기술 검사만 다시
  python curate.py accept <폴더> <이름> [--track video] [--note "..."]   그대로 쓰기로 확정
  python curate.py retake <폴더> <이름> --fix "영어 보완 문구" [--track video]  수동으로 재생성 지정
  python curate.py reset <폴더> <이름> [--track video]  시도 횟수를 0으로 (엘리먼트 정의·프롬프트를 고친 뒤 처음부터)
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import media
from elements import references, shot_uses, variant_for

DEFAULTS = {"max_attempts": 3, "pilot_video_general": 2, "pilot_video_key": 1, "batch_video": 6, "batch_images": 12}
FOLDER = {"images": "images", "video": "video"}
DONE = ("pass", "accepted")


def cfg() -> dict:
    return {**DEFAULTS, **media.CONFIG.get("curation", {})}


def track_of(stage: str) -> str:
    return "images" if stage == "images" else "video"


def review_path(out: Path, track: str) -> Path:
    return out / "media" / ("review.json" if track == "images" else "review_video.json")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------------------------------------------------------------- 상태
def _state_path(out: Path) -> Path:
    return out / "media" / "curation.json"


def load(out: Path) -> dict:
    p = _state_path(out)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"items": {}}


def save(out: Path, st: dict) -> None:
    p = _state_path(out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def item(st: dict, track: str, name: str) -> dict:
    return st["items"].setdefault(f"{track}:{name}", {"track": track, "name": name, "attempt": 1, "status": "new",
                                                      "fixes": [], "history": []})


def _log(it: dict, event: str, detail: str = "", by: str = "") -> None:
    it["history"].append({"at": _now(), "attempt": it["attempt"], "event": event, "detail": detail, "by": by})


def file_of(out: Path, track: str, name: str) -> Path | None:
    return media._find_any(out / "media" / FOLDER[track], name)


def fixes(out: Path, track: str) -> dict[str, str]:
    """재생성 프롬프트에 붙일 누적 보완 문구."""
    st = load(out)
    return {it["name"]: " ".join(dict.fromkeys(it["fixes"])) for it in st["items"].values()
            if it["track"] == track and it["fixes"]}


def _reviews(out: Path, track: str) -> dict[str, dict]:
    p = review_path(out, track)
    return {x["name"]: x for x in json.loads(p.read_text(encoding="utf-8"))} if p.exists() else {}


def _write_reviews(out: Path, track: str, rv: dict[str, dict]) -> None:
    p = review_path(out, track)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(list(rv.values()), ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- 웨이브
def waves(out: Path, stage: str) -> list[tuple[str, list[str]]]:
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    c = cfg()
    if stage == "images":
        refs = [n for n, _, _, _ in references(sl)]
        boards = [s["shot_id"] for s in sl["shots"]]
        b = max(1, c["batch_images"])
        return ([("기준 이미지", refs)] if refs else []) + \
               [(f"콘티 {i // b + 1}", boards[i:i + b]) for i in range(0, len(boards), b)]
    import production  # v0.5.6 컷 목적별 제작 방식: 핵심(hero)은 핵심 컷 단계, 정지·재사용·소리 대체는 만들지 않음
    if production.cfg()["enabled"]:
        ids = [s["shot_id"] for s in sl["shots"] if not production.is_free(s)
               and (production.classify(s) == "hero") == (stage == "video_key")]
    else:
        tier = "general" if stage == "video_general" else "key"
        ids = [s["shot_id"] for s in sl["shots"] if s["tier"] == tier and not s.get("skip_video")]
    pilot = max(1, c[f"pilot_{stage}"])
    b = max(1, c["batch_video"])
    rest = ids[pilot:]
    return ([("파일럿", ids[:pilot])] if ids else []) + [(f"묶음 {i // b + 1}", rest[i:i + b]) for i in range(0, len(rest), b)]


def wave_state(out: Path, track: str, names: list[str]) -> dict[str, list[str]]:
    """웨이브 안의 이름을 상태별로: missing(파일 없음, 만들 것) · unchecked · unreviewed · retake · escalated · done."""
    st = load(out)
    rv = _reviews(out, track)
    res = {k: [] for k in ("missing", "unchecked", "unreviewed", "pending_decision", "escalated", "done")}
    for n in names:
        it = item(st, track, n)
        if it["status"] in DONE:
            res["done"].append(n)
        elif it["status"] == "escalated":
            res["escalated"].append(n)
        elif not file_of(out, track, n):
            res["missing"].append(n)
        elif it["status"] in ("new", "retake"):
            res["unchecked"].append(n)
        elif n not in rv:
            res["unreviewed"].append(n)
        else:
            res["pending_decision"].append(n)
    return res


# ---------------------------------------------------------------- ① 기술 검사 (무료, ffprobe/ffmpeg)
def _probe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                       capture_output=True, text=True)
    try:
        return json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def _ffmpeg_log(path: Path, vf: str) -> str:
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vf", vf, "-an", "-f", "null", "-"],
                          capture_output=True, text=True).stderr


def _target_aspect() -> float:
    e = media.CONFIG.get("edit", {})
    return e.get("width", 1280) / e.get("height", 720)


def tech_issues(out: Path, track: str, name: str, shot: dict | None, is_reference: bool = False) -> list[str]:
    """생성 결과 자동 검사. 문제 목록(한국어)을 돌려준다. ffprobe가 없으면 건너뛴다."""
    f = file_of(out, track, name)
    if f is None:
        return ["파일 없음"]
    if f.stat().st_size < 2048:
        return [f"파일이 너무 작음({f.stat().st_size}바이트) — 다운로드 실패·손상 의심"]
    if not shutil.which("ffprobe"):
        return []
    pr = _probe(f)
    vs = [s for s in pr.get("streams", []) if s.get("codec_type") == "video"]
    if not vs:
        return ["열 수 없는 파일(영상·이미지 스트림 없음) — 손상 의심"]
    w, h = int(vs[0].get("width") or 0), int(vs[0].get("height") or 0)
    issues = []
    if w and h and not is_reference:
        want = _target_aspect()
        if abs(w / h - want) / want > 0.05:
            issues.append(f"화면비 불일치 {w}x{h} (편집 설정 {want:.2f}:1)")
    if track == "images":
        log = _ffmpeg_log(f, "signalstats,metadata=print")
        ymin = [float(x) for x in re.findall(r"signalstats\.YMIN=([\d.]+)", log)]
        ymax = [float(x) for x in re.findall(r"signalstats\.YMAX=([\d.]+)", log)]
        if ymin and ymax and max(ymax) - min(ymin) < 16:
            issues.append("단색·빈 화면")
        return issues
    dur = float(pr.get("format", {}).get("duration") or vs[0].get("duration") or 0)
    want_sec = float((shot or {}).get("duration_sec") or 0)
    if dur <= 0.3:
        return issues + ["재생 길이 0초 — 손상 의심"]
    if want_sec and dur < want_sec * 0.8:
        issues.append(f"길이 부족 {dur:.1f}초 (요청 {want_sec:g}초)")
    black = sum(b - a for a, b in ((float(x), float(y)) for x, y in re.findall(
        r"black_start:([\d.]+)\s+black_end:([\d.]+)", _ffmpeg_log(f, "blackdetect=d=0.3:pix_th=0.10"))))
    if black > dur * 0.4:
        issues.append(f"검은 화면 {black:.1f}초 / {dur:.1f}초")
    frz = _ffmpeg_log(f, f"freezedetect=n=0.002:d={max(1.0, dur * 0.85):.2f}")
    if "freeze_start" in frz and not (shot or {}).get("still_ok"):
        issues.append("움직임 없음(멈춘 영상) — 정지 컷이 의도면 샷에 still_ok: true")
    return issues


def tech_fix(issues: list[str]) -> str:
    txt = " ".join(issues)
    if "화면비" in txt:
        return f"Output must be {media.CONFIG.get('edit', {}).get('width', 1280)}x{media.CONFIG.get('edit', {}).get('height', 720)} aspect ratio."
    if "움직임 없음" in txt:
        return "Clear continuous motion from the first frame; subject and camera must move as described."
    if "길이 부족" in txt:
        return ""  # 같은 길이 설정으로 다시 요청
    return ""


def run_tech(out: Path, track: str, names: list[str], shots: dict[str, dict]) -> tuple[list[str], list[str]]:
    """새로 생긴 파일을 검사한다. (통과, 재생성으로 넘긴 이름)"""
    st = load(out)
    ref_names = set()
    if track == "images":
        sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
        ref_names = {n for n, _, _, _ in references(sl)}
    ok, bad = [], []
    for n in names:
        it = item(st, track, n)
        issues = tech_issues(out, track, n, shots.get(n), is_reference=n in ref_names)
        if issues:
            print(f"  ✗ 기술 검사 {n}: {'; '.join(issues)}")
            _retake(out, st, track, n, tech_fix(issues), "기술 검사: " + "; ".join(issues), "tech")
            bad.append(n)
        else:
            it["status"] = "checked"
            _log(it, "tech_ok")
            ok.append(n)
    save(out, st)
    return ok, bad


# ---------------------------------------------------------------- ④ 재생성 · 통과 · 에스컬레이션
def _retake(out: Path, st: dict, track: str, name: str, fix: str, reason: str, by: str) -> str:
    it = item(st, track, name)
    rv = _reviews(out, track)
    if it["attempt"] >= cfg()["max_attempts"]:
        it["status"] = "escalated"
        _log(it, "escalated", reason, by)
        if name in rv:
            rv[name]["verdict"] = "escalated"
            _write_reviews(out, track, rv)
        return "escalated"
    f = file_of(out, track, name)
    if f:
        rej = out / "media" / "rejected"
        rej.mkdir(parents=True, exist_ok=True)
        f.replace(rej / f"{name}__v{it['attempt']}{f.suffix}")
    if fix:
        it["fixes"].append(fix)
    _log(it, "retake", reason + (f" / 보완: {fix}" if fix else ""), by)
    it["attempt"] += 1
    it["status"] = "retake"
    rv.pop(name, None)  # 새로 만든 파일은 다시 검수
    _write_reviews(out, track, rv)
    return "retake"


def retake(out: Path, track: str, name: str, fix: str, reason: str, by: str) -> str:
    st = load(out)
    r = _retake(out, st, track, name, fix, reason, by)
    save(out, st)
    return r


def accept(out: Path, track: str, name: str, note: str = "", by: str = "user") -> None:
    st = load(out)
    it = item(st, track, name)
    it["status"] = "accepted"
    _log(it, "accepted", note, by)
    rv = _reviews(out, track)
    if name in rv:
        rv[name]["verdict"] = "accepted"
        _write_reviews(out, track, rv)
    save(out, st)


def reset(out: Path, track: str, name: str) -> None:
    st = load(out)
    it = item(st, track, name)
    f = file_of(out, track, name)
    if f:
        rej = out / "media" / "rejected"
        rej.mkdir(parents=True, exist_ok=True)
        f.replace(rej / f"{name}__v{it['attempt']}{f.suffix}")
    _log(it, "reset", f"{it['attempt']}회 시도 후 초기화 (보완 문구 {len(it['fixes'])}개 버림)", "user")
    it.update(attempt=1, status="new", fixes=[])
    rv = _reviews(out, track)
    rv.pop(name, None)
    _write_reviews(out, track, rv)
    save(out, st)


def reopen(out: Path, track: str, name: str, fix: str, issues: list[str], by: str) -> None:
    """통과했던 컷을 재생성 후보로 되돌린다 (시퀀스 검수처럼 컷 연결에서 문제가 나온 경우). 결정은 settle이 한다."""
    st = load(out)
    it = item(st, track, name)
    if it["status"] in ("accepted", "escalated"):
        return
    it["status"] = "checked"
    _log(it, "reopen", "; ".join(issues), by)
    rv = _reviews(out, track)
    rv[name] = {"name": name, "verdict": "retake", "issues": issues, "prompt_fix": fix, "by": by}
    _write_reviews(out, track, rv)
    save(out, st)


def settle(out: Path, track: str, names: list[str], decided_by_claude: bool) -> dict[str, list[str]]:
    """검수 판정(review 파일)을 루프 상태로 옮긴다. 1차(MiniMax·Gemini) retake는 Claude 결정 전이면 건드리지 않는다.
    반환: {"passed", "retake", "escalated", "undecided"}"""
    st = load(out)
    rv = _reviews(out, track)
    res = {"passed": [], "retake": [], "escalated": [], "undecided": []}
    for n in names:
        it = item(st, track, n)
        r = rv.get(n)
        if not r or it["status"] in DONE or it["status"] == "escalated":
            continue
        if r["verdict"] in ("pass", "accepted"):
            it["status"] = "accepted" if r["verdict"] == "accepted" else "pass"
            _log(it, it["status"], "", r.get("by", ""))
            res["passed"].append(n)
        elif r["verdict"] == "retake":
            first_pass = r.get("by") in ("minimax", "gemini", "antigravity")  # 1차 판정 — retake는 Claude가 확정
            if first_pass and not decided_by_claude:
                res["undecided"].append(n)
                continue
            out_ = _retake(out, st, track, n, r.get("prompt_fix", ""), "; ".join(r.get("issues", [])) or "검수 재생성",
                           r.get("by", ""))
            res["escalated" if out_ == "escalated" else "retake"].append(n)
            rv = _reviews(out, track)
    save(out, st)
    return res


# ---------------------------------------------------------------- 현황
def report(out: Path) -> str:
    st = load(out)
    label = {"new": "대기", "retake": "재생성 대기", "checked": "검수 대기", "pass": "✅ 통과", "accepted": "☑️ 그대로 사용",
             "escalated": "⚠️ 에스컬레이션"}
    lines = ["# 큐레이션 현황", "", "이미지·영상을 묶음별로 만들고 ① 기술 검사 → ② 1차 QC → ③ Claude 결정 → ④ 재생성/통과를 반복합니다.",
             f"컷당 최대 {cfg()['max_attempts']}회. 넘으면 에스컬레이션(프롬프트·엘리먼트 정의 수정 또는 그대로 사용 결정).", ""]
    for track, title in (("images", "이미지"), ("video", "영상")):
        its = [it for it in st["items"].values() if it["track"] == track]
        if not its:
            continue
        cnt: dict[str, int] = {}
        for it in its:
            cnt[it["status"]] = cnt.get(it["status"], 0) + 1
        retried = [it for it in its if it["attempt"] > 1]
        lines += [f"## {title} — {len(its)}개", "  ·  ".join(f"{label.get(k, k)} {v}" for k, v in cnt.items()),
                  f"재생성한 항목 {len(retried)}개 · 총 재생성 {sum(it['attempt'] - 1 for it in its)}회", ""]
        hot = [it for it in its if it["attempt"] > 1 or it["status"] == "escalated"]
        if hot:
            lines += ["| 이름 | 상태 | 시도 | 마지막 사유 |", "|---|---|---|---|"]
            for it in sorted(hot, key=lambda x: (x["status"] != "escalated", -x["attempt"])):
                last = next((h for h in reversed(it["history"]) if h["event"] in ("retake", "escalated")), {})
                lines.append(f"| {it['name']} | {label.get(it['status'], it['status'])} | {it['attempt']} | "
                             f"{(last.get('detail') or '').replace('|', '/')[:120]} |")
            lines.append("")
    text = "\n".join(lines) + "\n"
    (out / "15_큐레이션현황.md").write_text(text, encoding="utf-8")
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description="큐레이션 루프 상태·수동 조치")
    ap.add_argument("cmd", choices=["status", "check", "accept", "retake", "reset"])
    ap.add_argument("out")
    ap.add_argument("name", nargs="?")
    ap.add_argument("--track", choices=["images", "video"], default="images")
    ap.add_argument("--fix", default="")
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    out = Path(a.out)
    if a.cmd == "status":
        print(report(out))
    elif a.cmd == "check":
        sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
        shots = {s["shot_id"]: s for s in sl["shots"]}
        names = [f.stem for f in sorted((out / "media" / FOLDER[a.track]).glob("*.*"))] \
            if (out / "media" / FOLDER[a.track]).exists() else []
        ok, bad = run_tech(out, a.track, names, shots)
        print(f"기술 검사: 통과 {len(ok)} · 재생성 대상 {len(bad)}")
    elif a.cmd == "accept":
        accept(out, a.track, a.name, a.note)
        print(f"{a.name}: 그대로 사용으로 확정")
    elif a.cmd == "reset":
        reset(out, a.track, a.name)
        print(f"{a.name}: 초기화 — 다음 실행에서 처음부터 다시 만듭니다")
    elif a.cmd == "retake":
        print(f"{a.name}: {retake(out, a.track, a.name, a.fix, a.note or '수동 지정', 'user')}")
    report(out)


if __name__ == "__main__":
    main()
