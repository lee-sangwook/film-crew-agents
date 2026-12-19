"""v0.5.6: 컷 목적별 제작 방식·드래프트 → 최종·모델 점검·화-씬 머리.  python -m pytest tests -q"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import credits  # noqa: E402
import modelcheck  # noqa: E402
import production  # noqa: E402
import scene_loop  # noqa: E402

CHARS = [{"name": "MINA", "voice": "low warm female"}, {"name": "JUN", "voice": "dry male"}]


def shot(sid, **kw):
    base = {"shot_id": sid, "scene": 1, "summary": "", "tier": "general", "duration_sec": 5, "characters": ["MINA"],
            "dialogue": [], "sfx": "", "shot_role": "main", "video_prompt": "she turns", "image_prompt": "x"}
    base.update(kw)
    return base


def shotlist():
    return {"characters": CHARS, "locations": [], "props": [], "style_prompt": "", "shots": [
        shot("S01_01", tier="key", performance="turns away", dialogue=[{"character": "MINA", "line": "Go.", "delivery": "quiet"}]),
        shot("S01_02", dialogue=[{"character": "JUN", "line": "No.", "delivery": "flat"}], characters=["JUN"], sfx="door creak"),
        shot("S01_03"),
        shot("S01_04", characters=[], shot_role="insert"),
        shot("S01_05", skip_video=True),
        shot("S01_06", reuse_of="S01_03"),
        shot("S01_07", audio_replace={"cover": "S01_03"}),
    ]}


def test_classify():
    m = {s["shot_id"]: production.classify(s) for s in shotlist()["shots"]}
    assert m == {"S01_01": "hero", "S01_02": "dialogue", "S01_03": "motion", "S01_04": "insert",
                 "S01_05": "still", "S01_06": "reuse", "S01_07": "offscreen"}
    assert production.classify(shot("X", production="insert", tier="key")) == "insert"  # 명시가 우선


def test_offscreen_speaker_is_not_dialogue():
    s = shot("X", characters=["MINA"], dialogue=[{"character": "JUN", "line": "hey"}])
    assert production.classify(s) == "motion"
    s = shot("Y", dialogue=[{"character": "MINA", "line": "hey", "offscreen": True}])
    assert production.classify(s) == "motion"


def test_audio_block():
    sl = shotlist()
    txt, audio = production.audio_block(sl, sl["shots"][1])
    assert audio and 'JUN (dry male) says "No.", flat' in txt and "door creak" in txt and "No music" in txt
    assert "no slow motion" in txt and "start frame composition" in txt
    txt, audio = production.audio_block(sl, sl["shots"][3])  # 인서트: 무음
    assert not audio and "No speech" in txt


def test_lint_flags_lipsync_and_still_ratio():
    sl = {"characters": CHARS, "shots": [shot(f"S{i:02d}", scene="1-1", skip_video=True) for i in range(5)]
          + [shot("T1", scene="1-2", skip_video=True, dialogue=[{"character": "MINA", "line": "hi"}])]}
    issues = production.lint(sl)
    kinds = {b for _, b, _ in issues}
    assert "립싱크" in kinds and "정지 컷 비율" in kinds
    assert any(a == "(EP1)" for a, b, _ in issues if b == "정지 컷 비율")


def test_estimate_cheaper_than_all_final():
    e = production.estimate(shotlist())
    assert e["rows"]["still"]["credits"] == 0 and e["rows"]["reuse"]["credits"] == 0
    assert 0 < e["total"] < e["naive_all_final"]


def _project(tmp_path):
    out = tmp_path / "p"
    out.mkdir()
    (out / "06_샷리스트.json").write_text(json.dumps(shotlist(), ensure_ascii=False), encoding="utf-8")
    return out


def _jobs(out, stage):
    credits.plan(out, stage)
    return {j["name"]: j for j in json.loads((out / "media" / "mcp_jobs" / f"{stage}.json").read_text(encoding="utf-8"))["jobs"]}


def test_plan_routes_by_mode_and_draft_flow(tmp_path):
    out = _project(tmp_path)
    g = _jobs(out, "video_general")
    assert set(g) == {"S01_02", "S01_03", "S01_04"}  # 정지·재사용·소리 대체·핵심 컷은 여기서 만들지 않음
    assert g["S01_02"]["route"] == "video_dialogue" and g["S01_02"]["params"]["generate_audio"] is True
    assert g["S01_04"]["route"] == "video_insert" and g["S01_04"]["params"].get("generate_audio") is False
    # 핵심 컷: 드래프트가 없으면 최종을 만들지 않고 드래프트 작업만
    assert _jobs(out, "video_key") == {}
    d = _jobs(out, "video_draft")
    assert list(d) == ["S01_01"] and d["S01_01"]["params"]["draft"] is True
    assert d["S01_01"]["target"] == "media/video/drafts/S01_01.mp4"
    # 드래프트가 만들어지고 job_id가 기록되면 → 검토 전에는 최종 없음 → 승인하면 draft_job_id로 확정
    f = out / "media" / "video" / "drafts" / "S01_01.mp4"
    f.write_bytes(b"x")
    credits.record(out, "higgsfield", "S01_01", 15, None, "job-123")
    assert production.undecided(out, shotlist()) == ["S01_01"]
    assert _jobs(out, "video_key") == {}
    production.decide(out, "S01_01", "approve")
    k = _jobs(out, "video_key")["S01_01"]
    assert k["route"] == "video_hero" and k["params"]["draft_job_id"] == "job-123" and "duration" not in k["params"]
    # 승인 + 보완 문구 → 드래프트를 확정하지 않고 새로 최종 생성
    production.decide(out, "S01_01", "approve", "less smile")
    k = _jobs(out, "video_key")["S01_01"]
    assert "draft_job_id" not in k["params"] and k["prompt"].endswith("less smile")
    # 다시 드래프트 → 파일을 옮기고 최종 없음, 드래프트 작업이 다시 생김
    production.decide(out, "S01_01", "redraft", "turn slower")
    assert not f.exists() and _jobs(out, "video_key") == {}
    assert _jobs(out, "video_draft")["S01_01"]["prompt"].endswith("turn slower")


def test_report_writes_doc(tmp_path):
    out = _project(tmp_path)
    r = production.report(out)
    assert (out / "28_제작방식.md").exists() and r["total"] > 0


def test_parse_series_headings(tmp_path):
    out = tmp_path / "p"
    out.mkdir()
    (out / "04_시나리오.md").write_text("# 제목\n\n## 1-1 궁궐 마당 - 낮\n강쇠: 여기가 어디요\n\n## 1-2 복도 - 밤\n…\n\n### 2-1. 정원\n…\n",
                                      encoding="utf-8")
    sc = scene_loop.parse_scenes(out)
    assert [s["scene"] for s in sc] == [1, 2, 3]
    assert [s["label"] for s in sc] == ["1-1", "1-2", "2-1"] and [s["episode"] for s in sc] == [1, 1, 2]
    (out / "04_시나리오.md").write_text("S#1. 거실 - 밤\n…\nS#2. 복도 - 밤\n…\n", encoding="utf-8")
    assert [s["scene"] for s in scene_loop.parse_scenes(out)] == [1, 2]


def test_owners():
    assert scene_loop.SHOT_OWNERS["production"] == {"techsup", "pd"} and scene_loop.SHOT_OWNERS["reuse_of"] == {"editor"}


def test_modelcheck_flow(tmp_path):
    out = tmp_path / "p"
    out.mkdir()
    assert modelcheck.brief(out).exists()
    cat = tmp_path / "cat.json"
    cat.write_text(json.dumps({"models": [
        {"service": "higgsfield", "id": "seedance_2_5", "type": "video", "resolutions": ["480p", "720p", "1080p"],
         "audio": True, "draft": True, "start_frame": True, "price_5s": {"480p_draft": 15, "1080p": 80}},
        {"service": "higgsfield", "id": "seedance_2_6", "type": "video", "resolutions": ["480p", "1080p"],
         "audio": True, "draft": True, "start_frame": True, "price_5s": {"1080p": 60}},
        {"service": "higgsfield", "id": "seedance_2_0_mini", "type": "video", "resolutions": ["720p"], "audio": True,
         "start_frame": True, "price_5s": {"720p": 5}},
    ]}), encoding="utf-8")
    modelcheck.import_catalog(out, cat)
    r = modelcheck.review(out)
    hero = next(x for x in r["rows"] if x[0] == "video_hero")
    assert "seedance_2_6" in hero[4]  # 같은 계열 새 버전
    assert any(a == "video_hero" and "seedance_2_6" in c for a, b, c, *_ in r["recommend"])
    assert (out / modelcheck.DOC).exists() and "seedance_2_6" in modelcheck.guide_text(out)
    modelcheck.apply(out, ["video_hero=higgsfield/seedance_2_6"])
    R = credits.policy(out)["mcp_routing"]
    assert R["video_hero"]["model"] == "seedance_2_6" and R["video_hero"]["params"]["resolution"] == "1080p"
    assert credits.policy(Path(tmp_path / "other"))["mcp_routing"]["video_hero"]["model"] == "seedance_2_5"  # 작품에만


def test_curate_waves_follow_modes(tmp_path):
    import curate
    out = _project(tmp_path)
    gen = [n for _, ns in curate.waves(out, "video_general") for n in ns]
    key = [n for _, ns in curate.waves(out, "video_key") for n in ns]
    assert sorted(gen) == ["S01_02", "S01_03", "S01_04"] and key == ["S01_01"]


def test_style_lock_keeps_first_model(tmp_path, capsys):
    out = _project(tmp_path)
    _jobs(out, "video_general")
    credits.record(out, "higgsfield", "S01_02", 5, None, "j1")  # 첫 생성 → 그 모델로 고정
    assert production.style_lock(out)["video_dialogue"]["model"] == "seedance_2_0_mini"
    (out / "credit_policy.json").write_text(json.dumps({"mcp_routing": {"video_dialogue": {"model": "other_model"}}}), encoding="utf-8")
    assert _jobs(out, "video_general")["S01_02"]["params"]["model"] == "seedance_2_0_mini"  # 잠금이 배정보다 우선
    production.unlock(out, ["video_dialogue"])
    g = _jobs(out, "video_general")
    assert g["S01_02"]["params"]["model"] == "other_model"  # 잠금 해제 뒤에는 새 배정
    assert "스타일 고정" in capsys.readouterr().out


def test_video_jobs_carry_reference_images_and_voice(tmp_path):
    out = _project(tmp_path)
    sl = shotlist()
    sl["characters"] = [{"name": "JUN", "voice": "dry male", "description": "tall"}]
    (out / "06_샷리스트.json").write_text(json.dumps(sl, ensure_ascii=False), encoding="utf-8")
    import casting
    casting.pick(out, "JUN", "v123")
    f = out / "media" / "casting" / "voice" / "JUN__v123.mp3"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"x")
    j = _jobs(out, "video_general")["S01_02"]
    assert j["reference_audio"] == ["media/casting/voice/JUN__v123.mp3"]
    assert _jobs(out, "video_general")["S01_04"]["reference_audio"] == []  # 인서트는 무음


def test_longtake_lint():
    sl = {"characters": CHARS, "shots": [shot("A", production="longtake", dialogue=[{"character": "MINA", "line": "hi"}]), shot("B")]}
    kinds = {b for _, b, _ in production.lint(sl)}
    assert "긴 동작 + 대사" in kinds and "모델 섞임" in kinds


def test_projects_guard(tmp_path, monkeypatch):
    import projects
    monkeypatch.setattr(projects, "OUT", tmp_path / "output")
    monkeypatch.setattr(projects, "ACTIVE", tmp_path / "output" / ".active")
    assert projects.guard()[0] == 1          # 작품 폴더 없음
    projects.new("가")
    assert projects.guard()[0] == 0
    projects.new("나")
    (tmp_path / "output" / ".active").unlink()
    code, msg = projects.guard()
    assert code == 1 and "2개" in msg        # 지정 없는 여러 작품
