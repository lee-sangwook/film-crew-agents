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
MiniMax 발언이 엉뚱하면 다시 받지 말고 다음 결정의 '수정 지시'로 바로잡는다. 문서 초안이 결정과 어긋나면 그 문서만 Claude로 다시 쓴다. 영어·한자가 섞인 출력도 버리지 않고 기록하며(`llm.minimax.quality.mixed_language`: accept), 한자 섞임 표시가 붙은 발언은 PD 결정의 수정 지시에서 한글로 정리한다.

## 단계
| # | 단계 (키) | 먼저 발언 (순서대로) | 자유 토론 | 산출물 (작성자) |
|---|---|---|---|---|
| 1 | 기획 (concept) — 콘셉트·장르·타깃·포맷·로그라인 | pd(기획 의도·타깃·포맷·예산 가정·품질 기준 레퍼런스 3개·리텐션 가설) → writer(로그라인 2~3안) → director(방향·톤) | 4 | `01_기획안_v1.md` (pd): 가제, 장르, 포맷·분량, 타깃, 기획 의도, 로그라인, 콘셉트, 톤앤매너, 인물 개요, 예산 가정, 품질 기준, `## 리텐션 가설` 표, 오프닝 2안, 미결 |
| 2 | 스토리 (story) | writer(인물·구조) → director(강한/약한 장면) → casting(배우 유형) | 4 | `02_트리트먼트.md` (writer): 로그라인, 인물, 시놉시스, 씬 리스트(번호·장소·시간대·한 줄) |
| 3 | 프리프로덕션 (prepro) | ad(브레이크다운·리스크) → location → art → dop → gaffer → sound → composer(음악 콘셉트·테마) | 5 | `03_제작검토노트.md` (ad): 부서별 요구사항, 리스크·대응, 대본 수정 요청, 일정 초안 |
| 4 | 시나리오 (script) — 끝나면 '시나리오 검수 → 3×3 스토리보드' | writer(표준 형식 초고, 전 씬) → director(씬별 노트) → ad(제작 가능성) | 3 | `04_시나리오.md` (writer, Claude 담당): 제목, 등장인물표, 전 씬 수정고, 수정 내역 |
| 5 | 최종 확정 (final) | director(연출 콘셉트) → casting(캐스팅 계획) | 0 | `05_최종기획안.md` (pd) |
| 6 | 비주얼·사운드 (visual) — 샷 단위로 쪼개고 핵심/일반 등급 | director(바이블·핵심 컷·연기 디렉션) → casting(외형 고정) → art(팔레트 hex·컬러 스크립트·의상·소품·금지 요소·화면 글자) → location(공간 고정·평면도·리버스 앵글) → dop(샷·축·blocking·시작/끝 프레임) → gaffer(씬별 조명 공식·컬러 기준 컷) → sound(목소리·앰비언스·효과음) → composer(테마·큐 시트·히트 포인트·음악 프롬프트) → editor(리듬·핸들·J/L컷·전환) → techsup(모델 배정·위험 컷) → pd(크레딧 배분) → ad(컷 비율·생성 순서) | 3 | `06_비주얼사운드_바이블.md` (director), `06_샷리스트.json` (ad, 형식은 `shotlist.md`) |

## 납품 규격은 클립 기준 (v0.5.20, 4·5단계 공통)
`04_시나리오.md`·`05_최종기획안.md`의 포맷에는 '편집 컷 N개·평균 N초·정지 컷 N개'를 쓰지 않는다(1화 샘플: 1.5초 이하 컷 60% → 부자연스러움). 대신
연기 클립(B) 8~12초 × 화당 6~9개 + 구도 컷(A) 1.5~4초 × 8~14개 + 정지 박자 1개 이하로 정하고, 편집 컷 수는 결과값으로만 적는다.
1.5초 이하 컷은 A 인서트만. 점검은 `python framing.py variety <폴더>`.

## 시나리오 검수 → 3×3 스토리보드 (v0.5.19, 4단계 산출물 뒤 · 5단계 전 — 크레딧 쓰는 제작 전 필수)
사용자가 시나리오를 Google 문서에서 직접 고치고 확정해야, 화마다 9컷 한 장으로 흐름을 확인하고 제작에 들어간다. `pipeline.py`의 `review_gate` 단계도 같은 검사로 멈춘다.
1. **Google 문서로 올리기**: `python review_gate.py scenario export <폴더>` → Google Drive `create_file`(title = 출력된 제목, `textContent` = `media/review/04_시나리오_검수본.md` 전문,
   `contentMimeType` = `"text/markdown"`; Google 문서로 변환됨) → `python review_gate.py scenario link <폴더> <파일 id> --url <주소>` → 사용자에게 주소와 "고친 뒤 '시나리오 확정'이라고 알려 달라"를 한 줄로.
   Google Drive 커넥터가 없으면 검수본 파일을 사용자에게 보내고, 고친 파일을 받아 3으로.
2. 사용자가 문서 댓글로 질문·수정 요청을 하면 작가(crew-writer)·감독에게 반영안을 받아 Docs `update_doc`(replaceAllText 등)로 문서에 직접 고친다. 4단계 회의를 다시 열 만큼 크면 회의로.
3. **가져오기**: 사용자가 "확정"하면 Drive `download_file_content`(fileId, `exportMimeType` = `"text/markdown"`)를 파일로 저장 → `python review_gate.py scenario pull <폴더> <파일>`
   (원본 백업 `media/review/backup/`, 바뀐 화를 회의록에 기록) → 바뀐 화를 한두 줄로 보여 주고 → `python review_gate.py scenario confirm <폴더>`.
   확정 뒤 04_시나리오.md가 바뀌면(다시 pull·직접 수정) 확정과 스토리보드 확인이 풀린다.
4. **화별 3×3 스토리보드 (9컷)**: `python review_gate.py storyboard plan <폴더> --episode N` → 9컷 초안(`media/storyboard/E0N_beats.json`, 씬마다 최소 1컷·길이 비율).
   crew-director에게 그 화의 시나리오와 초안을 읽혀 시작·전개·정점·끝이 9컷에 순서대로 보이게 `beat`(한국어 한 줄)·`shot`·`characters`·`location`·`image_prompt`(영어, 인물 외형·의상·장소·빛)를 채운 JSON을 받아 저장(`_by: "claude"`).
   → `python review_gate.py storyboard requests <폴더> --episode N` → 잔액·견적(nano_banana_3 9건, 건당 약 0.75 크레딧) → `generate_image_batch` → `media/storyboard/E0N_p1.png`…`p9.png` 저장 → `credits.py record`
   → `python review_gate.py storyboard tile <폴더> --episode N` → `E0N_storyboard.png`(3×3, 번호·씬·한 줄)를 사용자에게 보낸다.
   이 9컷은 시나리오 확정 때 사용자가 요청한 검수 단계라 견적을 한 줄 알리고 만든다. 고칠 컷은 beats를 고쳐 그 컷만 다시 만들고 tile.
   흐름이 어색하면 이미지가 아니라 시나리오를 고친다(1로). 사용자가 "확인"하면 `python review_gate.py storyboard approve <폴더> --episode N`.
5. 현황 `python review_gate.py status <폴더>`. 확정·확인은 사용자 말이 있을 때만 기록하고, 둘 다 끝나기 전에는 이미지·영상 생성을 시작하지 않는다.

**1단계 시작 전 — 스토리 분석**: `python story.py export <폴더>` → `00_스토리분석.md`(ST110~ST121 분석 질문·심는 곳·회수·편집 연결, SA-01~10 체크리스트, 사용자 자료).
PD는 리텐션 가설 지점마다 ST 코드(SA-02), 작가·감독은 2·4단계에서 ST 코드로 분석한다. `02_트리트먼트.md`와 `04_시나리오.md` 맨 끝에
`## 스토리 장치` 표(`| ST 코드 | 장치 | 심는 씬 | 회수·효과 씬 | 메모 |`, 씬 번호)를 두고(02에는 `## 정보 공개 순서`도), 6단계 샷 리스트는 그 씬의 컷 `techniques`에 같은 ST 코드를 단다.

**1단계 산출물 직후 — 장르 지정**: `python genres.py suggest <폴더>`와 `01_기획안_v1.md`의 장르를 보고 주 장르 하나(+보조 장르·포맷, 예: 숏폼이면 `short_vertical`)를 골라
`python genres.py set <폴더> <주 장르> --secondary <보조,…>` → `00_장르가이드.md`(부서별 카메라·조명·색·미술·음악·사운드·편집·연기 관례).
이후 MiniMax 발언·crew-* 서브에이전트·사운드 플랜·편집안·최종 검수가 이 가이드를 함께 읽는다. 장르가 회의에서 바뀌면 다시 `set`. 목록: `python genres.py list`.

**6단계 시작 전 — 모델 노트**: `python modelnotes.py export <폴더>` → `00_모델노트.md`(배정 모델·모델별 요령·약점). 생성 기술감독(crew-techsup)이 읽는다.
**6단계 시작 전 — 시네마틱 사전**: `python cine.py export <폴더>` → `00_시네마틱사전.md`(Cinematique 3단 파이프라인·Kling 5블록·편집 규칙 EDT·품질 게이트 CHK와
기법 150개·렌즈·필름 스톡·LUT·카메라 코드와 영어 템플릿). 카메라·조명·미술·편집·생성 기술감독이 코드로 기법을 고르고, 룩 바이블(카메라·렌즈·필름·LUT·화면비)을 이 단계에서 잠근다.
장르 가이드의 '시네마틱 사전 추천 코드'가 출발점.

**6단계는 씬 하위 루프** (`scene_loop.py`, AGENT_DESIGN_PLAN PR 1 — `media_config.json`의 `meeting.scene_loop`가 false면 위 표의 예전 방식):
회의록 전체 대신 씬마다 이번 씬의 시나리오 조각과 현재 상태만 넘기고, 역할은 자기 필드만 패치한다.
씬마다 코어 4명(작가 → **감독: 씬 주도 편향 `scene_bias` + 비트별 디렉션** → 카메라 감독 → 편집감독) + 게이트가 깨운 조건부 역할(새 인물 = 캐스팅, 새 장소 = 로케이션,
새 소품·소품 상태 = 미술, 조명 셋업 변화 = 조명, 음악 진입·퇴장 = 음악감독, 첫·마지막·정점 씬 = PD의 tier 의견). 바뀐 것이 없는 씬은 코어 4명뿐이고
조명 문구·음악 큐는 앞 씬에서 이어진다. 주도 역할(`lead_voice`)은 그 씬에서 반드시 한 번 말하고(조건부·음향이면 깨움), 나머지는 비주도 —
창작 제안 없이 `subordinate_rule` 안에서 자기 필드만, 충돌은 note로. `forbidden_defaults`에 걸린 컷은 코드가 `human_review`로 표시한다(생성은 막지 않음). 모든 씬이 끝나면 잠금 직전 **생성 전 거부권**(PR 4): 음향(sfx·목소리, 소리 + 리액션 컷으로 대신할 설명 컷 `audio_replace`) →
생성 기술감독(복합 동작 후보를 `split`으로 나누거나 동작 하나로, 모든 컷 `usable_window`) → 조연출(컷 수·순서). 잠글 때 코드가 소리 대체·컷 나누기를 적용하고,
그래도 남은 복합 동작 컷은 `skip_video`(콘티 정지 화면)로 막아 크레딧을 쓰지 않는다 → `06_생성전게이트.md`.
1. `python scene_loop.py init <폴더>`
2. `python scene_loop.py next <폴더>` → `{role, scene, kind, prompt}`. crew-<role>에게 결과 폴더 경로와 prompt를 주고 OPS JSON만 받아
   `<폴더>/media/scene_loop/ops.json`에 저장 → `python scene_loop.py apply <폴더> --role <role> --ops <폴더>/media/scene_loop/ops.json`
   (권한 밖 변경·우선순위 1·2 위반은 거부되고 기록된다 — 의도적이면 op의 `override_reason`). `{"done": true}`가 나올 때까지 반복. 현황 `python scene_loop.py status <폴더>`.
3. `python scene_loop.py lock <폴더>` → `06_샷리스트.json` → `python framing.py variety <폴더>`(컷 변화 점검 — 지적이 있으면 카메라 감독·편집감독이 해당 씬을 고친다) → `python media.py export <폴더>`
4. PD 핵심 결정(그대로) → `06_비주얼사운드_바이블.md`(감독, 샷 리스트를 반영) → `python sound.py plan <폴더>`

4단계 산출물 직후(선택): `python crosscheck.py script <폴더>` — 종료 코드 4면 건너뜀(Codex 꺼짐). 결과가 있으면 crew-pd가 반영할 것만 골라 4단계 '수정 지시'에 덧붙인다.
6단계 끝: `python sound.py plan <폴더>` (사운드 플랜 — 음향 감독·음악감독), `python media.py export <폴더>` (엘리먼트 북).
선택(크레딧이 들어 사용자·PD 승인 후): 주요 인물 표정 시트 `python casting.py expressions <폴더> <인물,…>`, 음성 오디션 `python casting.py audition <폴더> --candidates <id,…>` → 사람이 듣고 `casting.py pick`.

단계가 끝날 때마다: `python llm.py status <폴더>`의 처리 건수 한 줄 + 제작 보드 업데이트(`board.md`).
