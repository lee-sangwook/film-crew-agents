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
}
ELEMENT_OWNERS = {"characters": "casting", "locations": "location", "props": "art"}
ELEMENT_FIELD_OVERRIDE = {("characters", "voice"): "sound"}
TOP_OWNERS = {"style_prompt": {"director"}, "look_bible": {"dop"}, "palette": {"art"}, "color_script": {"art"},
              "negative_prompt": {"art", "techsup"}}
SCENE_OWNERS = {"scene_facts": {"writer"}, "beats": {"writer"}}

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
            },
            "required": ["target", "id", "field", "value"], "additionalProperties": False}},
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
    "gaffer": "조명 셋업이 바뀐 이 씬의 lighting 문구를 이 씬의 모든 컷에 같은 문장으로 쓴다(셋업 → 키 라이트 광원·방향 → 질 → 색온도 → 대비비 → 보조광 → 분위기).",
    "composer": "음악이 들어오거나 나가는 이 씬의 컷에 music_cue(큐 이름·진입/퇴장 방식·히트 포인트)를 쓴다.",
    "pd": "이 씬 컷들의 tier(key|general)만 정한다 — 크레딧을 집중할 컷(첫 3초·감정 정점·마지막)만 key, 나머지 general.",
    "dop": "이 씬을 컷으로 나눈다: 새 컷마다 shot_id(S<씬>_<번호 2자리>), summary, shot_role(establishing|main|reaction|insert|cutaway), beats(이 컷이 다루는 beat_id 목록), "
           "characters, location, props, camera(샷 크기·렌즈·앵글·무빙 하나), blocking(화면 좌우 위치·시선·이동 방향·축), start_frame, end_frame, "
           "image_prompt(S1 정적 구도), video_prompt(S2 단일 동작+1축 무빙, 끝 0.5초 정지). 씬 첫 컷은 설정 컷. 대사 씬에는 reaction·insert 컷 하나 이상.",
    "director": "이 씬 컷마다 performance(시작 상태 → 행동 동사 → 끝 상태, 미세 표정)와 emotion(한국어 한 단어), techniques(ST·ED 코드)를 쓴다. 첫 씬이면 style_prompt(target=top)도.",
    "editor": "이 씬 컷마다 duration_sec(대사·동작보다 1~2초 길게)와 chain_from_previous(같은 동작이 그대로 이어지는 컷만 true)를 쓴다.",
    "sound": "모든 컷의 sfx와 인물 목소리(id='characters:<이름>', field=voice)를 쓴다.",
    "techsup": "모든 컷의 image_prompt·video_prompt를 모델 문법으로 점검해 고칠 것만 고친다(복합 동작은 PR 4에서 분할 게이트로).",
    "ad": "컷 수·순서·예산을 점검한다. 고칠 것만: order(컷 순서 정수), skip_video(정지 화면으로 충분한 컷 true).",
}


def enabled() -> bool:
    """media_config.json meeting.scene_loop (기본 true). false면 6단계를 예전처럼 작품 전체 한 번에."""
    cfg = json.loads((Path(__file__).parent / "media_config.json").read_text(encoding="utf-8"))
    return cfg.get("meeting", {}).get("scene_loop", True)


# ---------------------------------------------------------------- 씬 읽기
def parse_scenes(out: Path) -> list[dict]:
    """04_시나리오.md의 'S#번호.' 머리로 씬을 나눈다. 없으면 시나리오 전체를 한 씬으로."""
    src = out / "04_시나리오.md"
    text = src.read_text(encoding="utf-8") if src.exists() else ""
    marks = list(re.finditer(r"^\s*(?:#+\s*)?S#\s*(\d+)\.?\s*(.*)$", text, re.M))
    if not marks:
        return [{"scene": 1, "header": "S#1", "text": text[:12000]}]
    scenes = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        scenes.append({"scene": int(m.group(1)), "header": m.group(0).strip(), "text": text[m.start():end].strip()[:12000]})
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
        if not why:
            try:
                value = json.loads(op["value"])
            except (json.JSONDecodeError, TypeError):
                why = "value가 JSON이 아님"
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
        return {"role": st["queue"][0], "scene": scene["scene"], "kind": _kind(st["queue"][0])}
    if st["phase"] == "veto" and st["queue"]:
        return {"role": st["queue"][0], "scene": None, "kind": "veto"}
    return {"done": True}


def _kind(role: str) -> str:
    return "core" if role in CORE else "conditional" if role in CONDITIONAL else "veto"


def advance(st: dict, role: str) -> None:
    """방금 끝난 역할 다음 순서를 큐에 정한다."""
    st["queue"].pop(0)
    if st["phase"] == "scenes":
        scene = cur_scene(st)
        if role == "writer":
            cond = gate(st, scene)
            st["conditional_by_scene"][str(scene["scene"])] = cond
            # 인물·장소 정의는 컷 만들기 전, 소품·조명·음악·크레딧 배분은 컷이 생긴 뒤 (컷 필드에 써야 하므로)
            before = [r for r in ("casting", "location") if r in cond]
            after = [r for r in ("art", "gaffer", "composer", "pd") if r in cond]
            st["queue"] = before + ["dop"] + after + ["director", "editor"]
        if not st["queue"]:  # 씬 끝
            _fill_dialogue(st, scene)
            _carry(st, scene, st["conditional_by_scene"].get(str(scene["scene"]), []))
            _remember(st, scene)
            st["i"] += 1
            if st["i"] < len(st["scenes"]):
                st["queue"] = ["writer"]
            else:
                st["phase"], st["queue"] = "veto", list(VETO)
    elif st["phase"] == "veto" and not st["queue"]:
        st["phase"] = "locked_ready"


def prompt_for(out: Path, st: dict, role: str) -> str:
    """역할에게 줄 지시문 — 회의록 전체가 아니라 이 씬의 시나리오 조각과 현재 상태만."""
    from roles import ROLES
    scene = cur_scene(st)
    sl = st["shotlist"]
    els = {k: [e["name"] for e in sl[k]] for k in ("characters", "locations", "props")}
    parts = [f"[6단계 샷 설계 — {ROLES[role]['name']}] {ROLE_TASK[role]}",
             "출력: OPS_SCHEMA의 JSON(ops 목록 + note). 자기 소유 필드만 쓴다 — 다른 필드는 거부된다.",
             f"이미 정의된 엘리먼트: {json.dumps(els, ensure_ascii=False)}",
             "작품 결정·바이블은 `00_결정사항.md`, `06_비주얼사운드_바이블.md`(있으면)와 00_ 가이드 문서를 참고한다."]
    if scene:
        parts.append(f"## 이번 씬 {scene['header']}\n{scene['text']}")
        sd = st["scene_data"].get(str(scene["scene"]), {})
        if sd:
            parts.append("## 이 씬의 사실·비트\n" + json.dumps(sd, ensure_ascii=False))
        shots = scene_shots(st, scene["scene"])
        if shots:
            parts.append("## 이 씬의 컷 (현재 상태)\n" + json.dumps(shots, ensure_ascii=False))
        prev = scene_shots(st, st["scenes"][st["i"] - 1]["scene"]) if st["i"] > 0 else []
        if prev:  # 앞 씬은 마지막 컷만 (PR 3에서 ShotState 종료값으로 구조화)
            p = prev[-1]
            parts.append("## 앞 씬 마지막 컷\n" + json.dumps({k: p.get(k) for k in ("shot_id", "blocking", "end_frame", "lighting", "props")},
                                                        ensure_ascii=False))
    else:
        parts.append("## 전체 컷 (잠금 직전)\n" + json.dumps(sl["shots"], ensure_ascii=False))
    return "\n\n".join(parts)


def record_call(st: dict, role: str, prompt: str, out_text: str, applied: int, rejected: int) -> None:
    scene = cur_scene(st)
    st["calls"].append({"role": role, "kind": _kind(role) if st["phase"] == "scenes" else "veto",
                        "scene": scene["scene"] if scene else None, "in_chars": len(prompt), "out_chars": len(out_text),
                        "applied": applied, "rejected": rejected})


def lock(out: Path, st: dict) -> dict:
    """06_샷리스트.json으로 저장. 빠진 필드는 기본값, 컷 순서는 order(조연출) → 씬 → 생성 순."""
    sl = json.loads(json.dumps(st["shotlist"]))
    for i, s in enumerate(sl["shots"]):
        for k, v in SHOT_DEFAULTS.items():
            s.setdefault(k, v)
        s.setdefault("order", i)
    sl["shots"].sort(key=lambda s: (s["order"], s["scene"]))
    for s in sl["shots"]:
        s.pop("order", None)
    (out / "06_샷리스트.json").write_text(json.dumps(sl, ensure_ascii=False, indent=2), encoding="utf-8")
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
        if role == "sound":
            ops += [{"target": "shot", "id": s["shot_id"], "field": "sfx", "value": j("rain on window")} for s in st["shotlist"]["shots"]]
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
        for k in (1, 2):
            sid = f"S{n:02d}_{k:02d}"
            for f, v in (("summary", "설정" if k == 1 else "반응"), ("shot_role", "establishing" if k == 1 else "reaction"),
                         ("beats", [f"b{k}"]), ("characters", facts.get("characters", [])), ("location", facts.get("location", "")),
                         ("camera", "wide, 35mm lens, eye level, locked-off" if k == 1 else "close-up, 85mm lens, slow push-in"),
                         ("blocking", "screen-left facing right"), ("end_frame", "holds on face"),
                         ("image_prompt", "hallway at night"), ("video_prompt", "she turns her head, slow push-in, holds still for the final 0.5 seconds")):
                ops.append({"target": "shot", "id": sid, "field": f, "value": j(v)})
    elif role == "gaffer":
        ops += [{"target": "shot", "id": s["shot_id"], "field": "lighting", "value": j(f"{tod} practical key from left, warm 3200K")} for s in scene_shots(st, n)]
    elif role == "composer":
        sh = scene_shots(st, n)
        if sh:
            ops.append({"target": "shot", "id": sh[0]["shot_id"], "field": "music_cue", "value": j("theme A — 페이드 인")})
    elif role == "pd":
        sh = scene_shots(st, n)
        ops += [{"target": "shot", "id": s["shot_id"], "field": "tier", "value": j("key" if i == len(sh) - 1 else "general")} for i, s in enumerate(sh)]
    elif role == "director":
        ops += [{"target": "shot", "id": s["shot_id"], "field": f, "value": j(v)} for s in scene_shots(st, n)
                for f, v in (("performance", "starts still, turns toward the door, ends listening"), ("emotion", "긴장"))]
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
