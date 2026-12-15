# 변경 기록

## v0.5.20-beta (2026-12-15) — 컷이 부자연스러운 원인 수정: 납품 규격·샷 리스트 규칙을 클립 단위로
- 1화 샘플 측정: 편집 컷 60개 평균 2.04초, 1.5초 이하 36개(60%), 전부 하드컷. 원인은 규격('편집 컷 40~50·평균 2.5초·정지 컷 12~16')과
  '한 컷에 행동 하나·대사 씬마다 리액션 컷' 규칙이 연기를 짧은 컷으로 쪼개고, 컷마다 따로 영상을 생성해 얼굴·질감이 튀는 구조였던 것
  → 규격은 컷 수가 아니라 클립 수(연기 B 8~12초, 구도 A 1.5~4초, 정지 박자 화당 1개 이하): meeting.md '납품 규격은 클립 기준', shotlist.md '클립 단위',
  roles.py(조연출·카메라 조연·편집감독) 지시 추가
  → `framing.py variety`가 1.5초 이하 컷 비율(25% 초과)·3연속·인서트 아닌 짧은 컷·정지 박자 2개 이상을 지적 (`tests/test_short_cuts.py`)
- 남은 개선(미적용): 편집 자동화의 길이 하한·L·J컷 적용(원인 5), end_hold의 클립 단위 적용(원인 4)

## v0.5.19-beta (2026-12-10) — 제작 전 검수 게이트: 시나리오 Google 문서 · 3×3 스토리보드
- 1화 샘플을 끝까지 만든 뒤에야 "영상이 부자연스럽고 대본이 어색하다"는 판단이 나온 문제(사용자 지적). 사람이 대본과 흐름을 확인하는 지점이
  제작 전에 없었고, 애니매틱은 기준 이미지·콘티 크레딧을 쓴 뒤였음
  → 새 `review_gate.py`: ① 시나리오 `scenario export`(검수본) → Google Drive `create_file`(text/markdown → Google 문서) → `link` → 사용자가 문서에서 고침
  → `pull`(Drive `download_file_content` text/markdown, 원본 백업·바뀐 화 회의록 기록) → `confirm`.
  ② 화마다 `storyboard plan`(9컷 초안, 씬마다 최소 1컷·길이 비율) → 감독이 다듬음 → `requests`(nano_banana_3 9건, 엘리먼트 참조) → `tile`(3×3 한 장, 번호·씬·한 줄) → `approve`.
  상태는 작품 폴더 `00_검수.json`. 확정 뒤 04_시나리오.md가 바뀌면 확정·스토리보드 확인이 풀림
- `pipeline.py` 새 단계 `review_gate`(rights_check 뒤·images 전): 남은 검수가 있으면 handoff로 멈춤. 통과 뒤 시나리오가 바뀌면 다시 검사.
  `projects.py status`의 "다음 할 일"·제작 보드 단계(`board.py`)에도 반영. 화 샘플 폴더는 그 화만 검사
- 스킬: meeting.md '시나리오 검수 → 3×3 스토리보드' 절차, SKILL.md 상태표·절대 규칙, production.md handoff 표
- 테스트 5개 추가(`tests/test_review_gate.py`)

## v0.5.18-beta (2026-12-10) — 외국어 대사 더빙 원문으로 음성 생성
- 1화 1-2~1-6 제작 중: 프랑스어 대사가 샷 리스트에 한국어 번역(`line`)으로만 있어 TTS가 프랑스 인물 목소리로 한국어를 읽던 문제
  → 대사의 `dub`(실제로 말하는 원문)·`lang`(언어), `media.spoken_line()`이 `dub`이 있으면 그것을 읽고 `language_boost`를 그 언어로 맞춤
  (`lang`이 없으면 `delivery` 첫 항목이 French·Korean·English일 때 그 값). 자막은 그대로 `line`(번역)
- 테스트 1개 추가(`test_spoken_line_uses_dub_and_language`)

## v0.5.17-beta (2026-12-10) — A·B 혼합 영상 생성 표시
- 1화 A·B 비교 뒤 PD 결정(사용자 확인): 연기·대사·리액션은 B(인물 엘리먼트로 여러 컷을 한 클립), 암시·인서트·실루엣·POV·초점 이동은 A(키프레임 i2v).
  샷 리스트에 어느 방식인지 적을 곳이 없어 `media.py generate`가 B로 만들 컷까지 A로 다시 만들 수 있었음
  → 컷 필드 `gen`("A"|"B")·`b_clip`(묶음 id), 소유 PD·생성 기술감독(`scene_loop.SHOT_OWNERS`). `media.is_b_shot()`; 영상 생성·견적에서 gen B 컷 제외. shotlist.md 안내
- 테스트 2개 추가(`tests/test_gen_ab.py`)

## v0.5.16-beta (2026-12-10) — 암시 미장센 컷, 카메라 감독·PD 연출 보강
- 사용자 지적 "장면들이 너무 직설적": 레퍼런스(김 오르는 빈 욕조, 발치에 떨어진 드레스와 발만, 나무 둥치 뒤에서 반쯤 내다보는 얼굴)처럼 보여 주지 않고 말하는 컷이 없었음.
  기존 `imply`·`cutaway`도 줄거리를 그대로 찍는 인서트였음
  → `roles.py` MISE_NOTES: 카메라 감독(흔적·조각·가림의 미장센, 씬마다 암시 컷 1개 이상, 에피소드의 15~25%, 1~2초·움직이는 것 하나·얼굴은 밖),
  PD(줄거리 컷과 암시 컷 비율 판단, 길이가 늘면 설명 컷부터 줄임, 썸네일·첫 3초 후보에 암시 컷 한 안), 감독(감정 정점 앞뒤 배치), 미술(씬마다 흔적 소품)
- 새 coverage `empty_trace`·`fragment`·`concealed`(작품 `look_bible.naturalism.coverage` 문구), shotlist.md 안내.
  `framing.py variety`가 4컷 이상 씬에 암시 컷(empty_trace·fragment·concealed·imply·cutaway)이 없으면 지적(`MISE_COVERAGE`)
- 테스트 1개 추가(`test_variety_flags_scene_without_implied_shot`)

## v0.5.15-beta (2026-12-10) — 컷별 금지 요소 예외, 같은 키프레임 재사용 표시
- 1화 개정(조선 회상 1-2~1-4)에서 공통 금지 요소("강쇠 외 동아시아인·한복", "Korean women", "topknot sangtu")가 조선 컷의 아씨·주인 영감·하인까지 막던 문제
  → 컷의 `negative_exempt`(문구 목록): `media.negative(shotlist, shot)`가 그 컷에서만 해당 항목을 뺌(내보내기 CSV·영상 작업·수동 서비스 CSV 공통). scene_loop 권한은 생성 기술감독
- 콜드오픈(1-0)과 본편 1-4가 같은 물보라 얼굴 키프레임·클립을 쓰는데 표시할 필드가 없던 문제 → 컷 `same_keyframe_as`(편집감독 소유, 편집에서 같은 클립 사용 표시)
- 테스트 1개 추가(`test_negative_exempt_drops_listed_terms_only_for_that_shot`)
- 기준 이미지에서 조선 장소(폭풍의 강)에 파리 다리·노트르담이, 소품 시트(나들이 부채)에 갓 쓴 남자가 나온 문제 → `media.ref_prompt`: 장소의 era에 없는 도시(Paris 등)가 스타일에 있으면 그 도시 건물·다리·랜드마크를 빼는 문구로 바꾸고, 소품 시트는 작품 style_prompt 없이 "회색 배경, 사물만, 사람·손·얼굴 없음"으로

## v0.5.14-beta (2026-12-10) — 한 화 샘플 제작, 자연스러운 연출, 리뷰 이미지 크기
- 사용자 요청 "1화를 기준으로 시나리오대로 샘플 영상": 본편을 건드리지 않고 한 화만 파이프라인 전체를 돌릴 곳이 없던 문제
  → 새 `sample.py make <폴더> --episode N [--cut 15]` → `media/samples/epNN/`. 그 화 컷·장소·소품·의상 변형·사운드 플랜만 걸러 복사하고 스타일·캐스팅 이미지는 링크.
  `harvest`로 이미지·영상·음성을 본편 media로 되돌림. 처음엔 시리즈 전체 장소·소품이 기준 이미지 작업에 들어가 138건이 잡혔음 → 그 화에서 쓰는 것만(56건)
- 샘플 폴더(project.json `sample_of`)가 제작 보드 동기화 준비를 만들던 문제 → `pipeline.board_prep`이 건너뜀
- MiniMax 이미지 검수가 2k PNG에서 "media exceeds size limit"으로 실패 → `media._review_bytes`가 1600px JPEG로 줄여 보냄(시트·컷 검수 공통)
- 사용자 지시 "장면 연출이 경직되지 않게 자연스럽게": 935컷 중 823컷이 locked-off, 공통 스타일이 대칭 와이드 고정이던 문제
  → `look_bible.naturalism`(`image`·`video_move`): S1에 `Naturalism:` 줄, 영상 프롬프트·카메라의 locked-off를 미세 무빙으로 바꿈. `[정지]`·`still_beat` 컷은 그대로(`framing.natural_line`·`natural_camera`)
- 사용자 연출 예시(어깨 너머 대화·잎 너머 관찰·역광 옆얼굴·바닥 높이 암시 인서트) → 컷 `coverage`(dialogue|observe|intimate|imply, OTS는 자동 dialogue)와 `look_bible.naturalism.coverage` 문구가 S1·S2에 `Coverage:` 줄로 붙음. `still_beat` 필드, scene_loop 권한(카메라 감독·감독), shotlist.md 안내
- 사용자: 오버더숄더뿐 아니라 포커스 아웃 등 다양한 화면 구성과 컷 변화 → `coverage`를 목록으로, 종류 확대(rack_focus·focus_in·focus_out·frame_in_frame·silhouette·reflection·low/high_angle·pov·reaction·cutaway·walk_and_talk·pull_back·dirty_single), 움직임이 있는 구성은 S1 시작 상태와 S2 움직임 문구를 따로. 새 `framing.py variety`: 같은 크기 3연속·같은 크기+각도 연속(점프컷)·클로즈업 없는 씬·구성 종류 1개 이하를 `media/edit/variety.md`로(본편 현재 지적 230건). 회의 6단계 잠금 뒤 실행
- 키프레임 검수에서 파리 목욕선 손님으로 한복 입은 동양 여인이 나온 문제(사용자 지적: 파리의 조선인은 강쇠 혼자) → 작품 샷 리스트 스타일·금지 요소에 고정 문구(코드 변경 없음, 작품 데이터)

## v0.5.13-beta (2026-12-10) — 얕은 심도·보케와 전경 프레임(Shooting Through) 전환
- 사용자 요청: 얕은 심도·보케를 촬영 스타일에 넣고, 피사체 앞 흐린 전경 너머로 찍는 기법을 시퀀스가 바뀔 때 장면 전환으로 쓰되 앞뒤 장면을 보고 PD가 고르게.
  그동안 키프레임 프롬프트에는 `camera`의 첫 구절(샷 크기)만 들어가 컷에 적은 `shallow depth of field`가 실제 생성에 전달되지 않았음
  → `look_bible.depth`(렌즈별)·`bokeh`(REF 톤별) 문구를 S1 프롬프트에 `Depth:` 줄로 자동으로 붙임(`framing.depth_line`, 컷 `dof`로 덮어쓰기). 두 필드가 없는 예전 작품은 그대로
- 컷 `fg` 필드(전경 요소·`frame|in|out`·쪽·`join`): S1 `Foreground:`·S2 `Camera move:`(옆으로 흐르는 한 축). `in`+`join: dissolve`면 편집 기본안이 0.4초 디졸브로 들어감, 편집 입력표에 전경 표시
- 첫 실제 적용(PD 결정 17경계)에서 in/out 컷 24개 중 19개가 정지 컷(`skip_video`)이라 옆 무빙이 불가능한 문제 → `check`가 잡고,
  결정 JSON의 `convert`(영상으로 바꿈 + `video_action`)·`still_frame`(정지 frame 구도, in이면 0.4초 디졸브)로 처리. 정지 frame 컷도 디졸브 연결 가능
- 전경 전환 컷의 영상 프롬프트에 컷 `camera`의 `locked-off`가 남아 옆 무빙과 충돌하던 문제 → 그 컷에서만 자동으로 뺌. 딥 포커스 컷의 전경엔 `very close to the lens, fully defocused`
- 새 `framing.py`: `candidates`(씬 경계마다 앞뒤 컷·톤·장소·정서·음악·+/− 신호 → `media/edit/fg_candidates.md`, PD 판단 자료) · `apply`(PD 결정 JSON → 샷 리스트, 백업) · `check`(화당 경계 수, 다른 카메라 무빙과 충돌, 장소 전경 목록)

## v0.5.12-beta (2026-12-10) — 한 샷 리스트에 두 편집판(15세판·19금판), 컷별 의상 지정
- 사용자 결정으로 19금 장면을 실사 대신 생성 모델이 허용하는 범위로 AI 생성하게 되자, 19금판 컷과 〔15+ 대체〕 컷이 같은 타임라인에 함께 들어가는 문제
  → 컷의 `cut` 필드: `"19"` 19금판 전용, `"15"` 15세판 전용, 없으면 공통. `media.cut_shots()`가 편집판에 맞는 컷만 고르고,
  편집(`edit.timeline_cuts`·`timing`·`edit_input`), 길이 검사(`qc`), 사운드 타임라인, 견적의 최종 길이가 이를 따름.
  기본은 15세판, `media.py assemble --cut 19`(또는 `SF_CUT=19`)이면 `rough_cut_19.mp4`로 따로 씀. 생성·견적 작업 목록은 두 판의 컷을 모두 포함
- 같은 씬에서 19금판 컷만 옷을 벗은 시트(bare_torso)를 써야 하는데 의상이 씬 단위로만 정해지던 문제
  → 컷의 `outfits`({인물: 의상 id})가 씬 규칙보다 먼저 적용(`elements.variant_for`·`describe`, `credits.plan` 참조 이미지, 일관성 검사)

## v0.5.11-beta (2026-12-09) — 변형 시트의 기준(기본 시트)이 옮겨가던 문제
- 의상 변형 시트 19장을 만든 뒤 재생성 요청을 만들자, 변강쇠의 얼굴 기준이 기본 시트(s0_dolsoe)에서 방금 만든 s0_wet 시트로 바뀜.
  원인: `credits.plan`이 "의상 목록에서 파일이 있는 첫 시트"를 기본 시트로 골라서, 목록 앞쪽 변형이 나중에 생기면 기준이 그쪽으로 옮겨감
  → 처음 정한 기본 시트를 `media/images/primary_sheets.json`에 고정하고, 그 파일이 있는 동안 계속 씀
- 목욕통 장면 의상(물 위 어깨만 정한 설명)은 전신 시트에서 다 벗은 몸이 나올 수 있어, 서 있는 자세 + 무릎 길이 리넨 목욕 속바지 문구를 붙여 생성함

## v0.5.10-beta (2026-12-09) — 이미지 기본 모델을 Nano Banana 3로
- 사용자 결정: 이후 이미지(캐릭터 시트·기준 이미지·콘티)는 Higgsfield `nano_banana_3`. 16:9 2k 견적 0.75 크레딧(프로 2) — `credit_policy.json` routing·단가표, `media.CHARACTER_SHEET_PARAMS`(thinking_level high), 스킬·제작 절차·캐스팅 역할 문서 갱신.
  첫 두 장(루이즈 귀걸이 수정, 베르트랑 칸 폭 수정)이 모두 1회에 통과, 작업 기록 모델명도 `nano_banana_3`로 맞게 찍힘
- `hfsheet.py requests --names`가 `credits.plan(only=)`을 불러 `media/mcp_jobs/images.json`을 지정한 몇 개 작업만으로 덮어쓰던 문제 → 전체를 계획한 뒤 이름으로 거름
- `hfsheet.py save`의 기본 크레딧을 모델별 단가(`unit_price()`)로

## v0.5.9-beta (2026-12-09) — Higgsfield 캐릭터 시트 스킬과 검수 기준
- 새 스킬 `hf-character-sheet`: 나노바나나 프로 · 16:9 · 2k · 범용 3패널 템플릿 · 기준 이미지 첨부 → 생성 → 7개 항목 검수 → 재생성(시트당 2회) 절차.
  story-factory 제작 절차(production)의 캐릭터 시트 단계가 이 스킬을 따름
- 실제 시트 14장 생성에서 나온 배치 실패(4칸 이상·뒷모습 두 번·칸 폭 불균등·빈 띠·떠 있는 소품·정면 얼굴) →
  배치 검사 문구 `library/prompts/character_sheet_layout_check.txt`를 모든 시트 프롬프트 끝에 기본으로 붙임 (템플릿 원문은 그대로). 재생성 6장 중 5장이 이 문구로 통과
- `hfsheet.py`: `requests`(작업 목록 → generate_image_batch 요청, Higgsfield job_id를 기준 이미지로 바로 참조) · `save`(이전 판 takes 보관, job_id `media/images/hf_ids.json`, 크레딧 기록) · `ids` · `prompt`(작품 밖 단독) · `qc`
- 시트 요청에 `resolution: 2k` 고정 (`media.CHARACTER_SHEET_PARAMS`)
- 얼굴 바꾸기: `media/casting/<인물>.*`(얼굴 기준 사진)이 기존 시트보다 새로우면 얼굴 사진을 먼저 기준으로 씀 (이전에는 기존 시트가 우선이라 얼굴이 안 바뀜).
  새 기본 시트가 만들어지면 그 시트가 더 새로우므로 변형 시트는 다시 기본 시트를 따름. 얼굴만 가져올 때는 머리 모양도 설명을 따르게 NOTE 수정(의상 단계마다 머리가 바뀜)
- `hfsheet.py requests --ref <이름>=none`: 기준 이미지 없이 설명만으로 — 외형(의상·얼굴)을 새로 정해 기존 시트를 따라가면 안 될 때
- `hfsheet.py requests`의 출력 파일을 `media/hf_sheets.json`으로 옮김 — `media/mcp_jobs/`에 두면 `credits.py record`가 모든 파일에 `jobs`가 있다고 보고 멈췀

## v0.5.8-beta (2026-12-09) — 범용 캐릭터 시트 템플릿 (사용자 지정)
- 캐릭터 시트 프롬프트를 사용자가 준 범용 템플릿으로 교체 → `library/prompts/character_sheet.txt` (원문 그대로).
  가로 3패널(머리 뺀 정면 전신 · 뒷모습 전신 · 얼굴/상반신 클로즈업), #808080 이음매 없는 배경, 85mm 소프트 조명. 생성은 Higgsfield Nano Banana Pro, 화면비는 작품과 상관없이 16:9
- 시트 프롬프트 끝에 장면 스타일(`style_prompt` — 전경 꽃·3겹 깊이 등)이 붙어 회색 시트와 충돌하던 문제 → 시트에는 붙이지 않음 (`media.character_sheet_prompt()`)
- 템플릿이 "업로드한 기준 이미지"를 전제하므로 `credits.py plan`이 시트마다 기준 이미지를 붙임:
  `media/casting/<시트이름>.*`(의상까지) > 이미 있는 같은 시트(재생성) > `media/casting/<인물>.*` · 인물의 기본 시트(얼굴만, 의상은 텍스트 변형).
  붙일 이미지가 없으면 텍스트 설명을 기준으로 삼으라는 NOTE를 넣음. 표정 시트에도 기본 시트를 참조로 붙임

## v0.5.7-beta (2026-12-09) — 보드 내보내기: 현재판 문서·PD 결정 본문·단계 상태
- 문서를 고쳐 `_v2`로 다시 쓰면 01 자리에는 예전 `01_기획안_v1.md`가, 새 판은 읽기 전용 기타 문서로 올라가던 문제
  → `current_doc()`가 문서마다 현재판(꼬리 없는 이름, 없으면 가장 높은 `_vN`)만 그 자리에 올리고, 이전 판(`_v1` 백업 등)은 올리지 않음. `apply`도 `doc_spec()`으로 버전 붙은 이름을 수정 가능 문서로 인식
- `00_결정사항.md`의 `## 1 확정 사항 / 2 수정 지시 / 3 미결`이 따로 잘려 PD 결정이 제목만(본문 빈칸) 올라가던 문제 → 앞 단계 결정 본문에 붙임.
  `## 5 최종 확정 (v2 재개)`처럼 번호로 시작하는 제목은 회의 단계 번호(1~6)로 단계를 찾음 (낱말 추정이 '사운드'를 음향 단계로 보내던 문제)
- 제작 단계(영상 등)가 문서만 붙어 있어도(모델노트) '완료'로 보이던 문제 → 기획·프리프로덕션 밖에서는 회의나 결과물이 있어야 완료.
  회의 발언 없이 PD 결정만 있는 더 뒤 단계(6단계 등)를 진행 중으로 표시. 프로젝트 개요는 첫 발언 앞(사용자 개요)까지만

## v0.5.6-beta (2026-12-09) — 인물 목소리 설정 읽기 수정
- `media.py export`가 인물 목소리 설정을 최상위 `voice`에서만 읽어, 스키마(`elements.py`)대로 `attributes.voice`에 둔 샷 리스트에서 `KeyError: 'voice'`로 멈추던 문제
  → `media.char_voice()`가 두 위치를 모두 읽음. 같은 값을 빈칸으로 넘기던 `casting.py`(오디션 대본·출력)·`credits.py`(음성 작업 목록)도 이 함수로 통일

## v0.5.5-beta (2026-12-07) — 성능 지표 4종 (에이전트 설계 PR 5)
- `metrics.py`: 렌더 전 차단률·유효 컷당 재생성·씬 확정당 호출(토큰·지연)·사람 개입 사유(basic_break vs taste)를 작품 기록에서 계산 → `media/metrics.json` 스냅샷(6단계 잠금·파이프라인 끝 자동), `17_설계지표.md`
- `metrics.py compare --scenes N`: 같은 샘플 씬으로 예전 6단계와 지금을 비교 (1씬 입력 −78%·호출 −25%, 3씬 −68%·+40%, 10씬 −45%·+180%, 모의 추정)
- 씬 루프 호출 기록에 실제 입력 크기와 지연 시간 — `tests/test_metrics.py`, `design/PR5_결과.md`

## v0.5.4-beta (2026-12-07) — SceneBias 주입과 비주도 제약 모드 (에이전트 설계 PR 2)
- 6단계 씬 루프: 작가 → 감독(씬 주도 편향 `scene_bias` + 비트별 디렉션) → 카메라 감독 … — 코어 호출 수 그대로
- 주도 역할(`lead_voice`)은 그 씬에서 반드시 말하고, 비주도는 창작 제안 없이 `subordinate_rule` 안에서 자기 필드만(`crew.turn_prompt(lead=False)`, crew-* 지시)
- `forbidden_defaults` 9종을 코드가 씬 끝에 검사해 `human_review`로 표시(생성은 막지 않음) — `tests/test_scene_bias.py`, `design/PR2_결과.md`

## v0.5.3-beta (2026-12-07) — ShotState 전달과 우선순위 락 (에이전트 설계 PR 3)
- 컷 끝 상태 필드 `exit_screen_dir`·`exit_gaze`(카메라)·`key_light_side`(조명)·`prop_state`(미술) — 다음 씬에는 앞 컷의 이 값만 넘김, 안 불린 씬은 코드가 이어 씀
- `priority.py`: 인물 고정 자산·시퀀스 연속성(키 라이트 방향·좌우 위치·이동 방향)을 어기는 패치는 `override_reason` 없으면 거부, 컬러 스크립트 반대 색 어휘는 경고
  — 생성 뒤 `sequence.py`가 잡던 연속성 오류 일부를 생성 전에 막음
- 패치 형식에 `override_reason`, `tests/test_priority.py` — `design/PR3_결과.md`

## v0.5.2-beta (2026-12-07) — 생성 전 거부권 게이트 (에이전트 설계 PR 4, '생성 전 차단 우선' 결정으로 PR 3보다 먼저)
- 6단계 잠금 직전: 음향 `audio_replace`(설명 컷을 화면 밖 소리 + 리액션 컷으로 — 핵심 컷·씬의 유일한 컷·리액션 컷 없음은 거절),
  생성 기술감독 `split`(복합 동작 컷을 2~3개 단일 동작 컷으로, 뒤 조각은 이어 생성)·`usable_window`, 남은 복합 동작 컷은 코드가 `skip_video`로 막음(크레딧 0) → `06_생성전게이트.md`
- `cine.py`: `compound_action`(손 디테일·시선 전환·이동·접촉 중 2가지, 손 디테일 + 카메라 무빙, 2축 무빙) — `lint`의 'S2 복합 동작' 행으로도 (예전 방식 샷 리스트에도 경고)
- `edit.py`: 샷의 `usable_window`를 편집안 `in_sec` 기본값으로 (음향 스파팅은 편집안을 따름)
- `library/lessons.md` 주입 항목은 결정에 따라 삭제(원래 주입되는 곳 없음)
- `tests/test_gates.py`

## v0.5.1-beta (2026-12-07) — 6단계 씬 루프: 3계층 호출 게이트·필드 쓰기 권한 (에이전트 설계 PR 1)
- `scene_loop.py`: 6단계(샷 설계)를 씬마다 — 코어 4명(작가·카메라·감독·편집) + 바뀐 것이 있을 때만 조건부 6명(캐스팅·로케이션·미술·조명·음악·PD tier), 잠금 직전 음향·생성 기술·조연출
- 필드 쓰기 권한: 역할은 패치(ops)만, 소유 밖 필드·다른 씬의 컷은 거부·기록 (블로킹 = 카메라 감독, PD = tier)
- 회의록 전체 대신 씬 조각·현재 상태만 → 모의 측정에서 6단계 입력 토큰 1씬 −79%·3씬 −69%·10씬 −47% (호출 수는 3씬부터 증가) — `design/PR1_결과.md`
- 1~5단계 회의·PD 진행·결정은 그대로. 끄기: `media_config.json` `meeting.scene_loop: false`
- `tests/test_scene_loop.py` (조건부 0회·권한 밖 차단), `meeting_baseline.py --scene-loop --scenes`

## v0.5.0-beta (2026-12-07) — 두 갈래의 v0.4 작업을 main에 통합
- 따로 진행된 두 브랜치를 합침: 제작 보드·캐릭터 시트 검수 갈래(v0.4.1~v0.4.4)와 시네마틱 사전·Antigravity 실행자·스토리 분석 갈래
- 두 갈래가 같은 번호(v0.4.1~v0.4.3)를 서로 다른 변경에 썼으므로, 나중에 만들어진 갈래를 **v0.4.5~v0.4.7로 다시 매김** (아래 각 항목에 원래 번호 표기)
- 작품 산출물(`output/`)은 main에 넣지 않음 — 작품 작업 브랜치에만 있음

## v0.4.7-beta (2026-12-06) — 스토리 분석 연결 *(funny-volta 브랜치에서는 v0.4.3)*
스토리 분석이 시네마틱 사전과 따로 정리되면서, 이야기 단계(1~4단계)에서 쓸 기준이 회의에 들어가지 않았다(시네마틱 사전은 6단계부터).
- **`library/story_analysis.json`** + **`story.py`**: Cinematique ST110~ST121마다 분석 질문·심는 곳·회수·편집 규칙(EDT)·Kling 블록(KB) 연결·리텐션 지점,
  스토리 분석 체크리스트 SA-01~10(로그라인, 리텐션 가설별 장치, 인물 궤적, 정보 공개 순서, 복선 회수, 감정 곡선, Show Don't Tell·여운, 장르의 약속, 장치↔컷, 공간 지리)
- **1단계 회의 시작 때 `00_스토리분석.md`** 를 작품 폴더로 복사하고, 요약을 회의 맥락(Claude·MiniMax 발언)과 crew-* 서브에이전트 읽기 목록에 넣었다
- **회의 지시**: PD 리텐션 가설에 ST 코드(SA-02), 작가 로그라인(SA-01)·인물·정보 공개·복선·모티프 분석, 감독 감정 곡선·ST112. 
  `02_트리트먼트.md`·`04_시나리오.md` 끝에 `## 스토리 장치` 표(ST 코드·장치·심는 씬·회수 씬·메모), 트리트먼트에는 `## 정보 공개 순서`
- **샷 리스트**: 규칙 (21) — 장치표의 심는·회수 씬의 컷 techniques에 같은 ST 코드. 6단계 감독 발언에 장치별 컷 지목
- **스토리 점검** (`story.py check`, 애니매틱 때 자동, 크레딧 없음 → `27_스토리점검.md`, 제작 보드 문서): 회수 없는 복선·모티프, 회수가 심기보다 앞, 장치 아닌 코드, 컷에 ST 코드 없음
- **역할**: 작가(장치표 유지·정보 공개 시점, qc: 복선 회수), 감독(장치별 컷 지목), PD(리텐션 지점별 장치, qc: 완성본에서 작동하는가)
- **사용자 자료 가져오기**: `python story.py import <파일> [--title]`(.md .txt .csv .xlsx .json) → `user_sections`에 붙어 이후 작품의 `00_스토리분석.md`·회의 맥락에 들어간다. 여러 작품 공통 내용만, `story.py remove <제목>`으로 뺀다

## v0.4.6-beta (2026-12-06) — Antigravity 실행자 (Kling 생성·영상 1차 QC) *(funny-volta 브랜치에서는 v0.4.2)*
사용자 PC의 Google Antigravity(Kling AI MCP 연결)에 Kling 생성과 영상 1차 검수를 맡긴다. Antigravity는 데스크톱 프로그램이라 파이프라인이 직접 부르지 못해 파일로 주고받는다.
- **`antigravity.py`** (`enable`·`disable`·`status`): PC마다 켜고 끈다(`local_settings.json`, git 제외 · 환경 변수 `STORY_FACTORY_ANTIGRAVITY`가 우선).
  켜지 않은 PC에서는 예전처럼 기존 에이전트가 맡는다 (Kling 생성: 세션 Claude + MCP, 영상 1차 QC: llm 배분대로 MiniMax·Gemini·Claude)
- **Kling 생성**: MCP 작업 중 service가 kling인 것(기본 배정: 핵심 컷 영상)을 `media/antigravity/kling_<단계>.md|json` 지시서로 넘기고 멈춤.
  같은 단계의 다른 서비스 작업(Higgsfield·Runway)은 세션 Claude가 그대로. 크레딧 확인·기록은 같은 `credits.py` 절차, 유료 결제 금지
- **영상 1차 QC**: 큐레이션 루프의 영상 1차 QC를 `media/antigravity/video_qc.md` 지시서(프레임 3장·기준 이미지·샷 의도·체크리스트)로 넘기고,
  Antigravity가 `media/review_video.json`에 `by: "antigravity"`로 판정. retake는 MiniMax·Gemini 1차 판정처럼 Claude가 확정(크레딧이 드는 결정)
- **Antigravity 작업 공간 파일**: `.agents/rules/story-factory.md`(작품 폴더 밖 금지·결제 금지·프롬프트 그대로·스스로 재생성 금지),
  워크플로 `.agents/workflows/kling-generate.md`(`/kling-generate`), `.agents/workflows/video-qc.md`(`/video-qc`)

## v0.4.5-beta (2026-12-06) — 시네마틱 사전 (Cinematique 3단 프로덕션 파이프라인) *(funny-volta 브랜치에서는 v0.4.1)*
사용자가 정리한 시트 'Cinematique 3단 프로덕션 파이프라인 정리'를 library로 옮기고 부서별로 연결했다.
이미지 프롬프트와 영상 프롬프트를 어떻게 나눠야 하는지에 대한 규칙이 없어서, 영상에 외형·조명을 다시 써 얼굴·배경이 흔들리거나 다축 무빙이 섞이는 문제가 있었다.
- **`library/cinematique.json`** + **`cine.py`**: 기법 150개(CW·LT·CP·ED·ST·FX·GS), 렌즈 12(LNS), 필름 스톡 5(FS), LUT 39, 카메라 78(CAM),
  3단 파이프라인(S1 키프레임·S2 모션·S3 편집), Kling 5블록(KB1~5), 편집 규칙(EDT-01~04), 품질 게이트 10개(CHK), 용어 규칙, S1/S2/S3 예시.
  시트를 고치면 `python cine.py import <xlsx>`로 다시 변환. 6단계 전에 `00_시네마틱사전.md`로 작품 폴더에 복사, 회의 맥락에는 요약(규칙 + 코드 목록)
- **생성 프롬프트 3단 분리** (`media.build_prompt`·`_motion_prompt`, MCP 작업도 같은 함수):
  콘티(S1)는 image_prompt의 시간·동작 구절을 빼고 룩 바이블(카메라·렌즈·필름·화면비)을 붙인다. 첫 프레임이 있는 영상(S2)은 동작·무빙만 — 조명·스타일·외형 재서술을 뺐다
  (예전에는 외형 묘사 600자를 덧붙였음). 영상 프롬프트 끝에 0.5초 정지 문구(편집 핸들). 숫자만 쓴 'NNmm'은 'NNmm lens'로(필름은 'shot on 35mm film').
  `media_config.json` cine(i2v_motion_only·end_hold·look_in_image·lut_dir)로 끌 수 있다
- **샷 리스트**: 최상위 `look_bible`(camera·lens·film_stock·lut·aspect·codes — 작품 전체 잠금), 컷마다 `techniques`(기법 코드 2~5개), 규칙 (17)~(20)
- **장르 가이드**: 장르마다 추천 코드(장르 룩 GS·LUT·필름 스톡·렌즈·조명 LT·구도 CP)
- **역할**: 감독(ST 정보 공개), 작가(Show, Don't Tell·모티프), 카메라(룩 바이블·S1/S2 분리·1축 무빙·끝 정지·렌즈/필름 표기), 조명(LT 코드·광량비·색온도·KB5 S1 잠금),
  미술(CP·FX·GS·FS·LUT), 조연출(EDT-01 뼈대·기법 코드), 편집(EDT-02~04, J/L컷 12~24프레임, 끝 정지 구간은 핸들), 음향(룸톤 연속), 생성 기술감독(Kling 5블록). 6단계 발언 지시에도 반영
- **시네마틱 점검** (`cine.py lint`, 애니매틱 단계 자동, 크레딧 없음 → 25_시네마틱점검.md): S1 동작 어휘, 다축 무빙, 35mm 표기, 룩 바이블, 기법 코드, 씬 내 조명 문구 불일치
- **품질 게이트 실측** (`cine.py gates`, 컬러 매칭 뒤 자동 → 26_품질게이트.md): 클립 끝 0.5초 정지(CHK-CLP-01), 같은 씬 흑레벨 일치(CHK-COL-02).
  최종 컷 검수가 CHK 10개를 코드별 PASS/FAIL/NA로 판정(13_최종컷검수.md '품질 게이트')
- **편집안**: 입력표에 기법 열, J컷 선행 12~24프레임, ED 코드 연결 의도, 끝 정지 구간을 핸들로 잘라 쓰기
- **마스터 LUT**: 룩 바이블의 LUT 코드와 같은 이름의 `.cube`가 `media/luts/`나 `library/luts/`에 있으면 마스터링에 하나만 적용(EDT-04). 파일이 없으면 예전처럼 장르 룩
- 제작 보드 문서 25·26, 문서(meeting·shotlist·production·README·library) 갱신

## v0.4.4-beta (2026-12-06) — 보드: 같은 단계의 PD 결정 절이 덮어써지던 문제
- **문제**: `00_결정사항.md`에서 같은 단계로 묶이는 절(예: '1화 리메이크 편집 v1'과 '업스케일 견적')이 여럿이면
  모두 같은 문서 ID(`<보드ID>~d~00~<단계>`)로 올라가, 마지막 절만 남고 batches.json에 같은 문서가 두 번 들어가 보드 batch 쓰기가 거부될 수 있었다.
- **수정** (`board.py`): 단계별로 절을 모아 한 문서로 합친다(최신 결정이 위, 제목은 '마지막 절 외 N건').

## v0.4.3-beta (2026-12-06) — 캐릭터 시트 정밀 검수 (`sheetqc.py`)
- **문제**: 시트 검수(마스터·캐스팅·미술·생성 기술 부서)가 2000px로 줄인 시트 전체를 눈으로 봤다. 측면 패널의 발·손 방향,
  덧댄 보정(PIL 반전) 이음새는 축소본에서 안 보여, 사용자가 Nora 측면 발 방향·Priya 측면 발/손·골반 방향 오류를 먼저 찾았다.
  반전 보정도 발 주변만 확인해 몸통·손이 반대로 남은 것을 놓쳤다.
- **`sheetqc.py <프로젝트>`**: `media/casting/panels.json`의 패널 좌표로
  1) 측면 얼굴 방향(얼굴 남은 원본 `face_source`에서 피부가 머리 어느 쪽에 몰렸나)과 신발 앞코 방향을 자동 비교해 PASS/FAIL/CHECK/N/A,
  2) 원본 해상도 확대 이미지 `qc/side_<이름>.png`(머리·발 나란히)·`qc/hands_<이름>.png`(패널별 손 구간),
  3) `qc/report.md`·`report.json`을 만든다. FAIL이 있으면 종료 코드 1.
- **검수 규칙**: 시트 판정은 축소 시트가 아니라 이 확대 이미지로 한다. CHECK·FAIL은 사람이 확대 이미지를 본다.
  부분 반전 보정을 했으면 손·골반까지 같은 방향인지 hands 이미지로 확인한다.

## v0.4.2-beta (2026-12-06) — 제작 보드가 프로덕션 이후 단계를 따라가도록
- **문제**: 보드는 `pipeline.py` 실행 기록(pipeline_state.json)으로만 프로덕션 단계를 '완료'로 바꿨다. MCP로 직접 생성한 작품은
  콘티·영상·러프컷이 다 있어도 '기준 이미지·콘티'부터 전부 '대기'였고, 제작 중 열린 회의('영상 생성', 'QC 회의', '1화 리메이크' 등)는
  보드 단계 키와 이름이 달라 어느 단계에도 보이지 않았다. 작품별 문서(13_크레딧현황, 14_영상오디오_워크플로우, 25_1화리메이크_현황 등)도 빠졌다.
- **회의 단계 이름 연결** (`board.py` `STAGE_ALIASES`·`STAGE_KEYWORDS`·`stage_key()`): 보드 단계 이름과 제작 중 회의 이름을 단계 키로 바꾸고,
  없으면 이름 속 낱말(콘티·영상·편집·크레딧 등)로 찾는다. 끝내 못 찾은 이름은 export 때 경고로 알린다.
- **실제 결과물로 단계 판정** (`MEDIA_EVIDENCE`): media/images·video·sfx·video/rough·credits_ledger 등에 파일이 있으면 그 단계를 완료로 보고,
  결과물 탭에 '제작현황(자동)'(화별 개수·최근 파일·마지막 갱신)을 올린다.
- **작품별 문서**: DOCS 목록에 없는 `NN_*.md`도 이름으로 단계를 찾아 읽기 전용으로 올린다.
- **진행 중 표시**: 가장 최근 회의·결정이 열린 단계를 `doing`으로 보내고, 보드 화면(`board/index.html`)이 '진행 중'(● 표시)으로 보여 준다.
- 이 작품 반영: 125건 올림, 이름이 바뀐 옛 발언 문서 34건 정리.

## v0.4.1-beta (2026-12-06) — 제작 보드 문서 ID 수정
- **보드 동기화가 한글 단계 이름에서 막히던 문제**: 회의록.jsonl의 단계 이름이 한글·공백(예: '1화 리메이크', 'QC 회의')이면
  메시지 문서 ID에 그대로 들어가 보드 DB가 거부했다(ID는 영문·숫자·_-.~:@+만). `board.py`의 `safe_id()`가 그런 조각을
  같은 이름이면 늘 같은 짧은 키(`s<해시 8자리>`)로 바꾼다. 문서 안의 `stage` 필드는 원래 이름 그대로라 보드 화면 표시는 같다.
- 실제 작업: 11/29 이후 쌓인 157건(회의 발언 48·문서 섹션 108·프로젝트 1)이 이 문제로 올라가지 못하고 있었다.
- `board.py export`가 `board_sync/`를 비우면서 `edited.json`(보드에서 사람이 고친 문서 목록)까지 지워, 같은 명령을 다시 실행하면 실패하던 문제도 고쳤다(그 파일은 남긴다).

## v0.4.0-beta (2026-12-06) — 부서별 전문 도구 (커버리지·멀티 테이크·캐스팅·로케이션·미술·음향·생성 기술)
v0.3.0 검토 때 정리한 '역할별 추가 기능' 중 남은 항목과 6순위(표정 시트·커버리지·멀티 테이크)를 모두 넣었다.
크레딧이 추가로 드는 것(멀티 테이크, 표정 시트, 리버스 앵글 기준 이미지, 음성 오디션)은 꺼져 있거나 회의에서 정한 곳만, PD·사용자 승인 후.
- **PD — 품질 기준·리텐션 가설**: 1단계에서 레퍼런스 3개(가져올 한 가지씩)·리텐션 가설(첫 3초·15초·중간·마지막)·오프닝 2안을 기획안에.
  최종 컷 검수가 그 지점마다 1~5로 평가(`retention`, 13_최종컷검수.md '리텐션 가설 점검')
- **조연출 — 커버리지 컷**: 샷 리스트 `shot_role`(establishing·main·reaction·insert·cutaway), 대사 씬마다 리액션·인서트. 편집 입력표·편집안이 활용
- **핵심 컷 멀티 테이크** (`takes.py`, 파이프라인 `key_takes` 단계, `media_config.json` takes): 기본 꺼짐(key_takes 1). 켜면 견적 → 승인 → 추가 생성(`media/takes/<컷>/takeN.mp4`) →
  감독이 연기·모핑·구도·연결 기준으로 선택(PD 배분 `take_select`, decision·balanced 모드 Claude) → 21_테이크선택.md. 사람이 `takes.py use`로 바꿀 수 있음. MCP·웹은 handoff
- **캐스팅 — 표정 시트·음성 오디션** (`casting.py`): 지정한 인물만 표정 시트 기준 이미지(`expr_<인물>`), 후보 목소리로 대표 대사 생성 → 22_음성오디션.md → 사람이 `pick`
- **작품별 목소리**: 대사 음성의 voice_id를 작품 폴더 `media/voices.json`에서 먼저 찾는다. 예전에는 공통 설정(`media_config.json` voices)에 인물 이름별로 넣어야 해
  작품끼리 인물 설정이 섞일 수 있었다(한 세션 = 한 프로젝트 규칙과 어긋남). 공통 설정은 호환용으로만 남김. MCP 음성 작업 프롬프트에도 확정 목소리를 넘김
- **로케이션 — 평면도·리버스 앵글**: 장소 엘리먼트에 `floor_plan`(방위 기준 배치·이름 붙인 카메라 위치), `reverse_angle`(반대 방향 기준 이미지 `loc_<장소>__reverse`).
  카메라에 'reverse'가 있는 컷의 콘티는 이 이미지를 먼저 참조
- **미술 — 팔레트 hex·컬러 스크립트 스트립** (`colorscript.py`, 23_컬러스크립트.md, `media/colorscript.png`): 샷 리스트 `palette`·`color_script`,
  애니매틱(콘티)·컬러 매칭(영상) 단계에서 자동으로 스트립을 만들고 계획 색과의 차이를 표시. 크레딧 없음
- **화면 속 글자 후반 합성**: 샷 리스트 `onscreen_text`. 생성 프롬프트에는 '빈 간판·빈 화면'만 넣고, 마스터링에서 컷 시간에 맞춰 화면 위쪽에 합성(`media/onscreen_text.srt`)
- **카메라 — 렌즈·샷 크기 아크** 규칙 추가
- **음향 — D/M/E 스템 납품**(`media/deliver/stems`: 대사·음악·효과), **립싱크 검수**(최종 검수 issue `lip_sync`), **음악 히트 포인트**(큐 `hit_points`,
  음악 생성 프롬프트에 큐 시작 기준 초로)
- **생성 기술감독 역할 추가** (`roles.py` techsup, `crew-techsup`, Sonnet): 모델별 프롬프트 문법·강점·약점, 컷별 모델 배정과 위험 컷 대안, 후처리 판단.
  `library/model_notes.json` + `modelnotes.py`: 6단계 전에 `00_모델노트.md`로 작품 폴더에 복사, 승인된 prompt_suffix·negative_extra는 생성 프롬프트에 자동 반영,
  작품이 끝나면(report 단계) 큐레이션 기록에서 모델별 후보(24_모델노트후보.md) → 사용자 승인 후 `modelnotes.py add`
- 제작 보드 문서 21~24 추가, 문서(meeting·shotlist·production·SKILL·README·library) 갱신

## v0.3.1-beta (2026-12-06) — 장르 가이드·음악감독
장르마다 카메라·조명·색·미술·음악·편집의 관례가 다른데, 부서들이 매번 처음부터 정하거나 막연한 'cinematic'으로 썼다.
조사한 촬영·조명·색채·영화음악·AI 영상 프롬프트 자료를 장르별로 정리해 모든 부서가 같은 출발점을 읽게 했다.
- **장르 라이브러리** (`library/genres.json`, 여러 작품 공통): 시네마틱·드라마·로맨스·스릴러·호러·코미디·액션·SF·판타지·누아르·다큐·숏폼 세로(포맷) 12종.
  장르마다 카메라·조명·색(+마스터링용 약한 룩 값)·미술·음악·사운드·편집(평균 컷 길이)·연기·피할 것·네거티브·장르 QC 질문, 영어 프롬프트 어휘, 출처 목록
- **`genres.py`** (`list`·`show`·`suggest`·`set`): 작품 장르(주 + 보조)를 `project.json`에 저장하고 작품 폴더에 `00_장르가이드.md`를 쓴다
  (crew-* 서브에이전트는 작품 폴더만 읽을 수 있어서). API 실행(`main.py`)은 1단계 뒤 기획안 키워드로 자동 지정, 세션 모드는 마스터가 `set`
- **장르 가이드 연결**: MiniMax 발언 맥락(`llm._context`)·API 회의 맥락(`crew._context_block`)·crew-* 읽기 목록, 부서별 최종 영상 규칙(감독·작가·카메라·조명·미술·음향·편집),
  샷 리스트 규칙 (12) style_prompt에 장르 색 어휘·negative_prompt에 장르 네거티브, 사운드 플랜, 애니매틱 타이밍(장르 평균 컷 길이와 비교)·편집 입력, 최종 컷 검수(장르 QC 질문)
- **음악감독(컴포저) 역할 추가** (`roles.py` composer, `crew-composer`, Sonnet): 테마 선율·라이트모티프, 큐 시트(시작·끝 컷, 들어오고 빠지는 방식, 히트 포인트, 침묵),
  장르별 편성·템포·화성, 영어 음악 프롬프트 구조(장르·편성·BPM·분위기·intro→build→climax·instrumental). 3단계(음악 콘셉트)·6단계(큐 시트) 회의에서 발언,
  사운드 플랜은 음향 감독(배경음·효과음)과 음악감독(음악 큐) 공동 작성, 최종 검수 기준에 포함. 음향 감독은 사운드 디자인에 집중
- **장르 룩** (`post.master`, `edit.genre_look` 기본 0.5): 주 장르의 채도·대비·밝기·따뜻함을 eq·colorbalance로 약하게. LUT를 지정하면 쓰지 않는다
- 참고: 사용자가 보낸 조명·카메라 앵글 프롬프트 페이지(morphic.com, lumalabs.ai)는 이 환경의 네트워크 허용 목록 밖이라 직접 읽지 못해, 같은 주제의 공개 자료로 대신 조사했다

## v0.3.0-beta (2026-12-06) — 전문가 수준 편집·연기·색·사운드 (크레딧 추가 없음)
결함을 막는 장치는 있었지만 결과를 더 좋게 만드는 장치가 약했다. 러프컷이 클립을 그대로 이어 붙였고(트림·전환·J/L컷 없음),
색은 LUT 하나뿐, 연기 지시는 감정 한 단어, 검수는 결함만 봤다. 모두 ffmpeg·LLM으로 해결해 생성 크레딧은 늘지 않는다.
- **편집감독 역할 추가** (`roles.py` editor, `crew-editor`, Opus): 컷 포인트·J/L컷·리듬(평균 컷 길이)·전환·AI 클립의 정지·모핑 구간 잘라 내기.
  6단계 회의에서 리듬·핸들·전환 원칙을 말하고, 바이블에 편집 리듬이 들어간다
- **편집안** (`edit.py plan`, `media/edit/edit_plan.json`, `18_편집안.md`): 컷마다 쓸 구간(in/out)·전환(cut/dissolve/dip)·대사 오프셋(J컷)·빼기, 첫/끝 페이드.
  `media.assemble`이 편집안대로 자르고(트림), 디졸브(xfade)·딥(검은 화면 거치기)을 넣고, 대사를 타임라인에 직접 놓는다(J컷, 컷을 넘는 대사는 L컷).
  편집안이 없으면 기본 규칙(앞 0.3초 트림, 대사가 다 들리는 길이). 편집표 CSV에 소스 in/out·전환·오프셋, EDL에 소스 구간과 CMX 디졸브 이벤트.
  최종 컷 검수의 trim·extend·reorder 노트는 재생성 대신 편집안 수정으로 (`--redo edit_plan,…`)
- **애니매틱 리뷰** (`edit.py animatic`, `17_애니매틱리뷰.md`): 영상 크레딧 전에 감독·편집감독이 컷 길이(대사가 잘리는 컷은 늘림)·정지 화면 전환·연기 지시를 확정해
  샷 리스트에 반영(원본 백업). `ready: false`면 영상 단계 전에 멈춤. 타이밍 표 `media/qc/animatic_timing.md`
- **연기·시작/끝 프레임**: 샷 리스트에 `performance`(시작 상태 → 행동 동사 → 끝 상태, 미세 표정)·`start_frame`·`end_frame`.
  콘티는 start_frame을, 영상은 'Performance / Opens on / Ends on'으로 프롬프트에 자동 포함 (예전 샷 리스트도 그대로 동작)
- **감정 목표 달성도**: 콘티 검수(`emotion_score` 1~5, 핵심 컷 2점 이하면 retake)·최종 컷 검수(`emotion`)가 결함과 함께 평가
- **컬러 매칭** (`grade.py`, `20_컬러매칭.md`): 씬마다 기준 컷(지정 > 핵심 컷 > 밝기 중간 컷)에 맞춰 컷별 채널 기울기·오프셋(lutrgb)을 러프컷에 적용,
  보정 한계를 넘는 컷은 재생성 후보로 보고. `edit.grain`(필름 그레인)으로 질감 통일. 추가 라이브러리 없이 ffmpeg만
- **사운드 스파팅** (`sound.py spot`, `19_사운드스파팅.md`): 효과음을 계획 시점 ±0.75초 안에서 화면 움직임이 시작되는 프레임에 맞추고, 편집에서 잘린 구간을 반영.
  씬 전환 때 다음 씬 배경음을 0.8초 먼저 들임(프리랩, `sound.ambience_prelap_sec`). 효과음 offset은 생성 클립 시작 기준으로 정의
- **조명 문구 공식**: 셋업 이름 → 키 라이트 광원·방향 → 빛의 질 → 색온도 → 대비비 → 보조광·림·실용 광원 → 분위기 (조명감독·샷 리스트 규칙). 카메라 감독은 무빙 속도·심도·초점 이동 추가
- 파이프라인 ④ 구간: 편집안 → 컬러 매칭 → 러프컷 → 사운드(실제 타임라인 기준) → 스파팅 → 마스터링. ②에 애니매틱 리뷰.
  PD LLM 배분: `animatic_review`·`edit_plan`은 decision·balanced 모드에서 Claude
- 고침: 사운드 믹스·최종 믹스가 전체 길이를 컷 길이 합으로 계산(디졸브 겹침 미반영) → 마지막 컷 끝으로.
  지난 멈춤의 `media/handoff.md`가 남아 `projects.py status`가 끝난 일을 '멈춘 곳'으로 보여 줌 → 실행할 때 지우고 필요하면 다시 씀

## v0.2.2-beta (2026-11-30) — 마스터 에이전트(story-factory)로 통합, 컨텍스트 정리
- **진입점 하나**: `production-meeting`·`mcp-production` 두 스킬을 `story-factory` 마스터 스킬로 합침. 메인 세션이 마스터(서브에이전트는 다른 서브에이전트를 부를 수 없음)
  - `SKILL.md`는 상태 → 할 일 표와 절대 규칙만, 절차는 필요할 때만 읽는 참고 파일로: `meeting.md` · `shotlist.md` · `production.md` · `board.md`
  - `python projects.py status`: 진행 위치(회의 단계·파이프라인·멈춘 곳·큐레이션)와 다음 할 일
- **컨텍스트 정리**: CLAUDE.md는 규칙만(보드 절차는 board.md로), 스킬에서 꺼진 기능(Gemini·Codex) 설명·API 모드 중복 절차 제거,
  crew-* 서브에이전트에서 회의에 쓰지 않는 검수 체크리스트를 빼고 '일하는 방식'을 줄임 (검수 체크리스트는 파이프라인 검수 프롬프트에서 계속 씀)
- **동기화**: `python build_agents.py --check` — 에이전트가 roles.py와 같은지, 스킬이 가리키는 스크립트·참고 파일이 있는지, 없어진 스킬 이름이 남았는지,
  CLAUDE.md와 CHANGELOG 버전이 같은지 검사. 마스터가 시작할 때마다 실행

## v0.2.1-beta (2026-11-30) — 시퀀스 검수 (컷 연결·화면 방향·씬 구성)
- **시퀀스 검수** (`sequence.py`): 씬의 컷이 다 모이면 콘티에서 한 번(영상 크레딧 쓰기 전), 영상에서 한 번(앞 컷 끝 프레임 ↔ 다음 컷 시작 프레임) 점검
  - 화면 방향: 180도 축, 인물 화면 좌우 위치, 시선 매칭(아이라인), 이동 방향 연속성
  - 컷 연결: 동작 연결, 점프컷(같은 크기·각도), 카메라 무빙 방향 충돌
  - 씬 구성: 설정 컷, 샷 크기 흐름, 대사 장면 리액션·커버리지, 감정 정점, 빠진·중복 컷
  - 연속성: 조명·색·시간대, 의상·소품·헤어, 컷 길이·리듬
  - 재생성할 컷은 큐레이션 루프로 (통과했던 컷도 다시 열어 Claude가 결정), low는 기록만. 씬이 바뀌지 않으면 다시 보지 않음
  - 결과 `16_시퀀스검수.md` (재생성으로 고친 연결 이력 포함)
- **샷 리스트 `blocking`** (필수): 인물의 화면 좌우 위치·얼굴과 시선 방향·이동 방향·카메라 축 위치. 이미지·영상 프롬프트에 'Screen direction'으로 들어가고,
  시퀀스·최종 컷 검수가 이 의도와 비교한다. 카메라 감독 규칙에 축 설계·샷 크기 흐름·점프컷 금지 추가
- 영상 시퀀스는 일반·핵심 컷이 모두 모인 뒤(`video_key` 단계 끝)에 한다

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

## v0.1.1-beta 보충 (2026-11-29, 실제 프로젝트 운영 중 기록)
- MiniMax 외국어 섞임 처리 변경: 영어 원어 작품에서 대사·인물명 때문에 '영어 단어 과다' 검사가 거의 매번 걸려 발언을 버리고 Claude로 다시 받던 문제(실제 프로젝트에서 7회 중 4회). 이제 기본값은 받아서 기록하고(한자 섞임은 회의록에 표시), PD 결정·최종 문서(Claude)에서 한글로 정리한다. 예전 동작은 `credit_policy.json` `llm.minimax.quality.mixed_language: "reject"`.

- MiniMax 이미지 생성 실측(2026-11-29): 이 환경의 키로 image-01 생성 성공(1280×720). 결과 파일은 `hailuo-image-algeng-data-us.oss-us-east-1.aliyuncs.com`에서 내려받으므로 클라우드 환경 허용 목록에 추가함. 영상·음성 결과 호스트는 첫 생성 때 확인. M Plan 크레딧 차감 여부는 콘솔에서 확인 필요.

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
