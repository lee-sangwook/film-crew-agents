"""PR 2: SceneBias — 감독이 씬 주도 편향을 정하고, 비주도는 창작 제안 없이 규칙 안에서, 금지 기본값은 코드가 human_review로.  python -m pytest tests -q"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import crew  # noqa: E402
import scene_loop as sl  # noqa: E402

SCRIPT = """# 문틈
S#1. 복도 - 밤
미나가 문틈에 귀를 댄다. [소리주도] [소품:문=반쯤 열림]
미나: 누구랑 통화하는 거야.
S#2. 복도 - 밤
미나가 숨을 죽인다. [소품:문=반쯤 열림]
미나: …
"""


def _run(tmp_path):
    (tmp_path / "04_시나리오.md").write_text(SCRIPT, encoding="utf-8")
    return sl.run_mock(tmp_path)


def test_director_sets_bias_before_shots_without_extra_core_calls(tmp_path):
    st = _run(tmp_path)
    s2 = [c["role"] for c in st["calls"] if c["scene"] == 2 and c["kind"] == "core"]
    assert s2 == ["writer", "director", "dop", "editor"]  # 감독이 카메라 감독보다 먼저, 씬당 코어 4회 그대로 (마지막 씬이라 PD는 조건부로 따로)
    assert st["scene_data"]["1"]["scene_bias"]["lead_voice"] == "sound"


def test_lead_voice_gets_a_turn_in_its_scene(tmp_path):
    st = _run(tmp_path)
    s1 = [c for c in st["calls"] if c["scene"] == 1]
    assert any(c["role"] == "sound" and c["kind"] == "lead" for c in s1)  # 음향이 주도한 씬 1은 음향이 씬 안에서 말한다
    assert not any(c["role"] == "sound" for c in st["calls"] if c["scene"] == 2)


def test_forbidden_defaults_flagged_for_human_review(tmp_path):
    st = _run(tmp_path)
    shots = {s["shot_id"]: s for s in json.loads((tmp_path / "06_샷리스트.json").read_text(encoding="utf-8"))["shots"]}
    assert "wide_exposition" in shots["S01_01"].get("human_review", "")  # 소리 주도 씬의 설명용 와이드 설정 컷
    assert "human_review" not in shots["S01_02"] and "human_review" not in shots["S02_01"]  # 씬 2는 금지 기본값 없음
    assert not shots["S01_01"].get("skip_video")  # 취향 영역: 생성은 막지 않음
    assert "human_review" in (tmp_path / "06_생성전게이트.md").read_text(encoding="utf-8")


def test_beat_direction_reaches_shots(tmp_path):
    _run(tmp_path)
    shots = {s["shot_id"]: s for s in json.loads((tmp_path / "06_샷리스트.json").read_text(encoding="utf-8"))["shots"]}
    assert shots["S01_01"]["performance"].startswith("starts still") and shots["S01_02"]["emotion"] == "불안"


def test_non_lead_prompt_drops_creative_moves(tmp_path):
    (tmp_path / "04_시나리오.md").write_text(SCRIPT, encoding="utf-8")
    st = sl.init(tmp_path)
    for r in ("writer", "director"):
        sl.apply_ops(st, r, sl.mock_ops(st, r))
        sl.advance(st, r)
    assert sl.is_lead(st, "sound") and not sl.is_lead(st, "dop")
    p_dop = sl.prompt_for(tmp_path, st, "dop")
    assert "비주도" in p_dop and "forbidden_defaults" in p_dop
    assert "당신이 이 씬의 주도" in sl.prompt_for(tmp_path, st, "sound")
    assert "당신만 낼 수 있는 창작 제안" not in crew.turn_prompt("dop", "x", lead=False)
    assert "당신만 낼 수 있는 창작 제안" in crew.turn_prompt("dop", "x", lead=True)


def test_invalid_bias_rejected(tmp_path):
    (tmp_path / "04_시나리오.md").write_text(SCRIPT, encoding="utf-8")
    st = sl.init(tmp_path)
    n, rej = sl.apply_ops(st, "director", [{"target": "scene", "id": "", "field": "scene_bias", "override_reason": "",
                                           "value": json.dumps({"lead_voice": "nobody", "forbidden_defaults": []})}])
    assert n == 0 and "lead_voice" in rej[0]["reason"]
    n, rej = sl.apply_ops(st, "dop", [{"target": "scene", "id": "", "field": "scene_bias", "override_reason": "",
                                      "value": json.dumps({"lead_voice": "dop"})}])
    assert n == 0  # 주도 편향은 감독 소유


def test_reverse_per_line_rule():
    st = {"scene_data": {"1": {"scene_bias": {"lead_voice": "editor", "subordinate_rule": "한 화면에 둘",
                                              "forbidden_defaults": [{"code": "reverse_per_line", "note": ""}]}}},
          "shotlist": {"shots": [
              {"shot_id": "S01_01", "scene": 1, "camera": "medium two-shot", "dialogue": [{"line": "a"}]},
              {"shot_id": "S01_02", "scene": 1, "camera": "close-up, reverse", "dialogue": [{"line": "b"}]},
              {"shot_id": "S01_03", "scene": 1, "camera": "close-up, reverse", "dialogue": [{"line": "c"}]}]}}
    hits = sl.check_forbidden(st, {"scene": 1})
    assert hits == ["S01_02", "S01_03"]
