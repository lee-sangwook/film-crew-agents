# 06_샷리스트.json 형식 (6단계 산출물)

`crew.py`의 `SHOTLIST_SCHEMA`와 같은 형식. crew-ad에게 이 파일을 읽고 JSON만 돌려 달라고 하고, 돌려받은 JSON을 그대로 저장한 뒤
`python -c "import json;json.load(open('<폴더>/06_샷리스트.json'))"`로 형식을 확인하고 `python media.py export <폴더>`로 `06_엘리먼트북.md`를 만든다.

## 최상위
- `style_prompt`, `negative_prompt` (영어)
- `palette[]`(`name` 영어, `hex` #RRGGBB, `use`) — 미술감독의 작품 팔레트 3~5색 / `color_script[]`(`scene`, `dominant`, `hex`, `mood`) — 모든 씬의 지배 색(hex는 화면 평균 밝기에 가깝게)
- 엘리먼트 `characters[]` · `locations[]` · `props[]` (형식: `elements.py`의 `SPEC`)
  - 공통: `name`, `summary`, 고정 요소 `attributes` (영어)
    - 인물 `age_body`·`face`·`hair`·`skin`·`distinctive` (+ `voice`) / 장소 `structure`·`materials`·`landmarks`·`palette`·`era` (+ `floor_plan` 방위 기준 배치·이름 붙인 카메라 위치, `reverse_angle` 반대 방향 기준 이미지 여부) / 소품 `shape_size`·`color`·`material`·`details`
  - 씬 구간별 변형: 인물 `outfits[]`(`id`, `scenes`, `description`) / 장소 `variants[]`(`id`, `scenes`, `time_of_day`, `weather`, `lighting`) / 소품 `states[]`(`id`, `scenes`, `condition`)

## shots[]
`shot_id`, `scene`, `summary`, `tier`(`key`|`general`), `duration_sec`, `characters`, `location`, `props`, `emotion`,
`camera`(영어), `lighting`(영어), `continuity`, `blocking`(영어), `performance`(영어), `start_frame`(영어), `end_frame`(영어),
`chain_from_previous`, `shot_role`(`establishing`|`main`|`reaction`|`insert`|`cutaway`), `onscreen_text`(화면 속 글자 원문 또는 빈 문자열),
`image_prompt`(영어), `video_prompt`(영어),
`dialogue[]`(`character`, `line`, `delivery`), `sfx`, `music_cue`

`blocking` = 인물의 화면 좌우 위치, 얼굴·시선 방향, 이동 방향, 카메라가 축의 어느 쪽인지. 예: `MINA screen-left facing right, walks left-to-right; camera on south side of the axis`.
축을 일부러 넘으면 `crosses the axis on purpose: <이유>`. 시퀀스 검수와 최종 컷 검수가 이 의도와 화면을 비교한다.

`performance` = 감독의 연기 디렉션: 시작 상태 → 행동 동사 → 끝 상태 + 미세 표정. 결과 형용사(sad) 대신 보이는 행동.
예: `starts staring at the phone, slowly turns it face down, ends looking out the window; micro-expression: jaw tightens, one slow exhale`.
`start_frame`·`end_frame` = 카메라 감독의 첫·끝 구도(샷 크기, 인물 위치·자세). 콘티 이미지는 start_frame을 그리고(영상의 첫 프레임), end_frame은 다음 컷과 붙는 지점.
세 필드는 이미지·영상 프롬프트에 자동으로 들어간다 (`media.build_prompt`). 예전 샷 리스트에 없으면 빈 채로 동작.

## 품질 규칙
- 한 컷에 행동 하나·무빙 하나. `video_prompt`는 '주체 + 행동 + 무빙'으로 보이는 것만.
- 씬마다 180도 축을 정하고 좌우 위치·시선·이동 방향을 컷끼리 맞춘다. 같은 크기·각도 컷을 연달아 붙이지 않는다(점프컷).
- 씬 첫 컷은 설정 컷. 같은 씬은 같은 `lighting` 문구 — 순서: 셋업 이름 → 키 라이트 광원·방향 → 빛의 질 → 색온도 → 대비비 → 보조광·림·실용 광원 → 분위기.
- 인물·장소·소품은 엘리먼트로 한 번만 정의하고 컷에서는 이름으로 참조(변형은 씬 번호로 자동 선택).
- 컷 길이는 대사·동작보다 1~2초 길게(편집 핸들). 핵심 컷(`key`)은 첫 3초·감정 정점·마지막 컷 위주로 아껴 지정.
- `sfx`의 시점은 생성 클립 시작 기준. 편집 뒤 스파팅이 화면 움직임에 맞춘다.
- 커버리지: 대사 씬마다 `reaction`·`insert` 컷을 하나 이상 (정지 화면으로 충분하면 `skip_video`). 편집감독이 길이 조절·대사 사이를 덮는 데 쓴다.
- 화면 속 글자(간판·문자 메시지·편지)는 `onscreen_text`에만. 프롬프트에는 글자를 넣지 않는다(빈 간판) — 마스터링에서 화면 위쪽에 합성.
- 마주 보는 대화가 있는 장소는 `reverse_angle: true`, 리버스 컷의 `camera`에 `reverse` — 반대 방향 기준 이미지를 참조로 쓴다.
- 장르 가이드가 있으면 `style_prompt`에 장르 색 어휘, `negative_prompt`에 장르 네거티브 (회의 결정이 우선).
