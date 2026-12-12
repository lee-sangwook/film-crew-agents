# 제작진 멀티 에이전트 (Film Crew Agents)

PD · 작가 · 감독 · 조연출 · 카메라 감독 · 조명감독 · 음향 감독 · 음악감독 · 편집감독 · 생성 기술감독 · 캐스팅 디렉터 · 로케이션 디렉터 · 미술감독,
이렇게 13명의 Claude 에이전트가 회의하면서 **기획안 → 트리트먼트 → 제작 검토 → 시나리오 → 최종 기획안**을 만듭니다.

## 설치 · 실행
```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...      # 또는 `ant auth login`
python main.py "서울의 마지막 공중전화 부스를 지키는 노인과 배달 라이더 청년. 30분 단편, 저예산."
python main.py --brief-file brief.txt --interactive   # 단계마다 내가 코멘트
python main.py "..." --phases concept,story            # 일부 단계만
python main.py "..." --dry-run                         # API 없이 흐름만 확인
```

## 회의 흐름
| 단계 | 먼저 발언 | 자유 토론 | 산출물 |
|---|---|---|---|
| 1차 기획 회의 | PD → 작가 → 감독 | PD가 지명(최대 4회) | `01_기획안_v1.md` (PD) |
| 스토리·캐릭터 | 작가 → 감독 → 캐스팅 | 최대 4회 | `02_트리트먼트.md` (작가) |
| 프리프로덕션 검토 | 조연출 → 로케이션 → 미술 → 카메라 → 조명 → 음향 → 음악 | 최대 5회 | `03_제작검토노트.md` (조연출) |
| 시나리오 집필·리딩 | 작가 초고 → 감독 노트 → 조연출 | 최대 3회 | `04_시나리오.md` (작가 수정고) |
| 최종 확정 | 감독 → 캐스팅 | — | `05_최종기획안.md` (PD) |
| 비주얼·사운드 개발 | 감독 → 캐스팅 → 미술 → 로케이션 → 카메라 → 조명 → 음향 → 음악 → 편집 → 생성 기술 → PD → 조연출 | 최대 3회 | `06_비주얼사운드_바이블.md` (감독), `06_샷리스트.json` (조연출) |

전체 대화는 `회의록.md`에 남습니다.

### 🧰 v0.4.0 부서 도구
| 도구 | 담당 | 하는 일 |
|---|---|---|
| `takes.py plan·generate·select·use` | 조연출·감독·PD | 핵심 컷 멀티 테이크 (`media_config.json` takes.key_takes ≥ 2일 때, 추가 크레딧 승인 후) |
| `casting.py expressions·audition·pick·voices` | 캐스팅 디렉터 | 표정 시트 기준 이미지, 음성 오디션(사람이 듣고 고름), 작품별 목소리 `media/voices.json` |
| `colorscript.py` | 미술감독·조명감독 | 콘티/영상 컬러 스크립트 스트립과 팔레트(hex)·씬 계획 색 비교 |
| `modelnotes.py export·candidates·add` | 생성 기술감독 | 모델별 프롬프트 요령·약점(`library/model_notes.json`), 작품이 끝나면 후보 → 승인된 것만 추가 |

샷 리스트에 `shot_role`(커버리지: 리액션·인서트·컷어웨이), `onscreen_text`(화면 글자 — 생성하지 않고 마스터링에서 합성), `palette`·`color_script`,
장소 `floor_plan`·`reverse_angle`(리버스 앵글 기준 이미지), 음악 큐 `hit_points`가 추가됐습니다. 기획안에는 품질 기준·리텐션 가설·오프닝 2안이 들어가고
최종 컷 검수가 그 지점을 평가합니다(립싱크 항목 포함). 납품 폴더에 대사·음악·효과(D/M/E) 스템이 함께 나갑니다.

### 🛰️ Antigravity 실행자 (v0.4.6, `antigravity.py`)
Antigravity(Kling AI MCP 연결)가 설치된 PC에서 **Kling 생성**과 **영상 1차 QC**를 맡깁니다. 그 PC에서 한 번만:

```
python antigravity.py enable            # 두 역할 모두 (하나만: --roles kling 또는 --roles video_qc)
```

파이프라인이 해당 단계에서 지시서(`output/<작품>/media/antigravity/`)를 만들고 멈추면, Antigravity에서 이 저장소를 열고 `/kling-generate` 또는 `/video-qc`를 실행한 뒤
`python pipeline.py --out <작품>`을 다시 실행합니다. 켜지 않은 PC(다른 PC)에서는 기존 에이전트가 그대로 맡습니다. 끄기: `python antigravity.py disable`.
Antigravity가 읽는 규칙·워크플로: `.agents/rules/story-factory.md`, `.agents/workflows/`. 재생성(retake) 확정은 Claude가 합니다.

### 🎞️ 시네마틱 사전 (v0.4.5, `cine.py`, `library/cinematique.json`)
Cinematique 3단 프로덕션 파이프라인: **S1 키프레임 고정**(구도·조명·질감 — 콘티) → **S2 비디오 모션**(1축 무빙·단일 동작·끝 0.5초 정지 — 영상) → **S3 시퀀스 편집**(축·J/L컷·단일 LUT).
기법 150개(CW·LT·CP·ED·ST·FX·GS)와 렌즈·필름 스톡·LUT·카메라를 코드로 고르고, 샷 리스트에 룩 바이블(`look_bible`)과 컷별 기법 코드(`techniques`)를 남깁니다.

| 명령 | 하는 일 |
|---|---|
| `python cine.py show [코드\|접두어]` | 코드 조회 (예: `show LT045`, `show LUT`) |
| `python cine.py export <폴더>` | `00_시네마틱사전.md` (6단계 전 자동) |
| `python cine.py lint <폴더>` | 샷 리스트 점검 → `25_시네마틱점검.md` (애니매틱 때 자동) |
| `python cine.py gates <폴더>` | 끝 0.5초 정지·흑레벨 실측 → `26_품질게이트.md` (컬러 매칭 뒤 자동) |
| `python cine.py import <xlsx>` | 원본 시트를 고쳤을 때 library로 다시 변환 |

### 📖 스토리 분석 (v0.4.7, `story.py`, `library/story_analysis.json`)
작가·감독·PD가 이야기를 Cinematique 스토리텔링 기법 **ST110~ST121**(정보 지연·복선과 회수·Show, Don't Tell·긴장 고조·병치·인물 궤적·주관 시선·극적 아이러니·모티프·템포 급변·공간 지리·감정적 여운)과
스토리 분석 체크리스트 **SA-01~10**으로 분석합니다. 트리트먼트·시나리오 끝의 `## 스토리 장치` 표(ST 코드·심는 씬·회수 씬)가 6단계 샷 리스트의 컷 `techniques`까지 이어지고, 애니매틱 때 자동으로 점검합니다.

| 명령 | 하는 일 |
|---|---|
| `python story.py export <폴더>` | `00_스토리분석.md` (1단계 회의 시작 때 자동) |
| `python story.py show` | 회의 맥락에 들어가는 요약 |
| `python story.py check <폴더>` | 스토리 장치표 ↔ 샷 리스트 점검(회수 없는 복선, 회수가 심기보다 앞, ST 코드 없는 컷) → `27_스토리점검.md` (애니매틱 때 자동) |
| `python story.py import <파일> [--title 제목]` | 따로 정리한 스토리 분석 자료(.md .txt .csv .xlsx .json — 여러 작품 공통 내용만)를 라이브러리에 붙임 → 이후 작품의 `00_스토리분석.md`와 회의 맥락에 들어감 |
| `python story.py remove <제목>` | 붙인 자료 빼기 |

### 🎥 컷 목적별 제작 방식·드래프트·모델 점검 (v0.5.6~0.5.7, `production.py`, `modelcheck.py`)
v0.5.7: 생성 역할 분배 기준을 스타일·일관성 우선으로 다시 정함 — 이미지는 Nano Banana 3(기준 이미지·콘티 같은 모델), 영상은 Seedance 한 계열(핵심 2.5 드래프트→1080p, 나머지 2.0 Mini — 인서트 포함),
긴 동작·원테이크만 선택 경로 Kling 4.0(씬 단위). 처음 생성한 모델은 작품에 고정(`media/pd/style_lock.json`, 바꾸려면 `modelcheck.py unlock`),
영상 작업에도 기준 이미지 참조, 소리 포함 영상에는 확정 목소리 샘플 참조. 표는 스킬의 `production.md` '생성 역할 분배 기준'.

핵심 컷은 Seedance 2.5 **드래프트(480p)**로 먼저 보고 감독·편집감독이 승인한 것만 같은 작업을 1080p로 확정합니다. 나머지는 목적별로 —
화면에 말하는 얼굴이 보이는 컷은 **소리 포함 생성**(대사·립싱크·동기 효과음, 후반 더빙 안 함), 대사 없는 동작은 저가 모델, 인서트는 최저가 무음,
공간 설정·의도한 홀드·재사용·소리 대체 컷은 생성하지 않습니다(정지 컷은 화마다 15% 이하). 프리프로덕션(3단계)에서는 서비스별 최신 모델·기능·단가를 조회해 배정을 다시 맞춥니다.

| 명령 | 하는 일 |
|---|---|
| `python production.py report <폴더>` | 컷별 방식·견적(모두 최종 해상도로 만들 때와 비교)·자연스러움 경고(립싱크·후반 더빙·정지 비율·재사용 반복) → `28_제작방식.md` |
| `python production.py drafts <폴더>` | 드래프트 현황·만료일·프레임 → `29_드래프트검토.md` |
| `python production.py decide <폴더> <컷> approve\|redraft [--fix "..."]` | 드래프트 승인(→ 최종 확정) / 다시 |
| `python modelcheck.py brief <폴더>` | 모델 조회 체크리스트 (3단계 시작 때 자동) |
| `python modelcheck.py import <폴더> <json>` → `review <폴더>` | 조회 결과 → `00_모델점검.md`(사라진 모델·새 버전·컷 목적별 추천·5초 단가) |
| `python modelcheck.py apply <폴더> video_hero=higgsfield/<모델> …` | 사용자 승인 뒤 작품의 `credit_policy.json`에만 반영 |
| `python modelcheck.py unlock <폴더> <용도>` | 생성을 시작한 작품의 모델 고정 풀기 (사용자 승인 뒤, 이미 만든 컷은 다시) |

콘티 프롬프트에서는 동작 어휘를 빼고 룩 바이블을 붙이며, 첫 프레임이 있는 영상 프롬프트에는 움직임만 남깁니다(`media_config.json` `cine`).
LUT `.cube` 파일을 `library/luts/LUT-03.cube`처럼 두면 룩 바이블의 LUT가 마스터링에 쓰입니다.

### 🎬 장르 가이드 (`genres.py`, `library/genres.json`)
1차 기획 회의가 끝나면 기획안의 장르로 `00_장르가이드.md`를 만듭니다 (바꾸기: `python genres.py set <폴더> thriller --secondary short_vertical`).
장르 12종(시네마틱·드라마·로맨스·스릴러·호러·코미디·액션·SF·판타지·누아르·다큐·숏폼 세로)마다 카메라(샷·무빙·렌즈·앵글·구도)·조명(스타일·대비·색온도·셋업)·
색(팔레트·채도·그레이드)·미술(공간·의상·질감·소품)·음악(편성·템포·화성·침묵)·사운드·편집(평균 컷 길이·전환)·연기·피할 것·네거티브·장르 QC 질문과
바로 쓰는 영어 프롬프트 어휘가 있습니다. 회의(MiniMax·Claude)·샷 리스트(style/negative)·사운드 플랜·애니매틱 타이밍·편집안·최종 검수가 함께 읽고,
마스터링에서 주 장르 룩을 아주 약하게(`edit.genre_look` 0.5, 0 = 끔, LUT를 쓰면 생략) 겁니다. 장르는 규칙이 아니라 출발점입니다.

## 구조
- `roles.py` — 역할별 프로필: 창작 철학, 전문 기술, 항상 던지는 질문, 고유한 창작 제안, 협업 방식, 하지 말 것. 여기를 고치면 성격이 바뀝니다.
  고친 뒤 `python build_agents.py`를 실행하면 구독 버전 서브에이전트(`.claude/agents/crew-*.md`)도 같은 내용으로 다시 만들어집니다.
- `crew.py` — 회의 엔진. `PHASES` 목록을 고쳐 단계·발언 순서·산출물을 바꿀 수 있습니다.
  - 모든 에이전트가 하나의 회의록을 공유하고, 매 발언이 Claude 호출 1회입니다.
  - 자유 토론에서는 PD가 JSON 구조화 출력으로 "다음 발언자 + 질문"을 고릅니다 → 실제 회의처럼 흐름이 생깁니다.
  - 공통 시스템 프롬프트 + 회의록에 프롬프트 캐시를 걸어 비용을 줄입니다.
- 모델: `claude-opus-5-5`. 토론은 effort `medium`, 문서 작성은 `high` (`--discussion-effort`, `--writing-effort`로 조절).
- 거절 응답 시 서버 측 대체 모델로 재시도(`fallbacks: "default"`)가 켜져 있습니다.

## 비용 감각
한 번 전체 실행에 최대 약 54회 호출(고정 발언 17 + PD 지명 16 + 자유 발언 16 + 문서 5)이 들어가고, 시나리오 단계는 출력이 깁니다. 처음엔 `--phases concept`로 짧게 돌려 보세요.

## 구독(Pro/Max)으로 실행하기 — Claude Code 버전
API 키 없이 Claude 구독 사용량 안에서 돌리는 버전입니다.
- `.claude/agents/crew-*.md` — 역할 13명 (PD·작가·감독·미술·편집감독은 Opus, 나머지 부서(음악감독·생성 기술감독 포함)는 Sonnet)
- `.claude/skills/story-factory/` — **마스터 에이전트**(진입점 하나): `SKILL.md`(상태 → 할 일), `meeting.md`(회의), `shotlist.md`(샷 리스트 형식), `production.md`(생성·QC·납품), `board.md`(제작 보드)

```bash
cd film_crew_agents
claude                       # 구독 계정으로 로그인
> /story-factory 서울의 마지막 공중전화 부스를 지키는 노인과 배달 라이더 청년. 30분 단편.
```

## 🚀 자동 파이프라인 (`pipeline.py`) — 5구간
```bash
python pipeline.py "서울의 마지막 공중전화 부스를 지키는 노인과 배달 라이더 청년. 3분 숏폼." --out output/내작품
python pipeline.py --out output/내작품                         # 멈춘 곳부터 이어서 (끝난 단계·만든 파일은 건너뜀)
python pipeline.py --out output/내작품 --stop-after images     # 이미지까지만
python pipeline.py --out output/내작품 --redo video_general    # 특정 단계 다시
python curate.py status output/내작품                          # 큐레이션 현황 (15_큐레이션현황.md)
```

```
① 기획        회의 1~6단계 → 권리 사전 점검
② 이미지      [기준 이미지] ⟳ → 게이트 → [콘티 묶음] ⟳ → 🎬 시퀀스 검수 → 음성 → 애니매틱 → 🎞 애니매틱 리뷰(컷 길이 확정)
③ 영상        [파일럿] ⟳ → 게이트 → [묶음] ⟳ …   (일반 컷 → 핵심 컷) → 🎬 시퀀스 검수 → (선택) 핵심 컷 멀티 테이크·선택
④ 편집·색·사운드  편집안(편집감독) → 컬러 매칭·컬러 스크립트 → 러프컷 → 사운드 트랙 → 스파팅 → 마스터링(장르 룩·화면 글자 합성)
⑤ QC·납품     최종 컷 검수(재생성 컷은 ③ 루프로) → 기술 QC → 컴플라이언스 → 배급 → 크레딧 리포트

⟳ 큐레이션 루프 (묶음마다):
   생성 → ① 기술 검사(자동·무료) → ② 1차 QC(MiniMax) → ③ 재생성 결정(Claude) → ④ 재생성 or 통과
          깨진 파일·화면비·길이 부족·    인물·조명·왜곡·         후보만 보고 확정       누적 보완 문구로 다시,
          빈/검은 화면·멈춘 영상         엘리먼트 일관성                                 컷당 최대 3회 → 넘으면 사람에게
```

| 구간 | 핵심 규칙 | 산출물 |
|---|---|---|
| ① 기획 | 회의 산출물이 있는 단계는 건너뜀. 돈 쓰기 전에 권리·정책 점검 | 01~06 문서, 샷 리스트, 엘리먼트 북, `12` |
| ② 이미지 | **기준 이미지(인물·장소·소품)가 모두 통과해야 콘티를 만든다.** 콘티는 통과한 기준 이미지를 참조로 생성 | `media/images/`, `07`, `08`, `15` |
| ③ 영상 | **파일럿(일반 2컷·핵심 1컷)이 통과해야 나머지를 만든다.** 콘티를 첫 프레임으로 image-to-video, 6컷씩 묶어 QC. 핵심 컷도 같은 루프 | `media/video/`, `08`, `15` |
| ④ 편집·색·사운드 | 편집안대로 쓸 구간·전환·J/L컷, 씬별 기준 컷에 컬러 매칭, 효과음을 화면 움직임에 맞춤, 다음 씬 배경음 프리랩, 대사 구간 음악 자동 낮춤, -14 LUFS, 자막 | `17`~`20`, `rough_cut.mp4`, `master.mp4` |
| ⑤ QC·납품 | 최종 컷 검수의 재생성 결정은 ③ 루프로 돌아감. 기술 QC 실패·컴플라이언스 block이면 멈춤 | `11`~`14`, `media/deliver/` |

```
🎬 시퀀스 검수 (씬의 컷이 다 모이면, 콘티 한 번·영상 한 번):
   화면 방향 — 180도 축, 인물 좌우 위치, 시선 매칭, 이동 방향 (샷 리스트의 blocking과 비교)
   컷 연결   — 동작 연결(앞 컷 끝 ↔ 다음 컷 시작 프레임), 점프컷, 카메라 무빙 방향 충돌
   씬 구성   — 설정 컷, 샷 크기 흐름, 리액션·커버리지, 감정 정점, 빠진·중복 컷
   연속성    — 조명·색·시간대, 의상·소품·헤어, 컷 길이·리듬
   → 재생성할 컷은 같은 루프로 (Claude 결정), low는 기록만 · 결과 16_시퀀스검수.md
```

- **멈추는 곳은 세 종류뿐**: 생성(MCP 크레딧 확인 후), 재생성 결정(Claude가 후보만 확인), 에스컬레이션(같은 컷이 3번 실패 — 정의를 고치거나 그대로 사용).
- 루프 조정: `media_config.json`의 `curation`(`max_attempts`, `pilot_video_general`, `pilot_video_key`, `batch_video`, `batch_images`).
- 수동 조치: `python curate.py accept|retake|reset <폴더> <이름> [--track video]`. 버린 결과물은 `media/rejected/<이름>__v<회차>`에 남는다.
- 검수 기록은 트랙별: 이미지 `media/review.json`, 영상 `media/review_video.json`.

### 다른 계열 모델 연동 (선택)
- **Gemini 영상 검수 (Gemini CLI, API 키 불필요)**: 영상 일관성·최종 시사 1차 검수를 영상 전체로 한다. PC에서
  `npm i -g @google/gemini-cli` → `gemini` 실행 → **Login with Google**(개인 계정). 무료 사용분 입력은 Google 제품 개선에 쓰일 수 있음을
  확인한 뒤 `credit_policy.json`의 `llm.gemini.free_tier_confirmed`를 `true`로. 확인: `python gemini.py ping`.
  API 키 방식은 `llm.gemini.via`를 `api`로. 안 되면 자동으로 MiniMax 프레임 검수로 돌아간다. 영상은 파일당 20MB까지(CLI).
- **Codex 교차 검수**: `npm i -g @openai/codex` → `codex login`(ChatGPT 구독 로그인). 시나리오·컴플라이언스에 2차 의견이 붙는다
  (`python crosscheck.py script|compliance <폴더>`, 파이프라인은 자동). API 키 로그인이면 과금을 막기 위해 부르지 않는다.
- 상태: `python llm.py status <폴더>`

단독 실행: `python edit.py timing|animatic|plan|show <폴더>` · `python grade.py match <폴더>` · `python sound.py spot <폴더>` · `python post.py master|edl|mix <폴더>` · `python qc.py tech|final|compliance <폴더>` · `python deliver.py <폴더>`

### 🎧 사운드 트랙 (`sound.py`)
6단계 회의 끝에 음향 감독이 **사운드 플랜**(`06_사운드플랜.md/.json`)을 씁니다: 작품 음악 테마, 음악 큐(M1, M2…: 시작·끝 컷, 서사 기능, 분위기·템포·악기, 페이드), 의도적 침묵 구간, 씬별 배경음, 컷별 효과음(행동 시점 offset).

| 트랙 | 배치 방식 | 생성 경로 (`media_config.json` → `routing`) |
|---|---|---|
| 음악 | 큐 구간에 깔고 페이드 인/아웃, 짧으면 반복, **대사가 나오면 자동으로 낮춤(더킹)** | `manual_suno`(기본: Suno·MiniMax 웹·ElevenLabs 웹) · `minimax_music`(API, `music-2.5+` 연주곡 — ※2026-08-20 이후 신규 가입 불가) · `elevenlabs_music`(API, 형식 미확인) |
| 배경음 | 씬 길이만큼 반복, 씬 경계 크로스페이드, 대사 때 살짝 낮춤 → 컷 단절감을 소리로 이어 줌 | `elevenlabs_sfx`(API) · `manual_sfx` |
| 효과음 | 클립의 offset 시점 → **스파팅**(`sound.py spot`)이 화면 움직임이 시작되는 프레임에 맞추고, 편집에서 잘린 구간을 반영 | `elevenlabs_sfx`(API) · `manual_sfx` |

```bash
python sound.py plan|estimate|export|generate|import|mix output/내작품
python sound.py import output/내작품 --from ~/Downloads   # 파일명에 M1 / scene_3 / S03-02_1이 들어 있으면 자동 매칭
```
- 결과: 스템 4개(`media/sound/stems/dialogue·ambience·sfx·music.wav` — 편집 프로그램에서 다시 믹스 가능) + `media/mix.wav`. `post.py master`가 자동으로 사용합니다.
- 웹 수동 시트: `media/export/manual/sound_music.csv`(Suno 스타일 칸·필요 길이 포함), `sound_ambience_sfx.csv`, `sound_가이드.md`
- 트랙별 레벨·더킹 강도는 `media_config.json`의 `sound`에서 조정합니다.
- 파이프라인의 `sound` 단계 직전에도 PD 크레딧 검토가 들어갑니다. 립싱크가 필요하면 `lipsync.csv`로 웹 서비스에서 처리 후 `import --what video`.
색 보정은 `media_config.json`의 `edit.lut`에 .cube 파일 경로를 넣으면 마스터에 적용됩니다. 업로드는 각 플랫폼에서 직접 하며, 체크리스트에 AI·합성 콘텐츠 표기 설정이 포함됩니다.
※ 컴플라이언스 점검은 위험 신호를 찾는 사전 점검이며 법률 자문이 아닙니다.

자동화 안전장치
- **예산 상한**: `--budget`(기본 `media_config.json`의 `pipeline.budget_usd`) — 누적 예상 지출(`media/ledger.json`) + 다음 단계 예상 비용이 넘으면 그 단계 전에 멈춥니다.
- **승인 지점**: 기본으로 영상 단계(`video_general`, `video_key`) 전에만 묻습니다. `pipeline.approve_before`에서 바꾸거나 `--yes`로 생략.
- **이어하기**: 단계 완료 기록(`pipeline_state.json`)과 파일 존재 여부로 중복 생성·중복 과금을 막습니다.
- **병렬·재시도**: 생성 요청을 동시에 `workers`개씩 보내고, 네트워크·서버 오류는 최대 3회 자동 재시도합니다. 실패한 컷은 기록 후 계속 진행하고 마지막 요약에 표시합니다.

## 💳 구독 모드 (권장): Claude 구독 + MCP 구독 크레딧, 유료 과금 없음
`credit_policy.json`의 기본값은 **API 키 없이** 진행하는 구독 모드입니다.
- **Claude**: 회의·검수·PD 판단·컴플라이언스·배급 문구는 Claude Code 세션 안의 Claude와 `crew-*` 서브에이전트가 맡습니다 (Anthropic API 키 불필요).
- **생성**: Higgsfield·Kling AI·Runway MCP(각 구독 크레딧). 기본 배정 — 콘티 Higgsfield Nano Banana Pro, 일반 컷 Higgsfield Hailuo 2.3 Fast, 핵심 컷 Kling 3.0 Turbo, 대사 Runway Eleven v4(한국어), 음악 Runway Lyria, 효과음·배경음 Runway Sound Effects. 대안은 `credit_policy.json`의 `routing_alternatives`.
- **크레딧 관리 (`credits.py`)**: 생성마다 견적 → 검사 → (단계 합계가 크면) 사용자 승인 → 견적 그대로 생성 → 기록.
  - 서비스별 예비 크레딧 아래로는 쓰지 않음 · 작품 한도 · 작업당 상한 · 단계 합계 승인 기준 (Higgsfield 500/800/40/100, Kling 2000/3000/150/300, Runway 300/800/120/200)
  - 견적: Higgsfield는 견적 도구, Runway는 공개 단가표(`price_table`), Kling은 견적 도구가 없어 첫 작업의 잔액 차이로 단가를 실측
  - `python credits.py status|balance|plan|pending|check|record output/<작품>`
- **결제 차단**: `.claude/settings.json`이 Higgsfield·Runway 요금제/구매 화면, GPU 대여, 자동 충전 도구를 막고(deny), 세 서비스의 모든 생성 도구는 매번 승인(ask)을 받게 합니다.
- **진행**: `python pipeline.py --out output/<작품>` → 세션의 Claude·MCP가 할 일이 나오면 멈추고 `media/handoff.md`에 할 일을 씀 → 처리 후 같은 명령으로 이어서. 세션에서는 "영상까지 만들어줘"라고 하면 story-factory 마스터가 이 흐름을 따라갑니다.
- 기준 견적 (2026-11-28, Higgsfield): 이미지 2 · Hailuo 2.3 Fast 6초 4 · Kling 3.0 Pro 5초 7.5 · Seedance 2.5 5초 35 크레딧

## 🗂 웹 제작 보드 — 단계별 대화·결과물 확인과 부분 수정
보드: https://claude.ai/artifact/EtRdCTELX3W5ZtAwCzHQWA (소스: `board/index.html`)

- **구성**: 제작 구분(기획·프리프로덕션 → 프로덕션 → 포스트 → QC → 배급)별 단계 목록 → 단계마다 **대화**(역할별 발언, PD 진행 메모) · **결과물**(문서를 제목·씬 단위 섹션으로 나눠 표시) · **수정 이력**(누가·언제·무엇을, 이전/이후 비교)
- **수정 권한**: 보드 데이터는 서버 규칙으로 **편집자(Editor) 이상만 쓰기**가 가능합니다. 승인할 계정은 보드의 공유(Share) 메뉴에서 **편집자**로 추가하세요. 그 외(보기·댓글·기여자)는 읽기만 되고, 항목마다 **수정 제안**(댓글)을 남길 수 있습니다.
- **부분 수정**: 발언 하나, 또는 문서의 섹션 하나 단위로 고칩니다. 원본은 보존되어 "원본 보기 / 원본으로 되돌리기"가 가능합니다. 자동 생성 문서(엘리먼트 북, 검수·QC 리포트 등)는 읽기 전용입니다.
- **동기화**
  1. 올리기: `python board.py export output/내작품 --title "작품명"` → Claude에게 "제작 보드에 동기화해줘" (Claude가 `board_sync/batches.json`을 보드 데이터베이스에 씁니다)
  2. 내려받기: 보드의 **수정본 내보내기**(편집자) → `python board.py apply output/내작품 <프로젝트>_수정본.json`  
     또는 Claude에게 "보드 수정본을 파일에 반영해줘" (보드에서 읽어 와 `board.py apply`). 반영 전 원본은 `board_backup/`에 백업됩니다.
  3. 회의록이 수정되면 이후 단계(`--phases ...`)를 다시 돌릴 때 수정된 내용이 맥락으로 쓰입니다.

## 💰 PD 크레딧 지출 관리
PD가 비싼 단계(기준 이미지·콘티, 일반 컷 영상, 핵심 컷 영상) 직전마다 지출 현황과 남은 견적을 검토합니다.
- **보는 지표**: 누적 지출·남은 예산, 남은 단계 견적, 완성 1초당 비용, 재생성률·실패율, 서비스별·단계별 지출, 핵심 컷 비중
- **판단**: 진행 / 절감안 반영 후 진행 / 보류. 절감안은 컷 단위로 — 핵심→일반 컷으로 낮추기, 컷 길이 줄이기, 콘티 정지 화면으로 두기(첫 3초·감정 정점·마지막 컷은 품질 유지, 필요하면 일반→핵심으로 올리기도 제안)
- **모드**: `--pd advise`(기본: 절감안을 보여 주고 물어봄) · `--pd auto`(자동 반영) · `--pd off`. 반영 전 샷 리스트는 백업됩니다.
- **기록**: `09_PD_크레딧검토.md`(검토마다 판단·절감액·경고), `10_크레딧리포트.md`(최종 효율 리포트: 재생성이 많았던 항목은 다음 작품에서 정의를 먼저 보강할 곳)
- 6단계 회의에서도 PD가 크레딧을 집중할 컷과 아낄 컷, 목표 완성 1초당 비용을 먼저 정합니다.
- 단독 실행: `python budget.py metrics|review|apply|report output/내작품`

## 🌐 웹 구독 크레딧 활용 (Runway·Kling·Hailuo 웹에서 직접 생성)
웹 구독 크레딧은 API로 쓸 수 없으므로, 프롬프트를 자동으로 만들고 결과만 자동으로 가져오는 반자동 방식입니다.
1. `media_config.json`에서 웹으로 만들 등급을 `manual_premium`으로 (예: `"video_key": "manual_premium"`).
2. `media/export/manual/`의 `runway.csv`·`kling.csv`·`hailuo.csv`와 `가이드.md` — 컷마다 저장할 파일명, 첫 프레임으로 올릴 콘티 이미지, 서비스별 길이·프롬프트(클링은 제외 요소 칸 포함).
3. 내려받은 파일을 가져오기: `python media.py import output/내작품 --from ~/Downloads --what video` (파일명에 shot_id가 있으면 자동 매칭, 없으면 `--order`로 컷 순서대로).
4. `python pipeline.py --out output/내작품 --redo assemble` → 웹에서 만든 컷까지 포함된 러프컷.

## 6단계 이후: 이미지·영상·음성 생성 (`media.py`)
샷 리스트의 컷마다 `tier`(핵심 `key` / 일반 `general`)가 붙고, `media_config.json`의 `routing`대로 서비스가 배정됩니다.
기본값: 콘티·캐릭터 시트 = BytePlus Seedream, 일반 컷 = MiniMax Hailuo 2.3 Fast, 핵심 컷 = BytePlus Seedance, 대사 = MiniMax 음성.
핵심 컷을 Kling·Veo·Higgsfield 등에서 직접 만들려면 `video_key`를 `manual_premium`으로 바꾸세요(프롬프트만 내보냄).

```bash
python main.py "..." --out output/내작품                 # 1~6단계 전체
python main.py "..." --out output/내작품 --phases visual  # 이미 5단계까지 끝난 폴더에 6단계만 추가
python media.py estimate output/내작품                    # 비용 견적
python media.py export   output/내작품                    # 서비스별 프롬프트 CSV (media/export/)
export ARK_API_KEY=... MINIMAX_API_KEY=... DASHSCOPE_API_KEY=...
python media.py generate output/내작품 --what images      # 캐릭터 시트 + 콘티
python media.py generate output/내작품 --what video --tier general --limit 2   # 시험 생성
python media.py generate output/내작품 --what voice
```
- `generate`는 매번 견적을 보여 주고 `y`를 입력해야 실행합니다. 결과는 `media/`, 기록은 `media/manifest.json`과 `비용.md`에 남습니다.
- ⚠️ `media_config.json`의 API 주소·모델 ID·단가는 공식 문서로 확인하지 못한 값입니다. 첫 사용 전에 각 사 문서에서 확인하고, `--limit 1`로 시험해 보세요.
- **콘티 검수**: `python media.py review output/내작품` — Claude가 콘티 이미지와 캐릭터 시트를 직접 보고 인물 일관성, 조명·색 통일, 손·얼굴 왜곡, 이상한 글자, 감정 전달을 검수해 `07_콘티검수.md`를 씁니다. `generate --what images --retake-only`는 재생성 판정된 것만 보완 프롬프트로 다시 만듭니다.
- **엘리먼트 구조** (`elements.py`): 인물·장소·소품을 **고정 요소**와 **씬 구간별 변형**으로 나눠 정의하고, `06_엘리먼트북.md`로 정리합니다.

  | 엘리먼트 | 고정 요소 (모든 컷 동일) | 변형 (씬 번호로 자동 선택) |
  |---|---|---|
  | 인물 | 나이·체형, 얼굴, 헤어, 피부, 고유 특징 (+목소리) | 의상 |
  | 장소 | 공간 구조, 재질, 랜드마크, 색감, 시대감 | 시간대·날씨·조명 |
  | 소품 | 형태·크기, 색, 재질, 디테일 | 상태 (새것 → 깨짐 → 수리 등) |

  프롬프트는 컷의 씬 번호에 맞는 변형을 골라 자동 조립되고, 기준 이미지는 엘리먼트 × 변형마다 하나씩 만들어집니다 (예: `sheet_노인__raincoat`).
- **엘리먼트별 일관성 체크**: `python media.py consistency output/내작품 [--include-video]` — 엘리먼트 × 변형마다 기준 이미지(캐릭터 시트 `sheet_`, 장소 전경 `loc_`, 소품 기준샷 `prop_`)와 그 변형이 적용되는 컷들을 나란히 놓고 속성별로 1~5점을 매깁니다 (엘리먼트 구조의 고정 요소 각각 + 변형 요소). `--include-video`는 생성된 영상의 시작·중간·끝 프레임까지 검사해 컷 안에서 얼굴이 변하는 것도 잡습니다. 결과는 `08_엘리먼트일관성.md`, 재생성 대상은 `review.json`에 합쳐져 `--retake-only`로 바로 다시 만들 수 있습니다.
- **권장 순서**: 기준 이미지(캐릭터·장소·소품) → 콘티 → 검수·일관성 체크 → 재생성 → 일반 컷 영상 시험 2개 → 전체 영상 → 핵심 컷. 비싼 영상 생성 전에 이미지 단계에서 문제를 거릅니다.
- 편집: `media/` 폴더의 영상·음성을 DaVinci Resolve(무료)나 CapCut으로 불러와 `06_샷리스트.json`의 shot_id 순서대로 배치하면 됩니다.

## PD의 LLM 배분: MiniMax(기획 토론·초안) ↔ Claude(품질 결정)
- 기획 단계부터 PD가 일을 나눕니다. 모드는 `credit_policy.json`의 `llm.pd_mode`로 정하고, 작품마다 `python llm.py plan output/<작품> --mode decision|save|balanced|quality`로 바꿀 수 있습니다. 결과는 `media/pd/llm_plan.json`에 저장됩니다.
  - **decision**(기본): 핵심 결정만 Claude가 합니다. 단계마다 PD 결정(확정 사항·수정 지시·미결 → `00_결정사항.md`), 04 시나리오 최종고, 샷리스트(핵심/일반 컷 = 크레딧 배분), 이미지 검수가 Claude입니다. 부서 발언, 토론, 진행, 01·02·03·05 문서와 06 바이블 초안, 사운드 플랜은 MiniMax가 합니다. MiniMax 출력에 중국어가 섞이거나 빈 응답이 오면 그 발언은 자동으로 Claude로 넘깁니다.
  - **balanced**: 부서 발언, 자유 토론, 진행자 지명, 01~03 문서 초안은 MiniMax가 맡습니다. 04 시나리오, 05 최종 기획안, 06 바이블, 샷 리스트, 사운드 플랜, 이미지 검수는 Claude가 맡습니다.
  - **save**: 시나리오 최종고, 샷 리스트, 검수만 Claude가 하고 나머지는 모두 MiniMax가 합니다.
  - **quality**: 진행자 지명과 프리프로덕션 토론만 MiniMax가 하고 나머지는 Claude가 합니다.
- **과금 방지**
  - MiniMax는 M Plan(sk-cp-) 키로만 씁니다. `llm.minimax.plan_confirmed`가 `true`일 때만 호출하고, 기본값은 `false`입니다.
  - 잔액 부족(1008), 인증 오류, 할당량 초과가 나면 Claude로 넘기고 잠시 MiniMax를 부르지 않습니다.
  - 호출 횟수 한도는 작품당 300회, 5시간 창마다 80회입니다.
- **사용 기록**: 작품별 `media/llm_ledger.json`에 남고, `python llm.py status output/<작품>`으로 확인합니다. 회의록.jsonl에는 발언마다 `llm` 필드가 붙고, 크레딧 리포트에도 요약이 들어갑니다.
- **구독 세션**에서는 story-factory 마스터가 발언마다 `llm.py route`로 담당을 확인합니다. MiniMax 담당이면 `llm.py turn`으로, Claude 담당이면 crew-* 서브에이전트로 발언을 받습니다.

## 프로덕션~배급도 같은 구조: MiniMax 1차 작업 → Claude 핵심 결정
| 단계 | MiniMax (자동, 대량) | Claude (핵심 결정) |
|---|---|---|
| 콘티·영상 검수 | 이미지·영상 프레임 1차 검수, 엘리먼트 일관성 점수 (MiniMax-M3 이미지 이해) | 재생성 후보만 보고 재생성 확정 (크레딧 지출 결정) |
| PD 크레딧 검토 | — | 단계별 진행·절감안 판단 |
| 사운드 | 사운드 플랜 (음악 큐·배경음·효과음) | — |
| 애니매틱 리뷰 (영상 전) | — | 컷 길이·정지 화면·연기 지시 확정 (감독·편집감독) |
| 편집안 | — | 쓸 구간·전환·J/L컷 (편집감독) |
| 핵심 컷 멀티 테이크 (`takes.py`, 기본 꺼짐) | 추가 영상 크레딧 (PD·사용자 승인) | 컷당 2~3테이크 → 감독이 선택 (21_테이크선택.md) |
| 컬러 스크립트 (`colorscript.py`) | — | 콘티·영상 스트립 + 계획 색 대비 (23_컬러스크립트.md) |
| 최종 시사 | 컷별 1차 평가 | 재생성 제안 컷만 결정 |
| 컴플라이언스 | 1차 위험 점검 초안 | 판정 확정 (문제가 있을 때, 완성본은 항상) |
| 배급 | 썸네일 프레임 선택·제목·설명·태그, **다국어 자막·문구** (`subtitle_langs`, 기본 en·ja·zh) | — |
- 세션 모드에서도 MiniMax 작업은 멈추지 않고 자동으로 돌고, 멈추는 곳은 Claude의 결정 지점뿐입니다. MiniMax 1차 결과는 `media/qc/`, `media/review.json`(`by` 필드)에 남습니다.
- MiniMax를 쓸 수 없으면(키·한도·출력 문제) 그 작업은 예전처럼 Claude가 처음부터 합니다.
- MiniMax 음성(speech-2.8-hd)·음악(music-2.5)은 `routing_alternatives`에 있습니다. M Plan 크레딧 차감을 1건 확인한 뒤 기본 배정으로 바꿀 수 있습니다.

## PC·외부에서 쓰기
**1. 코드 받기 (PC, 예: `D:\story_factory`)**
```
git clone https://github.com/lee-sangwook/film-crew-agents.git D:\story_factory
cd D:\story_factory && 설치_Windows.bat
```
업데이트는 `git pull`. (git 없이 압축 파일로 받아도 되지만 업데이트가 번거롭습니다)

**2. 키 설정 (PC)** — 클라우드 환경의 Network secret은 PC에 적용되지 않습니다.
- MiniMax M Plan 키: `setx MINIMAX_API_KEY "sk-cp-…"` (새 터미널부터 적용). `llm.py`와 `media.py`가 이 값을 씁니다.
- Claude는 구독으로 쓰므로 `ANTHROPIC_API_KEY`는 넣지 않습니다 (넣으면 API 모드로 과금됨).

**3. Claude Code로 실행** — PC의 Claude 데스크톱 앱(Claude Code) 또는 터미널 `claude`로 `D:\story_factory`를 열고 `/story-factory`, `python pipeline.py --out output/<작품>`.
- Higgsfield·Kling AI·Runway는 claude.ai 계정에 연결한 커넥터라 같은 계정으로 로그인하면 PC에서도 보입니다(`/mcp`로 확인). 안 보이면 claude.ai 설정의 커넥터를 확인하세요.
- 생성 승인·결제 차단 설정(`.claude/settings.json`)과 크레딧 정책(`credit_policy.json`)은 폴더에 들어 있어 그대로 적용됩니다.

**4. 외부(휴대폰·다른 PC)에서**
- **클라우드 세션**: claude.ai/code 또는 Claude 앱에서 저장소 `lee-sangwook/film-crew-agents`, 환경 `film-crew-agents`로 새 세션. MiniMax 키는 환경의 Network secret(헤더 `Authorization`, 값 `Bearer sk-cp-…`)으로.
- **PC 폴더를 원격으로**: PC의 Claude 데스크톱 앱 설정 → Claude Code → Remote Control에서 `D:\story_factory`를 추가하면, 휴대폰·클라우드 세션이 PC 폴더(PC의 ffmpeg·파일)로 작업할 수 있습니다.
- **결과 공유**: 웹 제작 보드(편집자만 수정)로 회의록·문서를 공유합니다.
- 작품 결과물(`output/`)은 Git에 올리지 않으므로, PC와 클라우드를 오갈 때는 보드 동기화나 결과 폴더 압축으로 옮깁니다.
