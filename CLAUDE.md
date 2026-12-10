# Story Factory (film-crew-agents) 작업 규칙 — v0.5.19-beta

- **진입점은 `story-factory` 스킬(마스터 에이전트) 하나.** 작품 작업은 이 스킬의 절차를 따른다 (회의·제작·보드 절차는 스킬 폴더의 참고 파일).
- 한 세션 = 한 프로젝트(`output/<폴더>/`, `python projects.py status`). 다른 프로젝트의 파일·보드 문서·인물·줄거리·대사를 회의·검수·생성에 넣지 않고,
  crew-* 서브에이전트와 `llm.py`에는 현재 프로젝트 폴더 경로만 준다. 사용자 메모리에 작품 고유 내용을 저장하지 않는다.
- 유료 결제·충전·플랜 변경은 하지 않는다. 생성(이미지·영상·음성·음악)은 사용자가 요청했을 때만.
- 제작 전 검수: 시나리오는 Google 문서로 올려 사용자가 검수·확정하고, 화마다 3×3 스토리보드(9컷) 이미지로 흐름을 확인받은 뒤에만 제작한다 (`review_gate.py`).
- 회의 단계가 끝날 때와 `pipeline.py`가 멈출 때 제작 보드를 묻지 않고 업데이트한다 (`.claude/skills/story-factory/board.md`).
- 여러 작품에 공통인 것만 `library/`에 둔다. 새 항목은 프로젝트가 끝날 때 후보를 보여 주고 사용자가 승인한 것만.
- 베타: 실제 작업에서 생긴 문제는 고친 뒤 `CHANGELOG.md`에 버전을 올려 기록하고 이 파일 제목의 버전도 맞춘다.
- Antigravity가 켜진 PC(`python antigravity.py status`)에서는 Kling 생성·영상 1차 QC를 지시서(`media/antigravity/`)로 넘기고, 다른 PC에서는 기존 에이전트가 맡는다.
- `roles.py`·스킬·에이전트를 고친 뒤에는 `python build_agents.py` (동기화) → `python build_agents.py --check`.
