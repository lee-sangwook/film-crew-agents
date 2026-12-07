"""충돌 해결 우선순위 락 (AGENT_DESIGN_PLAN PR 3) — 패치가 상위 제약을 덮어쓰는지 검사한다.

  1 인물 고정 자산  — 이미 정의된 인물·장소의 고정 요소(attributes)를 바꾸거나, 컷 프롬프트가 인물의 머리색·나이대를 다르게 쓰면
  2 시퀀스 연속성  — 같은 조명 셋업(장소|시간대) 안에서 키 라이트 방향이 바뀌거나, 조명 문구가 그 방향과 반대이거나,
                     같은 씬의 앞 컷과 인물 좌우 위치가 뒤바뀌거나 이동 방향이 반대면 (blocking에 'crosses the axis on purpose'가 있으면 의도로 봄)
  3 컬러 스크립트  — 컷 조명·프롬프트의 색 온도 어휘(warm/cool)가 씬 지배 색과 반대면
  (4 주도 편향은 PR 2, 5 개별 샷 수식어는 위를 덮어쓸 수 없는 쪽)

결정 11: 1·2를 어기면 override_reason이 없을 때 거부, 3은 경고만. override_reason이 있으면 적용하고 기록한다.
"""

from __future__ import annotations

import colorsys
import re

LEVEL = {1: "인물 고정 자산", 2: "시퀀스 연속성", 3: "컬러 스크립트"}
BLOCK_LEVELS = {1, 2}

HAIR_COLORS = ["black", "brown", "blonde", "blond", "red", "auburn", "gray", "grey", "silver", "white", "pink", "blue", "green"]
AGE_RE = re.compile(r"\b(?:in (?:her|his|their) )?(?:early |mid |late )?(\d0)s\b")
PROMPT_FIELDS = ("image_prompt", "video_prompt", "performance", "start_frame", "end_frame")
OPPOSITE_DIR = {"left_to_right": "right_to_left", "right_to_left": "left_to_right", "toward_camera": "away", "away": "toward_camera"}
WARM = r"\b(warm|amber|orange|golden|sodium|tungsten|candle ?light|sunset)\b"
COOL = r"\b(cool|cold|blue|teal|cyan|moonlight|fluorescent|steel)\b"


def _side_in_text(text: str) -> str | None:
    """조명 문구에서 키 라이트 방향 (key/main light from the left|right)."""
    m = re.search(r"\b(?:key|main)(?: light)?[^.;]{0,40}?\bfrom (?:the |screen[- ])?(left|right)\b", (text or "").lower())
    return m.group(1) if m else None


def _positions(blocking: str) -> dict[str, str]:
    """'MINA screen-left …' → {'mina': 'left'}."""
    return {m.group(1).lower(): m.group(2) for m in re.finditer(r"([A-Za-z가-힣]+)\s+(?:is\s+|on\s+)?screen[- ](left|right)", blocking or "")}


def _hair_conflict(attr_hair: str, text: str) -> str | None:
    have = {c for c in HAIR_COLORS if re.search(rf"\b{c}\b", (attr_hair or "").lower())}
    if not have:
        return None
    for c in HAIR_COLORS:
        if c in have or (c in ("blond", "blonde") and have & {"blond", "blonde"}) or (c in ("gray", "grey") and have & {"gray", "grey"}):
            continue
        if re.search(rf"\b{c}(?:[- ]haired| hair)\b", text.lower()):
            return f"머리색 '{c}' ≠ 고정 요소 '{attr_hair}'"
    return None


def _age_conflict(attr_age: str, text: str) -> str | None:
    a = AGE_RE.search((attr_age or "").lower())
    b = AGE_RE.search(text.lower())
    if a and b and a.group(1) != b.group(1):
        return f"나이대 {b.group(1)}대 ≠ 고정 요소 {a.group(1)}대"
    return None


def _hue_temp(hex_color: str) -> str | None:
    try:
        r, g, b = (int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except (ValueError, AttributeError):
        return None
    h, s_, v = colorsys.rgb_to_hsv(r, g, b)
    if s_ < 0.15:
        return None  # 무채색이면 판단하지 않음
    deg = h * 360
    return "warm" if deg < 70 or deg > 330 else "cool" if 160 <= deg <= 260 else None


def conflicts(st: dict, role: str, op: dict, value) -> list[tuple[int, str]]:
    """이 패치가 상위 우선순위를 덮어쓰면 (레벨, 사유) 목록."""
    sl = st["shotlist"]
    out: list[tuple[int, str]] = []
    t, field = op["target"], op["field"]
    # 1. 인물·장소 고정 자산: 정의된 고정 요소는 바꾸지 않는다
    if t == "element" and field == "attributes":
        kind, name = op["id"].split(":", 1)
        el = next((e for e in sl.get(kind, []) if e["name"] == name), None)
        if el and el.get("attributes") and el["attributes"] != value:
            out.append((1, f"{name}의 고정 요소는 이미 정의됨 — 바꾸려면 override_reason"))
    if t != "shot":
        return out
    shot = next((s for s in sl["shots"] if s["shot_id"] == op["id"]), {})
    merged = {**shot, field: value}
    chars = {c["name"]: c for c in sl.get("characters", [])}
    if field in PROMPT_FIELDS and isinstance(value, str):
        for n in merged.get("characters", []):
            attrs = (chars.get(n) or {}).get("attributes") or {}
            for why in (_hair_conflict(attrs.get("hair", ""), value), _age_conflict(attrs.get("age_body", ""), value)):
                if why:
                    out.append((1, f"{n}: {why}"))
    # 2. 시퀀스 연속성
    setup = _setup(st, merged)
    lock_side = st.get("carry", {}).get("key_light_side", {}).get(setup) or next(
        (s["key_light_side"] for s in sl["shots"] if s.get("key_light_side") and s.get("shot_id") != merged.get("shot_id")
         and _setup(st, s) == setup), None)
    if field == "key_light_side" and lock_side and value != lock_side:
        out.append((2, f"같은 조명 셋업({setup})의 키 라이트는 {lock_side} — {value}로 바꾸려면 override_reason"))
    if field in ("lighting",) + PROMPT_FIELDS and isinstance(value, str):
        side = _side_in_text(value)
        want = merged.get("key_light_side") or lock_side
        if side and want and side != want:
            out.append((2, f"문구의 키 라이트 방향 {side} ≠ 셋업 키 라이트 {want}"))
    prev = _prev_in_scene(sl, merged)
    if prev and "crosses the axis on purpose" not in str(merged.get("blocking", "")).lower():
        if field == "blocking" and isinstance(value, str):
            a, b = _positions(prev.get("blocking", "")), _positions(value)
            swapped = [n for n in a if n in b and a[n] != b[n]]
            if swapped:
                out.append((2, f"앞 컷 {prev['shot_id']}과 좌우 위치가 뒤바뀜({', '.join(swapped)}) — 축을 넘는 의도면 blocking에 'crosses the axis on purpose: 이유'"))
        if field == "exit_screen_dir" and prev.get("exit_screen_dir") and OPPOSITE_DIR.get(prev["exit_screen_dir"]) == value:
            out.append((2, f"앞 컷 {prev['shot_id']} 이동 방향 {prev['exit_screen_dir']}의 반대({value})"))
    # 3. 컬러 스크립트 (경고)
    if field in ("lighting", "image_prompt") and isinstance(value, str):
        cs = next((c for c in sl.get("color_script", []) if c.get("scene") == merged.get("scene")), None)
        temp = _hue_temp((cs or {}).get("hex", ""))
        if temp == "warm" and re.search(COOL, value.lower()) and not re.search(WARM, value.lower()):
            out.append((3, f"씬 {merged.get('scene')} 지배 색이 따뜻함({cs['hex']})인데 차가운 색 어휘"))
        if temp == "cool" and re.search(WARM, value.lower()) and not re.search(COOL, value.lower()):
            out.append((3, f"씬 {merged.get('scene')} 지배 색이 차가움({cs['hex']})인데 따뜻한 색 어휘"))
    return out


def _setup(st: dict, shot: dict) -> str:
    f = st.get("scene_data", {}).get(str(shot.get("scene")), {}).get("scene_facts", {}) or {}
    return f"{f.get('location', '')}|{f.get('time_of_day', '')}"


def _prev_in_scene(sl: dict, shot: dict) -> dict | None:
    same = [s for s in sl["shots"] if s.get("scene") == shot.get("scene")]
    ids = [s["shot_id"] for s in same]
    if shot.get("shot_id") in ids:
        k = ids.index(shot["shot_id"])
        return same[k - 1] if k > 0 else None
    return same[-1] if same else None
