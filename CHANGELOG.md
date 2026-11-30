# 변경 기록

## v0.2.0-beta (2026-11-30) — 이미지·영상 큐레이션 루프, 워크플로우 5구간 정리
워크플로우 분석에서 찾은 문제와 고친 점:
- 기준 이미지와 콘티를 한꺼번에 만들어, 기준이 틀리면 콘티 전체를 다시 만들어야 했음 → **기준 이미지 게이트**: 기준이 모두 통과해야 콘티 생성
- 콘티가 기준 이미지를 참조하지 않고 텍스트로만 일관성을 잡음 → MCP 콘티 작업에 통과한 기준 이미지(`reference_images`)를 붙임
- 영상을 한 번에 다 만든 뒤 검사 → **영상 파일럿**(일반 2·핵심 1컷) 통과 후 6컷 묶음씩, 묶음마다 QC
- 핵심 컷 영상은 QC를 거치지 않았음 → 일반 컷과 같은 루프
- MCP 모드 재생성이 실제로는 이어지지 않았음(파일이 있으면 작업이 '완료'로 잡힘, 보완 문구 미반영, review 항목을 손으로 지워야 함)
  → 재생성할 파일은 `media/rejected/`로 옮기고, 누적 보완 문구를 붙인 작업이 자동으로 생김
- 생성 결과의 기술 오류 검사가 완성본에서만 있었음 → 묶음마다 자동 검사(손상·화면비·길이·빈/검은 화면·멈춘 영상), 실패는 바로 재생성
- 컷별 재시도 횟수를 세지 않았음 → 컷당 최대 3회, 넘으면 에스컬레이션(첫 묶음이면 멈춤)
- 영상 검사가 `review.json`을 비워 이미지 검수 기록이 사라졌음 → 트랙별 파일(`review.json` / `review_video.json`)
- 기준 이미지를 엘리먼트 정의와 비교하지 않았음 → 기준 이미지 검수에 엘리먼트 정의를 넣음
- 1차 QC가 이미지를 빠뜨리면 통과로 칠 수 있었음 → 판정이 없으면 다시 검수
- 최종 컷 검수의 재생성 결정 → 영상 큐레이션 루프로 되돌림
- 단계 정리: `qc`·`video_qc` 단계는 이미지·영상 단계 안의 루프로 합침 (예전 이름은 `--redo`·`--stop-after`에서 그대로 받음).
  파이프라인을 ① 기획 ② 이미지 ③ 영상 ④ 사운드·편집 ⑤ QC·납품 5구간으로 표시
- 새 파일: `curate.py`(루프 상태·기술 검사·accept/retake/reset), `15_큐레이션현황.md`, `media_config.json`의 `curation`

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
