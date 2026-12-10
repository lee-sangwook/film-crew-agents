# 제작 (② 이미지 → ③ 영상 → ④ 편집·색·사운드 → ⑤ QC·납품)

`python pipeline.py` (`--out` 생략 = 현재 프로젝트). 세션 Claude·MCP가 할 일이 나오면 멈추고 `media/handoff.md`에 적는다.
그 일을 하고 같은 명령을 다시 실행하면 이어진다(끝난 단계·만든 파일은 건너뜀). 멈출 때마다 먼저 제작 보드 업데이트(`board.md`).

## 크레딧 (생성 전 매번)
1. 잔액 → `python credits.py balance <폴더> <서비스> <잔액>` (higgsfield `balance` · kling `query_membership_and_credits` · runway `whoami`의 credits.total)
2. 견적 → `python credits.py check <폴더> <서비스> <최대 단가> --stage-total <합계>` — exit 0 진행 / 3 합계를 보여 주고 사용자 승인 / 2 멈추고 알림
   (higgsfield `estimate_*_cost` · runway·kling은 `credit_policy.json`의 price_table. kling은 견적 도구가 없어 처음 쓰는 모델은 1건만 먼저 만들어 단가를 잰다)
3. 견적과 같은 요청만: Higgsfield는 `quote_ref`로, Runway `confirmRepeat`은 사용자가 다시 뽑으라 할 때만, Kling `imageCount` 1. 무료·무제한(`use_unlim`, `use_free_gens`)은 사용자가 원할 때만.
4. 생성 후 → 잔액 재확인 → `python credits.py record <폴더> <서비스> <name> <실제 차감> --balance-after <잔액> --job-id <id>`
- 구매·충전·플랜 변경 도구는 부르지 않는다(`.claude/settings.json`이 요금제 도구 차단, 생성 도구는 매번 확인). "out of credits"면 멈추고 알린다.

## 서비스 (기본 배정은 `credit_policy.json`의 `mcp_routing`, 바꾸려면 작품 폴더의 `credit_policy.json`에 덮어씀)
| | 업로드(첫 프레임·참조) | 생성 | 결과 확인 |
|---|---|---|---|
| Higgsfield (기준 이미지·콘티 nano_banana_3, 일반 컷 minimax_hailuo) | `media_upload` → PUT → `media_confirm` | `generate_image/video/audio` | `jobs_wait` |
| Kling AI (핵심 컷 kling-video-v3_0_turbo, 먼저 `who_am_i`) | `file_upload` | `text_to_image`, `image_to_video`, `omni_ref_video` | `query_tasks` |
| Runway (대사 eleven_v4 ko, 음악 lyria-3-clip, 효과음·배경음 sound-effects) | `init_upload` → PUT → `complete_upload` | `generate_speech/music/sound_effect` 등 | `get_task` |

결과는 도구가 준 URL로 `curl -L -o <target> "<url>"`(서명 URL은 그대로). 클라우드에서 다운로드 호스트가 막히면 호스트 이름을 알리고 허용 목록 추가를 제안한다.

## 큐레이션 루프 (이미지·영상 — 파이프라인이 돌림)
묶음마다 생성 → ① 기술 검사(자동) → ② 1차 QC(MiniMax) → ③ 재생성 결정(Claude) → ④ 재생성/통과. 기준 이미지가 통과해야 콘티, 영상 파일럿이 통과해야 나머지.
씬이 다 모이면 시퀀스 검수(화면 방향·컷 연결·씬 구성·연속성)를 콘티와 영상에서 한 번씩. 컷당 최대 3회, 넘으면 에스컬레이션.
검수는 결함과 함께 **감정 목표 달성도(emotion_score 1~5)**를 매긴다. 핵심 컷이 2점 이하면 결함이 없어도 retake 후보.
현황 `python curate.py status <폴더>` (`15_큐레이션현황.md`, `16_시퀀스검수.md`).

## handoff별 할 일
| 멈춘 곳 | 할 일 |
|---|---|
| 검수 게이트 (v0.5.19, 이미지 단계 전) | 시나리오 Google 문서 확정·화별 3×3 스토리보드 확인이 남음 → `meeting.md` '시나리오 검수 → 3×3 스토리보드' 절차. 사용자 확정·확인 없이 넘기지 않는다 |
| PD 크레딧 검토 (이미지·일반 컷·핵심 컷·사운드 직전) | 잔액·견적 → `python budget.py metrics <폴더> --stage <단계>`를 crew-pd에게 → `budget.py` PD_SCHEMA JSON(첫 3초·감정 정점·마지막 컷은 품질 유지, 설정·전환 컷은 절감) → 사용자 확인 → `media/pd/<단계>.json` |
| 전경 프레임 전환 (v0.5.13, 샷 리스트 뒤·콘티 생성 전, 크레딧 없음) | 샷 리스트에 `look_bible.foreground`(장소별 전경 요소)가 있으면 `python framing.py candidates <폴더>` → crew-pd가 `media/edit/fg_candidates.md`와 바이블의 전경 프레임 절을 읽고 앞뒤 장면을 보아 경계마다 none/out/in/both·전경 요소·cut/dissolve를 결정(확정/수정 지시/미결 + 결정 JSON) → `00_결정사항.md` 기록 → `python framing.py apply <폴더> <결정.json>` → `python framing.py check <폴더>` |
| 한 화 샘플 (v0.5.14, 사용자가 "N화 샘플"을 요청할 때) | `python sample.py make <폴더> --episode N [--cut 15]` → 출력된 샘플 폴더로 `python pipeline.py --out <샘플 폴더>`(보드 동기화 없음). 승인된 결과만 `python sample.py harvest <샘플 폴더>`로 본편 media에 되돌림 |
| 캐릭터 시트 | `hf-character-sheet` 스킬 절차로 만든다 (Higgsfield 나노바나나 3 · 범용 3패널 템플릿 · 기준 이미지 첨부 · `python hfsheet.py requests/save/qc`). 콘티·장소·소품은 아래 MCP 생성 |
| MCP 생성 (묶음) | `python credits.py pending <폴더> --stage <단계>`의 작업마다 `service` 도구로 생성 → `target`에 저장. `start_image`·`reference_images`는 업로드해 참조로, `prompt`에 보완 문구가 이미 붙어 있음 |
| 1차 QC (MiniMax 불가 시) | handoff에 적힌 파일을 Read로 보고 `media/review.json`(이미지)·`media/review_video.json`(영상)에 `{name, verdict, issues, prompt_fix, emotion_score, by: "claude"}` |
| 애니매틱 리뷰 (영상 직전) | crew-director(필요하면 crew-editor 의견 먼저)에게 `media/qc/animatic_timing.md`·샷 리스트·콘티를 읽혀 `edit.py` ANIMATIC_SCHEMA JSON → `media/qc/animatic_review.json`(`_by: "claude"`). 다시 실행하면 샷 리스트에 반영(원본 백업 `media/edit/`)·애니매틱 재생성. `ready: false`면 멈춤 |
| 편집안 (영상이 모두 통과한 뒤) | crew-editor에게 `media/edit/edit_input.md`·`media/frames/`를 읽혀 `edit.py` EDIT_SCHEMA JSON → `media/edit/edit_plan.json`(`_by: "claude"`). 이후 컬러 매칭(`grade.py`)·러프컷·사운드·스파팅은 자동. 두 편집판이 있는 작품(컷의 `cut`: "19" 19금판 전용 / "15" 15+ 대체 전용)은 기본이 15세판이고, 19금판은 `SF_CUT=19` 또는 `media.py assemble <폴더> --cut 19` → `rough_cut_19.mp4` |
| 핵심 컷 추가 테이크 (`takes.key_takes` ≥ 2일 때만) | 추가 크레딧 견적(`python takes.py plan <폴더>`)을 사용자에게 보여 주고 승인 → 같은 프롬프트로 만들어 `media/takes/<컷>/take2.mp4`… (지금 영상은 take1). 승인 안 하면 `key_takes`를 1로 |
| 테이크 선택 | crew-director에게 샷 리스트와 `media/takes/<컷>/frames/`를 읽혀 `takes.py` TAKE_SCHEMA JSON → `media/takes/choice.json` → `python takes.py apply <폴더> <폴더>/media/takes/choice.json` (사람이 고르면 `takes.py use`) |
| 재생성 결정 | 1차 QC가 올린 후보만 보고 같은 파일의 항목을 확정(`by: "claude"`). 재생성은 크레딧을 쓰므로 실제로 문제가 될 때만 retake |
| 시퀀스 검수 (MiniMax 불가 시) | 씬의 컷을 순서대로(콘티 또는 영상 시작·끝 프레임) 보고 `sequence.py`의 CHECKLIST대로 점검 → handoff에 적힌 `media/qc/sequence_<track>_S<씬>.json`에 SEQUENCE_SCHEMA + `sig` + `"_by": "claude"` |
| 에스컬레이션 | `15_큐레이션현황.md`의 사유를 사용자에게 보여 주고, 엘리먼트 정의·프롬프트를 고쳐 `python curate.py reset <폴더> <이름>` 또는 그대로 `curate.py accept` |
| 컴플라이언스 판정 | `media/qc/compliance_first*.json`(MiniMax 초안)을 검토해 `12_컴플라이언스.md`(첫 줄 ✅/⚠️/⛔)·`media/deliver/disclosure.json` 확정 |
| Antigravity 지시서 (v0.4.6, 켜진 PC에서만) | handoff 제목이 'Antigravity — …'이면 사용자에게 Antigravity에서 `/kling-generate`(Kling 생성) 또는 `/video-qc`(영상 1차 QC)를 실행하라고 안내하고 기다린다. 이 세션에서 그 Kling 작업을 대신 만들거나 판정하지 않는다. 같은 단계의 다른 서비스 작업은 평소대로. Antigravity 판정(`by: "antigravity"`)의 retake는 Claude가 확정 |
| 최종 컷 재생성 결정 | `media/qc/final_first.json`의 regenerate 컷만 프레임을 보고 결정 → `13_최종컷검수.md`. 확정된 재생성은 영상 루프로 돌아감. trim·extend·reorder는 재생성 대신 편집안으로(`--redo edit_plan,…`) |
| 스토리 점검 (v0.4.7, 자동·크레딧 없음) | 애니매틱 때 `story.py check` → `27_스토리점검.md`(04_시나리오의 `## 스토리 장치` 표 ↔ 샷 리스트: 회수 없는 복선·모티프, 회수가 심기보다 앞, 심는·회수 씬의 컷에 ST 코드 없음). 영상 생성 전에 샷 리스트 techniques나 시나리오 표를 고친다 |
| 시네마틱 점검·품질 게이트 (v0.4.5, 자동·크레딧 없음) | 애니매틱 때 `cine.py lint` → `25_시네마틱점검.md`(S1 동작 어휘·다축 무빙·35mm 표기·룩 바이블·씬 조명 불일치 — 다축 무빙과 조명은 영상 생성 전에 샷 리스트에서 고친다). 컬러 매칭 뒤 `cine.py gates` → `26_품질게이트.md`(끝 0.5초 정지 CHK-CLP-01, 흑레벨 CHK-COL-02 실측). 최종 컷 검수는 품질 게이트 10개(CHK-VIS·CLP·AUD·COL)를 코드별 PASS/FAIL/NA로 판정 |
| 웹 수동 생성 | `media/export/manual/가이드.md` 안내 → 사용자가 내려받으면 `python media.py import <폴더> --from <폴더>` |
| (MiniMax 불가 시) 사운드 플랜·메타데이터 | crew-sound·crew-pd가 직접 작성 |

## 끝나면
요약: 서비스별 쓴 크레딧·남은 크레딧(`python credits.py status <폴더>`), 에스컬레이션·실패 컷, 기술 QC·컴플라이언스 결과, `14_배급패키지.md`의 업로드 체크리스트.
기술 QC 실패·컴플라이언스 block이면 파이프라인이 멈추므로 원인과 해결 방법을 제안한다. 프로젝트가 끝나면 `library/` 공유 후보를 제안한다(승인된 것만) — 모델 노트는 `24_모델노트후보.md`를 보여 주고 승인된 것만 `python modelnotes.py add`. 납품 폴더에 D/M/E 스템(`media/deliver/stems`)이 함께 나간다.
