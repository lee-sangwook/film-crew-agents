"""v0.5.13 심도·보케(Depth 줄)와 전경 프레임(fg) 프롬프트·편집 전환."""

import json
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


def test_coverage_line_from_field_or_ots():
    import framing
    sl = {"look_bible": {"naturalism": {"coverage": {"dialogue": "OTS soft shoulder", "imply": "low insert"}}}}
    assert framing.coverage_line(sl, {"camera": "OTS over Gangsoe's shoulder, 50mm"}) == "OTS soft shoulder"
    assert framing.coverage_line(sl, {"camera": "insert", "coverage": "imply"}) == "low insert"
    assert framing.coverage_line(sl, {"camera": "wide shot"}) == ""


def test_coverage_list_image_video_and_variety(tmp_path):
    import framing, json
    sl = {"look_bible": {"naturalism": {"coverage": {"rack_focus": {"image": "near sharp", "video": "pull focus"}, "reaction": "late look"}}},
          "shots": []}
    shot = {"camera": "close-up", "coverage": ["rack_focus", "reaction"]}
    assert framing.coverage_line(sl, shot, "image") == "near sharp; late look"
    assert framing.coverage_line(sl, shot, "video") == "pull focus; late look"
    sl["shots"] = [{"shot_id": f"E01_1_0{i}", "scene": "1-1", "camera": "medium shot, 50mm, eye level"} for i in range(1, 5)]
    (tmp_path / "06_샷리스트.json").write_text(json.dumps(sl, ensure_ascii=False), encoding="utf-8")
    notes = framing.variety(tmp_path, write=False)
    assert any("3연속" in n for n in notes) and any("클로즈업" in n for n in notes) and any("같은 각도" in n for n in notes)


def test_negative_exempt_drops_listed_terms_only_for_that_shot():
    import media
    sl = {"negative_prompt": "text, Korean women, hanbok on anyone other than Byeon Gangsoe, logos"}
    assert media.negative(sl) == sl["negative_prompt"]
    shot = {"negative_exempt": ["Korean women", "hanbok on anyone other than Byeon Gangsoe"]}
    assert media.negative(sl, shot) == "text, logos"


def test_variety_flags_scene_without_implied_shot(tmp_path):
    shots = [{"shot_id": f"E01_1_0{i}", "scene": "1-1", "camera": c, "coverage": cov}
             for i, (c, cov) in enumerate([("wide shot", "observe"), ("close-up", "reaction"),
                                           ("medium shot", "dialogue"), ("close-up, low angle", "low_angle")], 1)]
    (tmp_path / "06_샷리스트.json").write_text(json.dumps({"shots": shots}), encoding="utf-8")
    assert any("암시 컷 없음" in n for n in framing.variety(tmp_path, write=False))
    shots[3]["coverage"] = "empty_trace"
    (tmp_path / "06_샷리스트.json").write_text(json.dumps({"shots": shots}), encoding="utf-8")
    assert not any("암시 컷 없음" in n for n in framing.variety(tmp_path, write=False))


def test_quiet_shots_skip_naturalism_and_keep_locked_off():
    sl = {"look_bible": {"naturalism": {"image": "candid figure", "video_move": "floating camera"}}}
    quiet = {"coverage": "empty_trace", "camera": "wide shot, locked-off"}
    assert framing.natural_line(sl, quiet, "image") == ""
    assert framing.natural_camera(sl, quiet, quiet["camera"]) == "wide shot, locked-off"
    assert framing.natural_line(sl, {"coverage": "observe"}, "image") == "candid figure"
