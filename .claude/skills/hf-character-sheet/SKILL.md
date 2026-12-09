---
name: hf-character-sheet
description: Higgsfield 나노바나나 3(Nano Banana 3)로 실사 캐릭터 시트를 만든다 — 가로 3패널(머리 뺀 정면 전신 · 뒷모습 전신 · 3/4 얼굴 클로즈업), #808080 회색 배경, 기준 이미지를 그대로 옮기는 범용 템플릿. "캐릭터 시트 만들어줘", "시트 다시 뽑아", 의상 변형 시트, 시트 재생성·검수에 사용. story-factory 작품의 기준 이미지 단계에서도 이 절차로 만든다.
---

# Higgsfield 캐릭터 시트

## 고정 기준 (바꾸지 않는다)
- **모델:** Higgsfield `nano_banana_3` (나노바나나 3) · `aspect_ratio` 16:9 (작품 화면비와 무관) · `resolution` 2k · `thinking_level` high · `use_unlim: false` — 시트당 0.75 크레딧 (생성 전 `estimate_image_cost`로 확인)
  - 이전 기본은 `nano_banana_pro`(2 크레딧, 작업 기록에는 `nano_banana_2`로 찍힘). 사용자가 프로를 지정하면 그대로 쓰고, 기록 모델명이 요청과 다르면 알린다.
- **프롬프트:** `library/prompts/character_sheet.txt`(사용자가 준 범용 템플릿 원문 — 고치지 않는다)
  + `CHARACTER (for identification): <인물 설명>` + `library/prompts/character_sheet_layout_check.txt`(배치 검사 문구).
  장면 스타일(전경·깊이 레이어·필름 룩 문구)은 붙이지 않는다. 조합은 코드가 한다 (`media.character_sheet_prompt`).
- **기준 이미지를 꼭 붙인다.** 템플릿이 "업로드한 기준 이미지"를 정답으로 삼는다.
  - Higgsfield에서 만든 이미지 → 그 job_id를 `medias`에 `{"role": "image_references", "value": <job_id>}` (업로드 불필요)
  - 그 밖의 파일 → `media_upload` → curl PUT → `media_confirm`의 media_id
  - 우선순위: `media/casting/<시트이름>.*`(의상까지) > 같은 시트(재생성) > `media/casting/<인물>.*` · 인물의 기본 시트(얼굴만, 의상은 텍스트)
  - 얼굴을 바꿀 때: 새 얼굴 사진을 `media/casting/<인물>.png`로 두면(기존 시트보다 새 파일) 그 사진이 먼저 쓰이고, 머리·의상은 설명대로 나온다.
    기준 사진의 머리 모양·장신구·눈물 같은 연출은 `--fix`로 "얼굴만 가져오라"고 한 번 더 막는다. 인물 설명(06_샷리스트.json의 face·skin)도 함께 고치고 원본은 `media/edit/`에 백업.
  - 외형을 새로 정할 때(의상 색·얼굴을 바꿔 기존 시트가 오히려 방해될 때): `--ref <시트이름>=none`으로 설명만으로 만든다.
  - 실존 배우·유명인 사진은 기준 이미지로 쓰지 않는다(닮은꼴 문제). 분위기만 글로 옮기고 `--fix`에 "an original face, not a lookalike of any real actress or celebrity".
  - 기준 이미지가 전혀 없으면 텍스트 설명을 기준으로 삼으라는 NOTE가 자동으로 들어간다. 먼저 기본 시트를 만들고, 변형 시트는 그 기본 시트를 기준으로 만든다.

## 절차 (작품 안에서)
1. 대상 고르기 — 기본 시트(인물별 첫 의상)를 먼저, 사용자 승인 후 의상 변형·표정 시트.
2. 요청 만들기: `python hfsheet.py requests <폴더> --names <시트이름,…>` (없는 것만은 `--todo`) → `media/hf_sheets.json`.
   출력에 "업로드가 필요한 기준 이미지"가 있으면 올린 뒤 그 요청의 `medias`에 넣는다.
3. 크레딧: Higgsfield `balance` → `python credits.py balance <폴더> higgsfield <잔액>` → `python credits.py check <폴더> higgsfield 2 --stage-total <장수×2>`
   (0 진행 · 3 사용자에게 묻기 · 2 중단). 유료 결제·충전은 하지 않는다.
4. 생성: `generate_image_batch`에 요청의 `index`·`params`를 그대로 (12건씩) → `jobs_wait`(15초씩) → 끝나면 결과 URL.
5. 검수: 결과를 내려받아 직접 보고 `python hfsheet.py qc`의 7개 항목을 모두 확인한다.
   통과 → `python hfsheet.py save <폴더> <시트이름> <job_id> <URL>` (이전 판은 `takes/`로, job_id·크레딧 기록).
   통과 못 한 것은 받아 두기만 하고(작업 폴더 밖 임시 폴더) 바로 6으로.
6. 재생성: `python hfsheet.py requests <폴더> --names <이름> --fix "<이름>=<고칠 점을 영어로 구체적으로>"`.
   시트당 2회까지. 같은 배치 실패가 되풀이되면 기준 이미지가 원인일 수 있다(큰 얼굴 인셋이 있는 예전 양식 시트 등) —
   `--ref <이름>=<다른 job_id>`로 바꿔 보고, 그래도 안 되면 가장 나은 판을 두고 사용자에게 알린다.
7. 보고: 시트를 `SendUserFile`로 보여 주고, 판정·쓴 크레딧·잔액·남은 일을 알린다. 승인은 사용자가 한다.
   의상 변형 단계로 넘어가기 전에 묻는다 (생성은 사용자가 요청했을 때만).

## 자주 나온 실패와 보완 문구 (`--fix`에 쓰기)
| 증상 | 보완 |
|---|---|
| 클로즈업이 완전 정면 | `head turned about 20 degrees toward the subject's right, three-quarter view` |
| 4칸 이상(옆모습 전신·뒷모습 두 번) | `exactly three views; no side view, no second rear view` |
| 클로즈업 칸이 넓음 / 빈 띠 | `each panel exactly one third of the width; close-up panel not wider` |
| 칸 사이에 소품·손이 떠 있음 | 설명에서 그 소품을 빼고 `<소품> is not shown in this sheet; hands empty at the sides` |
| 입에 핀 등을 문 얼굴 | 설명의 습관 묘사(입에 핀) 빼기 + `mouth closed and empty` |
| 가면·모자 등이 얼굴을 가림 | `face fully visible and unmasked; no mask is worn in this sheet` |
| 일러스트·선화로 나옴 | `photorealistic live-action photograph of a real actor, NOT an illustration` |
| 의상 일부가 빠짐(스타킹 등) | 빠진 부분을 색·재질까지 명시 |

인물 설명의 동작·습관·소품 문구(부채, 장부, 빨래 방망이, 입에 문 핀)는 시트에 떠 있는 물건이나 이상한 얼굴로 나오기 쉽다.
작품의 인물 설명은 고치지 말고, 문제가 생긴 시트에서만 `--fix`로 막는다.

## 작품 밖에서 단독으로
`python hfsheet.py prompt --desc "<인물 설명>"`으로 프롬프트를 출력해 위 고정 기준(모델·16:9·2k·기준 이미지 첨부)대로 생성한다.
기준 이미지 없이 처음 만드는 경우 `--no-reference`, 얼굴만 기준 이미지에서 가져오고 의상은 설명대로 바꿀 때 `--outfit-from-text`.
