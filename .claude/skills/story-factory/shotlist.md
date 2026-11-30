# 06_샷리스트.json 형식 (6단계 산출물)

`crew.py`의 `SHOTLIST_SCHEMA`와 같은 형식. crew-ad에게 이 파일을 읽고 JSON만 돌려 달라고 하고, 돌려받은 JSON을 그대로 저장한 뒤
`python -c "import json;json.load(open('<폴더>/06_샷리스트.json'))"`로 형식을 확인하고 `python media.py export <폴더>`로 `06_엘리먼트북.md`를 만든다.

## 최상위
- `style_prompt`, `negative_prompt` (영어)
- 엘리먼트 `characters[]` · `locations[]` · `props[]` (형식: `elements.py`의 `SPEC`)
  - 공통: `name`, `summary`, 고정 요소 `attributes` (영어)
    - 인물 `age_body`·`face`·`hair`·`skin`·`distinctive` (+ `voice`) / 장소 `structure`·`materials`·`landmarks`·`palette`·`era` / 소품 `shape_size`·`color`·`material`·`details`
  - 씬 구간별 변형: 인물 `outfits[]`(`id`, `scenes`, `description`) / 장소 `variants[]`(`id`, `scenes`, `time_of_day`, `weather`, `lighting`) / 소품 `states[]`(`id`, `scenes`, `condition`)

## shots[]
`shot_id`, `scene`, `summary`, `tier`(`key`|`general`), `duration_sec`, `characters`, `location`, `props`, `emotion`,
`camera`(영어), `lighting`(영어), `continuity`, `blocking`(영어), `chain_from_previous`, `image_prompt`(영어), `video_prompt`(영어),
`dialogue[]`(`character`, `line`, `delivery`), `sfx`, `music_cue`

`blocking` = 인물의 화면 좌우 위치, 얼굴·시선 방향, 이동 방향, 카메라가 축의 어느 쪽인지. 예: `MINA screen-left facing right, walks left-to-right; camera on south side of the axis`.
축을 일부러 넘으면 `crosses the axis on purpose: <이유>`. 시퀀스 검수와 최종 컷 검수가 이 의도와 화면을 비교한다.

## 품질 규칙
- 한 컷에 행동 하나·무빙 하나. `video_prompt`는 '주체 + 행동 + 무빙'으로 보이는 것만.
- 씬마다 180도 축을 정하고 좌우 위치·시선·이동 방향을 컷끼리 맞춘다. 같은 크기·각도 컷을 연달아 붙이지 않는다(점프컷).
- 씬 첫 컷은 설정 컷. 같은 씬은 같은 `lighting` 문구.
- 인물·장소·소품은 엘리먼트로 한 번만 정의하고 컷에서는 이름으로 참조(변형은 씬 번호로 자동 선택).
- 컷 길이는 대사·동작보다 1~2초 길게. 핵심 컷(`key`)은 첫 3초·감정 정점·마지막 컷 위주로 아껴 지정.
