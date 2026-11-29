# 할 일: 컴플라이언스 판정 — 대본·엘리먼트 단계 (세션 Claude, 핵심 결정)

MiniMax 1차 점검 결과: `media/qc/compliance_first.json` — 이를 검토해 판정을 확정합니다 (놓친 위험은 추가, 과한 지적은 정리).
점검 항목: 실존 인물 닮음, 상표·로고, 기존 작품 차용, 음악 권리, 민감 요소, 미성년자, 오해 소지, 플랫폼 정책 (qc.py COMPLIANCE_SCHEMA).
`12_컴플라이언스.md`(첫 줄에 ✅ 통과 / ⚠️ 수정 필요 / ⛔ 배급 보류)와
`media/deliver/disclosure.json`({disclosure_ko, disclosure_en, platform_labels:[{platform, setting}], rating_note})을 씁니다.
법률 자문이 아니라 위험 신호 점검임을 문서에 밝힙니다.

## 제작 보드 자동 업데이트 (먼저)
바뀐 문서 80건: `/home/user/film-crew-agents/output/20261128_review/board_sync/batches.json`의 묶음마다 ArtifactData batch로 보드에 쓰고 `python board.py sent /home/user/film-crew-agents/output/20261128_review`. 보드에서 사람이 고친 문서는 덮어쓰지 않는다(production-meeting 스킬 참고).

끝나면 다시 실행: `python pipeline.py --out /home/user/film-crew-agents/output/20261128_review`
