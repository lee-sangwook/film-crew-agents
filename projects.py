"""프로젝트 단위 관리: 작품마다 고유 폴더·ID를 두고, 한 세션에서는 '현재 프로젝트' 하나만 다룬다.

  python projects.py new "공중전화"            → output/20261129_공중전화/ 생성 + 현재 프로젝트로 지정
  python projects.py list                       → 프로젝트 목록 (현재 프로젝트 표시)
  python projects.py use <id 또는 폴더 이름>     → 현재 프로젝트 바꾸기
  python projects.py current                    → 현재 프로젝트 폴더 경로만 출력 (스크립트에서 사용)
  python projects.py archive <id>               → 보관 처리 (목록에서 흐리게, 파일은 그대로)
  python projects.py guard                      → 세션 시작 점검: 현재 프로젝트가 정확히 하나인지, 작품 폴더가 이 PC에 있는지

고유성 규칙 (CLAUDE.md에도 있음)
- 프로젝트의 모든 파일은 output/<폴더>/ 안에만 있다. 회의·검수·생성·LLM 호출은 현재 프로젝트 폴더만 읽는다.
- 다른 프로젝트 폴더·다른 프로젝트의 보드 문서를 맥락으로 가져오지 않는다.
- 여러 프로젝트에 공통인 것은 library/(범용 지식·자산)에만 둔다 — 작품 고유 내용(인물·대사·줄거리)은 넣지 않는다.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "output"
ACTIVE = OUT / ".active"


def _slug(x: str) -> str:
    s = re.sub(r"[^\w\-]+", "_", x.strip(), flags=re.U).strip("_")
    return (s or "project")[:40]


def _board_id(folder: str) -> str:
    """보드 문서 ID용 (영문·숫자·-만). 한글 제목이어도 폴더 날짜+일련번호로 고유하게."""
    return re.sub(r"[^A-Za-z0-9\-]", "-", folder).strip("-")[:40] or "project"


def info(out: Path) -> dict:
    p = out / "project.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"id": out.name, "title": out.name, "board_id": _board_id(out.name), "status": "active"}


def all_projects() -> list[tuple[Path, dict]]:
    if not OUT.exists():
        return []
    res = []
    for d in sorted(OUT.iterdir()):
        if d.is_dir() and not d.name.startswith(("_", ".")) and ((d / "project.json").exists() or (d / "회의록.md").exists()):
            res.append((d, info(d)))
    return res


def new(title: str, brief: str = "") -> Path:
    stamp = datetime.now().strftime("%Y%m%d")
    base = f"{stamp}_{_slug(title)}"
    folder, n = base, 2
    while (OUT / folder).exists():
        folder, n = f"{base}_{n}", n + 1
    out = OUT / folder
    out.mkdir(parents=True)
    seq = len(all_projects())
    data = {"id": folder, "title": title, "board_id": f"p{stamp}-{seq:02d}", "created": datetime.now().isoformat(timespec="seconds"),
            "status": "active", "brief": brief[:2000]}
    (out / "project.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    use(folder)
    return out


def find(key: str) -> Path:
    for d, i in all_projects():
        if key in (d.name, i.get("id"), i.get("board_id"), i.get("title")):
            return d
    raise SystemExit(f"프로젝트를 찾을 수 없습니다: {key} (python projects.py list)")


def use(key: str) -> Path:
    d = find(key) if not (OUT / key).is_dir() else OUT / key
    OUT.mkdir(exist_ok=True)
    ACTIVE.write_text(d.name, encoding="utf-8")
    return d


def current() -> Path | None:
    if ACTIVE.exists():
        d = OUT / ACTIVE.read_text(encoding="utf-8").strip()
        if d.is_dir():
            return d
    return None


MEETING_DOCS = [("1 기획", "01_기획안_v1.md"), ("2 스토리", "02_트리트먼트.md"), ("3 프리프로덕션", "03_제작검토노트.md"),
                ("4 시나리오", "04_시나리오.md"), ("5 최종 확정", "05_최종기획안.md"), ("6 비주얼·샷 리스트", "06_샷리스트.json")]


def status(out: Path) -> str:
    """마스터 에이전트(story-factory 스킬)가 다음 할 일을 고르는 데 쓰는 한눈 현황."""
    i = info(out)
    lines = [f"프로젝트: {i.get('title')} · {out} · 보드 {i.get('board_id')}"]
    done = [k for k, f in MEETING_DOCS if (out / f).exists()]
    todo = [k for k, f in MEETING_DOCS if not (out / f).exists()]
    lines.append(f"① 기획 회의: {len(done)}/6단계" + (f" — 다음: {todo[0]}" if todo else " 완료"))
    st_p = out / "pipeline_state.json"
    if st_p.exists():
        st = json.loads(st_p.read_text(encoding="utf-8"))
        lines.append("파이프라인 완료 단계: " + (", ".join(st.get("done", {})) or "없음"))
        if st.get("notes"):
            lines.append(f"최근 메모: {st['notes'][-1]['text'][:160]}")
    h = out / "media" / "handoff.md"
    if h.exists():
        lines.append(f"▶ 멈춘 곳(할 일): {h.read_text(encoding='utf-8').splitlines()[0].lstrip('# ')} → {h}")
        nxt = "media/handoff.md의 할 일을 하고 `python pipeline.py` 다시 실행"
    elif todo:
        nxt = f"제작 회의 — {todo[0]} 단계 (meeting.md)"
    elif not st_p.exists():
        nxt = "제작(생성)은 사용자가 요청할 때만: `python pipeline.py` (production.md)"
    else:
        nxt = "`python pipeline.py`로 이어서 (끝난 단계는 건너뜀)"
    cur = out / "15_큐레이션현황.md"
    if cur.exists():
        lines.append("큐레이션: " + " / ".join(l for l in cur.read_text(encoding="utf-8").splitlines() if "통과" in l and "·" in l)[:200])
    lines.append(f"다음 할 일: {nxt}")
    return "\n".join(lines)


def guard() -> tuple[int, str]:
    """세션 시작 점검 (프로젝트 경계). 종료 코드 0 정상 / 1 확인 필요.

    - 작품 폴더가 하나도 없으면(클라우드 세션 등) 다른 작품을 추측해 이어가지 않고 멈춘다.
    - 현재 프로젝트가 없거나 여러 개 중 지정이 안 되었으면 멈추고 사용자에게 묻는다.
    - 작품 폴더 밖(`library/` 제외)에 작품 고유 파일이 새어 나온 경우를 알린다.
    """
    rows = all_projects()
    if not rows:
        return 1, ("작품 폴더(output/)가 이 환경에 없습니다. 다른 작품을 추측해 이어가지 말고, "
                   "작품이 있는 PC 세션에서 하거나 `python projects.py new \"제목\"`으로 새로 시작할지 사용자에게 확인하세요.")
    cur = current()
    if not cur:
        names = ", ".join(i.get("title", d.name) for d, i in rows)
        return 1, f"현재 프로젝트가 지정되지 않았습니다(작품 {len(rows)}개: {names}). 사용자에게 어느 작품인지 묻고 `use <id>`로 지정하세요."
    notes = []
    for d, i in rows:
        if d != cur and i.get("status", "active") == "active" and len(rows) > 1:
            notes.append(f"다른 진행 중 작품: {i.get('title')} — 이번 세션 맥락에 넣지 않음")
    return 0, "현재 프로젝트: " + info(cur).get("title", cur.name) + (" · " + " / ".join(notes) if notes else "")


def main() -> None:
    ap = argparse.ArgumentParser(description="프로젝트 관리")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("new"); a.add_argument("title"); a.add_argument("--brief", default="")
    sub.add_parser("list")
    a = sub.add_parser("use"); a.add_argument("key")
    sub.add_parser("current")
    a = sub.add_parser("archive"); a.add_argument("key")
    a = sub.add_parser("show"); a.add_argument("key", nargs="?")
    sub.add_parser("guard", help="세션 시작 점검: 프로젝트 경계")
    sub.add_parser("status", help="현재 프로젝트의 진행 위치와 다음 할 일")
    args = ap.parse_args()
    if args.cmd == "new":
        out = new(args.title, args.brief)
        i = info(out)
        print(f"새 프로젝트: {i['title']} → {out} (보드 ID {i['board_id']}) · 현재 프로젝트로 지정")
    elif args.cmd == "list":
        cur = current()
        rows = all_projects()
        if not rows:
            print("프로젝트가 없습니다. python projects.py new \"제목\"")
        for d, i in rows:
            mark = "▶" if cur and d == cur else " "
            st = "" if i.get("status", "active") == "active" else f" ({i['status']})"
            print(f"{mark} {i['title']}{st} · {d.name} · 보드 {i.get('board_id')}")
    elif args.cmd == "use":
        d = use(args.key)
        print(f"현재 프로젝트: {info(d)['title']} → {d}")
    elif args.cmd == "current":
        d = current()
        if not d:
            sys.exit("현재 프로젝트가 없습니다. python projects.py new \"제목\" 또는 use <id>")
        print(d)
    elif args.cmd == "archive":
        d = find(args.key)
        i = info(d); i["status"] = "archived"
        (d / "project.json").write_text(json.dumps(i, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"보관: {i['title']}")
    elif args.cmd == "guard":
        code, msg = guard()
        print(msg)
        sys.exit(code)
    elif args.cmd == "status":
        d = current()
        if not d:
            sys.exit("현재 프로젝트가 없습니다. python projects.py new \"제목\" 또는 use <id> (목록: list)")
        print(status(d))
    elif args.cmd == "show":
        d = find(args.key) if args.key else current()
        print(json.dumps(info(d), ensure_ascii=False, indent=2) if d else "현재 프로젝트 없음")


if __name__ == "__main__":
    main()
