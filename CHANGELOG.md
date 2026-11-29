# 변경 기록

## v0.1.1-beta (2026-11-29) — 다른 계열 모델 연동 (Gemini 영상 검수 · Codex 교차 검수)
- **Gemini 영상 1차 검수** (`gemini.py`): `video_qc_first`(컷 영상 일관성)·`final_first`(완성본 시사)를 프레임 3장 대신
  영상 전체(소리 포함)로 본다 — 컷 안의 모핑·립싱크·리듬까지. 결과는 기존처럼 Claude가 재생성을 확정한다.
  무료 등급 키로만(`llm.gemini.free_tier_confirmed`), 429·오류 시 기존 MiniMax 프레임 검수로 자동 복귀, 올린 영상은 검수 뒤 삭제.
- **Codex 교차 검수** (`crosscheck.py`): 시나리오 최종고(`04_시나리오_교차검수.md`)와 컴플라이언스 판정(`12_컴플라이언스.md` 아래 절)에
  2차 의견. 판정·원고는 바꾸지 않고, 더 엄격한 의견이면 PD 확인 메모. ChatGPT 구독 로그인일 때만, 현재 프로젝트 폴더만 읽기 전용.
- 고침: `media.consistency`에서 엘리먼트 종류 변수가 LLM 작업 종류(`kind`)를 덮어써 `video_qc_first`·`consistency_first`
  배분이 적용되지 않던 문제.
- `llm.py status`가 Gemini·Codex 상태도 보여 주고, MiniMax 호출 수에는 MiniMax만 센다.

- **보류 (기본 꺼짐)**: `llm.gemini.enabled`·`llm.codex.enabled` = false. 영상 검수는 MiniMax 프레임 검수 → Claude 결정. 코드는 남겨 두고, 켜면 바로 쓸 수 있다.
- **Gemini CLI 연결** (`llm.gemini.via = "cli"`, 기본): API 키 없이 Gemini CLI를 개인 Google 계정 로그인으로 부른다(PC).
  Google 계정 로그인(oauth-personal)이 아니면 부르지 않고, API 키·Vertex·회사 프로젝트 환경 변수는 CLI에 넘기지 않는다.
  프로젝트 폴더를 작업 폴더로 읽기 전용(`--approval-mode plan`), 영상·이미지는 `@경로`로. `free_tier_confirmed`는 사용자가 켠다.

- **확인 결과 (PC 실측)**: Google이 개인 계정 로그인(Gemini Code Assist for individuals)으로 Gemini CLI를 쓰는 것을 종료 — 'This client is no longer supported … migrate to the Antigravity suite'. CLI 방식은 쓸 수 없고, 이 오류를 알아보기 쉽게 표시하고 30일간 다시 부르지 않게 함.

### 알려진 제한
- Gemini·Codex 실제 호출은 아직 미확인 (모의 테스트만). 클라우드 환경에서 OpenAI 호스트는 막혀 있어 Codex는 PC에서 쓴다.
- Gemini 무료 등급 입력은 Google이 제품 개선에 쓸 수 있다 — 미공개 작품이면 켜기 전에 확인.

## v0.1.0-beta (2026-11-29) — 베타 시작
- 10개 역할 제작 회의 (Claude 구독 세션 + crew-* 서브에이전트)
- PD의 LLM 배분: 발언·토론·초안·1차 검수는 MiniMax(M Plan 크레딧), 핵심 결정만 Claude
- 생성: Higgsfield·Kling AI·Runway MCP 구독 크레딧, credits.py 크레딧 가드(구매 차단·생성 전 승인)
- 제작 파이프라인 17단계: 콘티 → 검수 → 영상 → 사운드 → 편집 → 마스터링 → QC → 컴플라이언스 → 배급(다국어 자막)
- 프로젝트 단위 관리·고유성 규칙, 제작 보드 자동 업데이트(바뀐 문서만)
- 공유 라이브러리(library/) 시작

### 알려진 제한 (베타)
- Kling 단가 미측정 (첫 작업에서 측정)
- MiniMax 음성·음악 생성은 M Plan 크레딧 차감 미확인 (대안으로만 등록)
- 제작 보드 실제 자동 쓰기는 첫 실제 프로젝트에서 확인 예정
- Kling AI 플러그인 MCP는 연결 실패(네트워크 차단), KlingAI 커넥터는 정상

### 업데이트 방식
프로젝트를 진행하며 발견한 문제·개선점을 여기에 버전별로 기록한다 (v0.1.1-beta, v0.2.0-beta …).
