# Nora 재캐스팅 후보 (2026-12-06, 캐스팅 디렉터 1차안)

제작사 요청: 여자 주인공 Nora를 "30세 정도의 매력적인 여성 이미지"로 교체 검토, 후보 3명.
유지: 세로선 자세, 낮은 말투, 정확한 손, 절제된 화장, 낮은 굽, 수트 의상. 바꾸는 것: 얼굴·헤어·피부.

| 후보 | 콘셉트 | 나이 | 핵심 외형 | 장점 | 위험 |
|---|---|---|---|---|---|
| A | 대리석 같은 평정 (기존 결 유지) | 32 | 긴 타원형·높은 광대, 짙은 갈색 낮은 번, 밝은 쿨톤, 모브 립 | 기존 컷·리듬 거의 그대로 | 새로움 적음, Eli와 나이 차 가장 큼 |
| B | 차분한 칼날 (동아시아계) | 30 | 갸름한 긴 타원형·아몬드형 눈, 푸른 흑발 센터 가르마 낮은 번, 밝은 뉴트럴-쿨 | 다른 인물과 덜 섞임, Eli와 대비 선명 | '냉정한 상사' 고정관념 피할 연기, 체구 작음 |
| C | 깊은 중저음의 사람 (흑인 여성) | 31 | 긴 타원형·부드러운 광대, 코일 헤어 낮은 트위스트 번, 깊은 갈색 웜톤, 175cm | 가장 강한 반전, 존재감 | Priya와 혼동 위험(실루엣 고정), 저노출 장면 조명 재설정 |

캐스팅 디렉터 추천: 1) B  2) C  3) A

## 엘리먼트북 고정 문장 (영어)
**A** — woman aged 32, average height, slim, upright vertical posture, long neck / long oval face, high defined cheekbones, straight dark eyebrows, steady level gaze, minimal makeup with a muted mauve lip / smooth dark brown hair in a neat low bun, single side part / fair skin with cool undertone / precise steady hands, upright posture like a vertical line, no heavy makeup, no power-heel styling

**B** — woman aged 30, slightly below average height, slender, narrow shoulders, upright vertical posture / slim long-oval face, almond-shaped eyes, soft defined lip line, steady level gaze, bare natural skin with groomed eyebrows / sleek blue-black straight hair, center part, pulled into a smooth low bun at the nape / fair skin with neutral-cool undertone, matte finish / precise steady hands, upright posture like a vertical line, no heavy makeup, no power-heel styling

**C** — woman aged 31, tall at about 175 cm, straight broad shoulders, upright vertical posture / long oval face, high soft cheekbones, full defined eyebrows, deep-set steady level gaze, thin base makeup with bare lips / dark brown-black coily hair gathered smoothly into a low twisted bun at the nape / deep brown skin with warm undertone and a healthy natural sheen / precise steady hands, upright posture like a vertical line, no heavy makeup, no power-heel styling

목소리: 현재 설명 유지(30대 초반, 낮고 또렷한 중저음). B는 '맑고 건조한', C는 '더 낮고 따뜻한'으로 한 단어 조정. 확정 후 음성 오디션 다시.

## 교체 시 영향
- Nora 기준 시트(suit·weekend·weekend_wet)와 `sheet_Nora__suit.png`를 새로 만들어야 함. Nora 등장 컷 29개(1~3화) 모두 해당.
- 1화 리메이크는 '기존 캐릭터 시트 유지'를 전제로 승인됨 → 교체하면 1화 리메이크의 Nora 컷도 새 시트로 생성(견적 변동).
- 새 시트 확정 전에는 Nora가 나오는 컷 생성을 멈춘다.

## 후보 캐릭터 시트 1차 (2026-12-06, Higgsfield 3장 · 6크레딧)
`media/casting/cast_Nora_A.png`, `cast_Nora_B.png`, `cast_Nora_C.png` — 같은 수트·같은 회색 배경, 얼굴 클로즈업 + 정면·3/4·측면.
- 서버가 nano_banana_pro 요청을 nano_banana_2로 처리함(결과에 표시).
- 마스터 판정: C는 30대 초반으로 읽힘. A·B는 평평한 조명 때문에 의도(30세)보다 나이 들어 보이고 '매력'이 약하게 읽힘 → 고른 뒤 시트를 만들 때 나이 표현과 조명 보정 필요.

## 새 Nora 기준 시트 (2026-12-06, 8크레딧)
- v1 (후보 B 시안을 참조로 수트·주말복·젖은 주말복 3장): 얼굴은 B와 같지만 30대 후반으로 보이고, 젖은 코트가 진흙 얼룩처럼 나옴 → 보류 (`media/casting/sheet_Nora__*_v1_ref.png`).
- v2 (참조 없이 나이 표현 강화, 수트 1장): 30세 인상. 확정되면 이 얼굴을 참조로 주말복·젖은 주말복을 다시 만든다 (`media/casting/sheet_Nora__suit_v2_young.png`).
- 확정 전까지 `media/images/sheet_Nora__suit.png`는 기존 시트로 두고, Nora 컷 생성은 멈춘다.
- 확정 시트 (v2 얼굴): 수트 01474938, 주말복 5c2c144d(젖은 시트의 트렌치코트에 맞춰 재생성 — 첫 생성은 울 코트로 나와 불일치, `media/casting/sheet_Nora__weekend_v2_woolcoat.png`), 젖은 주말복 c83f811a. 시트 작업 합계 14크레딧.

## 시트 보정 (2026-12-06, 사용자 지적)
- 측면 패널 발 방향이 얼굴과 반대 → Nora 3종 재수정(각 2cr, 총 6cr). 수트는 측면 전체가 다시 그려져 일치, 주말복·젖은 주말복은 모델이 계속 실패해 정강이 아래를 후반 좌우반전으로 보정.
  - 수정 원본 job: suit 8923e8d1…, weekend fcc95046…, wet 88f3c048…
- 사용자 요청: 일관성을 해칠 수 있는 **작은 전신컷의 얼굴 삭제** → 모든 캐릭터 시트(Nora 3·Eli·Marcus·Gavin·Priya·Ruth·Tess)의 정면·3/4·측면 전신 머리를 배경색으로 지움(후면은 얼굴이 없어 유지, 얼굴 클로즈업 패널은 유지). 무료 후반 처리.
  - 원본 백업: media/backup_before_deface_20261206/
  - 영상 생성 참조로 쓸 때는 이 로컬 파일을 media_upload로 다시 올려 새 id를 쓴다 (기존 job id는 얼굴 있는 원본).

## 시트 점검 후속 (2026-12-06, 한도 130→145 승인)
- Priya 시트 재생성: 참조형 1차(job 3518666b…)는 기존 얼굴·밝은 피부를 그대로 복사해 실패. 텍스트 전용 2차(job fc39b389-dc87-4b42-bf19-cfda1899b69d) 채택 — warm medium-brown 피부, 곱슬 어깨 길이, 측면 발 방향 정상. 얼굴이 바뀌었으므로 Priya가 보이는 v06 클립(A2·c08)은 재생성 대상. 4cr.
- 무료 보정: Nora 수트 정장 명도 낮춤(차콜), Tess 측면 다리 좌우반전, 바이블 5-2 Nora 외형 갱신.
- 패널 크롭: `media/casting/crop_panels.py` + `panels.json` → `media/casting/panels/<이름>__face/front/34/side/back.png` 49장(목 아래에서 잘라 회색 패치 없음). 영상 참조는 이 크롭을 media_upload로 올려 쓴다. 미리보기 `media/casting/panels_contact.png`.
- 남은 무료 항목: Tess 폰 스티커 채도(폰 패널은 참조 금지라 4화 전), Gavin 측면 넥타이(2화 전). 공통 negative·Eli 안경 장면별·Marcus no ponytail은 컷 프롬프트 작성 때 반영.
