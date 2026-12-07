---
description: Story Factory — 지시서대로 Kling AI(MCP)로 영상 생성 후 크레딧 기록
---

1. `python projects.py status`로 현재 작품 폴더를 확인하고, 그 폴더의 `media/antigravity/kling_*.md` 중 가장 최근 지시서를 연다. 없으면 사용자에게 알리고 끝낸다.
2. `python antigravity.py status <작품 폴더>`로 남은 작업(target 파일이 아직 없는 것)만 고른다.
3. Kling MCP `query_membership_and_credits` → `python credits.py balance <작품 폴더> kling <잔액>`.
4. 남은 작업의 예상 합계로 `python credits.py check <작품 폴더> kling <작업당 최대> --stage-total <합계>`. exit 2면 멈춤, exit 3이면 합계를 보여 주고 사용자 승인을 받는다.
5. 작업마다(같은 JSON의 jobs):
   - `start_image`가 있으면 `file_upload`로 올려 첫 프레임으로 쓴다.
   - `tool`(예: image_to_video)에 `prompt`·`params`(model, duration, resolution 등)를 그대로 넣어 제출하고 완료될 때까지 기다린다.
   - 결과를 `target` 경로(작품 폴더 기준)로 내려받는다.
   - 잔액을 다시 확인해 `python credits.py record <작품 폴더> kling <name> <실제 차감> --balance-after <잔액> --job-id <id>`.
6. 실패·차단·이상 결과는 재제출하지 말고 지시서 끝에 `## 문제` 절로 적는다.
7. 사용자에게 결과(만든 것·남은 것·쓴 크레딧)를 알리고, Claude 쪽에서 `python pipeline.py --out <작품 폴더>`를 다시 실행하라고 안내한다.
