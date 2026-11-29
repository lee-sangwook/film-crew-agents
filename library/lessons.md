# 실측·서비스 특성 (베타 시작 시점 2026-11-29)

## MiniMax
- LLM은 M Plan 키(`sk-cp-`)로만 구매 크레딧이 차감된다. 종량제 키와 바꿔 쓸 수 없다.
- 클라우드 환경 Network secret: 헤더 이름 `Authorization`, 값 `Bearer sk-cp-…` (헤더 이름이 다르면 1004 인증 오류).
- 모델: MiniMax-M3(기본), MiniMax-M3.1-Flash(빠른 일). M2는 서비스 종료.
- M3는 이미지를 읽을 수 있다. 다만 내용이 없는 이미지에서 없는 얼굴·의상을 지어내는 경우가 있어, 재생성 같은 크레딧 결정은 Claude가 확인한다.
- 한국어 문장에 가끔 맥락에 맞지 않는 단어가 섞인다 → 최종 문서는 Claude.
- 사고(thinking) 토큰이 출력 한도를 먹으므로 짧은 호출도 max_tokens를 넉넉히(300 이상).

## Kling AI
- MCP에 견적 도구가 없다. 모델별 실제 차감량은 첫 작업에서 잔액 차이로 재서 여기와 `credit_policy.json` price_table에 적는다. (미측정)

## Higgsfield / Runway
- 단가는 `credit_policy.json`의 price_table (2026-11-28 확인값). 생성 전 매번 견적.
