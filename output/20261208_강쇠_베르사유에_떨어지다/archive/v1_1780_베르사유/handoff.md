# 할 일: PD 크레딧 검토 — 이미지 — 기준 이미지 → 콘티 (큐레이션 루프) 직전 (crew-pd)

1. 이번 단계에 쓰는 서비스의 잔액 확인 → `python credits.py balance /home/user/film-crew-agents/output/20261208_강쇠_베르사유에_떨어지다 <서비스> <잔액>`, `python credits.py status /home/user/film-crew-agents/output/20261208_강쇠_베르사유에_떨어지다`
   (higgsfield `balance` · kling `query_membership_and_credits` · runway `whoami`)
2. 이번 단계 작업(`media/mcp_jobs/images.json`)의 견적 합계를 구합니다 (higgsfield estimate_*_cost · runway·kling price_table, 생성은 하지 않음).
3. crew-pd에게 크레딧 현황·견적·샷 목록(`python budget.py metrics /home/user/film-crew-agents/output/20261208_강쇠_베르사유에_떨어지다 --stage images`)을 주고
   budget.py PD_SCHEMA 형식(decision, summary, changes[], max_qc_rounds, warnings)으로 판단을 받습니다. saving_usd 칸에는 절감 크레딧을 넣습니다.
4. 사용자에게 판단과 절감안을 보여 주고 확인을 받은 뒤 `media/pd/images.json`에 저장합니다. (pause면 그대로 저장하면 파이프라인이 멈춥니다)

## 제작 보드 자동 업데이트 (먼저)
바뀐 문서 321건: `/home/user/film-crew-agents/output/20261208_강쇠_베르사유에_떨어지다/board_sync/batches.json`의 묶음마다 ArtifactData batch로 보드에 쓰고 `python board.py sent /home/user/film-crew-agents/output/20261208_강쇠_베르사유에_떨어지다`. 보드에서 사람이 고친 문서는 덮어쓰지 않는다(story-factory 스킬의 board.md).

끝나면 다시 실행: `python pipeline.py --out /home/user/film-crew-agents/output/20261208_강쇠_베르사유에_떨어지다`
