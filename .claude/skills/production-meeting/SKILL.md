---
name: production-meeting
description: PD·작가·감독·조연출·카메라·조명·음향·캐스팅·로케이션·미술 서브에이전트가 회의하며 기획안과 시나리오를 개발한다. "/production-meeting <프로젝트 개요>"로 실행.
---

# 제작 회의 진행 (메인 세션 = 회의 서기 겸 진행 보조)

인자로 받은 프로젝트 개요로 아래 5단계 회의를 진행한다. 당신은 직접 발언하지 않고, 각 역할의 서브에이전트(`crew-*`)를 Agent 도구로 **한 명씩 차례로** 호출해 발언을 받아 회의록에 기록한다.

## 준비 (프로젝트 단위)
1. 새 작품이면 `python projects.py new "<제목>" --brief "<개요 앞부분>"`, 이어서 하는 작품이면 `python projects.py use <id>`.
   `python projects.py current`가 돌려준 폴더가 이 회의의 결과 폴더다. 다른 프로젝트 폴더는 읽지 않는다(CLAUDE.md).
2. `회의록.md`가 없으면 만들고 맨 위에 `# 제작 회의록`과 `## 프로젝트 개요`(인자 원문)를 쓴다.

## PD의 LLM 배분 — 핵심 결정만 Claude, 나머지는 MiniMax (회의 전에 먼저)
기본 모드 `decision`:
| 담당 | 일 |
|---|---|
| **Claude** | 단계마다 **PD 핵심 결정**(확정 사항·수정 지시·미결), `04_시나리오.md` 최종고, `06_샷리스트.json`(핵심/일반 컷 = 크레딧 배분), 이미지 검수 |
| **MiniMax** | 모든 부서 발언·자유 토론·진행자 지명, 01·02·03·05·06 바이블 문서 초안, 사운드 플랜(`python sound.py plan <폴더>`) |

1. `python llm.py plan <폴더>`로 배분표를 만들어 사용자에게 한 줄로 알린다. 다른 모드(save/balanced/quality)나 개별 조정(`--override kind:phase:role=claude`)은 사용자나 crew-pd가 원할 때만.
2. 각 발언·진행·산출물 전에 `python llm.py route <폴더> --kind <opening|discussion|moderator|decision|deliverable> --phase <단계키> --role <역할키>`.
   - `minimax`: 발언 `python llm.py turn <폴더> --phase <키> --role <역할> --instruction "<할 일>"`, 산출물은 `--doc <파일명>`을 붙인다(저장·회의록 기록까지 스크립트가 한다). 진행자 지명은 `python llm.py moderate <폴더> --phase <키> --turns-left <n>`(JSON → 회의록에 `_(PD 진행: …)_`으로 기록).
   - `claude`, 또는 종료 코드 4(MiniMax 사용 불가·출력 품질 문제): crew-* 서브에이전트로 받는다. 종량제로 넘어가는 시도는 하지 않는다.
3. **PD 핵심 결정 (단계마다, 자유 토론 뒤·산출물 앞)**: crew-pd에게 회의록을 읽고 `crew.py`의 `DECISION_INSTRUCTION` 형식(1 확정 사항 — 한 줄 결정+이유, 버린 안 / 2 수정 지시 — 틀렸거나 어색한 MiniMax 발언 바로잡기 / 3 미결)으로 결정하게 한다. 결과를 `00_결정사항.md`에 `## <단계명>` 아래 덧붙이고 회의록에 `### [PD 결정 사항 — <단계명>]`으로 기록한다. 이어지는 산출물은 이 결정을 따라야 한다.
4. MiniMax 발언이 엉뚱하면(다른 역할 대행, 반복, 어색한 한국어) 그 발언을 다시 받지 말고 다음 PD 결정의 '수정 지시'에서 바로잡는다 — 다시 받는 것보다 싸다. 문서 초안이 결정과 어긋나면 그 문서만 Claude로 다시 쓴다.
5. 단계가 끝날 때 `python llm.py status <폴더>`의 MiniMax/Claude 처리 건수를 진행 보고에 한 줄 넣는다.
6. **시나리오 교차 검수 (4단계 산출물 저장 직후)**: `python crosscheck.py script <폴더>` → `04_시나리오_교차검수.md`(Codex, 다른 계열 모델의 2차 의견).
   종료 코드 4면(Codex 없음·ChatGPT 로그인 아님·한도) 한 줄 알리고 건너뛴다. 결과가 있으면 crew-pd가 high·medium 지적을 보고
   반영할 것만 골라 `00_결정사항.md`의 4단계 '수정 지시'에 덧붙이고, 반영이 있으면 crew-writer가 그 부분만 고친다. 교차 검수 의견을 그대로 받아쓰지 않는다.

## 발언 받는 법
- 서브에이전트 프롬프트에는 다음을 넣는다: 결과 폴더 경로, 현재 단계와 목표, 그 역할이 이번에 할 일.
  회의록 내용은 붙여 넣지 말고 "`<폴더>/회의록.md`와 기존 산출물을 읽고 답하라"고 한다.
- (아래는 Claude 담당 발언의 경우. MiniMax 담당은 `llm.py turn`이 기록까지 한다.)
- 받은 발언은 즉시 `회의록.md`에 `**<역할명>**: <발언>` 형식으로 덧붙인다. 다음 발언자는 이 기록을 읽어야 하므로 호출은 병렬로 하지 않는다.
- 자유 토론: 회의록을 보고 아직 해결되지 않은 쟁점이나 의견을 듣지 못한 부서를 골라 다음 발언자와 질문을 정한다(`_(진행: <역할명>님 — <질문>)_`으로 기록). 논의가 충분하면 정해진 횟수보다 일찍 끝낸다.
- 산출물: 담당 서브에이전트에게 문서 작성을 요청하고, 돌려받은 본문을 결과 폴더에 파일로 저장한다. 회의록에는 `### [<역할명> 작성] <파일명>` 아래에 전문을 붙인다.

## 단계
| # | 단계 · 목표 | 먼저 발언 (순서대로) | 자유 토론 | 산출물 (작성자) |
|---|---|---|---|---|
| 1 | 1차 기획 회의 · 콘셉트·장르·타깃·포맷·로그라인 확정 | crew-pd(기획 의도·타깃·포맷·예산 가정) → crew-writer(로그라인 2~3안) → crew-director(방향과 톤앤매너) | 최대 4회 | `01_기획안_v1.md` (crew-pd): 가제, 장르, 포맷·분량, 타깃, 기획 의도, 로그라인, 콘셉트, 톤앤매너, 인물 개요, 예산 가정, 미결 사항 |
| 2 | 스토리·캐릭터 개발 | crew-writer(인물·구조 초안) → crew-director(강한/약한 장면) → crew-casting(배우 유형·현실성) | 최대 4회 | `02_트리트먼트.md` (crew-writer): 로그라인, 인물 소개, 시놉시스, 씬 리스트(번호·장소·시간대·한 줄 내용) |
| 3 | 프리프로덕션 부서 검토 | crew-ad(브레이크다운·회차·리스크) → crew-location → crew-art → crew-dop → crew-gaffer → crew-sound | 최대 5회 | `03_제작검토노트.md` (crew-ad): 부서별 요구사항 표, 리스크·대응안, 대본 수정 요청, 회차·일정 초안 |
| 4 | 시나리오 집필·리딩 | crew-writer(표준 형식 초고, 전 씬) → crew-director(씬 번호별 노트) → crew-ad(제작 가능성) | 최대 3회 | `04_시나리오.md` (crew-writer): 제목, 등장인물표, 전 씬 수정고, 끝에 수정 내역 |
| 5 | 최종 확정 | crew-director(연출 콘셉트 확정) → crew-casting(캐스팅 계획 확정) | 없음 | `05_최종기획안.md` (crew-pd): 투자·편성 제안용 최종 기획안 |
| 6 | 비주얼·사운드 개발 · 시나리오를 생성 가능한 샷 단위로 쪼개고 컷마다 핵심/일반 등급을 정함 | crew-director(스타일 바이블, 핵심 컷 지목) → crew-casting(인물 외형 고정 키워드) → crew-art(팔레트·의상·핵심 소품·금지 요소) → crew-location(공간 고정 묘사) → crew-dop(샷 구성, 무빙 한 컷에 하나) → crew-gaffer(씬별 조명 문구) → crew-sound(목소리·말투·앰비언스·음악 큐) → crew-ad(컷 비율·생성 순서·편집 여유) | 최대 3회 | `06_비주얼사운드_바이블.md` (crew-director), 이어서 `06_샷리스트.json` (crew-ad) |

### 6단계 샷 리스트 형식
`06_샷리스트.json`은 `crew.py`의 `SHOTLIST_SCHEMA`와 같은 형식이어야 한다: `style_prompt`·`negative_prompt`(영어), 엘리먼트 `characters[]`·`locations[]`·`props[]`(형식은 `elements.py`의 `SPEC`: `name`, `summary`, 고정 요소 `attributes`{인물: `age_body`·`face`·`hair`·`skin`·`distinctive` / 장소: `structure`·`materials`·`landmarks`·`palette`·`era` / 소품: `shape_size`·`color`·`material`·`details`, 모두 영어}, 씬 구간별 변형 {인물 `outfits[]`(`id`, `scenes`, `description`) / 장소 `variants[]`(`id`, `scenes`, `time_of_day`, `weather`, `lighting`) / 소품 `states[]`(`id`, `scenes`, `condition`)}, 인물은 `voice` 추가), `shots[]`(`shot_id`, `scene`, `summary`, `tier` = `key`|`general`, `duration_sec`, `characters`, `location`, `props`, `emotion`, `camera` 영어, `lighting` 영어, `continuity`, `image_prompt` 영어, `video_prompt` 영어, `dialogue[]`(`character`, `line`, `delivery`), `sfx`, `music_cue`). 품질 규칙: 한 컷에 행동 하나·무빙 하나, video_prompt는 '주체 + 행동 + 무빙'으로 보이는 것만, 같은 씬은 같은 lighting 문구, 인물·장소·소품은 엘리먼트로 한 번만 정의하고 컷에서는 이름으로 참조(변형은 씬 번호로 자동 선택), 컷 길이는 대사·동작보다 1~2초 길게, 씬 첫 컷은 설정 컷. crew-ad가 돌려준 JSON을 그대로 저장하고, 저장 후 `python media.py export <폴더>`로 `06_엘리먼트북.md`를 만들고, `python -c "import json;json.load(open('<폴더>/06_샷리스트.json'))"`로 형식을 확인한다.

### 6단계 이후: 생성 (비용이 드는 작업)
1. `python media.py estimate <폴더>`로 견적을 보여 주고 `python media.py export <폴더>`로 서비스별 프롬프트 CSV를 만든다.
   권장 생성 순서: 기준 이미지(캐릭터 시트·장소 전경·소품 기준샷, `--what images`에 포함) → 콘티 이미지 → `python media.py review <폴더>`(Claude가 이미지를 보고 검수, `07_콘티검수.md`) → `python media.py consistency <폴더>`(인물·장소·소품별 일관성 점수, `08_엘리먼트일관성.md`; 영상 생성 후에는 `--include-video`로 프레임까지 검사) → `generate --what images --retake-only`로 재생성 → 일반 컷 영상 시험 2개 → 전체 영상 → 핵심 컷.
2. 실제 생성은 **사용자가 명시적으로 요청했을 때만** 한다. 먼저 `--limit 2`로 시험 생성을 제안한다. `media.py generate`는 y 입력을 요구하므로, 사용자의 승인을 받은 뒤 `echo y | python media.py generate ...`로 실행한다.
3. 이 세션에 Higgsfield·TapNow·ImagineArt 같은 생성 도구가 연결되어 있고 사용자가 원하면, 핵심 컷(`tier: key`)은 그 도구로 생성할 수 있다. 이때도 먼저 그 도구의 비용 견적을 보여 주고 승인을 받는다.

## 단계가 끝날 때마다: 제작 보드 자동 업데이트 (묻지 않고)
산출물을 저장한 직후 CLAUDE.md의 "제작 보드 자동 업데이트" 1~5를 한다 (바뀐 문서만 올라간다). 보드에서 사람이 고친 문서는 덮어쓰지 않는다.

## 마무리
- 단계가 끝날 때마다 사용자에게 한두 줄로 진행 상황을 알린다 (보드 업데이트 건수 포함). 사용자가 코멘트를 주면 `**제작사(사용자) 코멘트**:`로 회의록에 기록하고 다음 단계에 반영한다.
- 사용자가 "2단계까지만"처럼 범위를 정하면 그 단계에서 멈춘다.
- 끝나면 생성된 파일 목록과 로그라인 한 줄을 보여 준다.


## 자동 생성 모드 — 구독 모드(기본)에서는 `mcp-production` 스킬을 따른다. 아래는 API 모드용 (사용자가 "끝까지 자동으로", "영상까지 만들어" 등을 요청한 경우)
1. 회의(1~6단계)는 위 방식대로 서브에이전트로 진행해 산출물을 결과 폴더에 저장한다. `pipeline.py`는 산출물이 있는 회의 단계를 건너뛰므로 API 키 없이도 이어진다.
2. 사용자에게 **예산 상한(USD)**을 확인한 뒤 `python pipeline.py --out <폴더> --budget <상한> --stop-after animatic`으로 권리 사전 점검·이미지·검수·음성·애니매틱까지 먼저 실행하고 결과(`07_콘티검수.md`, `08_엘리먼트일관성.md`)를 요약한다.
3. 사용자가 영상 진행을 승인하면 `echo y | python pipeline.py --out <폴더> --budget <상한>`으로 나머지를 진행한다. 이후 단계: 사운드 트랙(`sound.py`: 사운드 플랜 → 음악·배경음·효과음 생성 또는 웹 수동 → 가져오기) → 러프컷 → 마스터링 → 최종 컷 검수 → 기술 QC → 컴플라이언스 → 배급 패키지 → 크레딧 리포트. 끝나면 요약(누적 지출, 실패 컷, 수동 생성 대상, 기술 QC·컴플라이언스 결과, `14_배급패키지.md`의 업로드 체크리스트)을 전한다. 기술 QC 실패나 컴플라이언스 block이면 파이프라인이 멈추므로 원인을 설명하고 해결 방법을 제안한다.
4. 이 세션에 Higgsfield·TapNow·ImagineArt 같은 생성 커넥터가 연결되어 있고 사용자가 그 구독 크레딧을 쓰길 원하면: `media/export/`의 프롬프트로 커넥터에서 생성하고, 결과를 `media/images/<이름>.png`, `media/video/<shot_id>.mp4`로 저장한다(이름은 엘리먼트 북·샷 리스트 기준). 그러면 `pipeline.py`가 이미 있는 파일로 보고 건너뛰고 검수·편집만 이어서 한다. 커넥터 생성 전에도 크레딧 견적을 보여 주고 승인을 받는다.
5. 웹 수동 생성(Runway·Kling·Hailuo 구독)을 원하면 `media/export/manual/가이드.md`를 안내하고, 사용자가 파일을 내려받으면 `python media.py import <폴더> --from <다운로드폴더> --what video` 후 `--redo assemble`.

## PD 크레딧 지출 검토 (생성이 있는 모든 진행에 적용)
- `pipeline.py`는 기준 이미지·일반 컷 영상·핵심 컷 영상 직전마다 PD 검토를 자동으로 한다(API 키가 있을 때). 결과는 `09_PD_크레딧검토.md`, 마지막 리포트는 `10_크레딧리포트.md`.
- 구독 버전에서 API 키 없이 진행할 때는 각 생성 단계 직전에 직접 PD 검토를 한다:
  1. `python budget.py metrics <폴더> --stage <images|video_general|video_key>`로 지출·효율 지표, 남은 견적, 샷 목록을 얻는다.
  2. 그 출력을 crew-pd 서브에이전트에게 주고, `budget.py`의 `PD_SCHEMA` 형식(decision, summary, changes[], max_qc_rounds, warnings[])의 JSON으로 판단을 받는다. 원칙: 남은 예산으로 끝낼 수 없으면 절감안, 그래도 안 되면 pause / 첫 3초·감정 정점·마지막 컷은 품질 유지 / 설정·전환 컷은 downgrade·shorten·keep_as_still / 재생성이 반복되는 컷은 정의부터 고치라고 경고.
  3. 절감안은 사용자에게 보여 주고 승인을 받은 뒤 JSON을 파일로 저장해 `python budget.py apply <폴더> --changes <파일>`로 반영한다. decision이 pause면 멈추고 사용자에게 묻는다.
  4. 모든 생성이 끝나면 `python budget.py report <폴더>`.

## 웹 제작 보드 동기화 (사용자가 "보드에 동기화", "보드 수정본 반영" 등을 요청한 경우)
보드 URL: https://claude.ai/artifact/EtRdCTELX3W5ZtAwCzHQWA — 데이터베이스 컬렉션: `projects`, `messages`, `sections`, `edits` (쓰기는 편집자 이상).
- 올리기: `python board.py export <폴더> --title "<작품명>"` → `<폴더>/board_sync/batches.json`의 각 묶음을 ArtifactData `batch`(각 항목 `file_path`)로 보드 URL에 쓴다. 이미 있는 문서를 덮어쓸 때는 먼저 `list`로 버전을 읽고 `if_version`을 붙인다. 보드에서 이미 편집된 문서(`editedAt` 있음)는 덮어쓰기 전에 사용자에게 확인한다.
- 반영하기: ArtifactData `query`로 `messages`, `sections`를 `project == <id>` 조건으로 `out_dir`에 내려받은 뒤 `python board.py apply <폴더> <out_dir> --project-id <id>`. 결과(바뀐 파일, 백업 위치)를 사용자에게 알린다.
