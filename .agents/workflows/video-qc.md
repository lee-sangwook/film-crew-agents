---
description: Story Factory — 지시서대로 생성 영상 1차 QC (프레임 vs 기준 이미지·샷 리스트) 후 판정 기록
---

1. `python projects.py status`로 현재 작품 폴더를 확인하고 `media/antigravity/video_qc.md`를 연다. 없으면 사용자에게 알리고 끝낸다.
2. 지시서의 컷마다 `media/frames/<컷>_a.jpg`, `_b.jpg`, `_c.jpg`(시작·중간·끝)와 기준 이미지를 열어 본다. 필요하면 `media/video/<컷>.mp4`도 본다.
3. 지시서의 항목(일관성, 모핑·왜곡·손, 동작과 한 축 무빙, 끝 프레임, 화면 방향, 깨진 글자)으로 판정한다.
4. `media/review_video.json`(JSON 배열, 없으면 새로)에 컷마다 한 항목을 추가한다. 같은 이름의 항목이 있으면 그 항목만 바꾼다:
   `{"name": "<컷>", "verdict": "pass" 또는 "retake", "issues": ["한국어"], "prompt_fix": "영어 보완 문구 또는 빈 문자열", "by": "antigravity"}`
   - retake는 화면에 실제로 남을 문제만. 편집으로 잘라 쓸 수 있는 짧은 흔들림은 pass + issues 메모.
5. 저장 후 `python -c "import json;json.load(open('<작품 폴더>/media/review_video.json'))"`로 형식을 확인한다.
6. 사용자에게 pass·retake 수를 알리고, Claude 쪽에서 `python pipeline.py --out <작품 폴더>`를 다시 실행하라고 안내한다 (retake는 Claude가 확정).
