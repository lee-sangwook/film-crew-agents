# 제작 회의 (① 기획: 1~6단계)

결과 폴더 = `python projects.py current`. `회의록.md`가 없으면 `# 제작 회의록`과 `## 프로젝트 개요`(개요 원문)로 만든다.

## 회의 전: PD의 LLM 배분
`python llm.py plan <폴더>` → 배분표를 사용자에게 한 줄로. 다른 모드(save/balanced/quality)·개별 조정(`--override kind:phase:role=claude`)은 요청이 있을 때만.

발언·진행·산출물마다 `python llm.py route <폴더> --kind <opening|discussion|moderator|decision|deliverable> --phase <단계키> --role <역할키>`:
- `minimax` → 발언 `python llm.py turn <폴더> --phase <키> --role <역할> --instruction "<할 일>"` (산출물은 `--doc <파일명>`; 저장·회의록 기록까지 스크립트가 함),
  진행자 지명 `python llm.py moderate <폴더> --phase <키> --turns-left <n>` → 회의록에 `_(PD 진행: …)_`
- `claude` 또는 종료 코드 4(MiniMax 불가·품질 문제) → crew-* 서브에이전트

## Claude 담당 발언 받기
- 서브에이전트에게 주는 것: 결과 폴더 경로, 현재 단계와 목표, 이번에 할 일. 회의록은 붙여 넣지 말고 "`<폴더>/회의록.md`와 기존 산출물을 읽고 답하라".
- 받은 발언은 바로 `회의록.md`에 `**<역할명>**: <발언>`으로. 다음 발언자가 읽어야 하므로 **한 명씩 차례로** 부른다.
- 자유 토론: 풀리지 않은 쟁점·의견을 못 들은 부서를 골라 다음 발언자와 질문을 정한다(`_(진행: <역할명>님 — <질문>)_`). 충분하면 일찍 끝낸다.
- 산출물: 담당에게 문서를 받아 파일로 저장하고, 회의록에 `### [<역할명> 작성] <파일명>` 아래 전문을 붙인다.

## 단계마다: PD 핵심 결정 (자유 토론 뒤 · 산출물 앞)
crew-pd에게 회의록을 읽고 `crew.py`의 `DECISION_INSTRUCTION` 형식(1 확정 사항 — 한 줄 결정+이유·버린 안 / 2 수정 지시 — 틀렸거나 어색한 발언 바로잡기 / 3 미결)으로 결정하게 한다.
`00_결정사항.md`의 `## <단계명>` 아래와 회의록 `### [PD 결정 사항 — <단계명>]`에 기록. 산출물은 이 결정을 따른다.
MiniMax 발언이 엉뚱하면 다시 받지 말고 다음 결정의 '수정 지시'로 바로잡는다. 문서 초안이 결정과 어긋나면 그 문서만 Claude로 다시 쓴다.

## 단계
| # | 단계 (키) | 먼저 발언 (순서대로) | 자유 토론 | 산출물 (작성자) |
|---|---|---|---|---|
| 1 | 기획 (concept) — 콘셉트·장르·타깃·포맷·로그라인 | pd(기획 의도·타깃·포맷·예산 가정·품질 기준 레퍼런스 3개·리텐션 가설) → writer(로그라인 2~3안) → director(방향·톤) | 4 | `01_기획안_v1.md` (pd): 가제, 장르, 포맷·분량, 타깃, 기획 의도, 로그라인, 콘셉트, 톤앤매너, 인물 개요, 예산 가정, 품질 기준, `## 리텐션 가설` 표, 오프닝 2안, 미결 |
| 2 | 스토리 (story) | writer(인물·구조) → director(강한/약한 장면) → casting(배우 유형) | 4 | `02_트리트먼트.md` (writer): 로그라인, 인물, 시놉시스, 씬 리스트(번호·장소·시간대·한 줄) |
| 3 | 프리프로덕션 (prepro) | ad(브레이크다운·리스크) → location → art → dop → gaffer → sound → composer(음악 콘셉트·테마) | 5 | `03_제작검토노트.md` (ad): 부서별 요구사항, 리스크·대응, 대본 수정 요청, 일정 초안 |
| 4 | 시나리오 (script) | writer(표준 형식 초고, 전 씬) → director(씬별 노트) → ad(제작 가능성) | 3 | `04_시나리오.md` (writer, Claude 담당): 제목, 등장인물표, 전 씬 수정고, 수정 내역 |
| 5 | 최종 확정 (final) | director(연출 콘셉트) → casting(캐스팅 계획) | 0 | `05_최종기획안.md` (pd) |
| 6 | 비주얼·사운드 (visual) — 샷 단위로 쪼개고 핵심/일반 등급 | director(바이블·핵심 컷·연기 디렉션) → casting(외형 고정) → art(팔레트 hex·컬러 스크립트·의상·소품·금지 요소·화면 글자) → location(공간 고정·평면도·리버스 앵글) → dop(샷·축·blocking·시작/끝 프레임) → gaffer(씬별 조명 공식·컬러 기준 컷) → sound(목소리·앰비언스·효과음) → composer(테마·큐 시트·히트 포인트·음악 프롬프트) → editor(리듬·핸들·J/L컷·전환) → techsup(모델 배정·위험 컷) → pd(크레딧 배분) → ad(컷 비율·생성 순서) | 3 | `06_비주얼사운드_바이블.md` (director), `06_샷리스트.json` (ad, 형식은 `shotlist.md`) |

**1단계 산출물 직후 — 장르 지정**: `python genres.py suggest <폴더>`와 `01_기획안_v1.md`의 장르를 보고 주 장르 하나(+보조 장르·포맷, 예: 숏폼이면 `short_vertical`)를 골라
`python genres.py set <폴더> <주 장르> --secondary <보조,…>` → `00_장르가이드.md`(부서별 카메라·조명·색·미술·음악·사운드·편집·연기 관례).
이후 MiniMax 발언·crew-* 서브에이전트·사운드 플랜·편집안·최종 검수가 이 가이드를 함께 읽는다. 장르가 회의에서 바뀌면 다시 `set`. 목록: `python genres.py list`.

**6단계 시작 전 — 모델 노트**: `python modelnotes.py export <폴더>` → `00_모델노트.md`(배정 모델·모델별 요령·약점). 생성 기술감독(crew-techsup)이 읽는다.
**6단계 시작 전 — 시네마틱 사전**: `python cine.py export <폴더>` → `00_시네마틱사전.md`(Cinematique 3단 파이프라인·Kling 5블록·편집 규칙 EDT·품질 게이트 CHK와
기법 150개·렌즈·필름 스톡·LUT·카메라 코드와 영어 템플릿). 카메라·조명·미술·편집·생성 기술감독이 코드로 기법을 고르고, 룩 바이블(카메라·렌즈·필름·LUT·화면비)을 이 단계에서 잠근다.
장르 가이드의 '시네마틱 사전 추천 코드'가 출발점.

4단계 산출물 직후(선택): `python crosscheck.py script <폴더>` — 종료 코드 4면 건너뜀(Codex 꺼짐). 결과가 있으면 crew-pd가 반영할 것만 골라 4단계 '수정 지시'에 덧붙인다.
6단계 끝: `python sound.py plan <폴더>` (사운드 플랜 — 음향 감독·음악감독), `python media.py export <폴더>` (엘리먼트 북).
선택(크레딧이 들어 사용자·PD 승인 후): 주요 인물 표정 시트 `python casting.py expressions <폴더> <인물,…>`, 음성 오디션 `python casting.py audition <폴더> --candidates <id,…>` → 사람이 듣고 `casting.py pick`.

단계가 끝날 때마다: `python llm.py status <폴더>`의 처리 건수 한 줄 + 제작 보드 업데이트(`board.md`).
