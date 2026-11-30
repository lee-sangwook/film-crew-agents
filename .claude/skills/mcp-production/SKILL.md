---
name: mcp-production
description: Claude 구독 세션에서 API 키 없이 제작 파이프라인을 진행한다. 판단 단계(검수·PD·컴플라이언스·메타데이터)는 세션의 Claude와 crew-* 서브에이전트가, 이미지·영상·음성·음악·효과음 생성은 Higgsfield·Kling AI·Runway MCP 구독 크레딧으로 하고, credits.py로 유료 과금이 생기지 않게 관리한다. "영상까지 만들어", "콘티 생성", "MCP로 생성", "크레딧 확인" 요청에 사용.
---

# MCP 구독 제작 진행 (Higgsfield · Kling AI · Runway)

## 절대 규칙 (크레딧)
1. **유료 결제를 하지 않는다.** 크레딧 구매·자동 충전·플랜 업그레이드·체험판 가입 도구는 부르지 않고(.claude/settings.json이 요금제 화면 도구를 차단), 사용자가 먼저 요청하지 않는 한 구매를 제안하지 않는다. 크레딧이 모자라거나 "out of credits"가 나오면 멈추고 알린다.
2. **생성 전: 잔액 → 견적 → 검사 → (필요하면) 승인.** `python credits.py check <폴더> <서비스> <단가> --stage-total <합계>` — exit 0 진행 / 3 사용자 승인 후 진행 / 2 멈춤.
3. **견적과 같은 요청만 보낸다.** Higgsfield는 견적의 `quote_ref`로 생성. Runway는 같은 요청 반복 시 이전 결과를 돌려주므로 `confirmRepeat`은 사용자가 다시 뽑으라고 할 때만 true. Kling은 `imageCount` 1을 기본으로(여러 개는 그만큼 과금).
4. 무료/무제한 사용(`use_unlim`, `use_free_gens`)은 사용자가 원할 때만.
5. **생성 후 기록.** 잔액을 다시 확인해 실제 차감량으로 `python credits.py record <폴더> <서비스> <name> <크레딧> --balance-after <잔액> --job-id <id>`. Kling은 견적 도구가 없으므로 처음 쓰는 모델은 1건만 먼저 만들어 실제 단가를 재고 `credit_policy.json`의 price_table.kling에 적는다.
6. 같은 컷을 두 번 이상 다시 만들게 되면, 더 쓰기 전에 프롬프트·엘리먼트 정의를 먼저 고친다.

## 서비스별 도구
| | 잔액 | 견적 | 업로드(첫 프레임·참조) | 생성 | 결과 확인 |
|---|---|---|---|---|---|
| Higgsfield | `balance` | `estimate_image/video/audio_cost` | `media_upload` → PUT → `media_confirm` | `generate_image/video/audio`(+`_batch`) | `jobs_wait` |
| Kling AI | `query_membership_and_credits` | 없음 (price_table 실측) | `file_upload` | `text_to_image`, `image_to_video`, `omni_ref_video` (먼저 `who_am_i`로 모델·인자 확인) | `query_tasks` |
| Runway | `whoami` (credits.total) | 도구 설명의 단가 = price_table | `init_upload` → PUT → `complete_upload` | `generate_image/video/speech/music/sound_effect`, `generate_talking_video` | `get_task` |

## 기본 배정 (credit_policy.json `mcp_routing`)
- 기준 이미지·콘티: Higgsfield nano_banana_pro (2)
- 일반 컷 영상: Higgsfield minimax_hailuo 2.3-fast 768 (6초 4)
- 핵심 컷 영상: Kling kling-video-v3_0_turbo 1080p (단가 실측) — 콘티를 first_image로
- 대사 음성: Runway eleven_v4, languageCode ko (1000자당 2.2)
- 음악: Runway lyria-3-clip (4) / 효과음·배경음: Runway sound-effects (초당 1, 배경음은 loop)
- 대안(`routing_alternatives`): Kling 4.0, Runway kling-4-flash·minimax-h3-lite, Higgsfield suno_music·sync_so(립싱크), Runway talking video
- 사용자가 바꾸라고 하면 작품 폴더의 `credit_policy.json`에 덮어쓴다. 크레딧이 가장 많은 Kling을 영상에 우선 쓰는 것도 선택지.

## 큐레이션 루프 (이미지·영상)
묶음마다 **생성 → ① 기술 검사(자동) → ② 1차 QC(MiniMax) → ③ 재생성 결정(Claude) → ④ 재생성/통과**를 `pipeline.py`가 돌린다.
기준 이미지가 모두 통과해야 콘티를, 영상 파일럿(일반 2·핵심 1컷)이 통과해야 나머지 컷을 만든다.
씬의 컷이 다 모이면 **시퀀스 검수**(180도 축·좌우 위치·시선·이동 방향, 동작 연결, 점프컷, 씬 구성, 연속성)를 콘티와 영상에서 한 번씩 하고,
재생성할 컷은 같은 루프로 돌아간다 (`16_시퀀스검수.md`). 재생성할 파일은 `media/rejected/`로 옮겨지고
작업 목록이 자동으로 다시 생기므로 **파일을 직접 지우거나 review 파일 항목을 손으로 지우지 않는다.** 현황: `python curate.py status <폴더>`.

## 진행 순서
현재 프로젝트를 확인한다(`python projects.py current`, 없으면 `projects.py use`). `python pipeline.py`(`--out` 생략 시 현재 프로젝트)를 실행한다.
멈출 때마다 `media/handoff.md` 맨 아래의 "제작 보드 자동 업데이트"를 먼저 한다(CLAUDE.md 절차). 세션 모드에서는 Claude·MCP가 해야 할 일이 나오면 멈추고 `media/handoff.md`에 할 일을 쓴다. 그 일을 하고 같은 명령을 다시 실행하면 이어진다. 끝난 단계와 이미 만든 파일은 건너뛴다.

원칙: **MiniMax가 1차 작업(이미지 포함 검수·컴플라이언스 초안·최종 시사 초안·사운드 플랜·메타데이터·다국어 자막)을 자동으로 하고,
세션 Claude는 핵심 결정(재생성 확정·PD 크레딧 판단·컴플라이언스 판정·최종 컷 재생성)만 한다.** 그래서 멈추는 횟수가 줄고,
멈추면 MiniMax 1차 결과 파일을 읽고 결정만 하면 된다. MiniMax를 쓸 수 없으면 예전처럼 처음부터 세션 Claude가 한다.
영상 1차 검수(`video_qc_first`·`final_first`)는 Gemini가 켜져 있으면 프레임 대신 영상 전체(소리 포함)를 보고 하며, 안 되면 MiniMax 프레임 검수로 돌아간다
(`python gemini.py status`). 시나리오·컴플라이언스에는 Codex 교차 의견이 붙는다(`python crosscheck.py status`). 둘 다 1차·의견일 뿐 결정은 Claude.

| 멈추는 지점 | 할 일 |
|---|---|
| 제작 회의 | `/production-meeting`으로 1~6단계 진행 |
| 권리 사전 점검·컴플라이언스 | `12_컴플라이언스.md` + `media/deliver/disclosure.json` 작성 |
| PD 크레딧 검토 (이미지·일반 컷·핵심 컷·사운드 직전) | 서비스별 잔액·견적 → crew-pd 판단 → 사용자 확인 → `media/pd/<단계>.json` |
| MCP 생성 (묶음 단위) | `python credits.py pending output/<작품> --stage <단계>`의 작업마다 `service`의 도구로 생성 → `target`에 저장. `start_image`·`reference_images`는 업로드해 참조로, `prompt`에는 재생성 보완 문구가 이미 붙어 있음 |
| 재생성 결정 (이미지·영상) | 1차 QC가 retake 후보로 올린 것만 Read로 보고 확정 — 이미지 `media/review.json`, 영상 `media/review_video.json`에 `by: "claude"` |
| 시퀀스 검수 (MiniMax 불가 시) | handoff의 씬마다 컷을 순서대로 보고(콘티 또는 영상 시작·끝 프레임) 화면 방향(blocking과 비교)·컷 연결·씬 구성·연속성을 점검해 `media/qc/sequence_<track>_S<씬>.json`에 SEQUENCE_SCHEMA + `sig` + `"_by": "claude"`로 저장 |
| 에스컬레이션 | 같은 컷이 최대 시도(기본 3회) 후에도 통과 못 함 → `15_큐레이션현황.md`의 사유를 사용자에게 보여 주고, 엘리먼트 정의·프롬프트를 고쳐 `python curate.py reset`, 또는 `python curate.py accept` |
| 컴플라이언스 판정 | `media/qc/compliance_first*.json`(MiniMax 초안)을 검토해 `12_컴플라이언스.md`·`disclosure.json` 확정. 다시 실행하면 Codex 교차 검수 의견이 문서 아래에 붙는다(판정은 그대로) — 더 엄격한 의견이면 PD가 확인 |
| 최종 컷 재생성 결정 | `media/qc/final_first.json`(`_by`가 gemini면 영상 전체를 보고 낸 1차 결과)의 regenerate 컷만 프레임 보고 결정 → `13_최종컷검수.md` |
| (MiniMax 불가 시) 콘티 검수·사운드 플랜·메타데이터 | 예전처럼 세션 Claude·crew-sound·crew-pd가 직접 작성 |

결과 파일은 각 도구가 돌려준 URL로 `curl -L -o <target> "<url>"`(서명된 URL은 그대로 복사). 클라우드 세션에서 내려받기 주소가 네트워크에 막히면 막힌 호스트 이름을 사용자에게 알리고 환경 허용 목록 추가를 제안한다.

## 보고
각 멈춤 지점이 끝날 때 한두 줄로: 한 일, 서비스별 쓴 크레딧, 남은 크레딧(`python credits.py status`), 다음 할 일.
