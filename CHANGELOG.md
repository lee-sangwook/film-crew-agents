# 변경 기록

## v0.4.3-beta (2026-12-06) — 스토리 분석 연결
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

## v0.4.2-beta (2026-12-06) — Antigravity 실행자 (Kling 생성·영상 1차 QC)
사용자 PC의 Google Antigravity(Kling AI MCP 연결)에 Kling 생성과 영상 1차 검수를 맡긴다. Antigravity는 데스크톱 프로그램이라 파이프라인이 직접 부르지 못해 파일로 주고받는다.
- **`antigravity.py`** (`enable`·`disable`·`status`): PC마다 켜고 끈다(`local_settings.json`, git 제외 · 환경 변수 `STORY_FACTORY_ANTIGRAVITY`가 우선).
  켜지 않은 PC에서는 예전처럼 기존 에이전트가 맡는다 (Kling 생성: 세션 Claude + MCP, 영상 1차 QC: llm 배분대로 MiniMax·Gemini·Claude)
- **Kling 생성**: MCP 작업 중 service가 kling인 것(기본 배정: 핵심 컷 영상)을 `media/antigravity/kling_<단계>.md|json` 지시서로 넘기고 멈춤.
  같은 단계의 다른 서비스 작업(Higgsfield·Runway)은 세션 Claude가 그대로. 크레딧 확인·기록은 같은 `credits.py` 절차, 유료 결제 금지
- **영상 1차 QC**: 큐레이션 루프의 영상 1차 QC를 `media/antigravity/video_qc.md` 지시서(프레임 3장·기준 이미지·샷 의도·체크리스트)로 넘기고,
  Antigravity가 `media/review_video.json`에 `by: "antigravity"`로 판정. retake는 MiniMax·Gemini 1차 판정처럼 Claude가 확정(크레딧이 드는 결정)
- **Antigravity 작업 공간 파일**: `.agents/rules/story-factory.md`(작품 폴더 밖 금지·결제 금지·프롬프트 그대로·스스로 재생성 금지),
  워크플로 `.agents/workflows/kling-generate.md`(`/kling-generate`), `.agents/workflows/video-qc.md`(`/video-qc`)

## v0.4.1-beta (2026-12-06) — 시네마틱 사전 (Cinematique 3단 프로덕션 파이프라인)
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
