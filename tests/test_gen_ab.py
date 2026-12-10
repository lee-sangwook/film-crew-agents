"""v0.5.17 A·B 혼합 연출: gen B 컷은 단일 컷 영상 생성에서 빠지고, gen·b_clip은 PD·생성 기술감독 소유."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import media  # noqa: E402
import scene_loop as sl  # noqa: E402


def test_is_b_shot():
    assert media.is_b_shot({"gen": "B"})
    assert media.is_b_shot({"gen": "b"})
    assert not media.is_b_shot({"gen": "A"})
    assert not media.is_b_shot({})


def test_gen_fields_owned_by_pd_and_techsup():
    for f in ("gen", "b_clip"):
        assert sl.SHOT_OWNERS[f] == {"pd", "techsup"}


def test_spoken_line_uses_dub_and_language():
    d = {"character": "루이즈", "line": "아씨? / 앉고 싶어요?", "dub": "Assis ? Vous voulez vous asseoir ?",
         "delivery": "French, gold subtitle"}
    assert media.spoken_line(d) == ("Assis ? Vous voulez vous asseoir ?", "French")
    assert media.spoken_line({"line": "…잠깐 / 빌리겄소.", "delivery": "Korean, Namdo"}) == ("…잠깐 빌리겄소.", "Korean")
    assert media.spoken_line({"line": "응."}) == ("응.", None)
