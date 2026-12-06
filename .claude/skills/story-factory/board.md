# 제작 보드 (회의 단계가 끝날 때·파이프라인이 멈출 때 — 묻지 않고)

보드 주소: `board_config.json`. 컬렉션 `projects`, `messages`, `sections`, `edits`. 보드 ID는 `python projects.py show`의 `board_id`.

## 올리기 (바뀐 문서만)
1. ArtifactData `query`로 `messages`, `sections`에서 `project == <보드 ID>`이고 `editedAt`이 있는 문서 ID를 모아 `<폴더>/board_sync/edited.json`(JSON 배열)에 저장.
   있으면 먼저 "보드에서 고친 내용이 있다"고 알리고, 원하면 아래 '반영하기'.
2. `python board.py export <폴더> --skip <폴더>/board_sync/edited.json`
3. `board_sync/batches.json`의 묶음마다 ArtifactData `batch`로 쓴다 (이미 있는 문서는 `list`로 버전을 읽어 `if_version`).
4. `python board.py sent <폴더>`
5. 보고에 "보드 업데이트: N건". 실패해도 제작은 계속하고 실패했다고 한 줄 알린다.

## 반영하기 (보드에서 사람이 고친 내용 → 프로젝트 파일)
ArtifactData `query`로 `messages`, `sections`를 `project == <보드 ID>` 조건으로 `<out_dir>`에 내려받고
`python board.py apply <폴더> <out_dir> --project-id <보드 ID>` → 바뀐 파일과 백업 위치를 알린다.
