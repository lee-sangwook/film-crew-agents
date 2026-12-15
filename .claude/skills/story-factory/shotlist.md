# 06_샷리스트.json 형식 (6단계 산출물)

`crew.py`의 `SHOTLIST_SCHEMA`와 같은 형식. crew-ad에게 이 파일을 읽고 JSON만 돌려 달라고 하고, 돌려받은 JSON을 그대로 저장한 뒤
`python -c "import json;json.load(open('<폴더>/06_샷리스트.json'))"`로 형식을 확인하고 `python media.py export <폴더>`로 `06_엘리먼트북.md`를 만든다.

## 최상위
- `style_prompt`, `negative_prompt` (영어)
- `palette[]`(`name` 영어, `hex` #RRGGBB, `use`) — 미술감독의 작품 팔레트 3~5색 / `color_script[]`(`scene`, `dominant`, `hex`, `mood`) — 모든 씬의 지배 색(hex는 화면 평균 밝기에 가깝게)
- `look_bible`(`camera`, `lens`, `film_stock`, `lut`, `aspect`, `codes[]`) — v0.4.5 룩 바이블(Cinematique S0). 작품 전체에서 잠그고 컷마다 바꾸지 않는다.
  카메라·렌즈·필름·화면비는 콘티 프롬프트 끝에 자동으로 붙고(`cine.look_line`), `lut`의 코드(예: `LUT-03`)와 같은 이름의 `.cube`가 `library/luts/`나 `media/luts/`에 있으면 마스터링에 쓰인다.
- 엘리먼트 `characters[]` · `locations[]` · `props[]` (형식: `elements.py`의 `SPEC`)
  - 공통: `name`, `summary`, 고정 요소 `attributes` (영어)
    - 인물 `age_body`·`face`·`hair`·`skin`·`distinctive` (+ `voice`) / 장소 `structure`·`materials`·`landmarks`·`palette`·`era` (+ `floor_plan` 방위 기준 배치·이름 붙인 카메라 위치, `reverse_angle` 반대 방향 기준 이미지 여부) / 소품 `shape_size`·`color`·`material`·`details`
  - 씬 구간별 변형: 인물 `outfits[]`(`id`, `scenes`, `description`) / 장소 `variants[]`(`id`, `scenes`, `time_of_day`, `weather`, `lighting`) / 소품 `states[]`(`id`, `scenes`, `condition`)

## shots[]
`shot_id`, `scene`, `summary`, `tier`(`key`|`general`), `duration_sec`, `characters`, `location`, `props`, `emotion`,
`camera`(영어), `lighting`(영어), `continuity`, `blocking`(영어), `performance`(영어), `start_frame`(영어), `end_frame`(영어),
`chain_from_previous`, `techniques`(기법 코드 2~5개, `00_시네마틱사전.md`), `shot_role`(`establishing`|`main`|`reaction`|`insert`|`cutaway`), `onscreen_text`(화면 속 글자 원문 또는 빈 문자열),
`image_prompt`(영어), `video_prompt`(영어),
`dialogue[]`(`character`, `line`, `delivery`), `sfx`, `music_cue`

`coverage`(선택, v0.5.14 자연스러운 연출, 문자열 또는 목록) = 화면 구성. 대화 `dialogue`(어깨 너머)·`dirty_single`·`reaction`·`walk_and_talk` / 초점 `rack_focus`(가까운 손·소품 → 얼굴)·`focus_in`·`focus_out`(씬 끝 흐려지며 퇴장) / 시점 `observe`(잎 너머 먼발치)·`pov`·`low_angle`·`high_angle` / 구도 `frame_in_frame`(문·창·거울 틀)·`silhouette`·`reflection` / 친밀 `intimate`(역광 옆얼굴) / 디테일 `imply`(바닥 높이 암시)·`cutaway`·`pull_back` / 암시 미장센(v0.5.16) `empty_trace`(사람이 떠난 공간의 흔적: 김 오르는 빈 욕조·식은 찻잔)·`fragment`(발끝·손·떨어진 천만, 얼굴은 프레임 밖)·`concealed`(나무 둥치·문틀 같은 큰 전경이 화면 절반을 덮고 인물은 반만). 4컷 이상 씬에는 암시 컷(empty_trace·fragment·concealed·imply·cutaway)을 하나 이상, 에피소드 컷의 15~25% — 없으면 `framing.py variety`가 지적한다. 문구는 `look_bible.naturalism.coverage`(초점 이동처럼 움직임이 있는 것은 S1 시작 상태와 S2 움직임이 따로). 없으면 `camera`의 OTS만 dialogue.
`gen`·`b_clip`(선택, v0.5.17 A·B 혼합 연출, PD·생성 기술감독) = 영상 생성 방식. `"A"`(기본) = 키프레임 한 컷 i2v — 암시 컷(empty_trace·fragment·concealed)·인서트·실루엣·POV·초점 이동·인물 없는 컷·북엔드 구도. `"B"` = 연기·대사·리액션 컷을 2~3컷씩 묶어 한 클립(8초 이하, 첫 컷 키프레임을 시작 프레임, 엘리먼트로 인물 고정)으로 생성하고 `b_clip`에 묶음 id(예: `B_2a`). 묶음 안에 암시 컷은 넣지 않는다. `media.py generate --what video`는 gen B 컷을 건너뛴다.
**컷 변화:** 같은 크기 3연속·같은 크기+각도 연속(점프컷)을 피하고, 씬마다 클로즈업·인서트·리액션과 연출 구성 2종 이상. 잠금 뒤 `python framing.py variety <폴더> [--episode N]`.
`still_beat: true` = 의도된 웃음 박자의 정지·대칭 컷(그 컷만 locked-off·대칭 유지). 그 밖의 컷은 포즈 대신 움직이는 순간, 시선은 렌즈 밖, 얼굴은 삼분선(9:16 크롭이 담기는 가운데 절반 안).
`blocking` = 인물의 화면 좌우 위치, 얼굴·시선 방향, 이동 방향, 카메라가 축의 어느 쪽인지. 예: `MINA screen-left facing right, walks left-to-right; camera on south side of the axis`.
축을 일부러 넘으면 `crosses the axis on purpose: <이유>`. 시퀀스 검수와 최종 컷 검수가 이 의도와 화면을 비교한다.

`performance` = 감독의 연기 디렉션: 시작 상태 → 행동 동사 → 끝 상태 + 미세 표정. 결과 형용사(sad) 대신 보이는 행동.
예: `starts staring at the phone, slowly turns it face down, ends looking out the window; micro-expression: jaw tightens, one slow exhale`.
`start_frame`·`end_frame` = 카메라 감독의 첫·끝 구도(샷 크기, 인물 위치·자세). 콘티 이미지는 start_frame을 그리고(영상의 첫 프레임), end_frame은 다음 컷과 붙는 지점.
세 필드는 이미지·영상 프롬프트에 자동으로 들어간다 (`media.build_prompt`). 예전 샷 리스트에 없으면 빈 채로 동작.

## 쓰기 권한 (씬 루프, `scene_loop.py`의 OWNERS)
작가 `dialogue`(비트로) · 감독 `performance`·`emotion`·`techniques`·`style_prompt` · 카메라 감독 컷 만들기·`camera`·`blocking`·`start_frame`·`end_frame`·`continuity`·프롬프트·`look_bible` ·
편집감독 `duration_sec`·`chain_from_previous` · 조명 `lighting` · 음악 `music_cue` · 음향 `sfx`·인물 `voice` · 미술 소품·`palette`·`color_script`·`onscreen_text`·`negative_prompt` ·
캐스팅 인물 · 로케이션 장소 · PD `tier` · 생성 기술감독 프롬프트 점검·`split`·`usable_window` · 음향 `audio_replace` · 조연출 순서·`skip_video`. 다른 역할 소유 필드를 바꾸면 거부된다.
**컷 끝 상태(ShotState, PR 3)**: `exit_screen_dir`·`exit_gaze`(카메라 감독), `key_light_side`(조명감독 — 같은 조명 셋업 안에서 고정, 안 불린 씬은 앞 씬 값),
`prop_state`(미술 — 기본값은 작가 scene_facts). 다음 씬에는 앞 컷의 이 값만 넘긴다.
**우선순위 락**: 인물 고정 요소(머리색·나이대, 정의된 attributes 재정의)와 시퀀스 연속성(같은 셋업의 키 라이트 방향, 앞 컷과 좌우 위치·이동 방향)을
어기는 패치는 그 op의 `override_reason`(연출 이유)이 없으면 거부된다. 컬러 스크립트와 반대인 색 온도 어휘는 경고만. `priority.py`.
**씬 주도 편향(PR 2)**: 감독이 씬마다 `scene_bias` = {`lead_voice`, `subordinate_rule`, `forbidden_defaults`: [{code, note}]} (code는 `scene_loop.FORBIDDEN_RULES`:
wide_exposition·reverse_per_line·follow_pan·handheld·slow_motion·insert_shot·close_up·dutch_angle·music)와 비트별 `performance`·`emotion`·`techniques`를 정하고, 코드가 비트를 맡은 컷에 넣는다.
금지 기본값에 걸린 컷은 `human_review`(사람 확인) — 취향 영역이라 생성은 막지 않는다.
`usable_window` = 생성 클립에서 쓸 구간 [시작초, 끝초] — `edit.py` 편집안의 `in_sec` 기본값(음향 스파팅도 이 값을 따른다). `gate_block` = 잠금 때 복합 동작으로 생성이 막힌 사유(고친 뒤 지우고 다시 잠금).

## 품질 규칙
- 한 컷에 행동 하나·무빙 하나. `video_prompt`는 '주체 + 행동 + 무빙'으로 보이는 것만.
- **클립 단위(v0.5.20)**: 규격은 컷 수가 아니라 클립 수. 연기 클립(B)은 같은 장소·축·조명, 고정 인물 2명 이내, 8~12초(상한 15초), 안의 컷 나눔은 최대 3컷·각 2.5초 이상.
  구도 컷(A: 인서트·암시·설정·실루엣)은 1.5~4초. **1.5초 미만 컷은 만들지 않고, 1.5초 이하 컷은 A 인서트만, 연달아 둘 이상 두지 않는다.** 정지+줌 컷은 화당 1개 이하(`still_beat`).
  클립 하나에 모델을 섞지 않는다. 평균 컷 길이를 목표로 컷을 늘리지 않는다. 점검: `python framing.py variety <폴더>`가 1.5초 이하 컷 비율·연속·정지 컷 수를 지적한다.
- 씬마다 180도 축을 정하고 좌우 위치·시선·이동 방향을 컷끼리 맞춘다. 같은 크기·각도 컷을 연달아 붙이지 않는다(점프컷).
- 씬 첫 컷은 설정 컷. 같은 씬은 같은 `lighting` 문구 — 순서: 셋업 이름 → 키 라이트 광원·방향 → 빛의 질 → 색온도 → 대비비 → 보조광·림·실용 광원 → 분위기.
- 인물·장소·소품은 엘리먼트로 한 번만 정의하고 컷에서는 이름으로 참조(변형은 씬 번호로 자동 선택).
- 컷 길이는 대사·동작보다 1~2초 길게(편집 핸들). 핵심 컷(`key`)은 첫 3초·감정 정점·마지막 컷 위주로 아껴 지정.
- `sfx`의 시점은 생성 클립 시작 기준. 편집 뒤 스파팅이 화면 움직임에 맞춘다.
- 커버리지: 대사 씬마다 `reaction`·`insert` 컷을 하나 이상(1.5초 이상 A 컷으로, 연기 클립 대사 중간에 끼우지 않는다) (정지 화면으로 충분하면 `skip_video`). 편집감독이 길이 조절·대사 사이를 덮는 데 쓴다.
- 화면 속 글자(간판·문자 메시지·편지)는 `onscreen_text`에만. 프롬프트에는 글자를 넣지 않는다(빈 간판) — 마스터링에서 화면 위쪽에 합성.
- 마주 보는 대화가 있는 장소는 `reverse_angle: true`, 리버스 컷의 `camera`에 `reverse` — 반대 방향 기준 이미지를 참조로 쓴다.
- 장르 가이드가 있으면 `style_prompt`에 장르 색 어휘, `negative_prompt`에 장르 네거티브 (회의 결정이 우선).

## Cinematique 3단 규칙 (v0.4.5, `00_시네마틱사전.md`)
- **S1 `image_prompt`** = 키프레임: 샷 크기·앵글·렌즈·광원·색온도·질감만. dolly·pan·tracking·zoom·rack focus·slow motion 같은 시간·동작 어휘 금지 (남아 있으면 생성 때 그 구절을 뺀다).
- **S2 `video_prompt`** = 모션: 피사체 단일 동작 하나 + 카메라 한 축의 무빙과 속도 + 끝 0.5초 정지. 외형·배경·조명을 다시 쓰지 않는다 — 첫 프레임이 있으면 생성 프롬프트에서도 빠진다 (`media_config.json` `cine.i2v_motion_only`). 정지 컷은 `locked-off, no camera movement`.
- **S3** = 편집: 씬마다 마스터 → 커버리지 → 인서트 뼈대(EDT-01), 축·아이라인(ED095·ED096), 연결 의도는 `techniques`에 ED 코드(ED098 J컷, ED103 컷 온 액션, ED104 스매시 컷).
- 렌즈는 `50mm lens`, 필름은 `shot on 35mm film`. 숫자만 쓴 `35mm`는 생성 때 `35mm lens`로 바뀐다.
- 점검: `python cine.py lint <폴더>` → `25_시네마틱점검.md` (애니매틱 단계에서 자동, 크레딧 없음).
- **스토리 장치 (v0.4.7)**: `04_시나리오.md` `## 스토리 장치` 표의 심는 씬·회수 씬마다 그 장치를 보여 주는 컷 하나 이상의 `techniques`에 같은 ST 코드(ST110~ST121).
  점검: `python story.py check <폴더>` → `27_스토리점검.md` (애니매틱 때 자동).
