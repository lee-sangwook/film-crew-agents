"""v0.5.13 심도·보케(Depth 줄)와 전경 프레임(fg) 프롬프트·편집 전환."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edit  # noqa: E402
import framing  # noqa: E402

SL = {"look_bible": {"depth": {"85mm": "D85", "50mm": "D50", "35mm": "D35", "wide": "DW"},
                     "bokeh": {"REF02": "candle discs", "default": "round"}}}


def test_depth_by_lens_and_tone():
    assert framing.depth_line(SL, {"camera": "close-up, 85mm lens", "lighting": "REF02 Candlelit"}) == "D85, candle discs"
    assert framing.depth_line(SL, {"camera": "medium, 50mm lens", "lighting": "REF01"}) == "D50, round"
    assert framing.depth_line(SL, {"camera": "wide, 28mm lens, deep focus"}) == "DW"  # 딥 포커스는 보케 강조 없음
    assert framing.depth_line(SL, {"camera": "wide, 85mm lens", "dof": "deep"}) == "DW"
    assert framing.depth_line({}, {"camera": "85mm lens"}) == ""  # 예전 작품은 그대로


def test_fg_lines():
    s = {"fg": {"element": "drifting bath steam", "move": "out", "side": "left"}}
    assert "drifts across" in framing.fg_line(s, "video") and "near foreground" in framing.fg_line(s, "image")
    s["fg"]["move"] = "in"
    assert "out from behind" in framing.fg_line(s, "video") and "never over the eyes" in framing.fg_line(s, "image")
    assert framing.fg_line({}, "image") == ""


def test_fg_dissolve_join(tmp_path):
    s = {"shot_id": "X", "duration_sec": 3, "fg": {"element": "e", "move": "in", "join": "dissolve"}}
    c = edit.auto_cut(tmp_path, s, still=True)
    assert c["transition"] == "dissolve" and c["transition_sec"] == 0.4
    s["fg"]["join"] = "cut"
    assert edit.auto_cut(tmp_path, s, still=True)["transition"] == "cut"


def test_naturalism_replaces_locked_off_except_still_beats():
    import media
    sl = {"look_bible": {"naturalism": {"image": "candid", "video_move": "gentle drift"}}, "style_prompt": ""}
    moving = {"shot_id": "A", "summary": "걷는다", "video_prompt": "He walks, locked-off", "image_prompt": "He walks",
              "camera": "medium shot, 50mm lens, locked-off"}
    still = dict(moving, shot_id="B", summary="[정지] 굳은 사람들")
    v = media.build_prompt(sl, moving, "video")
    assert "locked-off" not in v and "gentle drift" in v
    assert "Naturalism: candid" in media.build_prompt(sl, moving, "image")
    assert "locked-off" in media.build_prompt(sl, still, "video")
    assert "Naturalism" not in media.build_prompt(sl, still, "image")
