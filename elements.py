"""엘리먼트(캐릭터·장소·소품) 정의의 단일 기준.

엘리먼트마다
- attributes: 작품 내내 변하지 않는 고정 요소 (영어로 작성 → 프롬프트에 그대로 들어감)
- variants:   씬 구간에 따라 바뀌는 요소 (캐릭터 = 의상, 장소 = 시간대·날씨, 소품 = 상태)
를 따로 정의한다. 고정 요소는 모든 컷에 똑같이 붙고, 변형 요소는 그 컷의 씬 번호에 맞는 것만 붙는다.

이 파일 하나가 샷 리스트 스키마(crew.py), 프롬프트 조립·기준 이미지·일관성 체크(media.py)에 함께 쓰인다.
"""

from __future__ import annotations

# kind → 고정 요소 (키, 한국어 이름, 작성 가이드)
SPEC: dict[str, dict] = {
    "character": {
        "ko": "인물",
        "list_key": "characters",
        "prefix": "sheet",
        "attributes": [
            ("age_body", "나이·체형", "age, height, build, posture (e.g. 'man in his early 70s, short and slightly hunched, thin')"),
            ("face", "얼굴", "face shape, eyes, nose, mouth, wrinkles, facial hair (e.g. 'long oval face, deep-set narrow eyes, prominent nose')"),
            ("hair", "헤어", "length, colour, texture, style (e.g. 'short cropped silver-grey hair, receding hairline')"),
            ("skin", "피부", "skin tone and texture (e.g. 'tanned weathered skin with age spots')"),
            ("distinctive", "고유 특징", "1-2 features that never change: scar, glasses, mole, jewellery (e.g. 'thin gold-rimmed glasses, small scar on left eyebrow')"),
        ],
        "variants_key": "outfits",
        "variant_label": "의상",
        "variant_fields": [
            ("description", "의상 묘사", "full outfit, colours, materials, condition (e.g. 'faded navy cardigan over white shirt, grey slacks, worn brown loafers')"),
        ],
    },
    "location": {
        "ko": "장소",
        "list_key": "locations",
        "prefix": "loc",
        "attributes": [
            ("structure", "공간 구조", "layout, size, height, positions of doors/windows (e.g. 'narrow alley, phone booth on the right corner, shop shutters on the left')"),
            ("materials", "재질·마감", "surfaces and their condition (e.g. 'cracked asphalt, rusted red steel booth frame, scratched plexiglass')"),
            ("landmarks", "랜드마크", "distinctive fixed objects that identify the place (e.g. 'faded payphone sign, convex traffic mirror, tangled overhead wires')"),
            ("palette", "색감", "dominant colours (e.g. 'faded red, concrete grey, sodium orange')"),
            ("era", "시대감", "period and wear (e.g. 'contemporary Seoul, 1990s fixtures left behind')"),
        ],
        "variants_key": "variants",
        "variant_label": "시간대·날씨",
        "variant_fields": [
            ("time_of_day", "시간대", "e.g. 'dusk'"),
            ("weather", "날씨", "e.g. 'light drizzle, wet ground'"),
            ("lighting", "조명", "e.g. 'warm sodium streetlight from the right, cool blue ambient sky'"),
        ],
    },
    "prop": {
        "ko": "소품",
        "list_key": "props",
        "prefix": "prop",
        "attributes": [
            ("shape_size", "형태·크기", "shape and real-world size (e.g. 'palm-sized rounded rectangle coin purse')"),
            ("color", "색", "exact colours (e.g. 'dark chestnut brown with brass clasp')"),
            ("material", "재질", "e.g. 'soft cracked leather, brass kiss-lock clasp'"),
            ("details", "디테일", "identifying marks (e.g. 'initials K.S. embossed in the corner')"),
        ],
        "variants_key": "states",
        "variant_label": "상태",
        "variant_fields": [
            ("condition", "상태 묘사", "how it looks at this point of the story (e.g. 'clasp broken, held shut with red thread')"),
        ],
    },
}

KINDS = list(SPEC)


# ---------------------------------------------------------------- 스키마 (구조화 출력용)
def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


def element_schema(kind: str) -> dict:
    spec = SPEC[kind]
    attr_props = {k: {"type": "string", "description": f"{ko} (영어): {hint}"} for k, ko, hint in spec["attributes"]}
    var_props = {
        "id": {"type": "string", "description": "짧은 영문 식별자 (예: casual, rain_night, broken)"},
        "scenes": {"type": "array", "items": {"type": "integer"}, "description": "이 변형이 적용되는 씬 번호들"},
        **{k: {"type": "string", "description": f"{ko} (영어): {hint}"} for k, ko, hint in spec["variant_fields"]},
    }
    props = {
        "name": {"type": "string", "description": "시나리오에서 쓰는 한국어 이름 (샷에서 이 이름으로 참조)"},
        "summary": {"type": "string", "description": "이 엘리먼트가 이야기에서 갖는 의미 한 줄 (한국어)"},
        "attributes": _obj(attr_props, list(attr_props)),
        spec["variants_key"]: {"type": "array", "items": _obj(var_props, list(var_props)),
                               "description": f"씬 구간별 {spec['variant_label']}. 최소 1개."},
    }
    if kind == "character":
        props["voice"] = {"type": "string", "description": "목소리 설정 (한국어): 나이, 음색, 속도, 말버릇"}
    if kind == "location":  # v0.4.0 로케이션 디렉터: 평면도·카메라 위치(180도 축의 근거)와 역방향 기준 이미지
        props["floor_plan"] = {"type": "string", "description": (
            "평면도 (영어): 위에서 본 배치를 방위로 — 문·창·랜드마크가 어느 벽(north/south/east/west)에 있는지, "
            "인물이 주로 서는 자리, 이름 붙인 카메라 위치(예: 'A: south wall facing north (main), B: north side facing south (reverse)')")}
        props["reverse_angle"] = {"type": "boolean", "description": (
            "숏/리버스 숏(마주 보는 대화 등)이 있어 반대 방향 기준 이미지가 필요하면 true — 리버스 컷의 배경이 일치하도록")}
    return {"type": "array", "items": _obj(props, list(props))}


# ---------------------------------------------------------------- 조회·조립
def elements_of(shotlist: dict, kind: str) -> list[dict]:
    return shotlist.get(SPEC[kind]["list_key"], [])


def variant_for(el: dict, kind: str, scene: int | None, shot: dict | None = None) -> dict | None:
    """그 씬의 변형. v0.5.12 컷의 "outfits"({엘리먼트 이름: 변형 id})가 있으면 씬 규칙보다 먼저 따른다
    (예: 19금 AI판 컷만 bare_torso 시트를 쓰고, 같은 씬의 15+ 컷은 씬 의상 그대로)."""
    variants = el.get(SPEC[kind]["variants_key"], [])
    if not variants:
        return None
    want = ((shot or {}).get("outfits") or {}).get(el.get("name"))
    if want:
        for v in variants:
            if v.get("id") == want:
                return v
    if scene is not None:
        for v in variants:
            if scene in v.get("scenes", []):
                return v
    return variants[0]


def fixed_text(el: dict, kind: str) -> str:
    """고정 요소를 한 문장으로. 예전 형식(visual_prompt 한 줄)도 지원."""
    attrs = el.get("attributes")
    if not attrs:
        return el.get("visual_prompt", "")
    return ", ".join(attrs[k] for k, _, _ in SPEC[kind]["attributes"] if attrs.get(k))


def variant_text(v: dict | None, kind: str) -> str:
    if not v:
        return ""
    return ", ".join(v[k] for k, _, _ in SPEC[kind]["variant_fields"] if v.get(k))


def describe(el: dict, kind: str, scene: int | None = None, shot: dict | None = None) -> str:
    """프롬프트에 들어갈 완성 묘사 = 고정 요소 + 그 씬의 변형 요소."""
    v = variant_for(el, kind, scene, shot)
    parts = [fixed_text(el, kind)]
    vt = variant_text(v, kind)
    if vt:
        parts.append({"character": "wearing ", "location": "", "prop": "condition: "}[kind] + vt)
    return ", ".join(p for p in parts if p)


def ref_name(kind: str, el: dict, variant: dict | None = None) -> str:
    """기준 이미지 파일 이름. 변형이 여러 개면 변형마다 따로 만든다 (sheet_노인__casual)."""
    base = f"{SPEC[kind]['prefix']}_{el['name']}"
    variants = el.get(SPEC[kind]["variants_key"], [])
    if variant is not None and len(variants) > 1:
        return f"{base}__{variant['id']}"
    return base


def references(shotlist: dict) -> list[tuple[str, str, dict, dict | None]]:
    """만들어야 할 기준 이미지 목록: (이름, kind, 엘리먼트, 변형)."""
    out = []
    for kind in KINDS:
        for el in elements_of(shotlist, kind):
            variants = el.get(SPEC[kind]["variants_key"], []) or [None]
            for v in variants:
                out.append((ref_name(kind, el, v), kind, el, v))
    # v0.4.0 리버스 앵글 기준 이미지 (로케이션 디렉터가 reverse_angle=true로 정한 장소)
    for el in elements_of(shotlist, "location"):
        if el.get("reverse_angle"):
            out.append((f"{SPEC['location']['prefix']}_{el['name']}__reverse", "location", el,
                        {"id": "reverse", "scenes": [], "_extra": True, "_reverse": True}))
    # v0.4.0 표정 시트 (casting.py expressions로 지정한 인물만 — 크레딧 추가). 변형과 짝이 없어 콘티 참조·일관성 비교에는 쓰지 않는다
    chars = {c["name"]: c for c in elements_of(shotlist, "character")}
    for n in shotlist.get("expression_sheets", []):
        if n in chars:
            out.append((f"expr_{n}", "character", chars[n], {"id": "expressions", "scenes": [], "_extra": True, "_expression": True}))
    return out


def shot_uses(shot: dict, kind: str, name: str) -> bool:
    if kind == "location":
        return shot.get("location") == name
    return name in shot.get(SPEC[kind]["list_key"], [])


def check_attributes(kind: str) -> list[str]:
    """일관성 체크에서 채점할 속성 (한국어 이름)."""
    spec = SPEC[kind]
    return [ko for _, ko, _ in spec["attributes"]] + [spec["variant_label"]]


# ---------------------------------------------------------------- 엘리먼트 북 (사람이 보는 문서)
def element_book(shotlist: dict) -> str:
    lines = ["# 엘리먼트 북", "",
             "고정 요소는 모든 컷에 똑같이, 변형 요소는 해당 씬에만 적용됩니다. 생성 프롬프트는 이 내용으로 자동 조립됩니다.", ""]
    for kind in KINDS:
        spec = SPEC[kind]
        els = elements_of(shotlist, kind)
        if not els:
            continue
        lines += [f"## {spec['ko']}", ""]
        for el in els:
            shots = [s["shot_id"] for s in shotlist.get("shots", []) if shot_uses(s, kind, el["name"])]
            lines += [f"### {el['name']}", el.get("summary", ""), ""]
            if kind == "character" and el.get("voice"):
                lines += [f"- 목소리: {el['voice']}"]
            if kind == "location" and el.get("floor_plan"):
                lines += [f"- 평면도·카메라 위치: {el['floor_plan']}"] + (["- 리버스 앵글 기준 이미지: 만듦"] if el.get("reverse_angle") else [])
            lines += [f"- 등장 컷 ({len(shots)}): {', '.join(shots) if shots else '없음'}", "",
                      "| 고정 요소 | 내용 |", "|---|---|"]
            attrs = el.get("attributes") or {}
            for k, ko, _ in spec["attributes"]:
                lines.append(f"| {ko} | {attrs.get(k, '')} |")
            if not attrs and el.get("visual_prompt"):
                lines.append(f"| 묘사 | {el['visual_prompt']} |")
            variants = el.get(spec["variants_key"], [])
            if variants:
                head = ["변형", "씬"] + [ko for _, ko, _ in spec["variant_fields"]] + ["기준 이미지"]
                lines += ["", f"**{spec['variant_label']}**", "", "| " + " | ".join(head) + " |",
                          "|" + "---|" * len(head)]
                for v in variants:
                    cells = [v["id"], ", ".join(map(str, v.get("scenes", [])))] + \
                            [v.get(k, "") for k, _, _ in spec["variant_fields"]] + [ref_name(kind, el, v)]
                    lines.append("| " + " | ".join(cells) + " |")
            lines.append("")
    return "\n".join(lines)
