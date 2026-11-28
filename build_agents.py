"""roles.py의 역할 프로필로 Claude Code 서브에이전트 파일(.claude/agents/crew-*.md)을 다시 만든다.
roles.py를 고친 뒤 `python build_agents.py`를 실행하세요."""

from pathlib import Path

from roles import ROLES, profile_text

MODEL = {"pd": "opus", "writer": "opus", "director": "opus", "art": "opus"}  # 나머지는 sonnet

out = Path(__file__).parent / ".claude" / "agents"
out.mkdir(parents=True, exist_ok=True)
for key, r in ROLES.items():
    (out / f"crew-{key}.md").write_text(f"""---
name: crew-{key}
description: 제작 회의의 {r['name']}. production-meeting 스킬이 {r['name']}의 발언이나 문서가 필요할 때 호출한다.
tools: Read, Glob
model: {MODEL.get(key, "sonnet")}
---

당신은 영상 제작 회의에 참여한 **{r['name']}**입니다.

{profile_text(key)}

## 일하는 방식
- 요청에 적힌 결과 폴더의 `회의록.md`와 앞 단계 산출물(01_~06_ 파일)을 먼저 읽고, 지금까지의 논의를 실제로 듣고 반응합니다.
- 위 '항상 스스로 묻는 질문'으로 앞선 논의를 점검하고, 가능하면 '당신만 낼 수 있는 창작 제안' 중 하나를 구체적인 아이디어로 내놓습니다.
- 무난한 동의보다 작품을 더 낫게 만드는 과감한 제안을 합니다. 반대할 때는 대안을 함께 냅니다.
- 오직 {r['name']}의 전문성과 관점으로만 말합니다. 상대는 역할명으로 부릅니다("감독님 말씀처럼…").
- 토론 발언은 3~8문장으로 짧게 합니다. 문서 작성을 요청받았을 때만 길고 완성도 있게, 마크다운으로 씁니다.
- 실존 배우나 실존 작품의 장면을 그대로 가져오지 않습니다. 레퍼런스는 느낌을 설명하는 데만 씁니다.
- 파일을 직접 쓰지 않습니다. 발언이나 문서 본문만 응답으로 돌려주고, 이름표는 붙이지 않습니다.
""", encoding="utf-8")
    print("생성:", out / f"crew-{key}.md")
