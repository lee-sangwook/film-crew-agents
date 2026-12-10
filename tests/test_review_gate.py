import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import review_gate as rg  # noqa: E402

SCRIPT = """# 04 시나리오 — 시험

# 1화 「처음」 · 목표 60초

## 1-1 강가 · 낮 · 0~20초
[톤: REF01]
- 〔와이드〕 강가에 사람이 누워 있다. (2초)
- 〔클로즈업〕 눈을 뜬다. (1.5초)

## 1-2 마당 · 낮 · 20~60초
- 〔미디엄〕 둘이 마주 선다. (3초)
- 〔인서트〕 손이 닿는다. (1초)
- 〔와이드〕 문이 닫힌다. (2초)

# 2화 「둘째」 · 목표 30초

## 2-1 배 · 밤 · 0~30초
- 〔와이드〕 배가 흔들린다. (2초)
"""


def make(tmp: Path) -> Path:
    (tmp / "04_시나리오.md").write_text(SCRIPT, encoding="utf-8")
    (tmp / "project.json").write_text(json.dumps({"title": "시험"}), encoding="utf-8")
    return tmp


def test_gate_requires_confirmed_scenario_then_storyboards(tmp_path):
    out = make(tmp_path)
    assert "Google 문서" in rg.gate_problems(out)[0]
    rg.scenario_confirm(out)
    probs = rg.gate_problems(out)
    assert [p.split("화")[0] for p in probs] == ["1", "2"]  # 화마다 스토리보드
    for ep in (1, 2):
        sd = out / "media" / "storyboard"
        sd.mkdir(parents=True, exist_ok=True)
        (sd / f"E{ep:02d}_storyboard.png").write_bytes(b"x")
        rg.approve(out, ep)
    assert rg.gate_problems(out) == []


def test_script_change_after_confirm_reopens_gate(tmp_path):
    out = make(tmp_path)
    rg.scenario_confirm(out)
    (out / "04_시나리오.md").write_text(SCRIPT.replace("눈을 뜬다", "벌떡 일어난다"), encoding="utf-8")
    assert "바뀌었습니다" in rg.gate_problems(out)[0]


def test_plan_beats_nine_panels_covering_every_scene(tmp_path):
    out = make(tmp_path)
    data = rg.plan_beats(out, 1)
    panels = data["panels"]
    assert len(panels) == 9
    assert {p["scene"] for p in panels} == {"1-1", "1-2"}
    assert sum(p["scene"] == "1-2" for p in panels) > sum(p["scene"] == "1-1" for p in panels)  # 긴 씬에 더 많이
    assert panels[0]["shot"] == "와이드" and "초)" not in panels[0]["beat"]


def test_pull_reports_only_changed_episode_and_strips_review_note(tmp_path):
    out = make(tmp_path)
    exported = rg.scenario_export(out)
    edited = exported.read_text(encoding="utf-8").replace("배가 흔들린다", "배가 뒤집힌다").replace("\n\n", "\n\n\n")
    src = tmp_path / "pulled.md"
    src.write_text(edited.replace("## 2-1", "\\#\\# 2-1"), encoding="utf-8")
    assert rg.scenario_pull(out, src)
    assert rg.load(out)["scenario"]["changed_episodes"] == [2]
    text = (out / "04_시나리오.md").read_text(encoding="utf-8")
    assert "검수본입니다" not in text and "## 2-1" in text and "배가 뒤집힌다" in text
    assert list((out / "media" / "review" / "backup").glob("*_04_시나리오.md"))


def test_sample_folder_checks_only_its_episode(tmp_path):
    out = make(tmp_path)
    (out / "project.json").write_text(json.dumps({"title": "시험", "episode": 2}), encoding="utf-8")
    assert rg.episodes(out) == [2]
