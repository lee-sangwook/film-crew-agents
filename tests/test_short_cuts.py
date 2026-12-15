import framing


def _sl(durs):
    shots = [{"shot_id": f"S{i}", "scene": "1-1", "duration_sec": d, "camera": "medium shot"} for i, d in enumerate(durs)]
    return {"shots": shots}


def test_many_short_cuts_flagged():
    notes = framing._short_cut_notes(_sl([1.0, 1.2, 1.4, 1.5, 3, 4]), None)
    assert any("이하 컷" in n and "/" in n for n in notes)
    assert any("3연속" in n for n in notes)


def test_clip_units_pass():
    assert framing._short_cut_notes(_sl([10, 3, 9, 2.5, 11]), None) == []


def test_still_beat_limit():
    sl = _sl([4, 4, 4])
    sl["shots"][0]["still_beat"] = sl["shots"][1]["still_beat"] = True
    assert any("정지 박자" in n for n in framing._short_cut_notes(sl, None))
