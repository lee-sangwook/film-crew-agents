# Story Factory (film-crew-agents) 작업 규칙 — v0.1.1-beta

베타 운영: 실제 프로젝트에서 생긴 문제·개선점은 고친 뒤 CHANGELOG.md에 버전을 올려 기록한다. 프로젝트가 끝나면 library/ 공유 후보를 사용자에게 제안한다(승인된 것만 추가).

## 프로젝트 단위 작업과 고유성
- 작품 하나 = 프로젝트 하나 = `output/<폴더>/` 하나 (`project.json`에 id·제목·보드 ID).
  새 작품은 `python projects.py new "제목"`, 이어서 할 때는 `python projects.py use <id>` → `python projects.py current`로 폴더 확인.
- 세션에서는 **현재 프로젝트 하나만** 다룬다. 사용자가 다른 작품 이야기를 꺼내면 먼저 프로젝트를 바꿀지 묻고 `projects.py use`로 바꾼다.
- **다른 프로젝트의 맥락을 가져오지 않는다**: 다른 `output/<폴더>`의 파일, 다른 프로젝트의 보드 문서, 이전 대화에서 본 다른 작품의 인물·줄거리·대사를
  회의·검수·생성 프롬프트에 넣지 않는다. crew-* 서브에이전트와 `llm.py`(MiniMax)에는 현재 프로젝트 폴더 경로만 준다.
- 사용자 메모리(Claude Code memory)에는 작품 고유 내용(줄거리·인물·대사·결정)을 저장하지 않는다. 그런 내용은 프로젝트 폴더에만 둔다.
- 크레딧 기록(`media/credits_ledger.json`), MiniMax 사용 기록(`media/llm_ledger.json`), PD 결정은 프로젝트별로 따로 쌓인다.

## 프로젝트 간 공유 (범용 업무만)
- 여러 작품에 똑같이 반복되는 것만 `library/`에서 함께 쓴다 (작업 방식·체크리스트·단가 실측·범용 효과음 등). 작품 고유 내용은 넣지 않는다.
- library에 새 항목을 넣는 것은 프로젝트가 끝날 때 후보를 보여 주고 사용자가 승인한 것만.

## 제작 보드 자동 업데이트
- 보드 주소: `board_config.json`. 회의 단계가 끝날 때마다, 그리고 `pipeline.py`가 멈출 때마다(handoff.md의 "제작 보드 자동 업데이트") 묻지 않고 올린다:
  1. ArtifactData `query`로 `messages`, `sections`에서 `project == <보드 ID>`이고 `editedAt`이 있는 문서 ID를 모아 `<폴더>/board_sync/edited.json`(JSON 배열)에 저장
     — 있으면 먼저 사용자에게 "보드에서 고친 내용이 있다"고 알리고, 원하면 `board.py apply`로 반영한다.
  2. `python board.py export <폴더> --skip <폴더>/board_sync/edited.json` (바뀐 문서만)
  3. `board_sync/batches.json`의 묶음마다 ArtifactData `batch`로 보드에 쓴다 (이미 있는 문서는 `list`로 버전을 읽어 `if_version`).
  4. `python board.py sent <폴더>`
  5. 진행 보고에 "보드 업데이트: N건" 한 줄.
- 보드 쓰기가 실패해도 제작은 계속하고, 실패했다고 한 줄 알린다.

## 크레딧
- 유료 결제·충전·플랜 변경은 하지 않는다. 생성은 `mcp-production` 스킬, LLM 배분은 `credit_policy.json`의 `llm`(PD 배분: 핵심 결정만 Claude).
