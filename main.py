"""실행 예:
  python main.py "서울의 마지막 공중전화 부스를 지키는 노인과 배달 라이더 청년의 이야기. 30분 단편영화."
  python main.py --brief-file brief.txt --interactive
  python main.py "..." --dry-run          # API 호출 없이 흐름만 확인
"""

import argparse
from datetime import datetime
from pathlib import Path

from crew import PHASES, CrewMeeting


def main() -> None:
    p = argparse.ArgumentParser(description="제작진 멀티 에이전트 기획·시나리오 개발")
    p.add_argument("brief", nargs="?", help="프로젝트 개요(아이디어, 포맷, 분량, 예산 등)")
    p.add_argument("--brief-file", help="개요가 담긴 텍스트 파일")
    p.add_argument("--out", help="결과 폴더 (기본: output/날짜시간)")
    p.add_argument("--phases", help="실행할 단계 키를 쉼표로: " + ",".join(ph.key for ph in PHASES))
    p.add_argument("--discussion-effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--writing-effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--interactive", action="store_true", help="단계마다 사용자 코멘트를 받음")
    p.add_argument("--dry-run", action="store_true", help="API 호출 없이 흐름 테스트")
    a = p.parse_args()

    brief = Path(a.brief_file).read_text(encoding="utf-8") if a.brief_file else a.brief
    if not brief:
        brief = input("프로젝트 개요를 입력하세요: ").strip()
    out = Path(a.out or f"output/{datetime.now():%Y%m%d_%H%M%S}")

    CrewMeeting(
        brief, out,
        discussion_effort=a.discussion_effort,
        writing_effort=a.writing_effort,
        dry_run=a.dry_run,
        interactive=a.interactive,
    ).run(only=a.phases.split(",") if a.phases else None)


if __name__ == "__main__":
    main()
