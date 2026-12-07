"""PR 5: 지표 4종 — 렌더 전 차단률·유효 컷당 재생성·씬 확정당 호출·사람 개입 사유(basic_break vs taste).  python -m pytest tests -q"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import curate  # noqa: E402
import metrics  # noqa: E402
import scene_loop as sl  # noqa: E402

SCRIPT = """S#1. 복도 - 밤
미나가 문틈에 귀를 댄다. [소리주도] [설명]
미나: 누구야.
S#2. 복도 - 밤
미나가 전화기를 든다. [복합]
미나: …
"""


def _project(tmp_path: Path) -> Path:
    (tmp_path / "04_시나리오.md").write_text(SCRIPT, encoding="utf-8")
    st = sl.run_mock(tmp_path)
    # 우선순위 2 거부 하나와 쓰기 권한 거부 하나를 기록에 남긴다
    st["phase"], st["i"] = "scenes", 1
    sl.apply_ops(st, "dop", [{"target": "shot", "id": "S02_01", "field": "exit_screen_dir", "value": json.dumps("right_to_left"), "override_reason": ""}])
    st["shotlist"]["shots"][[s["shot_id"] for s in st["shotlist"]["shots"]].index("S02_01")]["exit_screen_dir"] = "left_to_right"
    sl.apply_ops(st, "dop", [{"target": "shot", "id": "S02_02", "field": "exit_screen_dir", "value": json.dumps("right_to_left"), "override_reason": ""},
                             {"target": "shot", "id": "S02_01", "field": "lighting", "value": json.dumps("x"), "override_reason": ""}])
    st["phase"] = "locked"
    sl.save(tmp_path, st)
    # 큐레이션: 기술 검사 재생성 1 → 통과, 일관성 재생성 1 → 에스컬레이션, 사람이 그대로 쓰기 1
    curate.retake(tmp_path, "video", "S01_01", "", "기술 검사: 길이 부족", "tech")
    st_c = curate.load(tmp_path)
    curate.item(st_c, "video", "S01_01")["status"] = "pass"
    curate.save(tmp_path, st_c)
    for _ in range(3):
        curate.retake(tmp_path, "video", "S02_02a", "keep face", "엘리먼트 일관성 불일치", "claude")
    curate.accept(tmp_path, "video", "S02_02b", "이 흔들림이 좋다")
    return tmp_path


def test_collect_four_metrics(tmp_path):
    d = metrics.collect(_project(tmp_path))
    m1 = d["pre_render_block"]
    assert m1["designed_shots"] == 5 and m1["audio_replaced"] == 1 and m1["split"] == 1 and m1["rate"] == 0.4
    assert m1["priority_rejects"] == 1 and m1["ownership_rejects"] == 1
    v = d["regen_per_valid_cut"]["video"]
    assert v["regenerations"] == 1 + 2 and v["final_ok"] == 2  # S02_02a는 2회 재생성 후 에스컬레이션(확정 아님)
    m3 = d["per_scene"]
    assert m3["scenes"] == 2 and m3["calls"] > 0 and m3["calls_per_scene"] == round(m3["calls"] / 2, 2) and m3["latency_sec"] is None
    m4 = d["human_intervention"]
    assert m4["basic_break"]["tech_fail"] == 1 and m4["basic_break"]["consistency"] == 2 and m4["basic_break"]["escalated"] == 1
    assert m4["basic_break"]["priority_reject"] == 1
    assert m4["taste"]["human_review"] >= 1 and m4["taste"]["accepted_by_user"] == 1
    assert 0 < m4["taste_share"] < 1


def test_snapshot_and_report(tmp_path):
    out = _project(tmp_path)
    metrics.snapshot(out, "첫 번째")
    metrics.snapshot(out, "두 번째")
    hist = json.loads((out / "media" / "metrics.json").read_text(encoding="utf-8"))["snapshots"]
    assert [h["note"] for h in hist] == ["첫 번째", "두 번째"]
    r = metrics.report(out)
    for head in ("1. 렌더 전 차단률", "2. 유효 컷당 재생성", "3. 씬 확정당 호출", "4. 사람 개입 사유", "PR 0 기준선", "쌓인 스냅샷"):
        assert head in r
