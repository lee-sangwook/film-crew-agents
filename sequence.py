"""시퀀스 검수 — 컷 하나가 아니라 씬 안의 컷 '연결'을 본다. 큐레이션 루프(curate.py)의 마지막 관문.

언제
- 콘티: 씬의 콘티가 모두 통과하면 (영상 크레딧을 쓰기 전에 방향·구성 문제를 잡는다)
- 영상: 씬의 영상(일반·핵심 컷)이 모두 통과하면 — 앞 컷의 끝 프레임과 다음 컷의 시작 프레임을 나란히 본다
- 씬 구성이 바뀌지 않았으면(같은 컷·같은 회차) 다시 보지 않는다

점검 항목
- 화면 방향: 180도 축, 인물의 화면 좌우 위치, 시선 방향(아이라인) 매칭, 이동 방향 연속성 — 샷의 blocking(의도)과 비교
- 컷 연결: 동작 연결(앞 컷 끝 동작 ↔ 다음 컷 시작), 점프컷(같은 크기·비슷한 각도), 카메라 무빙 방향 충돌
- 씬 구성: 설정 컷, 샷 크기 흐름, 대사 장면의 리액션·커버리지, 감정 정점의 클로즈업, 빠진 컷·중복 컷
- 연속성: 조명·색·시간대, 의상·소품·헤어, 컷 길이와 리듬

결과: 16_시퀀스검수.md · media/qc/sequence_<track>_S<씬>.json(캐시). 재생성할 컷은 루프의 검수 파일에 retake 후보로 들어가
Claude가 결정한다. MiniMax를 쓸 수 없으면 NeedsSceneReview → 세션 Claude가 같은 형식의 JSON을 써 둔다.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import curate
import media

ISSUES = ["axis_180", "position_swap", "eyeline", "screen_direction", "action_match", "jump_cut", "shot_size_flow",
          "camera_move_clash", "lighting_color", "costume_prop", "time_of_day", "pacing", "coverage", "other"]
ISSUE_KO = {"axis_180": "180도 축", "position_swap": "좌우 위치 뒤바뀜", "eyeline": "시선 매칭", "screen_direction": "이동 방향",
            "action_match": "동작 연결", "jump_cut": "점프컷", "shot_size_flow": "샷 크기 흐름", "camera_move_clash": "무빙 방향 충돌",
            "lighting_color": "조명·색", "costume_prop": "의상·소품", "time_of_day": "시간대", "pacing": "컷 길이·리듬",
            "coverage": "커버리지", "other": "기타"}

SEQUENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "structure": {"type": "string", "description": "씬 구성 평가 (설정 컷, 샷 크기 흐름, 커버리지·리액션, 감정 정점) 한국어 2~4문장"},
        "missing": {"type": "string", "description": "빠졌거나 중복된 컷 제안 (없으면 빈 문자열)"},
        "cuts": {
            "type": "array",
            "description": "문제가 있는 컷 연결만 (문제없는 연결은 넣지 않음)",
            "items": {
                "type": "object",
                "properties": {
                    "from_shot": {"type": "string"},
                    "to_shot": {"type": "string"},
                    "issue": {"type": "string", "enum": ISSUES},
                    "severity": {"type": "string", "enum": ["low", "medium", "high"]},
                    "detail": {"type": "string", "description": "무엇이 어색한지 (한국어)"},
                    "fix_shot": {"type": "string", "description": "다시 만들 컷의 shot_id (편집으로 해결되면 빈 문자열)"},
                    "prompt_fix": {"type": "string", "description": "다시 만들 때 붙일 영어 문구 (방향은 screen-left/right로 구체적으로)"},
                },
                "required": ["from_shot", "to_shot", "issue", "severity", "detail", "fix_shot", "prompt_fix"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["structure", "missing", "cuts"],
    "additionalProperties": False,
}

CHECKLIST = """점검 항목 (컷 연결을 봅니다 — 컷 하나의 품질은 이미 검수했습니다):
1. 화면 방향: 180도 축을 지키는가, 인물의 화면 좌우 위치가 컷마다 바뀌지 않는가, 마주 보는 인물의 시선이 서로 맞는가(아이라인),
   이동 방향(왼→오 등)이 컷을 넘어 이어지는가. 각 컷의 blocking(의도)과 실제 화면을 비교하고, 'crosses the axis on purpose'는 문제 삼지 않는다.
2. 컷 연결: 앞 컷 끝 동작과 다음 컷 시작 동작이 이어지는가(동작 연결), 같은 크기·비슷한 각도의 컷이 붙어 튀지 않는가(점프컷),
   카메라 무빙 방향이 컷마다 반대로 튀지 않는가.
3. 씬 구성: 씬 첫 컷이 공간을 알려 주는가(설정 컷), 샷 크기가 의도에 맞게 흐르는가, 대사 장면에 듣는 사람(리액션) 컷이 있는가,
   감정 정점에 가까운 샷이 있는가, 빠지거나 중복된 컷이 있는가.
4. 연속성: 조명 방향·색·시간대, 의상·소품·헤어, 컷 길이와 리듬(대사보다 짧거나 지나치게 긴 컷).
재생성이 필요하면 fix_shot에 고칠 컷 하나를 적는다(보통 뒤 컷). 편집(순서·길이)으로 해결되면 fix_shot은 빈 문자열.
high = 관객이 방향을 잃거나 인물이 바뀐 것처럼 보임, medium = 눈에 띄게 어색함, low = 사소함."""


class NeedsSceneReview(RuntimeError):
    """MiniMax를 쓸 수 없어 세션 Claude가 씬 검수 JSON을 써야 한다."""

    def __init__(self, track: str, todo: list[dict]):
        super().__init__(f"{track} 시퀀스 검수 {len(todo)}씬")
        self.track, self.todo = track, todo


def _shotlist(out: Path) -> dict:
    return json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))


def _scene_shots(sl: dict, track: str) -> dict[int, list[dict]]:
    scenes: dict[int, list[dict]] = {}
    for s in sl["shots"]:
        scenes.setdefault(s["scene"], []).append(s)
    return scenes


def _ready(out: Path, st: dict, track: str, shots: list[dict]) -> bool:
    for s in shots:
        if track == "video" and s.get("skip_video"):
            continue
        it = st["items"].get(f"{track}:{s['shot_id']}")
        if not it or it["status"] not in ("pass", "accepted", "escalated"):
            return False
    return True


def _sig(st: dict, track: str, shots: list[dict]) -> str:
    parts = []
    for s in shots:
        it = st["items"].get(f"{track}:{s['shot_id']}", {})
        parts.append(f"{s['shot_id']}:{it.get('attempt', 0)}:{s.get('blocking', '')}")
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]


def _cache(out: Path, track: str, scene: int) -> Path:
    return out / "media" / "qc" / f"sequence_{track}_S{scene}.json"


def _content(out: Path, track: str, scene: int, shots: list[dict]) -> list:
    blocks = [{"type": "text", "text": (
        f"당신은 감독·편집감독·카메라 감독·스크립터로 구성된 시퀀스 검수팀입니다. 씬 {scene}의 컷을 순서대로 봅니다. "
        + ("각 컷의 콘티 이미지입니다 (영상 생성 전)." if track == "images" else
           "각 컷의 시작 프레임과 끝 프레임입니다. 앞 컷 '끝'과 다음 컷 '시작'이 실제로 붙는 지점입니다.")
        + "\n\n" + CHECKLIST)}]
    img_dir = out / "media" / "images"
    for s in shots:
        dl = " / ".join(f"{d['character']}: {d['line']}" for d in s.get("dialogue", []))
        blocks.append({"type": "text", "text": (
            f"[{s['shot_id']}] {s['summary']} · {s['duration_sec']}초 · 감정 {s.get('emotion', '')}\n"
            f"카메라: {s.get('camera', '')}\n화면 방향(의도): {s.get('blocking') or '(적혀 있지 않음)'}\n"
            f"연속성 메모: {s.get('continuity', '')}" + (f"\n대사: {dl}" if dl else "")
            + ("\n(앞 컷 마지막 프레임에서 이어 생성)" if s.get("chain_from_previous") else ""))})
        if track == "images" or s.get("skip_video"):
            f = media._find(img_dir, s["shot_id"])
            if f:
                blocks += [{"type": "text", "text": f"{s['shot_id']} 콘티" + (" (정지 컷)" if track == "video" else "")},
                           media._image_block(f)]
            continue
        frames = media._video_frames(out, s["shot_id"])
        for f in frames:
            if f.stem.endswith(("_a", "_c")):
                blocks += [{"type": "text", "text": f"{s['shot_id']} {'시작' if f.stem.endswith('_a') else '끝'}"},
                           media._image_block(f)]
    return blocks


def run(out: Path, track: str) -> dict[str, dict]:
    """준비된 씬(컷이 모두 통과)을 검수한다. 반환: {shot_id: {"fix": 영어 문구, "issues": [..], "by": ...}} — 재생성 후보."""
    import llm
    sl, st = _shotlist(out), curate.load(out)
    seq_state = st.setdefault("sequence", {}).setdefault(track, {})
    todo, results = [], {}
    for scene, shots in sorted(_scene_shots(sl, track).items()):
        if len(shots) < 2 or not _ready(out, st, track, shots):
            continue
        sig = _sig(st, track, shots)
        if seq_state.get(str(scene)) == sig:
            continue
        cp = _cache(out, track, scene)
        cached = json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else None
        if cached and cached.get("sig") == sig:
            results[scene] = cached
            continue
        try:
            d = llm.structured(_content(out, track, scene, shots), SEQUENCE_SCHEMA, "sequence_first", out, "qc", role="director")
        except llm.NeedsClaude:
            todo.append({"scene": scene, "sig": sig, "shots": [s["shot_id"] for s in shots], "cache": str(cp.relative_to(out))})
            continue
        if not d:
            continue
        # API 모드: MiniMax 1차 결과의 재생성 제안은 Claude가 씬 단위로 확정 (세션 모드는 큐레이션 루프의 결정 단계에서)
        import os
        if d.get("_by") == "minimax" and not os.environ.get("FILMCREW_SESSION") \
                and llm.route("review", "qc", "pd", out) == "claude" \
                and any(c["fix_shot"] and c["severity"] != "low" for c in d["cuts"]):
            dec = llm.decide(d, f"씬 {scene} 시퀀스 검수 1차 결과의 재생성 제안(fix_shot)을 확정한다. 편집으로 해결되거나 사소하면 "
                                "fix_shot을 비우거나 severity를 low로 낮춘다.", SEQUENCE_SCHEMA, "review", out, "qc",
                             extra=_content(out, track, scene, shots)[1:])
            if dec:
                d = dec
        d["sig"] = sig
        if cached:  # 이전 회차에서 나온 문제는 기록으로 남긴다 (고친 연결 추적)
            d["previous"] = cached.get("previous", []) + ([{"sig": cached.get("sig"), "cuts": cached["cuts"]}] if cached["cuts"] else [])
        cp.parent.mkdir(parents=True, exist_ok=True)
        cp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        results[scene] = d
    if todo:
        raise NeedsSceneReview(track, todo)
    cands: dict[str, dict] = {}
    for scene, d in results.items():
        ids = {s["shot_id"] for s in _scene_shots(sl, track)[scene]}
        for c in d["cuts"]:
            n = c["fix_shot"]
            it = st["items"].get(f"{track}:{n}", {})
            if c["severity"] == "low" or n not in ids or it.get("status") in ("accepted", "escalated"):
                continue
            x = cands.setdefault(n, {"fix": [], "issues": [], "by": d.get("_by", "claude")})
            x["issues"].append(f"시퀀스({ISSUE_KO[c['issue']]}, {c['from_shot']}→{c['to_shot']}): {c['detail']}")
            if c["prompt_fix"]:
                x["fix"].append(c["prompt_fix"])
        seq_state[str(scene)] = d["sig"]
    curate.save(out, st)
    if results:
        _report(out)
    return {n: {"fix": " ".join(dict.fromkeys(x["fix"])), "issues": x["issues"], "by": x["by"]} for n, x in cands.items()}


def _report(out: Path) -> None:
    lines = ["# 시퀀스 검수", "", "씬 안의 컷 연결을 봅니다: 화면 방향(180도 축·좌우 위치·시선·이동 방향), 동작 연결, 점프컷, 씬 구성, 연속성.",
             "재생성이 필요한 연결은 큐레이션 루프로 넘어가 Claude가 결정합니다 (low는 기록만).", ""]
    for track, title in (("images", "콘티 (영상 생성 전)"), ("video", "영상 (컷 연결 지점)")):
        files = sorted((out / "media" / "qc").glob(f"sequence_{track}_S*.json"),
                       key=lambda p: int(p.stem.rsplit("S", 1)[1])) if (out / "media" / "qc").exists() else []
        if not files:
            continue
        lines += [f"## {title}", ""]
        for f in files:
            d = json.loads(f.read_text(encoding="utf-8"))
            lines += [f"### 씬 {f.stem.rsplit('S', 1)[1]}", d["structure"]]
            if d.get("missing"):
                lines.append(f"- 빠지거나 중복된 컷: {d['missing']}")
            if d["cuts"]:
                lines += ["", "| 연결 | 항목 | 심각도 | 내용 | 조치 |", "|---|---|---|---|---|"]
                lines += [f"| {c['from_shot']}→{c['to_shot']} | {ISSUE_KO[c['issue']]} | {c['severity']} | {c['detail']} | "
                          f"{'재생성 ' + c['fix_shot'] if c['fix_shot'] else '편집'} |" for c in d["cuts"]]
            else:
                lines.append("- 컷 연결 문제 없음")
            fixed = [c for prev in d.get("previous", []) for c in prev["cuts"] if c["fix_shot"] and c["severity"] != "low"]
            if fixed:
                lines += ["", "이전 회차에서 재생성으로 고친 연결:",
                          *[f"- {c['from_shot']}→{c['to_shot']} {ISSUE_KO[c['issue']]}: {c['detail']} (재생성 {c['fix_shot']})" for c in fixed]]
            lines.append("")
    (out / "16_시퀀스검수.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
