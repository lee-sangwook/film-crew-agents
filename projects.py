"""프로젝트 단위 관리: 작품마다 고유 폴더·ID를 두고, 한 세션에서는 '현재 프로젝트' 하나만 다룬다.

  python projects.py new "공중전화"            → output/20261129_공중전화/ 생성 + 현재 프로젝트로 지정
  python projects.py list                       → 프로젝트 목록 (현재 프로젝트 표시)
  python projects.py use <id 또는 폴더 이름>     → 현재 프로젝트 바꾸기
  python projects.py current                    → 현재 프로젝트 폴더 경로만 출력 (스크립트에서 사용)
  python projects.py archive <id>               → 보관 처리 (목록에서 흐리게, 파일은 그대로)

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


def main() -> None:
    ap = argparse.ArgumentParser(description="프로젝트 관리")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("new"); a.add_argument("title"); a.add_argument("--brief", default="")
    sub.add_parser("list")
    a = sub.add_parser("use"); a.add_argument("key")
    sub.add_parser("current")
    a = sub.add_parser("archive"); a.add_argument("key")
    a = sub.add_parser("show"); a.add_argument("key", nargs="?")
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
    elif args.cmd == "show":
        d = find(args.key) if args.key else current()
        print(json.dumps(info(d), ensure_ascii=False, indent=2) if d else "현재 프로젝트 없음")


if __name__ == "__main__":
    main()
