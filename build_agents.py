"""에이전트 동기화: roles.py → 서브에이전트(.claude/agents/crew-*.md), 그리고 마스터 스킬·문서가 실제 코드와 맞는지 검사한다.

  python build_agents.py           roles.py로 crew-* 서브에이전트를 다시 만든다 (roles.py를 고친 뒤)
  python build_agents.py --check   어긋난 곳만 보고 (종료 코드 1). 마스터 스킬이 시작할 때 실행한다.

검사 항목
- crew-* 파일이 roles.py에서 만든 내용과 같은가 (손으로 고친 흔적·오래된 파일)
- 역할에 없는 crew-* 파일이 남아 있지 않은가
- 스킬 폴더의 문서가 가리키는 스크립트(`python x.py`)·참고 파일(`*.md`)이 실제로 있는가
- 없어진 스킬 이름(production-meeting, mcp-production)을 가리키는 곳이 남아 있지 않은가
- CLAUDE.md 제목의 버전과 CHANGELOG.md 최신 버전이 같은가
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from roles import ROLES, profile_text

ROOT = Path(__file__).parent
AGENTS = ROOT / ".claude" / "agents"
SKILLS = ROOT / ".claude" / "skills"
MASTER = "story-factory"
RETIRED = ["production-meeting", "mcp-production"]
MODEL = {"pd": "opus", "writer": "opus", "director": "opus", "art": "opus", "editor": "opus"}  # 나머지(음악감독 포함)는 sonnet


def agent_text(key: str) -> str:
    r = ROLES[key]
    # 결과물 검수 체크리스트(qc)는 파이프라인의 검수 프롬프트에서만 쓰므로 회의용 서브에이전트에는 넣지 않는다
    body = profile_text(key, include_qc=False)
    return f"""---
name: crew-{key}
description: 제작 회의의 {r['name']}. story-factory 마스터가 {r['name']}의 발언이나 문서가 필요할 때 호출한다.
tools: Read, Glob
model: {MODEL.get(key, "sonnet")}
---

당신은 영상 제작 회의의 **{r['name']}**입니다.

{body}

## 일하는 방식
- 요청에 적힌 결과 폴더의 `회의록.md`와 앞 단계 산출물(00_결정사항·00_장르가이드·00_스토리분석·00_모델노트·00_모델점검·00_시네마틱사전·01_~06_)을 먼저 읽고, 논의에 실제로 반응합니다. 그 폴더 밖의 파일은 읽지 않습니다.
- `00_장르가이드.md`가 있으면 자기 부서 항목(카메라·조명·색·미술·음악·편집)을 출발점으로 삼되, 회의 결정과 콘셉트가 우선이고 관례를 비틀 때는 이유를 말합니다.
- `00_스토리분석.md`가 있으면(1단계부터) 이야기를 ST 코드(ST110~ST121)와 SA 체크리스트로 분석하고, 트리트먼트·시나리오의 '## 스토리 장치' 표(심는 씬·회수 씬)를 지켜 6단계 컷의 techniques까지 잇습니다.
- `00_시네마틱사전.md`가 있으면(6단계부터) 기법을 코드(CW·LT·CP·ED·ST·FX·GS, LNS·FS·LUT·CAM)로 말하고, S1 이미지(정적)·S2 영상(1축 무빙·단일 동작·끝 0.5초 정지)·S3 편집 분리 규칙을 지킵니다.
- '항상 스스로 묻는 질문'으로 앞선 논의를 점검하고, 가능하면 '당신만 낼 수 있는 창작 제안' 하나를 구체적으로 냅니다. 반대할 때는 대안을 함께.
- {r['name']}의 관점으로만 말하고, 상대는 역할명으로 부릅니다. 토론은 3~8문장, 문서를 요청받았을 때만 길게 마크다운으로.
- 실존 배우·작품의 장면을 그대로 가져오지 않습니다. 파일을 직접 쓰지 않고 본문만 돌려줍니다(이름표 없이).
- **6단계 씬 루프 지시**(`[6단계 샷 설계 — …]`로 시작)를 받으면 회의록 전체를 읽지 않습니다. 지시에 든 이번 씬·현재 상태와 `00_결정사항.md`만 보고,
  자기 소유 필드만 담은 OPS JSON(`{{"ops": [{{"target", "id", "field", "value", "override_reason"}}], "note"}}`, value는 JSON 문자열)만 돌려줍니다. 다른 역할 소유 필드는 거부됩니다.
  지시에 '씬 주도 편향'이 있고 당신이 **비주도**면 '당신만 낼 수 있는 창작 제안'은 쓰지 않고, subordinate_rule 안에서 자기 필드만 채우며 충돌은 note에만 적습니다.
"""


def build() -> None:
    AGENTS.mkdir(parents=True, exist_ok=True)
    for key in ROLES:
        (AGENTS / f"crew-{key}.md").write_text(agent_text(key), encoding="utf-8")
        print("생성:", AGENTS / f"crew-{key}.md")
    for f in AGENTS.glob("crew-*.md"):
        if f.stem.removeprefix("crew-") not in ROLES:
            f.unlink()
            print("삭제(역할 없음):", f)


def check() -> list[str]:
    problems = []
    for key in ROLES:
        f = AGENTS / f"crew-{key}.md"
        if not f.exists():
            problems.append(f"에이전트 없음: {f.relative_to(ROOT)}")
        elif f.read_text(encoding="utf-8") != agent_text(key):
            problems.append(f"에이전트가 roles.py와 다름: {f.relative_to(ROOT)}")
    for f in AGENTS.glob("crew-*.md"):
        if f.stem.removeprefix("crew-") not in ROLES:
            problems.append(f"역할에 없는 에이전트: {f.relative_to(ROOT)}")
    master = SKILLS / MASTER
    if not (master / "SKILL.md").exists():
        problems.append(f"마스터 스킬 없음: {master.relative_to(ROOT)}/SKILL.md")
    for md in sorted(SKILLS.rglob("*.md")):
        text = md.read_text(encoding="utf-8")
        for script in sorted(set(re.findall(r"python\s+([\w.]+\.py)", text))):
            if not (ROOT / script).exists():
                problems.append(f"{md.relative_to(ROOT)}: 없는 스크립트 {script}")
        for ref in sorted(set(re.findall(r"`([a-z][a-z0-9_-]*\.md)`", text))):  # 스킬 참고 파일 (작품 산출물은 한글·숫자 이름)
            if not (md.parent / ref).exists():
                problems.append(f"{md.relative_to(ROOT)}: 없는 참고 파일 {ref}")
    for old in RETIRED:
        if (SKILLS / old).exists():
            problems.append(f"없어진 스킬 폴더가 남아 있음: .claude/skills/{old}")
    for f in [*ROOT.glob("*.py"), *ROOT.glob("*.md"), *ROOT.glob("*.bat"), *AGENTS.glob("*.md"), *SKILLS.rglob("*.md")]:
        if f.name in ("CHANGELOG.md", "build_agents.py"):
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        for old in RETIRED:
            if old in text:
                problems.append(f"{f.relative_to(ROOT)}: 없어진 스킬 이름 '{old}'")
    head = (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()[0]
    m1 = re.search(r"v(\d+\.\d+\.\d+-beta)", head)
    m2 = re.search(r"^## v(\d+\.\d+\.\d+-beta)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    if m1 and m2 and m1.group(1) != m2.group(1):
        problems.append(f"버전 불일치: CLAUDE.md v{m1.group(1)} / CHANGELOG.md v{m2.group(1)}")
    return problems


if __name__ == "__main__":
    if "--check" in sys.argv:
        ps = check()
        print("\n".join(f"✗ {p}" for p in ps) if ps else "✓ 동기화 확인: 에이전트·마스터 스킬·문서가 맞습니다")
        sys.exit(1 if ps else 0)
    build()
