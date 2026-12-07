"""PR 1 완료 기준: 변화 없는 씬에서 조건부 호출 0회, 권한 밖 필드 덮어쓰기 차단.  python -m pytest tests -q"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scene_loop as sl  # noqa: E402

SCRIPT = """# 문틈
S#1. 복도 - 밤
비가 창을 두드린다. [소품:문=반쯤 열림]
미나: 누구랑 통화하는 거야.
S#2. 복도 - 밤
미나가 숨을 죽인다. [소품:문=반쯤 열림]
미나: …
S#3. 방 안 - 새벽
정점. 문이 열린다. [소품:문=활짝 열림]
지호: 다 들었어?
미나: 응.
"""


def _proj(tmp_path: Path) -> Path:
    (tmp_path / "04_시나리오.md").write_text(SCRIPT, encoding="utf-8")
    return tmp_path


def j(v):
    return json.dumps(v, ensure_ascii=False)


def test_unchanged_scene_calls_no_conditional(tmp_path):
    st = sl.run_mock(_proj(tmp_path))
    by_scene = st["conditional_by_scene"]
    assert by_scene["2"] == []  # 같은 인물·장소·시간대·소품 상태·음악 이어짐·정점 아님·마지막 아님
    calls_s2 = [c for c in st["calls"] if c["scene"] == 2]
    assert {c["role"] for c in calls_s2} == set(sl.CORE)
    assert all(c["kind"] == "core" for c in calls_s2)
    # 첫 씬은 모두 새로워 조건부 전부, 마지막 정점 씬은 새 인물·장소·소품 상태·조명·PD
    assert set(by_scene["1"]) == set(sl.CONDITIONAL)
    assert {"casting", "location", "art", "gaffer", "pd"} <= set(by_scene["3"]) and "composer" not in by_scene["3"]


def test_unchanged_scene_carries_lighting_and_music(tmp_path):
    out = _proj(tmp_path)
    sl.run_mock(out)
    shots = {s["shot_id"]: s for s in json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))["shots"]}
    assert shots["S02_01"]["lighting"] == shots["S01_01"]["lighting"] != ""
    assert shots["S02_01"]["music_cue"] == "theme A — 페이드 인"
    assert shots["S03_01"]["lighting"].startswith("새벽")


def test_out_of_scope_writes_are_rejected(tmp_path):
    out = _proj(tmp_path)
    st = sl.init(out)
    # 씬 1: 작가 → (조건부) → 카메라 감독이 컷을 만든다
    sl.apply_ops(st, "writer", sl.mock_ops(st, "writer"))
    sl.advance(st, "writer")
    while sl.next_step(st)["role"] != "dop":
        r = sl.next_step(st)["role"]
        sl.apply_ops(st, r, sl.mock_ops(st, r))
        sl.advance(st, r)
    sl.apply_ops(st, "dop", sl.mock_ops(st, "dop"))
    shot = sl.scene_shots(st, 1)[0]
    before = dict(shot)

    cases = [
        ("director", {"target": "shot", "id": shot["shot_id"], "field": "blocking", "value": j("swap sides")}),  # 블로킹은 카메라 감독
        ("pd", {"target": "shot", "id": shot["shot_id"], "field": "lighting", "value": j("noon sun")}),  # 조명은 조명감독
        ("writer", {"target": "shot", "id": shot["shot_id"], "field": "camera", "value": j("drone")}),
        ("editor", {"target": "shot", "id": "S09_01", "field": "duration_sec", "value": j(9)}),  # 없는 컷 생성은 카메라 감독만
        ("casting", {"target": "element", "id": "props:문", "field": "states", "value": j([])}),  # 소품은 미술
        ("casting", {"target": "element", "id": "characters:미나", "field": "voice", "value": j("low")}),  # 목소리는 음향
        ("dop", {"target": "top", "id": "", "field": "palette", "value": j([])}),  # 팔레트는 미술
        ("dop", {"target": "shot", "id": shot["shot_id"], "field": "made_up_field", "value": j(1)}),
        ("dop", {"target": "scene", "id": "", "field": "scene_facts", "value": j({})}),  # 씬 사실은 작가
    ]
    for role, op in cases:
        n, rej = sl.apply_ops(st, role, [op])
        assert n == 0 and len(rej) == 1, (role, op)
    assert sl.scene_shots(st, 1)[0] == before  # 하나도 바뀌지 않음
    assert len(st["rejected"]) == len(cases)

    # 소유자는 쓸 수 있다
    ok = [("dop", {"target": "shot", "id": shot["shot_id"], "field": "blocking", "value": j("screen-left facing right")}),
          ("pd", {"target": "shot", "id": shot["shot_id"], "field": "tier", "value": j("key")}),
          ("sound", {"target": "element", "id": "characters:미나", "field": "voice", "value": j("low")}),
          ("techsup", {"target": "shot", "id": shot["shot_id"], "field": "video_prompt", "value": j("x")})]
    for role, op in ok:
        n, rej = sl.apply_ops(st, role, [op])
        assert n == 1 and not rej, (role, op)


def test_other_scene_shots_are_locked(tmp_path):
    out = _proj(tmp_path)
    st = sl.run_mock(out)
    st["phase"], st["i"] = "scenes", 1  # 씬 2를 진행 중이라고 가정
    n, rej = sl.apply_ops(st, "dop", [{"target": "shot", "id": "S01_01", "field": "camera", "value": j("whip pan")}])
    assert n == 0 and "다른 씬" in rej[0]["reason"]


def test_dialogue_comes_from_writer_beats(tmp_path):
    out = _proj(tmp_path)
    sl.run_mock(out)
    shots = {s["shot_id"]: s for s in json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))["shots"]}
    assert shots["S01_02"]["dialogue"] and shots["S01_01"]["dialogue"] == []
