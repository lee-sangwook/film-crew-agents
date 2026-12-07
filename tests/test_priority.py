"""PR 3: ShotState 전달과 우선순위 락 — 1 인물 고정·2 시퀀스 연속성은 override_reason 없으면 거부, 3 컬러 스크립트는 경고.  python -m pytest tests -q"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scene_loop as sl  # noqa: E402

j = json.dumps


def _state():
    """씬 1(복도|밤)에 컷 2개, 인물 MINA(짧은 검은 머리·20대), 키 라이트 left, 지배 색 따뜻함."""
    return {"phase": "scenes", "i": 0, "scenes": [{"scene": 1, "header": "S#1. 복도 - 밤", "text": ""}], "rejected": [],
            "scene_data": {"1": {"scene_facts": {"location": "복도", "time_of_day": "밤"}}},
            "carry": {"lighting": {}, "music_cue": "", "key_light_side": {"복도|밤": "left"}},
            "shotlist": {"characters": [{"name": "MINA", "attributes": {"hair": "short black hair", "age_body": "woman in her early 20s"}}],
                         "locations": [{"name": "복도", "attributes": {"structure": "narrow"}}], "props": [],
                         "color_script": [{"scene": 1, "dominant": "sodium amber", "hex": "#B5651D"}],
                         "shots": [{"shot_id": "S01_01", "scene": 1, "characters": ["MINA"], "blocking": "MINA screen-left facing right",
                                    "exit_screen_dir": "left_to_right", "key_light_side": "left"},
                                   {"shot_id": "S01_02", "scene": 1, "characters": ["MINA"]}]}}


def op(target, id_, field, value, why=""):
    return {"target": target, "id": id_, "field": field, "value": j(value), "override_reason": why}


def test_identity_lock_rejects_prompt_overwrite():
    st = _state()
    n, rej = sl.apply_ops(st, "dop", [op("shot", "S01_02", "image_prompt", "MINA with long blonde hair in the hallway")])
    assert n == 0 and "우선순위 1" in rej[0]["reason"] and "blonde" in rej[0]["reason"]
    n, rej = sl.apply_ops(st, "dop", [op("shot", "S01_02", "image_prompt", "MINA, woman in her 40s, in the hallway")])
    assert n == 0 and "나이대" in rej[0]["reason"]
    n, rej = sl.apply_ops(st, "dop", [op("shot", "S01_02", "image_prompt", "MINA with short black hair in the hallway")])
    assert n == 1 and not rej  # 정의와 같으면 통과


def test_identity_lock_rejects_redefining_assets():
    st = _state()
    n, rej = sl.apply_ops(st, "casting", [op("element", "characters:MINA", "attributes", {"hair": "long red hair"})])
    assert n == 0 and "고정 요소는 이미 정의됨" in rej[0]["reason"]
    assert st["shotlist"]["characters"][0]["attributes"]["hair"] == "short black hair"


def test_continuity_lock_light_axis():
    st = _state()
    n, rej = sl.apply_ops(st, "gaffer", [op("shot", "S01_02", "key_light_side", "right")])
    assert n == 0 and "우선순위 2" in rej[0]["reason"]
    n, rej = sl.apply_ops(st, "gaffer", [op("shot", "S01_02", "lighting", "practical key light from the right, 3200K")])
    assert n == 0 and "키 라이트 방향" in rej[0]["reason"]
    n, rej = sl.apply_ops(st, "gaffer", [op("shot", "S01_02", "lighting", "practical key light from the left, 3200K")])
    assert n == 1


def test_continuity_lock_screen_position_and_direction():
    st = _state()
    n, rej = sl.apply_ops(st, "dop", [op("shot", "S01_02", "blocking", "MINA screen-right facing left")])
    assert n == 0 and "좌우 위치" in rej[0]["reason"]
    n, rej = sl.apply_ops(st, "dop", [op("shot", "S01_02", "exit_screen_dir", "right_to_left")])
    assert n == 0 and "이동 방향" in rej[0]["reason"]
    # 의도적으로 축을 넘는 경우: blocking에 명시하거나 override_reason
    n, rej = sl.apply_ops(st, "dop", [op("shot", "S01_02", "blocking", "MINA screen-right facing left; crosses the axis on purpose: 관계 역전")])
    assert n == 1 and not rej


def test_override_reason_applies_and_is_recorded():
    st = _state()
    n, rej = sl.apply_ops(st, "gaffer", [op("shot", "S01_02", "key_light_side", "right", "번개가 반대쪽에서 친다")])
    assert n == 1 and not rej and st["shotlist"]["shots"][1]["key_light_side"] == "right"
    assert st["overrides"][-1]["override_reason"] == "번개가 반대쪽에서 친다"


def test_color_script_is_warning_only():
    st = _state()
    n, rej = sl.apply_ops(st, "gaffer", [op("shot", "S01_02", "lighting", "cold blue fluorescent key light from the left")])
    assert n == 1 and not rej
    assert any("우선순위 3" in w["msg"] for w in st["warnings"])


def test_next_scene_gets_only_shot_state(tmp_path):
    (tmp_path / "04_시나리오.md").write_text("S#1. 복도 - 밤\n미나: 누구야.\nS#2. 복도 - 밤\n미나: …\n", encoding="utf-8")
    st = sl.init(tmp_path)
    while sl.next_step(st)["scene"] == 1:
        r = sl.next_step(st)["role"]
        sl.apply_ops(st, r, sl.mock_ops(st, r))
        sl.advance(st, r)
    prompt = sl.prompt_for(tmp_path, st, "writer")
    assert "앞 컷 끝 상태 (ShotState)" in prompt and '"exit_gaze": "camera_right"' in prompt
    assert "holds on face" not in prompt and "hallway at night" not in prompt  # 앞 씬 컷의 다른 필드는 넘기지 않음
    s01 = sl.scene_shots(st, 1)
    assert all(s["key_light_side"] == "left" for s in s01)
