"""6단계(샷 설계) 씬 하위 루프 — 3계층 호출 게이트와 필드 쓰기 권한 (AGENT_DESIGN_PLAN PR 1).

1~5단계 회의는 그대로 두고, 6단계만 '작품 전체 한 번에'에서 '씬마다'로 바꾼다.
회의록 전체를 넘기지 않고 이 씬의 시나리오 조각 + 현재 상태(엘리먼트·앞 씬에서 이어지는 값)만 넘긴다.

씬마다 순서
  1. 작가(코어)        scene_facts(등장인물·장소·시간대·소품 상태·음악 진입·정점 여부) + beats(비트별 대사)
  2. 게이트(코드)      scene_facts와 지금까지의 상태를 비교해 조건부 역할을 깨운다 — 바뀐 것이 없으면 0명
       캐스팅 = 새 인물 · 로케이션 = 새 장소 · 미술 = 새 소품·소품 상태 변화·팔레트 없음
       조명 = 장소·시간대(조명 셋업) 변화 · 음악 = 음악 진입·퇴장 · PD = 첫 씬·마지막 씬·정점 씬(크레딧 배분 tier 의견만)
  3. 조건부 역할       자기 필드만 패치
  4. 카메라 감독(코어) 이 씬의 컷 만들기(beats 연결) + camera·blocking·start/end_frame·프롬프트
  5. 감독(코어)        performance·emotion·techniques
  6. 편집감독(코어)    duration_sec·chain_from_previous
  (코드) 조명 문구·음악 큐·소품 상태는 바뀌지 않았으면 앞 씬 값을 이어 쓴다
모든 씬이 끝나면 잠금 직전(제약 계층): 음향(sfx·목소리) → 생성 기술감독(프롬프트 점검) → 조연출(컷 수·순서·예산) → PD 핵심 결정(그대로).

쓰기 권한: 역할은 `ops`(패치 목록)만 돌려준다. 각 op = {target: shot|element|top|scene, id, field, value(JSON 문자열)}.
OWNERS에 없는 필드·다른 씬의 컷·다른 역할 소유 필드는 거부하고 `rejected`에 사유와 함께 남긴다.

CLI (세션 모드 — 마스터가 서브에이전트를 부르고 결과를 넣는다)
  python scene_loop.py init <폴더>                     04_시나리오.md에서 씬을 읽어 상태 시작
  python scene_loop.py next <폴더>                     다음에 부를 역할과 지시문(JSON) — 끝났으면 {"done": true}
  python scene_loop.py apply <폴더> --role <역할> --ops <ops.json>   패치 적용(권한 검사) 후 다음 단계로
  python scene_loop.py status <폴더>                   진행·호출·거부 현황
  python scene_loop.py lock <폴더>                     06_샷리스트.json으로 저장 (잠금)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

CORE = ["writer", "director", "dop", "editor"]
CONDITIONAL = ["casting", "location", "art", "gaffer", "composer", "pd"]
VETO = ["sound", "techsup", "ad"]  # 잠금 직전 (PR 4에서 거부권 게이트로 확장)

# 필드 → 쓸 수 있는 역할 (코드 스키마 기준 매핑, design/PR0_진단.md)
SHOT_OWNERS: dict[str, set[str]] = {
    # 컷 만들기(shot 생성)는 카메라 감독이 제안 — 생성 시 아래 dop 필드와 함께 shot_id·scene·summary·shot_role·characters·location·props·beats
    "summary": {"dop"}, "shot_role": {"dop"}, "characters": {"dop"}, "location": {"dop"}, "props": {"dop"}, "beats": {"dop"},
    "camera": {"dop"}, "blocking": {"dop"}, "start_frame": {"dop"}, "end_frame": {"dop"}, "continuity": {"dop"},
    "image_prompt": {"dop", "techsup"}, "video_prompt": {"dop", "techsup"},
    "performance": {"director"}, "emotion": {"director"}, "techniques": {"director", "dop"},
    "dialogue": {"writer"},
    "duration_sec": {"editor"}, "chain_from_previous": {"editor"},
    "lighting": {"gaffer"},
    "music_cue": {"composer"},
    "sfx": {"sound"},
    "onscreen_text": {"art"},
    "tier": {"pd"},
    "skip_video": {"ad"}, "order": {"ad"},
    # v0.5.6 컷 목적별 제작 방식 (production.py): hero|dialogue|motion|insert|still|reuse|offscreen
    "production": {"techsup", "pd"},
    "reuse_of": {"editor"},        # 이미 만든 클립의 구간을 다시 쓸 때 원본 shot_id (한 번까지)
    # PR 4 생성 전 거부권 (잠금 직전)
    "split": {"techsup"},          # 복합 동작 컷 나누기: [{summary, video_prompt, duration_sec}, ...] 2~3개
    "usable_window": {"techsup"},  # 생성 클립에서 쓸 구간 [시작초, 끝초] → edit.py in_sec 기본값
    "audio_replace": {"sound"},    # 소리로 대신할 설명 컷: {cover: 리액션 컷 shot_id, offscreen_sfx, reason}
    # PR 3 ShotState (컷 끝 상태 — 다음 컷·다음 씬에는 이것만 넘긴다)
    "exit_screen_dir": {"dop"},    # left_to_right|right_to_left|toward_camera|away|static
    "exit_gaze": {"dop"},          # camera_left|camera_right|camera|down|up|offscreen_left|offscreen_right
    "key_light_side": {"gaffer"},  # left|right|front|back|top (같은 조명 셋업 안에서 고정)
    "prop_state": {"art"},         # {소품 이름: 상태} (기본값은 작가 scene_facts)
}
SHOT_STATE_FIELDS = ("exit_screen_dir", "exit_gaze", "key_light_side", "prop_state", "usable_window")
ELEMENT_OWNERS = {"characters": "casting", "locations": "location", "props": "art"}
ELEMENT_FIELD_OVERRIDE = {("characters", "voice"): "sound"}
TOP_OWNERS = {"style_prompt": {"director"}, "look_bible": {"dop"}, "palette": {"art"}, "color_script": {"art"},
              "negative_prompt": {"art", "techsup"}}
SCENE_OWNERS = {"scene_facts": {"writer"}, "beats": {"writer"}, "scene_bias": {"director"}, "beat_direction": {"director"}}
LEAD_ROLES = CORE + CONDITIONAL + ["sound"]  # 씬을 주도할 수 있는 역할 (PR 2 SceneBias)

# 금지 기본값 (SceneBias.forbidden_defaults의 code) — 코드가 이 씬의 컷에서 찾아 human_review로 넘긴다 (취향 영역이라 막지 않음)
FORBIDDEN_RULES: dict[str, tuple[str, object]] = {
    "wide_exposition": ("상황 설명용 와이드·설정 컷", lambda s: s.get("shot_role") in ("establishing", "insert", "cutaway")
                        and bool(re.search(r"\b(?:extreme )?wide\b|establishing", (s.get("camera") or "").lower()))),
    "reverse_per_line": ("대사마다 리버스 샷", None),  # 씬 단위 검사 (아래)
    "follow_pan": ("인물을 따라가는 팬·트래킹", lambda s: bool(re.search(r"\b(pan|pans|panning|tracking|follow(?:s|ing)?)\b", (s.get("camera", "") + " " + s.get("video_prompt", "")).lower()))),
    "handheld": ("핸드헬드", lambda s: "handheld" in (s.get("camera", "") + s.get("video_prompt", "")).lower()),
    "slow_motion": ("슬로 모션", lambda s: bool(re.search(r"slow[- ]?mo(?:tion)?", (s.get("video_prompt") or "").lower()))),
    "insert_shot": ("인서트 컷", lambda s: s.get("shot_role") == "insert"),
    "close_up": ("클로즈업", lambda s: bool(re.search(r"\b(?:extreme )?close[- ]?up\b", (s.get("camera") or "").lower()))),
    "dutch_angle": ("더치 앵글", lambda s: "dutch" in (s.get("camera") or "").lower()),
    "music": ("음악 큐", lambda s: bool(s.get("music_cue"))),
}

SHOT_DEFAULTS = {"summary": "", "tier": "general", "duration_sec": 6, "characters": [], "location": "", "props": [],
                 "emotion": "", "camera": "", "lighting": "", "continuity": "", "blocking": "", "performance": "",
                 "start_frame": "", "end_frame": "", "shot_role": "main", "onscreen_text": "", "techniques": [],
                 "chain_from_previous": False, "image_prompt": "", "video_prompt": "", "dialogue": [], "sfx": "", "music_cue": ""}

OPS_SCHEMA = {
    "type": "object",
    "properties": {
        "ops": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "enum": ["shot", "element", "top", "scene"]},
                "id": {"type": "string", "description": "shot: shot_id (새 컷이면 새 id) / element: '<characters|locations|props>:<이름>' / top·scene: 빈 문자열"},
                "field": {"type": "string"},
                "value": {"type": "string", "description": "값을 JSON으로 인코딩한 문자열 (문자열 값도 따옴표 포함)"},
                "override_reason": {"type": "string", "description": "인물 고정 요소·시퀀스 연속성(축·광원 방향)을 일부러 깨는 경우의 연출 이유. 아니면 빈 문자열"},
            },
            "required": ["target", "id", "field", "value", "override_reason"], "additionalProperties": False}},
        "note": {"type": "string", "description": "결정 이유 한두 문장 (한국어)"},
    },
    "required": ["ops", "note"], "additionalProperties": False,
}

ROLE_TASK = {
    "writer": "이 씬의 scene_facts와 beats를 쓴다. scene_facts = {characters:[이름], location, time_of_day, props:[{name,state}], "
              "music: none|enter|continue|exit, peak: 감정 정점 씬이면 true}. beats = [{beat_id, intent(한국어 한 줄), dialogue:[{character,line,delivery}]}] "
              "— 대사는 시나리오 원문 그대로. target=scene, field=scene_facts 또는 beats.",
    "casting": "이 씬에 처음 나오는 인물만 엘리먼트로 정의한다(target=element, id='characters:<이름>', field=attributes·summary·outfits). "
               "고정 요소는 구체적으로, 인물끼리 실루엣·헤어·의상 색이 구분되게.",
    "location": "이 씬에 처음 나오는 장소만 정의한다(id='locations:<이름>', field=attributes·summary·variants·floor_plan·reverse_angle). "
                "floor_plan에 방위 기준 배치와 이름 붙인 카메라 위치.",
    "art": "새 소품·소품 상태 변화만 정의하고(id='props:<이름>', field=attributes·summary·states), 작품 팔레트가 없으면 palette·color_script(target=top), "
           "화면 속 글자가 있는 컷은 onscreen_text.",
    "gaffer": "조명 셋업이 바뀐 이 씬의 lighting 문구를 이 씬의 모든 컷에 같은 문장으로 쓴다(셋업 → 키 라이트 광원·방향 → 질 → 색온도 → 대비비 → 보조광 → 분위기). "
              "컷마다 key_light_side(left|right|front|back|top) — 같은 셋업 안에서는 하나로 고정.",
    "composer": "음악이 들어오거나 나가는 이 씬의 컷에 music_cue(큐 이름·진입/퇴장 방식·히트 포인트)를 쓴다.",
    "pd": "이 씬 컷들의 tier(key|general)만 정한다 — 크레딧을 집중할 컷(첫 3초·감정 정점·마지막)만 key, 나머지 general.",
    "dop": "이 씬을 컷으로 나눈다: 새 컷마다 shot_id(S<씬>_<번호 2자리>), summary, shot_role(establishing|main|reaction|insert|cutaway), beats(이 컷이 다루는 beat_id 목록), "
           "characters, location, props, camera(샷 크기·렌즈·앵글·무빙 하나), blocking(화면 좌우 위치·시선·이동 방향·축), start_frame, end_frame, "
           "image_prompt(S1 정적 구도), video_prompt(S2 단일 동작+1축 무빙, 끝 0.5초 정지), 컷 끝 상태 exit_screen_dir(left_to_right|right_to_left|toward_camera|away|static)·"
           "exit_gaze(camera_left|camera_right|camera|down|up|offscreen_left|offscreen_right). 씬 첫 컷은 설정 컷. 대사 씬에는 reaction·insert 컷 하나 이상. "
           "앞 컷의 끝 상태(좌우 위치·이동 방향)를 이어 받는다 — 축을 일부러 넘으면 blocking에 'crosses the axis on purpose: 이유'.",
    "director": "작가의 비트를 보고 이 씬의 주도 편향과 비트별 디렉션을 정한다(컷은 아직 없다 — 카메라 감독이 이 결정을 보고 컷을 나눈다). "
                "(1) target=scene, field=scene_bias = {lead_voice: 이 씬을 주도할 역할 키(writer|director|dop|editor|casting|location|art|gaffer|composer|pd|sound), "
                "subordinate_rule: 나머지가 지킬 한 문장(예: '카메라는 인물을 따라 패닝하지 않고 문틈 고정 프레임을 유지한다'), "
                "forbidden_defaults: [{code, note}] — 이 씬에서 쓰지 않을 무난한 기본값 (code: " + ", ".join("{}={}".format(k, v[0]) for k, v in FORBIDDEN_RULES.items()) + ")}. "
                "무난한 커버리지로 수렴하지 않게 씬마다 하나를 앞세운다. "
                "(2) field=beat_direction = [{beat_id, performance(시작 상태 → 행동 동사 → 끝 상태, 미세 표정), emotion(한국어 한 단어), techniques(ST·ED 코드)}] "
                "— 비트를 맡은 컷에 그대로 들어간다. 첫 씬이면 style_prompt(target=top)도.",
    "editor": "이 씬 컷마다 duration_sec(대사·동작보다 1~2초 길게)와 chain_from_previous(같은 동작이 그대로 이어지는 컷만 true)를 쓴다.",
    "sound": "모든 컷의 sfx와 인물 목소리(id='characters:<이름>', field=voice)를 쓴다. 생성 전 거부권: 상황을 '설명'만 하는 컷 중 "
             "화면 밖 소리 + 같은 씬의 리액션 컷으로 대신할 수 있는 컷에 audio_replace = {cover: 리액션 컷 shot_id, offscreen_sfx: 들려줄 소리(영어), reason}. "
             "핵심 컷(tier key)·씬의 유일한 컷은 빼지 않는다. 확실할 때만.",
    "techsup": "생성 전 거부권: 아래 '복합 동작 후보' 컷마다 (a) split = [{summary, video_prompt(단일 동작+1축 무빙), duration_sec}, …] 2~3개로 나누거나 "
               "(b) video_prompt를 동작 하나로 고친다. 둘 다 못 하면 그대로 두면 잠금 때 정지 화면으로 돌려 크레딧을 쓰지 않는다. "
               "모든 컷에 usable_window = [시작초, 끝초](생성 클립에서 쓸 구간 — 모델의 첫 프레임 흔들림·끝 정지를 고려) 기본값을 쓴다. 다른 컷의 프롬프트는 모델 문법상 꼭 필요할 때만.",
    "ad": "컷 수·순서·예산을 점검한다. 고칠 것만: order(컷 순서 정수), skip_video(정지 화면으로 충분한 컷 true).",
}


def enabled() -> bool:
    """media_config.json meeting.scene_loop (기본 true). false면 6단계를 예전처럼 작품 전체 한 번에."""
    cfg = json.loads((Path(__file__).parent / "media_config.json").read_text(encoding="utf-8"))
    return cfg.get("meeting", {}).get("scene_loop", True)


# ---------------------------------------------------------------- 씬 읽기
SCENE_HEADS = (
    # 'S#3.' / '## S#3 거실' (기본 형식)
    re.compile(r"^\s*(?:#+\s*)?S#\s*(\d+)\.?\s*(.*)$", re.M),
    # v0.5.6 시리즈 형식 '## 1-1 장소' / '### 3-2.' / '## EP1-S2' (화-씬). 이 형식을 못 읽어 씬 루프를 건너뛴 일이 있었다
    re.compile(r"^\s*#{1,4}\s*(?:EP\.?\s*)?(\d+)\s*[-–]\s*(?:S#?\s*)?(\d+)\b\.?\s*(.*)$", re.M | re.I),
    # '## 씬 3' / '## Scene 3' / '## 장면 3'
    re.compile(r"^\s*#{1,4}\s*(?:씬|장면|scene)\s*(\d+)\b\.?\s*(.*)$", re.M | re.I),
)


def parse_scenes(out: Path) -> list[dict]:
    """04_시나리오.md의 씬 머리로 씬을 나눈다 ('S#번호.', '## 화-씬', '## 씬 n'). 없으면 시나리오 전체를 한 씬으로.
    화-씬 형식은 씬 번호를 1부터 차례로 다시 매기고 원래 표기는 label, 화 번호는 episode에 남긴다 (scene은 정수여야 한다)."""
    src = out / "04_시나리오.md"
    text = src.read_text(encoding="utf-8") if src.exists() else ""
    for k, rx in enumerate(SCENE_HEADS):
        marks = list(rx.finditer(text))
        if marks:
            break
    else:
        return [{"scene": 1, "header": "S#1", "text": text[:12000]}]
    scenes = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.start():end].strip()[:12000]
        if k == 1:
            scenes.append({"scene": i + 1, "label": f"{int(m.group(1))}-{int(m.group(2))}", "episode": int(m.group(1)),
                           "header": m.group(0).strip(), "text": body})
        else:
            scenes.append({"scene": int(m.group(1)), "header": m.group(0).strip(), "text": body})
    return scenes


# ---------------------------------------------------------------- 상태
def state_path(out: Path) -> Path:
    return out / "media" / "scene_loop" / "state.json"


def load(out: Path) -> dict:
    return json.loads(state_path(out).read_text(encoding="utf-8"))


def save(out: Path, st: dict) -> None:
    p = state_path(out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def init(out: Path) -> dict:
    scenes = parse_scenes(out)
    st = {"created": datetime.now().isoformat(timespec="seconds"), "scenes": scenes, "i": 0, "queue": [], "phase": "scenes",
          "shotlist": {"style_prompt": "", "negative_prompt": "", "palette": [], "color_script": [], "look_bible": {},
                       "characters": [], "locations": [], "props": [], "shots": []},
          "scene_data": {}, "seen": {"characters": [], "locations": [], "props": {}, "setup": None, "music_on": False},
          "carry": {"lighting": {}, "music_cue": ""}, "calls": [], "rejected": [], "conditional_by_scene": {}}
    st["queue"] = ["writer"]
    save(out, st)
    return st


def cur_scene(st: dict) -> dict | None:
    return st["scenes"][st["i"]] if st["phase"] == "scenes" and st["i"] < len(st["scenes"]) else None


def scene_shots(st: dict, scene: int) -> list[dict]:
    return [s for s in st["shotlist"]["shots"] if s.get("scene") == scene]


# ---------------------------------------------------------------- 게이트
def gate(st: dict, scene: dict) -> list[str]:
    """scene_facts와 지금까지의 상태를 비교해 깨울 조건부 역할 (바뀐 것이 없으면 빈 목록)."""
    f = st["scene_data"].get(str(scene["scene"]), {}).get("scene_facts", {}) or {}
    seen = st["seen"]
    roles = []
    if any(c not in seen["characters"] for c in f.get("characters", [])):
        roles.append("casting")
    if f.get("location") and f["location"] not in seen["locations"]:
        roles.append("location")
    props = {p["name"]: p.get("state", "") for p in f.get("props", []) if isinstance(p, dict) and p.get("name")}
    if not st["shotlist"]["palette"] or any(n not in seen["props"] or seen["props"][n] != s for n, s in props.items()):
        roles.append("art")
    setup = f"{f.get('location', '')}|{f.get('time_of_day', '')}"
    if setup != seen["setup"]:
        roles.append("gaffer")
    music = f.get("music", "none")
    if music in ("enter", "exit") or (music == "continue" and not seen["music_on"]) or (music == "none" and seen["music_on"]):
        roles.append("composer")
    first, last = st["i"] == 0, st["i"] == len(st["scenes"]) - 1
    if first or last or f.get("peak"):
        roles.append("pd")
    return [r for r in CONDITIONAL if r in roles]


def _remember(st: dict, scene: dict) -> None:
    f = st["scene_data"].get(str(scene["scene"]), {}).get("scene_facts", {}) or {}
    seen = st["seen"]
    for c in f.get("characters", []):
        if c not in seen["characters"]:
            seen["characters"].append(c)
    if f.get("location") and f["location"] not in seen["locations"]:
        seen["locations"].append(f["location"])
    for p in f.get("props", []):
        if isinstance(p, dict) and p.get("name"):
            seen["props"][p["name"]] = p.get("state", "")
    seen["setup"] = f"{f.get('location', '')}|{f.get('time_of_day', '')}"
    music = f.get("music", "none")
    seen["music_on"] = music in ("enter", "continue")


def _carry(st: dict, scene: dict, called: list[str]) -> None:
    """조건부 역할을 부르지 않은 값은 앞 씬에서 이어 쓴다 (조명 셋업이 같으면 같은 문구, 음악이 이어지면 같은 큐)."""
    f = st["scene_data"].get(str(scene["scene"]), {}).get("scene_facts", {}) or {}
    setup = f"{f.get('location', '')}|{f.get('time_of_day', '')}"
    shots = scene_shots(st, scene["scene"])
    if "gaffer" in called:
        lit = next((s["lighting"] for s in shots if s.get("lighting")), "")
        if lit:
            st["carry"]["lighting"][setup] = lit
    for s in shots:
        if not s.get("lighting") and st["carry"]["lighting"].get(setup):
            s["lighting"] = st["carry"]["lighting"][setup]
    keys = st["carry"].setdefault("key_light_side", {})
    side = next((s["key_light_side"] for s in shots if s.get("key_light_side")), "")
    if side and setup not in keys:
        keys[setup] = side
    for s in shots:
        if not s.get("key_light_side") and keys.get(setup):
            s["key_light_side"] = keys[setup]
    states = {p["name"]: p.get("state", "") for p in f.get("props", []) if isinstance(p, dict) and p.get("name")}
    for s in shots:  # 소품 상태 기본값 = 작가의 scene_facts (미술이 컷별로 다르게 쓴 값은 그대로)
        if states and not s.get("prop_state"):
            s["prop_state"] = {n: v for n, v in states.items() if not s.get("props") or n in s["props"]} or dict(states)
    if "composer" in called:
        cue = next((s["music_cue"] for s in shots if s.get("music_cue")), "")
        st["carry"]["music_cue"] = cue if f.get("music") != "exit" else ""
    elif f.get("music") == "continue" and st["carry"]["music_cue"]:
        for s in shots:
            s["music_cue"] = s.get("music_cue") or st["carry"]["music_cue"]


# ---------------------------------------------------------------- 패치·권한
def _owner_ok(role: str, op: dict, st: dict, scene: dict | None) -> str:
    t, field = op["target"], op["field"]
    if t == "shot":
        if field not in SHOT_OWNERS:
            return f"알 수 없는 컷 필드 '{field}'"
        if role not in SHOT_OWNERS[field]:
            return f"'{field}'는 {'/'.join(sorted(SHOT_OWNERS[field]))} 소유"
        shot = next((s for s in st["shotlist"]["shots"] if s["shot_id"] == op["id"]), None)
        if shot is None and role != "dop":
            return f"없는 컷 '{op['id']}' (컷 만들기는 카메라 감독)"
        if scene is not None and shot is not None and shot.get("scene") != scene["scene"]:
            return f"다른 씬의 컷 '{op['id']}' (지금은 씬 {scene['scene']})"
        return ""
    if t == "element":
        kind = op["id"].split(":", 1)[0]
        if kind not in ELEMENT_OWNERS:
            return f"알 수 없는 엘리먼트 종류 '{kind}'"
        owner = ELEMENT_FIELD_OVERRIDE.get((kind, field), ELEMENT_OWNERS[kind])
        return "" if role == owner else f"{kind}.{field}는 {owner} 소유"
    if t == "top":
        if field not in TOP_OWNERS:
            return f"알 수 없는 최상위 필드 '{field}'"
        return "" if role in TOP_OWNERS[field] else f"'{field}'는 {'/'.join(sorted(TOP_OWNERS[field]))} 소유"
    if t == "scene":
        return "" if role in SCENE_OWNERS.get(field, set()) else f"씬 필드 '{field}'는 작가 소유"
    return f"알 수 없는 대상 '{t}'"


def apply_ops(st: dict, role: str, ops: list[dict]) -> tuple[int, list[dict]]:
    """권한을 검사해 적용한다. (적용 수, 거부 목록)"""
    scene = cur_scene(st)
    applied, rejected = 0, []
    for op in ops:
        why = _owner_ok(role, op, st, scene)
        value = None
        if not why:
            try:
                value = json.loads(op["value"])
            except (json.JSONDecodeError, TypeError):
                why = "value가 JSON이 아님"
        if not why and op["target"] == "scene" and op["field"] == "scene_bias":
            if not isinstance(value, dict) or value.get("lead_voice") not in LEAD_ROLES:
                why = f"scene_bias.lead_voice는 {', '.join(LEAD_ROLES)} 중 하나"
            elif not isinstance(value.get("forbidden_defaults", []), list):
                why = "forbidden_defaults는 목록"
        if not why:  # 우선순위 락 (PR 3): 1 인물 고정·2 시퀀스 연속성은 거부, 3 컬러 스크립트는 경고
            import priority
            reason = (op.get("override_reason") or "").strip()
            for level, msg in priority.conflicts(st, role, op, value):
                tag = f"우선순위 {level}({priority.LEVEL[level]}): {msg}"
                if level in priority.BLOCK_LEVELS and not reason:
                    why = tag
                    break
                (st.setdefault("overrides", []) if level in priority.BLOCK_LEVELS else st.setdefault("warnings", [])).append(
                    {"role": role, "scene": scene["scene"] if scene else None, "op": op, "msg": tag, "override_reason": reason})
        if why:
            rejected.append({"role": role, "scene": scene["scene"] if scene else None, "op": op, "reason": why})
            continue
        t, field = op["target"], op["field"]
        sl = st["shotlist"]
        if t == "shot":
            shot = next((s for s in sl["shots"] if s["shot_id"] == op["id"]), None)
            if shot is None:
                shot = {"shot_id": op["id"], "scene": scene["scene"] if scene else 0}
                sl["shots"].append(shot)
            shot[field] = value
        elif t == "element":
            kind, name = op["id"].split(":", 1)
            el = next((e for e in sl[kind] if e["name"] == name), None)
            if el is None:
                el = {"name": name}
                sl[kind].append(el)
            el[field] = value
        elif t == "top":
            sl[field] = value
        elif t == "scene":
            st["scene_data"].setdefault(str(scene["scene"]), {})[field] = value
        applied += 1
    st["rejected"] += rejected
    return applied, rejected


def _fill_dialogue(st: dict, scene: dict) -> None:
    """작가의 beats 대사를 그 beat를 맡은 첫 컷에 넣는다 (dialogue는 작가 소유 — 코드가 옮길 뿐)."""
    beats = {b.get("beat_id"): b for b in st["scene_data"].get(str(scene["scene"]), {}).get("beats", []) or []}
    used = set()
    for s in scene_shots(st, scene["scene"]):
        if s.get("dialogue"):
            continue
        lines = []
        for bid in s.get("beats", []):
            if bid in beats and bid not in used:
                lines += beats[bid].get("dialogue", [])
                used.add(bid)
        s["dialogue"] = lines


# ---------------------------------------------------------------- 진행
def next_step(st: dict) -> dict:
    """다음에 부를 역할. {"done": True}면 잠글 차례."""
    if st["phase"] == "scenes":
        scene = cur_scene(st)
        r = st["queue"][0]
        return {"role": r, "scene": scene["scene"], "kind": "lead" if r in VETO else _kind(r), "lead": is_lead(st, r)}
    if st["phase"] == "veto" and st["queue"]:
        return {"role": st["queue"][0], "scene": None, "kind": "veto"}
    return {"done": True}


def _kind(role: str) -> str:
    return "core" if role in CORE else "conditional" if role in CONDITIONAL else "veto"


def lead_of(st: dict, scene: dict) -> str:
    b = st["scene_data"].get(str(scene["scene"]), {}).get("scene_bias") or {}
    return b.get("lead_voice") if b.get("lead_voice") in LEAD_ROLES else "director"


def is_lead(st: dict, role: str) -> bool:
    """이 씬의 주도 역할인가. 주도 편향이 아직 없으면(작가·감독 차례) 모두 주도로 본다."""
    scene = cur_scene(st)
    if scene is None or not (st["scene_data"].get(str(scene["scene"]), {}).get("scene_bias")):
        return True
    return lead_of(st, scene) == role


def _fill_direction(st: dict, scene: dict) -> None:
    """감독의 비트별 디렉션을 그 비트를 맡은 컷에 넣는다 (performance·emotion·techniques는 감독 소유 — 코드가 옮길 뿐, 이미 쓴 값은 그대로)."""
    bd = {b.get("beat_id"): b for b in st["scene_data"].get(str(scene["scene"]), {}).get("beat_direction", []) or []}
    for s in scene_shots(st, scene["scene"]):
        b = next((bd[x] for x in s.get("beats", []) if x in bd), None)
        if not b:
            continue
        for f in ("performance", "emotion"):
            if not s.get(f) and b.get(f):
                s[f] = b[f]
        if b.get("techniques"):
            s["techniques"] = list(dict.fromkeys((s.get("techniques") or []) + list(b["techniques"])))


def check_forbidden(st: dict, scene: dict) -> list[str]:
    """SceneBias.forbidden_defaults에 걸린 컷을 찾아 human_review로 넘긴다 (취향 영역 — 생성은 막지 않음)."""
    b = st["scene_data"].get(str(scene["scene"]), {}).get("scene_bias") or {}
    shots = scene_shots(st, scene["scene"])
    hits = []
    for fd in b.get("forbidden_defaults") or []:
        code = fd.get("code") if isinstance(fd, dict) else str(fd)
        label, test = FORBIDDEN_RULES.get(code, (None, None))
        if label is None:
            continue
        if code == "reverse_per_line":
            rev = [s for s in shots if "reverse" in (s.get("camera") or "").lower() and s.get("dialogue")]
            bad = rev if len(rev) >= 2 else []
        else:
            bad = [s for s in shots if test(s)]
        for s in bad:
            msg = f"금지 기본값 '{label}'({code}) — 주도 {b.get('lead_voice')}: {b.get('subordinate_rule', '')}"
            s["human_review"] = "; ".join(x for x in (s.get("human_review", ""), msg) if x)
            hits.append(s["shot_id"])
            st.setdefault("bias_flags", []).append({"scene": scene["scene"], "shot_id": s["shot_id"], "code": code, "msg": msg})
    return hits


def advance(st: dict, role: str) -> None:
    """방금 끝난 역할 다음 순서를 큐에 정한다."""
    st["queue"].pop(0)
    if st["phase"] == "scenes":
        scene = cur_scene(st)
        if role == "writer":
            st["queue"] = ["director"]  # 감독이 주도 편향을 먼저 정하고, 컷은 그 뒤에
        elif role == "director":
            cond = gate(st, scene)
            lead = lead_of(st, scene)
            if lead in CONDITIONAL and lead not in cond:
                cond.append(lead)  # 주도 역할은 이 씬에서 반드시 한 번 말한다
            cond = [r for r in CONDITIONAL if r in cond]
            st["conditional_by_scene"][str(scene["scene"])] = cond
            # 인물·장소 정의는 컷 만들기 전, 소품·조명·음악·크레딧 배분은 컷이 생긴 뒤 (컷 필드에 써야 하므로)
            before = [r for r in ("casting", "location") if r in cond]
            after = [r for r in ("art", "gaffer", "composer", "pd") if r in cond] + (["sound"] if lead == "sound" else [])
            st["queue"] = before + ["dop"] + after + ["editor"]
        if not st["queue"]:  # 씬 끝
            _fill_dialogue(st, scene)
            _fill_direction(st, scene)
            check_forbidden(st, scene)
            _carry(st, scene, st["conditional_by_scene"].get(str(scene["scene"]), []))
            _remember(st, scene)
            st["i"] += 1
            if st["i"] < len(st["scenes"]):
                st["queue"] = ["writer"]
            else:
                st["phase"], st["queue"] = "veto", list(VETO)
                st["gate"] = {"flagged": compound_flags(st["shotlist"]["shots"])}  # 생성 기술감독에게 보여 줄 복합 동작 후보
    elif st["phase"] == "veto" and not st["queue"]:
        st["phase"] = "locked_ready"


def prompt_for(out: Path, st: dict, role: str) -> str:
    """역할에게 줄 지시문 — 회의록 전체가 아니라 이 씬의 시나리오 조각과 현재 상태만."""
    from roles import ROLES
    scene = cur_scene(st)
    sl = st["shotlist"]
    els = {k: [e["name"] for e in sl[k]] for k in ("characters", "locations", "props")}
    parts = [f"[6단계 샷 설계 — {ROLES[role]['name']}] {ROLE_TASK[role]}",
             "출력: OPS_SCHEMA의 JSON(ops 목록 + note). 자기 소유 필드만 쓴다 — 다른 필드는 거부된다. "
             "인물 고정 요소·키 라이트 방향·좌우 위치·이동 방향을 일부러 깨면 그 op의 override_reason에 연출 이유를 쓴다(없으면 거부).",
             f"이미 정의된 엘리먼트: {json.dumps(els, ensure_ascii=False)}",
             "작품 결정·바이블은 `00_결정사항.md`, `06_비주얼사운드_바이블.md`(있으면)와 00_ 가이드 문서를 참고한다."]
    if scene:
        parts.append(f"## 이번 씬 {scene['header']}\n{scene['text']}")
        sd = st["scene_data"].get(str(scene["scene"]), {})
        if sd:
            parts.append("## 이 씬의 사실·비트·디렉션\n" + json.dumps({k: v for k, v in sd.items() if k != "scene_bias"}, ensure_ascii=False))
        bias = sd.get("scene_bias")
        if bias:
            lead = lead_of(st, scene)
            parts.insert(1, "## 씬 주도 편향 (SceneBias)\n" + json.dumps(bias, ensure_ascii=False) + "\n" + (
                f"당신이 이 씬의 주도({ROLES[lead]['name']})다. 이 씬을 당신의 관점으로 과감하게 끌고 간다." if role == lead else
                f"주도는 {ROLES[lead]['name']}다. 당신은 비주도: 새 연출안을 덧붙이지 말고 subordinate_rule 안에서 자기 필드만 채운다. "
                "forbidden_defaults를 쓰지 않는다. 주도 의도와 부딪히는 점은 note에만 적는다."))
        shots = scene_shots(st, scene["scene"])
        if shots:
            parts.append("## 이 씬의 컷 (현재 상태)\n" + json.dumps(shots, ensure_ascii=False))
        prev = scene_shots(st, st["scenes"][st["i"] - 1]["scene"]) if st["i"] > 0 else []
        if prev:  # 앞 씬은 회의록·컷 전체가 아니라 마지막 컷의 끝 상태(ShotState)만
            parts.append("## 앞 컷 끝 상태 (ShotState)\n" + json.dumps(shot_state(prev[-1]), ensure_ascii=False))
    else:
        parts.append("## 전체 컷 (잠금 직전)\n" + json.dumps(sl["shots"], ensure_ascii=False))
        if role == "techsup":
            fl = st.get("gate", {}).get("flagged", {})
            parts.append("## 복합 동작 후보 (cine.compound_action)\n" + (json.dumps(fl, ensure_ascii=False) if fl else "없음"))
    return "\n\n".join(parts)


def shot_state(s: dict) -> dict:
    """컷 경계 상태 — 다음 컷에 넘기는 유일한 값 (AGENT_DESIGN_PLAN 데이터 계약 2)."""
    return {"shot_id": s.get("shot_id"), **{k: s.get(k) for k in SHOT_STATE_FIELDS if s.get(k) not in (None, "", {}, [])}}


def record_call(st: dict, role: str, prompt: str, out_text: str, applied: int, rejected: int,
                in_total: int | None = None, latency: float | None = None) -> None:
    """호출 기록 (PR 5 지표 3의 원자료). in_total = 시스템·맥락·역할 프로필까지 실제로 보낸 글자 수, latency = 실제 호출 시간(초, 모의면 없음)."""
    scene = cur_scene(st)
    st["calls"].append({"role": role, "kind": ("lead" if role in VETO else _kind(role)) if st["phase"] == "scenes" else "veto",
                        "scene": scene["scene"] if scene else None, "in_chars": in_total or len(prompt), "out_chars": len(out_text),
                        "applied": applied, "rejected": rejected, "latency_sec": round(latency, 2) if latency is not None else None})


# ---------------------------------------------------------------- 생성 전 거부권 게이트 (PR 4)
def compound_flags(shots: list[dict]) -> dict[str, list[str]]:
    import cine
    return {s["shot_id"]: w for s in shots if not s.get("skip_video") and (w := cine.compound_action(s))}


def apply_gates(sl: dict, log: list[str]) -> dict:
    """잠금 직전: ① 음향의 소리 대체(설명 컷 빼기) ② 생성 기술감독의 컷 나누기 ③ 남은 복합 동작은 정지 화면으로 막기 ④ usable_window 기본값.
    반환: 건수. log에는 사람이 읽을 기록."""
    import edit
    n = {"audio_replaced": 0, "audio_refused": 0, "split": 0, "blocked": 0}
    shots = sl["shots"]
    by_id = {s["shot_id"]: s for s in shots}
    # ① 소리 대체 — 핵심 컷·씬의 마지막 남은 컷·리액션 컷이 없으면 거절
    for s in list(shots):
        ar = s.pop("audio_replace", None)
        if not ar:
            continue
        cover = by_id.get((ar or {}).get("cover", ""))
        same = [x for x in shots if x["scene"] == s["scene"]]
        why = ("핵심 컷" if s.get("tier") == "key" else "씬에 남는 컷 없음" if len(same) <= 1 else
               "대신할 리액션 컷 없음" if not cover or cover is s or cover["scene"] != s["scene"] else "")
        if why:
            n["audio_refused"] += 1
            log.append(f"소리 대체 거절 {s['shot_id']}: {why}")
            continue
        cover["duration_sec"] = int(cover.get("duration_sec", 0)) + int(s.get("duration_sec", 0))
        cover["dialogue"] = (cover.get("dialogue") or []) + (s.get("dialogue") or [])  # 대사는 화면 밖 목소리로 리액션 컷 위에
        cover["sfx"] = "; ".join(x for x in (cover.get("sfx", ""), f"offscreen: {ar.get('offscreen_sfx', '')}") if x)
        shots.remove(s)
        n["audio_replaced"] += 1
        log.append(f"소리 대체 {s['shot_id']} → {cover['shot_id']} 위에 화면 밖 소리 '{ar.get('offscreen_sfx', '')}' ({ar.get('reason', '')})")
    # ② 컷 나누기 — 앞 조각이 대사·첫 구도를 갖고, 뒤 조각은 앞 조각 끝에서 이어 생성
    out = []
    for s in shots:
        parts = s.pop("split", None)
        if not parts or len(parts) < 2:
            out.append(s)
            continue
        for k, part in enumerate(parts[:3]):
            p = dict(s)
            p["shot_id"] = f"{s['shot_id']}{'abc'[k]}"
            p["video_prompt"] = part.get("video_prompt", s.get("video_prompt", ""))
            p["summary"] = part.get("summary") or f"{s.get('summary', '')} ({k + 1}/{len(parts[:3])})"
            p["duration_sec"] = int(part.get("duration_sec") or max(2, int(s.get("duration_sec", 6)) // len(parts[:3])))
            p["dialogue"] = s.get("dialogue", []) if k == 0 else []
            p["chain_from_previous"] = s.get("chain_from_previous", False) if k == 0 else True
            p.pop("usable_window", None)
            out.append(p)
        n["split"] += 1
        log.append(f"컷 나누기 {s['shot_id']} → " + ", ".join(x["shot_id"] for x in out[-len(parts[:3]):]))
    sl["shots"] = out
    # ③ 남은 복합 동작 — 생성하지 않고 콘티 정지 화면으로 (크레딧 차단). 사람이 고치면 다시 잠근다.
    for s, why in ((x, compound_flags([x]).get(x["shot_id"])) for x in sl["shots"]):
        if why:
            s["skip_video"] = True
            s["gate_block"] = "; ".join(why)
            n["blocked"] += 1
            log.append(f"생성 차단 {s['shot_id']}: {'; '.join(why)} → 정지 화면 (고친 뒤 skip_video를 지우고 다시 잠금)")
    # ④ usable_window 기본값 (생성 기술감독이 안 썼으면): 첫 프레임 흔들림만 잘라 냄 — edit.py in_sec 기본값
    for s in sl["shots"]:
        if not s.get("usable_window"):
            s["usable_window"] = [edit.ED["trim_head_sec"], float(s.get("duration_sec", 6))]
    return n


def write_gate_doc(out: Path, st: dict) -> None:
    g = st.get("gate", {})
    lines = ["# 생성 전 게이트 (6단계 잠금 직전)", "",
             "음향(소리 대체)·생성 기술감독(복합 동작 나누기)·코드(남은 복합 동작 차단)가 크레딧을 쓰기 전에 고친 내용입니다.", "",
             f"- 복합 동작 후보 {len(g.get('flagged', {}))}컷 · 나눔 {g.get('split', 0)} · 고침 {g.get('fixed', 0)} · 정지 화면으로 차단 {g.get('blocked', 0)}",
             f"- 소리로 대체해 뺀 설명 컷 {g.get('audio_replaced', 0)} · 대체 거절 {g.get('audio_refused', 0)}", ""]
    lines += [f"- {x}" for x in g.get("log", [])] or ["- 고친 것 없음"]
    flags = st.get("bias_flags", [])
    lines += ["", "## 씬 주도 편향 — 사람 확인(human_review)", "금지 기본값에 걸린 컷입니다. 취향 영역이라 생성을 막지 않고 표시만 합니다.", ""]
    lines += [f"- {f['shot_id']}: {f['msg']}" for f in flags] or ["- 없음"]
    (out / "06_생성전게이트.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def lock(out: Path, st: dict) -> dict:
    """06_샷리스트.json으로 저장. 생성 전 게이트 적용 → 빠진 필드는 기본값 → 컷 순서는 order(조연출) → 씬 → 생성 순."""
    sl = json.loads(json.dumps(st["shotlist"]))
    g = st.setdefault("gate", {})
    flagged = g.get("flagged", {})
    log: list[str] = []
    cnt = apply_gates(sl, log)
    ids = {s["shot_id"]: s for s in sl["shots"]}
    g.update(cnt, log=log, fixed=sum(1 for sid in flagged if sid in ids and not ids[sid].get("gate_block")))
    meta = {sc["scene"]: sc for sc in st["scenes"]}
    for i, s in enumerate(sl["shots"]):
        for k, v in SHOT_DEFAULTS.items():
            s.setdefault(k, v)
        s.setdefault("order", i)
        sc = meta.get(s.get("scene"), {})
        if sc.get("episode") is not None:  # 화-씬 시나리오: 원래 표기와 화 번호 (production.py가 화별 정지 컷 비율을 본다)
            s.setdefault("episode", sc["episode"])
            s.setdefault("scene_label", sc["label"])
    sl["shots"].sort(key=lambda s: (s["order"], s["scene"]))
    for s in sl["shots"]:
        s.pop("order", None)
    (out / "06_샷리스트.json").write_text(json.dumps(sl, ensure_ascii=False, indent=2), encoding="utf-8")
    write_gate_doc(out, st)
    st["phase"] = "locked"
    save(out, st)
    return sl


def status(st: dict) -> str:
    from collections import Counter
    c = Counter(x["kind"] for x in st["calls"])
    lines = [f"씬 {min(st['i'] + 1, len(st['scenes']))}/{len(st['scenes'])} · 단계 {st['phase']} · 호출 {len(st['calls'])} "
             f"(코어 {c.get('core', 0)} · 조건부 {c.get('conditional', 0)} · 잠금 직전 {c.get('veto', 0)}) · 컷 {len(st['shotlist']['shots'])} · 거부 {len(st['rejected'])}",
             "씬별 조건부 호출: " + ", ".join(f"S{k}={v or '없음'}" for k, v in st["conditional_by_scene"].items())]
    for r in st["rejected"][-5:]:
        lines.append(f"  거부: {r['role']} {r['op']['target']}:{r['op']['id']}.{r['op']['field']} — {r['reason']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- 모의 응답 (dry-run·측정·테스트)
def mock_ops(st: dict, role: str) -> list[dict]:
    """대본의 씬 머리에서 그럴듯한 패치를 만든다 — 실제 LLM 없이 흐름·호출 수를 재기 위한 것."""
    j = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731
    scene = cur_scene(st)
    ops: list[dict] = []
    if scene is None:
        shots = st["shotlist"]["shots"]
        if role == "sound":
            ops += [{"target": "shot", "id": s["shot_id"], "field": "sfx", "value": j("rain on window")} for s in shots]
            for s in shots:  # 시나리오의 [설명] 컷 → 같은 씬 리액션 컷 위의 화면 밖 소리로
                cover = next((x for x in shots if x["scene"] == s["scene"] and x.get("shot_role") == "reaction"), None)
                if "설명" in s.get("summary", "") and cover:
                    ops.append({"target": "shot", "id": s["shot_id"], "field": "audio_replace",
                                "value": j({"cover": cover["shot_id"], "offscreen_sfx": "muffled phone voice through the door", "reason": "통화 내용을 소리로"})})
        if role == "techsup":
            for sid in st.get("gate", {}).get("flagged", {}):
                ops.append({"target": "shot", "id": sid, "field": "split", "value": j([
                    {"summary": "전화기를 든다", "video_prompt": "she picks up the phone, locked-off", "duration_sec": 3},
                    {"summary": "문을 본다", "video_prompt": "she glances at the door, slow push-in", "duration_sec": 3}])})
            ops += [{"target": "shot", "id": s["shot_id"], "field": "usable_window", "value": j([0.4, s.get("duration_sec", 5)])}
                    for s in shots if s["shot_id"] not in st.get("gate", {}).get("flagged", {})]
        return ops
    n = scene["scene"]
    hdr = scene["header"]
    m = re.search(r"S#\s*\d+\.?\s*([^-–]+)\s*[-–]\s*(.+)$", hdr)
    loc, tod = (m.group(1).strip(), m.group(2).strip()) if m else ("장소", "밤")
    chars = re.findall(r"^([가-힣A-Za-z]{1,8})\s*:", scene["text"], re.M) or ["인물"]
    chars = list(dict.fromkeys(chars))
    facts = st["scene_data"].get(str(n), {}).get("scene_facts", {})
    if role == "writer":
        music = "enter" if n == 1 else "continue"
        props = re.findall(r"\[소품:([^\]=]+)=([^\]]+)\]", scene["text"])
        ops += [{"target": "scene", "id": "", "field": "scene_facts", "value": j({
            "characters": chars, "location": loc, "time_of_day": tod, "music": music, "peak": "정점" in scene["text"],
            "props": [{"name": a.strip(), "state": b.strip()} for a, b in props]})},
            {"target": "scene", "id": "", "field": "beats", "value": j([{"beat_id": "b1", "intent": "상황 제시", "dialogue": []},
                                                                         {"beat_id": "b2", "intent": "반응", "dialogue": [
                                                                             {"character": chars[0], "line": "…", "delivery": "낮게"}]}])}]
    elif role == "casting":
        ops += [{"target": "element", "id": f"characters:{c}", "field": "attributes", "value": j({"face": "oval"})}
                for c in facts.get("characters", []) if c not in st["seen"]["characters"]]
    elif role == "location":
        ops.append({"target": "element", "id": f"locations:{facts.get('location')}", "field": "attributes", "value": j({"structure": "narrow hallway"})})
    elif role == "art":
        if not st["shotlist"]["palette"]:
            ops.append({"target": "top", "id": "", "field": "palette", "value": j([{"name": "sodium amber", "hex": "#D98E3A", "use": "밤"}])})
        for p in facts.get("props", []):
            ops.append({"target": "element", "id": f"props:{p['name']}", "field": "states", "value": j([{"id": p["state"], "scenes": [n], "condition": p["state"]}])})
    elif role == "dop":
        if "[설명]" in scene["text"]:  # 상황을 보여 주기만 하는 인서트 (음향의 소리 대체 후보)
            sid = f"S{n:02d}_03"
            for f, v in (("summary", "설명 인서트: 통화 화면"), ("shot_role", "insert"), ("beats", []), ("camera", "insert, 50mm lens, locked-off"),
                         ("video_prompt", "phone screen glows, locked-off"), ("image_prompt", "phone on table")):
                ops.append({"target": "shot", "id": sid, "field": f, "value": j(v)})
        for k in (1, 2):
            sid = f"S{n:02d}_{k:02d}"
            for f, v in (("summary", "설정" if k == 1 else "반응"), ("shot_role", "establishing" if k == 1 else "reaction"),
                         ("beats", [f"b{k}"]), ("characters", facts.get("characters", [])), ("location", facts.get("location", "")),
                         ("camera", "wide, 35mm lens, eye level, locked-off" if k == 1 else "close-up, 85mm lens, slow push-in"),
                         ("blocking", "MINA screen-left facing right"), ("end_frame", "holds on face"),
                         ("exit_screen_dir", "static"), ("exit_gaze", "camera_right"),
                         ("image_prompt", "hallway at night"),
                         ("video_prompt", "slow dolly in as she picks up the phone and glances at the door" if (k == 2 and "[복합]" in scene["text"])
                          else "she turns her head, slow push-in, holds still for the final 0.5 seconds")):
                ops.append({"target": "shot", "id": sid, "field": f, "value": j(v)})
    elif role == "gaffer":
        ops += [{"target": "shot", "id": s["shot_id"], "field": f, "value": j(v)} for s in scene_shots(st, n)
                for f, v in (("lighting", f"{tod} practical key from left, warm 3200K"), ("key_light_side", "left"))]
    elif role == "composer":
        sh = scene_shots(st, n)
        if sh:
            ops.append({"target": "shot", "id": sh[0]["shot_id"], "field": "music_cue", "value": j("theme A — 페이드 인")})
    elif role == "pd":
        sh = scene_shots(st, n)
        ops += [{"target": "shot", "id": s["shot_id"], "field": "tier", "value": j("key" if i == len(sh) - 1 else "general")} for i, s in enumerate(sh)]
    elif role == "director":
        sound_led = "[소리주도]" in scene["text"]
        ops.append({"target": "scene", "id": "", "field": "scene_bias", "value": j({
            "lead_voice": "sound" if sound_led else "director",
            "subordinate_rule": "카메라는 문틈 고정 프레임을 유지하고 소리가 이야기를 끈다" if sound_led else "감정의 거리를 유지한다",
            "forbidden_defaults": [{"code": "wide_exposition", "note": "설명용 와이드 금지"}, {"code": "follow_pan", "note": ""}] if sound_led else []})})
        ops.append({"target": "scene", "id": "", "field": "beat_direction", "value": j([
            {"beat_id": "b1", "performance": "starts still, turns toward the door, ends listening", "emotion": "긴장", "techniques": []},
            {"beat_id": "b2", "performance": "holds breath, eyes drop, ends frozen", "emotion": "불안", "techniques": []}])})
        if n == 1:
            ops.append({"target": "top", "id": "", "field": "style_prompt", "value": j("muted amber night, 35mm film grain")})
    elif role == "editor":
        ops += [{"target": "shot", "id": s["shot_id"], "field": "duration_sec", "value": j(5)} for s in scene_shots(st, n)]
    return ops


def run_mock(out: Path) -> dict:
    """모의 응답으로 루프를 끝까지 돈다 (측정·테스트용)."""
    st = init(out)
    while not next_step(st).get("done"):
        role = next_step(st)["role"]
        prompt = prompt_for(out, st, role)
        ops = mock_ops(st, role)
        a, r = apply_ops(st, role, ops)
        record_call(st, role, prompt, json.dumps(ops, ensure_ascii=False), a, len(r))
        advance(st, role)
    lock(out, st)
    return st


def main() -> None:
    ap = argparse.ArgumentParser(description="6단계 씬 하위 루프 (3계층 호출 게이트·쓰기 권한)")
    ap.add_argument("cmd", choices=["init", "next", "apply", "status", "lock", "mock"])
    ap.add_argument("out")
    ap.add_argument("--role")
    ap.add_argument("--ops", help="ops JSON 파일 ({ops:[...], note} 또는 [...])")
    a = ap.parse_args()
    out = Path(a.out)
    if a.cmd == "init":
        st = init(out)
        print(f"씬 {len(st['scenes'])}개로 시작 → {state_path(out)}")
    elif a.cmd == "mock":
        print(status(run_mock(out)))
    else:
        st = load(out)
        if a.cmd == "next":
            step = next_step(st)
            if not step.get("done"):
                step["prompt"] = prompt_for(out, st, step["role"])
            print(json.dumps(step, ensure_ascii=False, indent=1))
        elif a.cmd == "apply":
            step = next_step(st)
            if step.get("done") or step["role"] != a.role:
                sys.exit(f"지금 차례는 {step.get('role', '잠금')}입니다 (받은 역할: {a.role})")
            raw = json.loads(Path(a.ops).read_text(encoding="utf-8"))
            ops = raw["ops"] if isinstance(raw, dict) else raw
            prompt = prompt_for(out, st, a.role)
            n, rej = apply_ops(st, a.role, ops)
            record_call(st, a.role, prompt, json.dumps(raw, ensure_ascii=False), n, len(rej))
            advance(st, a.role)
            save(out, st)
            print(f"적용 {n} · 거부 {len(rej)}" + "".join(f"\n  거부: {r['op']['field']} — {r['reason']}" for r in rej))
        elif a.cmd == "status":
            print(status(st))
        elif a.cmd == "lock":
            sl = lock(out, st)
            print(f"잠금: 컷 {len(sl['shots'])}개 → {out / '06_샷리스트.json'}")


if __name__ == "__main__":
    main()
