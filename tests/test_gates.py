"""PR 4: 생성 전 거부권 게이트 — 복합 동작 검사(cine.lint 확장)·컷 나누기·남은 복합 동작 차단·소리 대체·usable_window.  python -m pytest tests -q"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cine  # noqa: E402
import edit  # noqa: E402
import scene_loop as sl  # noqa: E402

SCRIPT = """# 문틈
S#1. 복도 - 밤
미나가 문 앞에 멈춘다. [설명] [소품:문=반쯤 열림]
미나: 누구랑 통화하는 거야.
S#2. 복도 - 밤
미나가 전화기를 든다. [복합] [소품:문=반쯤 열림]
미나: …
"""


@pytest.mark.parametrize("vp,cam,bad", [
    ("she turns her head, slow push-in", "close-up, slow push-in", False),  # 동작 하나 + 1축: 정상
    ("rain streaks the window, locked-off", "wide, locked-off", False),
    ("he sits down", "medium, locked-off", False),
    ("slow dolly in as she picks up the phone and glances at the door", "medium, dolly in", True),  # 손 + 시선 + 무빙
    ("he walks to the window then looks back", "wide, locked-off", True),  # 이동 + 시선
    ("she types on the keyboard", "insert, slow push-in", True),  # 손 디테일 + 무빙
])
def test_compound_action(vp, cam, bad):
    assert bool(cine.compound_action({"video_prompt": vp, "camera": cam})) is bad


def test_lint_reports_compound(tmp_path):
    shots = [{"shot_id": "S01_01", "scene": 1, "camera": "medium, dolly in", "techniques": ["CW001"],
              "video_prompt": "slow dolly in as she picks up the phone and glances at the door", "image_prompt": "x", "lighting": "a"}]
    (tmp_path / "06_샷리스트.json").write_text(json.dumps({"look_bible": {"camera": "x"}, "shots": shots}), encoding="utf-8")
    rows = cine.lint(tmp_path, write=False)["rows"]
    assert any(r[1] == "S2 복합 동작" and r[0] == "S01_01" for r in rows)


def _run(tmp_path):
    (tmp_path / "04_시나리오.md").write_text(SCRIPT, encoding="utf-8")
    st = sl.run_mock(tmp_path)
    shots = {s["shot_id"]: s for s in json.loads((tmp_path / "06_샷리스트.json").read_text(encoding="utf-8"))["shots"]}
    return st, shots


def test_gates_split_and_audio_replace(tmp_path):
    st, shots = _run(tmp_path)
    g = st["gate"]
    # 복합 동작 컷(S02_02)은 생성 기술감독이 둘로 나눔 — 뒤 조각은 앞 조각 끝에서 이어 생성, 대사는 앞 조각
    assert "S02_02" in g["flagged"] and "S02_02" not in shots
    assert shots["S02_02a"]["dialogue"] and not shots["S02_02b"]["dialogue"]
    assert shots["S02_02b"]["chain_from_previous"] is True
    assert g["split"] == 1 and g["blocked"] == 0 and g["fixed"] == 0
    # 설명 인서트(S01_03)는 음향이 빼고, 리액션 컷(S01_02) 위의 화면 밖 소리로
    assert "S01_03" not in shots and g["audio_replaced"] == 1
    assert "offscreen" in shots["S01_02"]["sfx"] and shots["S01_02"]["duration_sec"] > 5
    # 남은 복합 동작 없음, 모든 컷에 usable_window
    assert not any(s.get("gate_block") for s in shots.values())
    assert all(s.get("usable_window") for s in shots.values())
    assert (tmp_path / "06_생성전게이트.md").exists()


def test_unresolved_compound_is_blocked_before_generation():
    shot = {"shot_id": "S01_01", "scene": 1, "tier": "general", "duration_sec": 6, "camera": "medium, dolly in",
            "video_prompt": "slow dolly in as she picks up the phone and glances at the door"}
    data = {"shots": [shot, {"shot_id": "S01_02", "scene": 1, "video_prompt": "she nods, locked-off", "camera": "close-up, locked-off"}]}
    log = []
    n = sl.apply_gates(data, log)
    s = data["shots"][0]
    assert n["blocked"] == 1 and s["skip_video"] is True and "손 디테일" in s["gate_block"]
    assert data["shots"][1].get("skip_video") is None  # 정상 컷은 그대로


def test_audio_replace_refused_for_key_or_without_cover():
    data = {"shots": [
        {"shot_id": "S01_01", "scene": 1, "tier": "key", "duration_sec": 4, "audio_replace": {"cover": "S01_02"}},
        {"shot_id": "S01_02", "scene": 1, "tier": "general", "duration_sec": 4, "shot_role": "reaction"},
        {"shot_id": "S02_01", "scene": 2, "tier": "general", "duration_sec": 4, "audio_replace": {"cover": "S09_09"}},
        {"shot_id": "S02_02", "scene": 2, "tier": "general", "duration_sec": 4}]}
    log = []
    n = sl.apply_gates(data, log)
    assert n["audio_replaced"] == 0 and n["audio_refused"] == 2
    assert {s["shot_id"] for s in data["shots"]} == {"S01_01", "S01_02", "S02_01", "S02_02"}


def test_gate_fields_are_owned():
    st = {"phase": "veto", "scenes": [], "i": 0, "rejected": [],
          "shotlist": {"shots": [{"shot_id": "S01_01", "scene": 1}], "characters": [], "locations": [], "props": []}}
    j = json.dumps
    for role, field in (("dop", "split"), ("director", "usable_window"), ("techsup", "audio_replace")):
        n, rej = sl.apply_ops(st, role, [{"target": "shot", "id": "S01_01", "field": field, "value": j([1])}])
        assert n == 0 and rej, (role, field)
    for role, field, v in (("techsup", "split", []), ("techsup", "usable_window", [0.3, 5]), ("sound", "audio_replace", {})):
        n, rej = sl.apply_ops(st, role, [{"target": "shot", "id": "S01_01", "field": field, "value": j(v)}])
        assert n == 1 and not rej


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 필요")
def test_edit_uses_usable_window(tmp_path):
    (tmp_path / "media" / "video").mkdir(parents=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=6",
                    "-pix_fmt", "yuv420p", str(tmp_path / "media" / "video" / "S01_01.mp4")], check=True)
    base = {"shot_id": "S01_01", "duration_sec": 4, "dialogue": []}
    assert edit.auto_cut(tmp_path, base)["in_sec"] == edit.ED["trim_head_sec"]
    c = edit.auto_cut(tmp_path, {**base, "usable_window": [1.2, 5.5]})
    assert c["in_sec"] == 1.2 and c["out_sec"] == 5.2 and c["reason"] == ""
