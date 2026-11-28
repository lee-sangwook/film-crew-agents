---
name: mcp-production
description: Claude 구독 세션에서 API 키 없이 제작 파이프라인을 진행한다. 판단 단계(검수·PD·컴플라이언스·메타데이터)는 세션의 Claude와 crew-* 서브에이전트가, 이미지·영상·음성·사운드 생성은 Higgsfield 등 MCP 구독 크레딧으로 하고, credits.py로 유료 과금이 생기지 않게 관리한다. "영상까지 만들어", "콘티 생성", "MCP로 생성", "크레딧 확인" 요청에 사용.
---

# MCP 구독 제작 진행

## 절대 규칙 (크레딧)
1. **유료 결제를 하지 않는다.** 크레딧 구매·자동 충전·플랜 업그레이드·체험판 가입 도구는 부르지 않고(.claude/settings.json에서 차단), 사용자가 먼저 요청하지 않는 한 구매를 제안하지 않는다. 크레딧이 모자라면 멈추고 알린다.
2. **모든 생성 전에 견적 → 검사 → 승인.** `estimate_*_cost`로 견적을 내고 `python credits.py check <폴더> higgsfield <단가> --stage-total <합계>`를 통과해야 생성한다.
   - exit 0 ✅ 진행 / exit 3 ✋ 합계를 보여 주고 사용자 승인 후 진행 / exit 2 ⛔ 멈추고 이유를 알린다.
3. **견적 그대로 생성한다.** 견적의 `quote_ref`를 `params: {"ref": "<quote_ref>"}`로 넘겨, 견적과 다른 요청이 나가지 않게 한다.
4. `use_unlim`, `use_free_gens`는 사용자가 원할 때만. 서버가 `unlim_choice`를 물어 오면 그대로 사용자에게 묻는다.
5. **생성할 때마다 기록한다.** 끝나면 `mcp__Higgsfield__balance`로 잔액을 확인하고 `python credits.py record <폴더> higgsfield <name> <크레딧> --balance-after <잔액> --job-id <job_id>`.
6. 같은 컷을 두 번 이상 다시 만들게 되면, 더 쓰기 전에 프롬프트·엘리먼트 정의를 먼저 고친다.

## 진행 순서
`python pipeline.py --out output/<작품>`을 실행한다. 세션 모드(credit_policy.json의 claude_mode: session)에서는 사람·Claude·MCP가 해야 할 일이 나오면 **멈추고 `media/handoff.md`에 할 일을 쓴다**. 그 일을 하고 같은 명령을 다시 실행하면 이어서 진행한다. 끝난 단계와 이미 만든 파일은 건너뛴다.

| 멈추는 지점 | 할 일 |
|---|---|
| 제작 회의 | `/production-meeting`으로 1~6단계 진행 (같은 결과 폴더) |
| 권리 사전 점검·컴플라이언스 | 대본·엘리먼트(완성본이면 프레임도) 보고 `12_컴플라이언스.md` + `media/deliver/disclosure.json` 작성 |
| PD 크레딧 검토 (이미지·일반 컷·핵심 컷·사운드 직전) | 잔액 확인 → 그 단계 작업 견적 합계 → crew-pd 판단 → 사용자 확인 → `media/pd/<단계>.json` |
| MCP 생성 (이미지·음성·일반 컷·핵심 컷·사운드) | `media/mcp_jobs/<단계>.json`의 작업을 아래 "MCP 생성 방법"대로 |
| 콘티 검수 | 이미지를 Read로 직접 보고 `07_콘티검수.md`, `08_엘리먼트일관성.md`, `media/review.json` |
| 영상 프레임 일관성 | `media/frames/`를 보고 `08_엘리먼트일관성.md` 갱신 |
| 사운드 플랜 | crew-sound → `06_사운드플랜.json` |
| 최종 컷 검수 | `python deliver.py --frames output/<작품>` → 프레임 보고 `13_최종컷검수.md` |
| 배급 메타데이터 | 썸네일 후보 보고 `media/deliver/metadata_draft.json` |

## MCP 생성 방법 (Higgsfield)
- 작업 목록: `python credits.py pending output/<작품> --stage <단계>` — 각 작업에 `tool`, `params`(model 포함), `prompt`, `start_image`(로컬 경로), `target`(저장 경로)이 있다.
- 처음 한 번: `mcp__Higgsfield__get_preferences`로 기본 폴더 설정 확인. 작품마다 프로젝트/폴더를 쓰면 같은 folder_id를 계속 쓴다.
- `start_image`가 있으면 그 파일을 `media_upload` → (안내대로 업로드) → `media_confirm`으로 올려 받은 id를 `medias: [{value: <id>, role: "start_image"}]`로 넣는다. 모델별 역할 이름은 `models_explore get`으로 확인.
- 여러 장은 `generate_image_batch` / `generate_video_batch`를 한 번에 쓰고 `jobs_wait`로 기다린다.
- 결과 파일은 반환된 URL로 `target` 경로에 내려받는다(`curl -L -o <target> <url>`). 클라우드 세션에서 내려받기 주소가 네트워크에 막히면 막힌 호스트 이름을 사용자에게 알리고 환경 허용 목록 추가를 제안한다.
- 음성·음악·효과음은 `models_explore`(type: audio)로 맞는 모델을 찾은 뒤 견적을 내고 같은 절차로 진행한다. 맞는 모델이 없으면 웹 수동(`media/export/manual/`)으로 안내한다.
- 모델 배정은 `credit_policy.json`의 `mcp_routing` (기본: 이미지 nano_banana_pro, 일반 컷 minimax_hailuo 2.3-fast 768, 핵심 컷 kling3_0 pro 무음). 사용자가 바꾸라고 하면 작품 폴더의 `credit_policy.json`에 덮어쓴다.

## 다른 구독 계정 (Kling·Runway 웹)
MCP가 없으므로 웹에서 직접 만든다: `media/export/manual/kling.csv`, `runway.csv`, `가이드.md` → 사용자가 내려받으면 `python media.py import output/<작품> --from <다운로드폴더> --what video`. 이 크레딧은 credits.py 장부 밖이므로 사용자에게 각 서비스 잔액을 직접 확인하라고 알린다.

## 보고
각 멈춤 지점이 끝날 때 사용자에게 한두 줄로: 무엇을 했는지, 쓴 크레딧, 남은 크레딧(`python credits.py status`), 다음 할 일.
