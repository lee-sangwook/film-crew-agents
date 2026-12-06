# Story Factory — Antigravity 작업 규칙

이 저장소는 Claude Code의 story-factory 파이프라인입니다. Antigravity는 이 PC에서 두 가지 일만 맡습니다 (`python antigravity.py status`):
1. **Kling AI 생성** (`/kling-generate`): 파이프라인이 만든 지시서 `output/<작품>/media/antigravity/kling_<단계>.md|json`대로 Kling MCP로 생성
2. **영상 1차 QC** (`/video-qc`): 지시서 `output/<작품>/media/antigravity/video_qc.md`대로 클립 프레임을 보고 판정

반드시 지킬 것
- 한 번에 한 작품만: 지시서에 적힌 작품 폴더 밖의 파일(다른 작품의 인물·줄거리·대사 포함)은 읽거나 고치지 않는다.
- 유료 결제·충전·플랜 변경은 절대 하지 않는다. 크레딧 확인·기록은 `python credits.py balance|check|record`로. check가 exit 2면 멈추고, exit 3이면 사용자 승인 후 진행.
- 지시서의 prompt·params는 고치지 않는다 (Cinematique S2 규칙으로 정리된 프롬프트: 동작·무빙만, 끝 0.5초 정지).
- 생성 결과를 보고 스스로 재생성하지 않는다. 재생성 여부는 파이프라인의 검수 루프와 Claude가 정한다.
- 파이프라인 코드·샷 리스트·회의 문서는 고치지 않는다. 쓰는 곳은 지시서가 정한 결과 파일뿐: `media/video/*.mp4`, `media/review_video.json`(항목 추가), `media/antigravity/*.md`(문제 기록).
- 실패·차단·빈 결과는 다시 제출하지 말고 지시서 아래에 적고 사용자에게 알린다.
- 끝나면 사용자에게 Claude 쪽에서 `python pipeline.py --out <작품 폴더>`를 다시 실행하라고 알린다.
