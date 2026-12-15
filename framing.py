"""심도·보케와 전경 프레임(Shooting Through) (v0.5.13).

샷 리스트에 두 가지를 더한다.
- look_bible.depth: 렌즈별 심도 문구 {"85mm": ..., "50mm": ..., "35mm": ..., "wide": ...}와
  look_bible.bokeh: 톤(REF 코드)별 보케 문구 {"REF01": ..., "default": ...}.
  S1 키프레임 프롬프트에 `Depth: …`로 붙는다. 컷의 "dof" 필드가 있으면 그것이 우선("deep"·"wide"·"35mm"·"50mm"·"85mm" 또는 영어 문장).
- 컷의 "fg": 전경 프레임 {"element": 전경 요소(영어), "move": "frame"|"in"|"out", "side": "left"|"right"|"bottom",
  "join": "cut"|"dissolve"(move=in일 때 앞 컷에서 들어오는 방식), "reason": 판단 이유}.
  · frame: 컷 안에서 전경 흐림 너머로 본다(관찰·거리감). 카메라는 그대로.
  · out:   시퀀스 마지막 컷. 카메라가 옆으로 흘러 흐린 전경이 화면을 덮으며 끝난다(다음 씬으로 넘기는 커튼).
  · in:    시퀀스 첫 컷. 흐린 전경이 화면을 덮은 채 시작해 카메라가 옆으로 빠지며 인물이 드러난다.
  look_bible.foreground: 장소별로 전경에 쓸 수 있는 요소 목록 {장소: [영어 요소, …]} — 그 공간에 실제로 있는 것만.

  python framing.py candidates <폴더>             씬 경계마다 앞뒤 씬 정보·판단 신호 → media/edit/fg_candidates.md (PD 판단 자료)
  python framing.py apply      <폴더> <결정.json> PD 결정을 샷 리스트 fg 필드에 반영(백업 media/edit/)
  python framing.py check      <폴더>             fg·dof 규칙 검사(화당 개수, 카메라 축 충돌, 장소 요소 목록)
  python framing.py variety    <폴더> [--episode N]  컷 변화 점검(같은 크기 연속·점프컷·클로즈업 없는 씬·연출 구성 종류) → media/edit/variety.md

PD 결정 파일 형식: {"boundaries": [{"boundary": "1-1>1-2", "use": "none"|"out"|"in"|"both",
  "element_out": "...", "element_in": "...", "side_out": "left", "side_in": "right", "join": "cut"|"dissolve", "reason": "..."}],
  "shots": [{"shot_id": "E04_4_03", "element": "...", "side": "left", "reason": "..."}],   (shots = 컷 안 관찰용 frame)
  "convert": [shot_id…], "video_action": {shot_id: 영어 동작}, "still_frame": [shot_id…]}   (in/out이 걸린 정지 컷 처리)
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

MOVES = ("frame", "in", "out")
SIDES = {"left": "left third", "right": "right third", "bottom": "lower third"}
LENS_RE = re.compile(r"\b(24|28|35|50|85)\s*mm\b", re.I)
REF_RE = re.compile(r"\bREF0\d\b")
CAMERA_MOVE_RE = re.compile(r"\b(push[- ]in|pull[- ]?(out|back)|dolly|tilt|pan|track(ing)?|slide|crane|orbit|arc)\b", re.I)
PER_EPISODE_MAX = 3  # 화당 전환용(in/out 경계) 최대 — 너무 자주 쓰면 장치가 아니라 버릇이 된다


# ---------------------------------------------------------------- 프롬프트 문구
def lens_of(shot: dict) -> str | None:
    m = LENS_RE.search(shot.get("camera", "") or "")
    return f"{m.group(1)}mm" if m else None


def depth_line(sl: dict, shot: dict) -> str:
    """S1 키프레임용 심도·보케 문구. look_bible.depth가 없으면 빈 문자열(예전 작품은 그대로)."""
    lb = sl.get("look_bible") or {}
    depth = lb.get("depth") or {}
    if not depth:
        return ""
    want = (shot.get("dof") or "").strip()
    cam = (shot.get("camera") or "").lower()
    if want and want not in depth and want != "deep":
        base = want  # 컷 고유 문장
    else:
        key = want or ("wide" if "deep focus" in cam else (lens_of(shot) or "50mm"))
        key = "wide" if key in ("deep", "24mm", "28mm") else key
        base = depth.get(key) or depth.get("50mm", "")
    bokeh = lb.get("bokeh") or {}
    ref = REF_RE.search(shot.get("lighting", "") or "")
    bk = bokeh.get(ref.group(0)) if ref else None
    bk = bk or bokeh.get("default", "")
    if (want == "deep" or "deep focus" in cam) and bk:
        bk = ""  # 딥 포커스 컷에는 보케를 강조하지 않는다
    return ", ".join(x for x in (base, bk) if x)


# v0.5.14 자연스러운 연출: look_bible.naturalism = {"image": S1에 붙는 문구, "video_move": 'locked-off' 대신 쓸 카메라 문구}.
# [정지]·정지 박자 컷(still_beat true, 요약에 [정지])은 locked-off를 그대로 둔다.
def is_still_beat(shot: dict) -> bool:
    return bool(shot.get("still_beat")) or "[정지]" in (shot.get("summary") or "")


QUIET_COVERAGE = {"empty_trace", "fragment", "concealed"}  # v0.5.16 암시 컷: 인물 연기·떠다니는 카메라 문구를 붙이지 않음


def is_quiet(shot: dict) -> bool:
    """암시 미장센 컷(빈 공간의 흔적·몸/사물 조각·가림) — 고정 카메라, 움직이는 것 하나."""
    cov = shot.get("coverage")
    return bool(set([cov] if isinstance(cov, str) else (cov or [])) & QUIET_COVERAGE)


def natural_line(sl: dict, shot: dict, kind: str) -> str:
    nat = (sl.get("look_bible") or {}).get("naturalism") or {}
    if kind == "image" and not is_still_beat(shot) and not is_quiet(shot):
        return nat.get("image", "")
    return ""


def natural_camera(sl: dict, shot: dict, cam: str) -> str:
    """영상 카메라 문구에서 locked-off를 자연스러운 미세 무빙으로 바꾼다(정지 박자 컷 제외)."""
    move = ((sl.get("look_bible") or {}).get("naturalism") or {}).get("video_move")
    if not move or is_still_beat(shot) or is_quiet(shot):
        return cam
    return re.sub(r"(locked-off|static camera|no camera movement)[^,]*", move, cam, flags=re.I)


def coverage_of(shot: dict) -> list[str]:
    """컷의 연출 화면 구성 목록: 컷 "coverage"(문자열 또는 목록) 우선, 없으면 카메라의 OTS로 dialogue 추정."""
    cov = shot.get("coverage")
    if cov:
        return [cov] if isinstance(cov, str) else list(cov)
    cam = (shot.get("camera") or "").lower()
    return ["dialogue"] if ("over-the-shoulder" in cam or re.search(r"\bots\b", cam)) else []


def coverage_line(sl: dict, shot: dict, kind: str = "image") -> str:
    """look_bible.naturalism.coverage[종류] — 문자열(S1·S2 공통) 또는 {"image": 시작 상태, "video": 움직임}."""
    table = ((sl.get("look_bible") or {}).get("naturalism") or {}).get("coverage") or {}
    out = []
    for c in coverage_of(shot):
        v = table.get(c)
        if isinstance(v, dict):
            v = v.get(kind) or v.get("image", "")
        if v:
            out.append(v)
    return "; ".join(out)


# 컷 변화(v0.5.14): 연속 컷이 같은 크기·같은 각도로 이어지면 화면이 단조롭다 → variety가 표시
SIZE_RE = [("insert", r"\binsert\b|detail"), ("ecu", r"extreme close"), ("cu", r"close[- ]?up|\bcu\b"),
           ("mcu", r"medium close"), ("ms", r"medium|two-shot|\bms\b"), ("ews", r"extreme wide|establishing"),
           ("ws", r"\bwide\b|full shot|long shot")]
ANGLE_RE = [("ots", r"over-the-shoulder|\bots\b"), ("low", r"low angle|low at|looking up"), ("high", r"high angle|overhead|top[- ]down"),
            ("profile", r"profile|side-on"), ("pov", r"\bpov\b|point of view")]


def size_of(shot: dict) -> str:
    cam = (shot.get("camera") or "").lower()
    for k, rx in SIZE_RE:
        if re.search(rx, cam):
            return k
    return "?"


def angle_of(shot: dict) -> str:
    cam = (shot.get("camera") or "").lower()
    for k, rx in ANGLE_RE:
        if re.search(rx, cam):
            return k
    return "eye"


# 암시 미장센 컷(v0.5.16): 보여 주지 않고 말하는 컷. 4컷 이상 씬에 하나도 없으면 variety가 표시
MISE_COVERAGE = {"empty_trace", "fragment", "concealed", "imply", "cutaway"}


# 클립 단위 점검(v0.5.20): 1.5초 이하 컷이 많으면 부자연스럽다 (1화 샘플: 60% → 실패)
SHORT_CUT_SEC = 1.5
SHORT_CUT_MAX_RATIO = 0.25
STILL_BEAT_MAX = 1


def _short_cut_notes(sl: dict, episode: str | None) -> list[str]:
    notes = []
    eps: dict[str, list[dict]] = {}
    for sc in scenes(sl):
        ep = str(sc["scene"]).split("-")[0]
        if episode and ep != str(episode):
            continue
        eps.setdefault(ep, []).extend(sc["shots"])
    for ep, shots in eps.items():
        durs = [float(s.get("duration_sec") or 0) for s in shots]
        if not shots:
            continue
        short = [i for i, d in enumerate(durs) if 0 < d <= SHORT_CUT_SEC]
        ratio = len(short) / len(shots)
        if ratio > SHORT_CUT_MAX_RATIO:
            notes.append(f"{ep}화: {SHORT_CUT_SEC}초 이하 컷 {len(short)}/{len(shots)}개({ratio:.0%}) — {SHORT_CUT_MAX_RATIO:.0%} 이하로. 연기는 8~12초 클립으로 묶을 것")
        for i in range(2, len(shots)):
            if {i - 2, i - 1, i} <= set(short):
                notes.append(f"{ep}화: {shots[i-2]['shot_id']}~{shots[i]['shot_id']} {SHORT_CUT_SEC}초 이하 컷 3연속")
        for i in short:
            if size_of(shots[i]) != "insert" and not shots[i].get("still_beat"):
                notes.append(f"{shots[i]['shot_id']}: {durs[i]:g}초 컷은 A 인서트만 허용 — 클립에 합치거나 길이를 늘릴 것")
        stills = [s["shot_id"] for s in shots if s.get("still_beat")]
        if len(stills) > STILL_BEAT_MAX:
            notes.append(f"{ep}화: 정지 박자(still_beat) {len(stills)}개 — 화당 {STILL_BEAT_MAX}개 이하 ({', '.join(stills[:4])})")
    return notes


def variety(out: Path, episode: str | None = None, write: bool = True) -> list[str]:
    """씬마다 컷 변화 점검: 같은 크기 3연속, 같은 크기+각도 2연속(인서트 제외), 클로즈업·인서트·리액션 없는 씬, 연출 구성 종류 수."""
    sl = _shotlist(out)
    notes = []
    for sc in scenes(sl):
        if episode and not sc["scene"].startswith(f"{episode}-"):
            continue
        shots = sc["shots"]
        sizes = [size_of(s) for s in shots]
        run = 1
        for i in range(1, len(shots)):
            run = run + 1 if sizes[i] == sizes[i - 1] and sizes[i] != "?" else 1
            if run == 3:
                notes.append(f"{sc['scene']}: {shots[i-2]['shot_id']}~{shots[i]['shot_id']} 같은 크기({sizes[i]}) 3연속 — 크기나 각도를 바꿀 것")
            if (sizes[i] == sizes[i - 1] and sizes[i] not in ("insert", "?")
                    and angle_of(shots[i]) == angle_of(shots[i - 1]) and not shots[i].get("still_beat")):
                notes.append(f"{sc['scene']}: {shots[i-1]['shot_id']}→{shots[i]['shot_id']} 같은 크기·같은 각도로 붙음(점프컷처럼 보임)")
        if len(shots) >= 4:
            if not set(sizes) & {"cu", "ecu", "mcu", "insert"}:
                notes.append(f"{sc['scene']}: 클로즈업·인서트가 없음")
            covs = {c for s in shots for c in coverage_of(s)} | {"fg" for s in shots if s.get("fg")}
            if len(covs) < 2:
                notes.append(f"{sc['scene']}: 연출 구성(coverage) 종류 {len(covs)}개 — 초점 이동·관찰·인서트 등 2개 이상 권장")
            if not covs & MISE_COVERAGE:
                notes.append(f"{sc['scene']}: 암시 컷 없음 — 빈 공간의 흔적(empty_trace)·몸/사물 조각(fragment)·가림(concealed) 중 하나를 "
                             "줄거리 컷 사이에 넣을 것 (v0.5.16)")
    notes += _short_cut_notes(sl, episode)
    if write:
        p = out / "media" / "edit" / "variety.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# 컷 변화 점검 (framing.py variety)\n\n" + ("\n".join(f"- {n}" for n in notes) or "- 지적 없음") + "\n", encoding="utf-8")
    print("\n".join(notes) if notes else "컷 변화 점검 통과")
    return notes


def fg_line(shot: dict, kind: str) -> str:
    """전경 프레임 문구. image = 첫 프레임 상태, video = 카메라 한 축(옆으로 흐름)."""
    fg = shot.get("fg") or {}
    el, move = fg.get("element"), fg.get("move", "frame")
    if not el or move not in MOVES:
        return ""
    side = SIDES.get(fg.get("side", "left"), "left third")
    cam = (shot.get("camera") or "").lower()
    if "deep focus" in cam or lens_of(shot) in ("24mm", "28mm"):
        el = f"{el} very close to the lens, fully defocused"  # 딥 포커스에서 반쯤 흐린 이물이 되지 않게 (PD 수정 지시)
    if kind == "image":
        if move == "in":
            return (f"Shot through {el} in the extreme near foreground, heavily out of focus, soft blurred shapes covering "
                    f"most of the {side.split()[0]} half of frame, the subject sharp and visible in the clear part of frame, "
                    "foreground never over the eyes")
        return (f"Shot through {el} in the near foreground, softly out of focus, blurred shapes framing the {side} "
                "of frame, the subject sharp beyond it, foreground never over the eyes")
    if move == "in":
        return (f"Camera slides slowly sideways out from behind the out-of-focus {el} in the foreground, "
                "revealing the subject, until the blur covers less than a third of frame, then holds still")
    if move == "out":
        return (f"Camera slides slowly sideways until the out-of-focus {el} in the foreground drifts across "
                "and fills the whole frame with soft blur, then holds on the full blur")
    return f"The out-of-focus {el} stays in the near foreground, camera locked-off"


# ---------------------------------------------------------------- 후보 (PD 판단 자료)
def _shotlist(out: Path) -> dict:
    return json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))


def scenes(sl: dict) -> list[dict]:
    seq: list[dict] = []
    for s in sl["shots"]:
        if s.get("cut") == "19":
            continue  # 판단은 15+판 기준 흐름으로(19금판은 같은 경계를 공유)
        if not seq or seq[-1]["scene"] != s["scene"]:
            seq.append({"scene": s["scene"], "shots": []})
        seq[-1]["shots"].append(s)
    return seq


def _tone(s: dict) -> str:
    m = REF_RE.search(s.get("lighting", "") or "")
    return m.group(0) if m else "-"


def signals(a: dict, b: dict) -> list[str]:
    """경계 하나의 판단 신호. +는 전경 전환이 어울릴 근거, −는 피할 근거. 결정은 PD."""
    la, fa = a["shots"][-1], b["shots"][0]
    ea, eb = a["scene"].split("-")[0], b["scene"].split("-")[0]
    sig = []
    if ea != eb:
        sig.append("− 화 경계(다음 화 첫 3초 훅이 먼저 — in은 신중히, out은 화 끝 엔딩 훅과 충돌)")
    if la.get("location") != fa.get("location"):
        sig.append("+ 장소 바뀜")
    if _tone(la) != _tone(fa):
        sig.append(f"+ 톤 바뀜 {_tone(la)}→{_tone(fa)} (시간 경과를 부드럽게)")
    else:
        sig.append("− 같은 톤 연속")
    chain = (fa.get("chain_from_previous") or "") + " " + (la.get("chain_from_previous") or "")
    if re.search(r"hard cut|cut to black|match|cold open|smash", chain, re.I):
        sig.append(f"− 이미 정한 연결이 있음: {chain.strip()[:60]}")
    roles = {la.get("shot_role"), fa.get("shot_role")}
    if "reaction" in roles or "insert" in roles:
        sig.append("− 경계 컷이 반응·인서트(웃음이 하드 컷에서 나옴)")
    if la.get("tier") == "hero" or fa.get("tier") == "hero":
        sig.append("− 핵심 컷(얼굴이 가려지면 안 됨)")
    if la.get("dialogue") and fa.get("dialogue"):
        sig.append("− 대사가 경계를 넘어 이어짐")
    if any(w in (fa.get("emotion", "") + la.get("emotion", "")) for w in ("설렘", "그리움", "애틋", "고요", "몰래", "훔쳐", "관찰")):
        sig.append("+ 정서가 부드러움·관찰 쪽")
    return sig


def candidates(out: Path) -> Path:
    sl = _shotlist(out)
    fg_pool = (sl.get("look_bible") or {}).get("foreground") or {}
    seq = scenes(sl)
    rows = ["# 전경 프레임 전환 후보 (PD 판단 자료)", "",
            "규칙: `06_비주얼사운드_바이블.md` §1-2. 결정 형식은 `python framing.py -h`.",
            f"화당 전환(in/out 경계) 최대 {PER_EPISODE_MAX}개. 전경 요소는 그 장소 목록에서만.", ""]
    data = []
    for a, b in zip(seq, seq[1:]):
        la, fa = a["shots"][-1], b["shots"][0]
        sig = signals(a, b)
        score = sum(1 for x in sig if x.startswith("+")) - sum(1 for x in sig if x.startswith("−"))
        item = {"boundary": f"{a['scene']}>{b['scene']}", "score": score, "signals": sig,
                "out_shot": la["shot_id"], "in_shot": fa["shot_id"],
                "out_location": la.get("location"), "in_location": fa.get("location"),
                "out_pool": fg_pool.get(la.get("location"), []), "in_pool": fg_pool.get(fa.get("location"), [])}
        data.append(item)
        rows += [f"## {item['boundary']}  (신호 점수 {score:+d})",
                 f"- 앞 씬 끝 {la['shot_id']} · {la.get('location')} · {_tone(la)} · {la.get('shot_role', 'main')} · {la.get('emotion', '')} — {la.get('summary', '')}",
                 f"  카메라: {la.get('camera', '')} · 음악: {la.get('music_cue', '') or '-'}",
                 f"- 뒷 씬 첫 {fa['shot_id']} · {fa.get('location')} · {_tone(fa)} · {fa.get('shot_role', 'main')} · {fa.get('emotion', '')} — {fa.get('summary', '')}",
                 f"  카메라: {fa.get('camera', '')} · 음악: {fa.get('music_cue', '') or '-'}",
                 *[f"- {x}" for x in sig],
                 f"- 전경 요소 후보: out {item['out_pool'] or '-'} / in {item['in_pool'] or '-'}", ""]
    d = out / "media" / "edit"
    d.mkdir(parents=True, exist_ok=True)
    (d / "fg_candidates.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    p = d / "fg_candidates.md"
    p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"경계 {len(data)}곳 → {p}")
    return p


# ---------------------------------------------------------------- 반영·검사
def apply(out: Path, decision: Path) -> int:
    sl = _shotlist(out)
    dec = json.loads(decision.read_text(encoding="utf-8"))
    seq = scenes(sl)
    first = {x["scene"]: x["shots"][0]["shot_id"] for x in seq}
    last = {x["scene"]: x["shots"][-1]["shot_id"] for x in seq}
    by_id = {s["shot_id"]: s for s in sl["shots"]}
    for s in sl["shots"]:
        s.pop("fg", None)  # 결정 파일이 전체 기준
    n = 0
    for b in dec.get("boundaries", []):
        use = b.get("use", "none")
        a, c = b["boundary"].split(">")
        if use in ("out", "both") and b.get("element_out"):
            by_id[last[a]]["fg"] = {"element": b["element_out"], "move": "out", "side": b.get("side_out", "left"),
                                    "reason": b.get("reason", "")}
            n += 1
        if use in ("in", "both") and b.get("element_in"):
            by_id[first[c]]["fg"] = {"element": b["element_in"], "move": "in", "side": b.get("side_in", "left"),
                                     "join": b.get("join", "cut"), "reason": b.get("reason", "")}
            n += 1
    for x in dec.get("shots", []):
        if x.get("shot_id") in by_id and x.get("element"):
            by_id[x["shot_id"]]["fg"] = {"element": x["element"], "move": "frame", "side": x.get("side", "left"),
                                         "reason": x.get("reason", "")}
            n += 1
    # 정지 컷 처리 (PD 결정): convert = 영상으로 바꿔 옆 무빙, still_frame = 정지 frame 구도(+in이면 0.4초 디졸브)
    acts = dec.get("video_action") or {}
    for sid in dec.get("convert", []):
        s = by_id.get(sid)
        if s and s.get("fg"):
            s["skip_video"] = False
            if acts.get(sid):
                s["video_prompt"] = acts[sid].rstrip(".") + "."
    for sid in dec.get("still_frame", []):
        s = by_id.get(sid)
        if s and s.get("fg"):
            was_in = s["fg"]["move"] == "in"
            s["fg"]["move"] = "frame"
            s["fg"]["join"] = "dissolve" if was_in else "cut"
    p = out / "06_샷리스트.json"
    bk = out / "media" / "edit" / f"06_샷리스트.before_fg_{datetime.now():%Y%m%d_%H%M%S}.json"
    bk.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(p, bk)
    p.write_text(json.dumps(sl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"fg {n}컷 반영 (백업 {bk.name})")
    return n


def check(out: Path) -> list[str]:
    sl = _shotlist(out)
    pool = (sl.get("look_bible") or {}).get("foreground") or {}
    issues, per_ep = [], {}
    for s in sl["shots"]:
        fg = s.get("fg")
        if not fg:
            continue
        sid = s["shot_id"]
        if fg.get("move") not in MOVES:
            issues.append(f"{sid}: move '{fg.get('move')}'는 frame|in|out 중 하나")
        if fg.get("move") in ("in", "out"):
            ep = s["scene"].split("-")[0]
            per_ep.setdefault(ep, set()).add(s["scene"])
            other = CAMERA_MOVE_RE.search(re.sub(r"locked-off|no camera movement", "", s.get("video_prompt", "") or "", flags=re.I))
            if other:
                issues.append(f"{sid}: video_prompt에 다른 카메라 무빙('{other.group(0)}') — 전경 전환 컷은 옆으로 흐르는 한 축만")
        if s.get("skip_video") and fg.get("move") in ("in", "out"):
            issues.append(f"{sid}: 정지 컷에는 in/out을 쓸 수 없음(옆 무빙이 없음)")
        if s.get("tier") == "hero" and fg.get("move") == "in":
            issues.append(f"{sid}: 핵심 컷을 전경으로 가리며 시작함")
        loc_pool = pool.get(s.get("location"), [])
        if loc_pool and fg.get("element") not in loc_pool:
            issues.append(f"{sid}: 전경 '{fg.get('element')}'가 {s.get('location')} 목록에 없음")
    for ep, scs in per_ep.items():
        if len(scs) > PER_EPISODE_MAX * 2:
            issues.append(f"{ep}화: 전경 전환 씬 {len(scs)}곳 — 화당 경계 {PER_EPISODE_MAX}개 이내")
    print("\n".join(issues) if issues else "fg 검사 통과")
    return issues


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("candidates", "check"):
        sub.add_parser(c).add_argument("folder")
    v = sub.add_parser("variety")
    v.add_argument("folder")
    v.add_argument("--episode")
    a = sub.add_parser("apply")
    a.add_argument("folder")
    a.add_argument("decision")
    args = ap.parse_args()
    out = Path(args.folder)
    if args.cmd == "candidates":
        candidates(out)
    elif args.cmd == "apply":
        apply(out, Path(args.decision))
    elif args.cmd == "variety":
        variety(out, args.episode)
    else:
        sys.exit(1 if check(out) else 0)


if __name__ == "__main__":
    main()
