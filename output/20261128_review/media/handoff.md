# 할 일: 제작 회의 진행

먼저 PD가 LLM 배분을 정합니다: `python llm.py plan /home/user/film-crew-agents/output/20261128_review` (모드 save/balanced/quality, 결과 media/pd/llm_plan.json)
그다음 `/production-meeting`으로 다음 단계를 진행해 결과 폴더 `/home/user/film-crew-agents/output/20261128_review`에 저장하세요: concept, story, prepro, final, visual
발언·문서마다 `python llm.py route`로 담당을 확인하고, minimax면 `python llm.py turn …`, claude면 crew-* 서브에이전트로 받습니다.
(6단계까지 끝나면 06_샷리스트.json, 06_엘리먼트북.md, 06_사운드플랜.json이 있어야 합니다)

## 제작 보드 자동 업데이트 (먼저)
바뀐 문서 1건: `/home/user/film-crew-agents/output/20261128_review/board_sync/batches.json`의 묶음마다 ArtifactData batch로 보드에 쓰고 `python board.py sent /home/user/film-crew-agents/output/20261128_review`. 보드에서 사람이 고친 문서는 덮어쓰지 않는다(production-meeting 스킬 참고).

끝나면 다시 실행: `python pipeline.py --out /home/user/film-crew-agents/output/20261128_review`
