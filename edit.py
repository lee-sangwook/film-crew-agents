"""편집감독 (v0.3.0): 애니매틱 리뷰(영상 크레딧 전에 컷 길이 확정)와 편집안(쓸 구간·전환·J/L컷).

  python edit.py timing   <폴더>          애니매틱 타이밍 표 (대사 길이 vs 컷 길이) → media/qc/animatic_timing.md
  python edit.py animatic <폴더>          애니매틱 리뷰 (감독·편집감독) → 17_애니매틱리뷰.md, 컷 길이·연기 지시 반영
  python edit.py plan     <폴더> [--auto] 편집안 → media/edit/edit_plan.json, 18_편집안.md (--auto: LLM 없이 기본 규칙)
  python edit.py show     <폴더>          편집안이 적용된 타임라인 요약

편집안 (media/edit/edit_plan.json)
- cuts[]: shot_id, in_sec·out_sec(생성 클립에서 쓸 구간), transition(cut|dissolve|dip — 이 컷으로 들어올 때),
  transition_sec, audio_offset_sec(대사 시작을 화면보다 앞(음수, J컷)·뒤로), drop(빼기), reason
- start_fade_sec·end_fade_sec: 첫 컷 페이드 인, 마지막 컷 페이드 아웃
- 대사가 컷보다 길면 다음 컷 위로 이어진다(L컷). 편집안에 없는 컷은 기본 규칙(auto)으로 채운다.
media.assemble이 이 편집안대로 러프컷을 만들고, 편집표.csv·EDL·자막·사운드 타임라인이 모두 이것을 따른다.
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

import media
from roles import profile_text

ED = {"voice_delay": 0.5, "tail_sec": 0.6, "trim_head_sec": 0.3, "start_fade_sec": 0.5, "end_fade_sec": 1.5,
      **media.CONFIG.get("edit", {})}
CHARS_PER_SEC = 1 / 0.18  # 음성 파일이 없을 때 한국어 대사 길이 추정 (assemble과 같은 값)


# ---------------------------------------------------------------- 공통
def _shotlist(out: Path) -> dict:
    return json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))


def _voices(out: Path, sid: str) -> list[Path]:
    d = out / "media" / "voice"
    return sorted(d.glob(f"{media.glob_escape(sid)}_*.mp3")) if d.exists() else []


def voice_seconds(out: Path, shot: dict) -> float:
    """컷의 대사 총 길이: 음성 파일이 있으면 실제 길이, 없으면 글자 수로 추정."""
    vs = _voices(out, shot["shot_id"])
    if vs:
        return sum(media._duration(v) or 0 for v in vs)
    return sum(max(1.0, len(d["line"]) / CHARS_PER_SEC) for d in shot.get("dialogue", []))


def clip_seconds(out: Path, sid: str) -> float | None:
    v = media._find_any(out / "media" / "video", sid)
    return media._duration(v) if v else None


def needed_seconds(out: Path, shot: dict) -> float:
    """대사가 다 들리고 여운이 남는 최소 길이."""
    vs = voice_seconds(out, shot)
    return ED["voice_delay"] + vs + ED["tail_sec"] if vs else 0.0


# ---------------------------------------------------------------- 애니매틱 리뷰
def timing(out: Path, sl: dict | None = None) -> tuple[list[dict], str]:
    sl = sl or _shotlist(out)
    rows, scenes = [], {}
    for s in media.cut_shots(sl):
        need = needed_seconds(out, s)
        d = float(s["duration_sec"])
        status = "빠듯 (대사가 잘림)" if need > d + 0.05 else ("여유 큼" if need and d - need > 3 else "OK")
        rows.append({"shot_id": s["shot_id"], "scene": s["scene"], "tier": s["tier"], "duration_sec": d,
                     "voice_sec": round(voice_seconds(out, s), 2), "need_sec": round(need, 2), "status": status,
                     "emotion": s.get("emotion", ""), "still": bool(s.get("skip_video"))})
        scenes.setdefault(s["scene"], []).append(d)
    md = ["# 애니매틱 타이밍", "", "대사 필요 길이 = 대사 시작 지연 + 대사 길이 + 여운. 컷 길이가 이보다 짧으면 대사가 잘립니다.", "",
          "| 컷 | 씬 | 등급 | 컷 길이 | 대사 | 필요 | 상태 | 감정 |", "|---|---|---|---|---|---|---|---|"]
    md += [f"| {r['shot_id']} | {r['scene']} | {r['tier']}{' (정지)' if r['still'] else ''} | {r['duration_sec']:.0f} | "
           f"{r['voice_sec']:.1f} | {r['need_sec']:.1f} | {r['status']} | {r['emotion']} |" for r in rows]
    md += ["", "## 씬별 리듬", "| 씬 | 컷 수 | 길이 | 평균 컷 길이 |", "|---|---|---|---|"]
    md += [f"| {k} | {len(v)} | {sum(v):.0f}초 | {sum(v) / len(v):.1f}초 |" for k, v in sorted(scenes.items())]
    total = sum(r["duration_sec"] for r in rows)
    md += ["", f"전체 {total:.0f}초 · 컷 {len(rows)}개 · 평균 컷 길이 {total / max(1, len(rows)):.1f}초"]
    import genres
    rng = genres.asl_range(out)
    if rng:  # 장르 관례와 비교 (규칙이 아니라 참고)
        asl = total / max(1, len(rows))
        where = "장르 관례보다 느림" if asl > rng[1] else ("장르 관례보다 빠름" if asl < rng[0] else "장르 관례 범위 안")
        md += [f"장르 평균 컷 길이 관례 {rng[0]:g}–{rng[1]:g}초 → {where}", "", genres.editing_brief(out)]
    text = "\n".join(md) + "\n"
    p = out / "media" / "qc" / "animatic_timing.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return rows, text


ANIMATIC_SCHEMA = {
    "type": "object",
    "properties": {
        "rhythm": {"type": "string", "description": "전체 리듬 평가 (늘어지는 곳·급한 곳)"},
        "emotion_curve": {"type": "string", "description": "감정 곡선이 의도대로 오르내리는가"},
        "changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "shot_id": {"type": "string"},
                    "action": {"type": "string", "enum": ["retime", "keep_as_still", "revise_performance"]},
                    "new_duration_sec": {"type": "integer", "description": "retime일 때 새 길이(초), 그 외 0"},
                    "new_performance": {"type": "string", "description": "revise_performance일 때 새 연기 지시(영어), 그 외 빈 문자열"},
                    "reason": {"type": "string"},
                },
                "required": ["shot_id", "action", "new_duration_sec", "new_performance", "reason"],
                "additionalProperties": False,
            },
        },
        "ready": {"type": "boolean", "description": "영상 생성으로 넘어가도 되는가 (이야기 전달에 큰 문제가 있으면 false)"},
        "blockers": {"type": "array", "items": {"type": "string"}, "description": "ready=false일 때 먼저 고칠 것"},
    },
    "required": ["rhythm", "emotion_curve", "changes", "ready", "blockers"],
    "additionalProperties": False,
}


def review_path(out: Path) -> Path:
    return out / "media" / "qc" / "animatic_review.json"


def animatic_content(out: Path, sl: dict, table: str, max_images: int = 40) -> list:
    content = [{"type": "text", "text": (
        "[애니매틱 리뷰] 당신은 감독과 편집감독입니다. 영상 생성 크레딧을 쓰기 전에, 콘티(각 컷의 첫 프레임)와 대사 길이로 만든 "
        "애니매틱을 보고 컷 길이와 리듬을 확정합니다.\n"
        "- retime: 대사가 잘리는 컷(상태 '빠듯')은 늘리고, 늘어지는 컷은 줄입니다. 핵심 컷 직전은 점점 짧게, 핵심 컷과 여운 컷은 길게.\n"
        "- keep_as_still: 움직임이 필요 없는 설정·전환 컷은 정지 화면으로 (영상 크레딧 절약).\n"
        "- revise_performance: 콘티의 표정·자세가 감정 목표와 어긋나면 연기 지시(영어: 시작 상태 → 행동 동사 → 끝 상태; micro-expression)를 고칩니다.\n"
        "바꿀 필요가 없는 컷은 changes에 넣지 않습니다. 이야기 전달에 큰 문제가 있을 때만 ready=false.\n\n"
        f"{profile_text('director', include_qc=False)}\n\n{profile_text('editor', include_qc=False)}\n\n{table}")}]
    img_dir = out / "media" / "images"
    n = 0
    for s in sl["shots"]:
        img = media._find(img_dir, s["shot_id"])
        content.append({"type": "text", "text": (
            f"[{s['shot_id']}] 씬 {s['scene']} · {s['tier']} · {s['duration_sec']}초 · 감정 {s.get('emotion', '')} · {s['summary']} · "
            f"연기: {s.get('performance', '')} · 대사: {' / '.join(d['line'] for d in s.get('dialogue', []))}")})
        if img and n < max_images:
            content.append(media._image_block(img))
            n += 1
    return content


def apply_animatic(out: Path, data: dict) -> int:
    """리뷰 결과를 샷 리스트에 반영한다 (원본은 media/edit/에 백업). 한 번만 적용."""
    if data.get("applied"):
        return 0
    path = out / "06_샷리스트.json"
    sl = json.loads(path.read_text(encoding="utf-8"))
    bk = out / "media" / "edit" / f"06_샷리스트_애니매틱전_{datetime.now():%Y%m%d_%H%M%S}.json"
    bk.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, bk)
    by_id = {s["shot_id"]: s for s in sl["shots"]}
    n = 0
    for c in data["changes"]:
        s = by_id.get(c["shot_id"])
        if not s:
            continue
        if c["action"] == "retime" and 2 <= c["new_duration_sec"] <= 20 and c["new_duration_sec"] != s["duration_sec"]:
            s["duration_sec"] = int(c["new_duration_sec"])
        elif c["action"] == "keep_as_still":
            s["skip_video"] = True
        elif c["action"] == "revise_performance" and c["new_performance"].strip():
            s["performance"] = c["new_performance"].strip()
        else:
            continue
        s.setdefault("edit_notes", []).append(f"애니매틱 {c['action']}: {c['reason']}")
        n += 1
    path.write_text(json.dumps(sl, ensure_ascii=False, indent=2), encoding="utf-8")
    data["applied"] = True
    data["applied_at"] = datetime.now().isoformat(timespec="seconds")
    review_path(out).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    write_animatic_doc(out, data, n)
    return n


def write_animatic_doc(out: Path, data: dict, applied: int) -> None:
    lines = ["# 애니매틱 리뷰", "", f"(판정: {data.get('_by', '?')}) · 영상 진행: {'✅ 가능' if data['ready'] else '⛔ 먼저 고칠 것'}"
             + (f" · 샷 리스트 반영 {applied}건" if applied else ""), "",
             f"- 리듬: {data['rhythm']}", f"- 감정 곡선: {data['emotion_curve']}", ""]
    if data.get("blockers"):
        lines += ["## 먼저 고칠 것", *[f"- {b}" for b in data["blockers"]], ""]
    if data["changes"]:
        lines += ["## 변경", "| 컷 | 조치 | 새 길이 | 이유 |", "|---|---|---|---|"]
        lines += [f"| {c['shot_id']} | {c['action']} | {c['new_duration_sec'] or ''} | {c['reason']} |" for c in data["changes"]]
    t = out / "media" / "qc" / "animatic_timing.md"
    if t.exists():
        lines += ["", t.read_text(encoding="utf-8").replace("# 애니매틱 타이밍", "## 타이밍 (리뷰 전)")]
    (out / "17_애니매틱리뷰.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def animatic_review(out: Path, dry_run: bool = False) -> dict | None:
    """감독·편집감독의 애니매틱 리뷰 (PD 배분 kind=animatic_review). 세션 모드에서 Claude 담당이면 llm.NeedsClaude."""
    import llm
    sl = _shotlist(out)
    p = review_path(out)
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
    else:
        rows, table = timing(out, sl)
        if dry_run:
            data = {"rhythm": "모의 리뷰", "emotion_curve": "", "ready": True, "blockers": [],
                    "changes": [{"shot_id": r["shot_id"], "action": "retime", "new_duration_sec": int(r["need_sec"] + 1.5),
                                 "new_performance": "", "reason": "대사가 잘림"} for r in rows if r["status"].startswith("빠듯")]}
            data["_by"] = "auto"
        else:
            data = llm.structured(animatic_content(out, sl, table), ANIMATIC_SCHEMA, "animatic_review", out, "animatic",
                                  role="director", max_tokens=12000)
            if not data:
                return None
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    n = apply_animatic(out, data)
    print(f"애니매틱 리뷰: 변경 {len(data['changes'])}건 (반영 {n}) · 영상 진행 {'가능' if data['ready'] else '보류'} → 17_애니매틱리뷰.md")
    return data


# ---------------------------------------------------------------- 편집안
EDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "cuts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "shot_id": {"type": "string"},
                    "in_sec": {"type": "number", "description": "생성 클립에서 쓰기 시작할 지점(초)"},
                    "out_sec": {"type": "number", "description": "쓰기를 끝낼 지점(초). 클립보다 길면 마지막 프레임을 멈춰 이어 붙임"},
                    "transition": {"type": "string", "enum": ["cut", "dissolve", "dip"], "description": "이 컷으로 들어오는 전환"},
                    "transition_sec": {"type": "number", "description": "cut이면 0, dissolve·dip은 0.3~1.5"},
                    "audio_offset_sec": {"type": "number", "description": "대사 시작을 화면 기준 기본 위치에서 옮기는 값. 음수 = J컷(소리가 먼저), 0 = 기본"},
                    "drop": {"type": "boolean", "description": "편집에서 뺄 컷"},
                    "reason": {"type": "string", "description": "이 편집 결정의 이유 (한국어 한 줄, 기본값 그대로면 빈 문자열)"},
                },
                "required": ["shot_id", "in_sec", "out_sec", "transition", "transition_sec", "audio_offset_sec", "drop", "reason"],
                "additionalProperties": False,
            },
        },
        "start_fade_sec": {"type": "number"},
        "end_fade_sec": {"type": "number"},
        "rhythm_notes": {"type": "string", "description": "씬별 리듬 설계 요약 (평균 컷 길이, 가속·감속 구간)"},
    },
    "required": ["cuts", "start_fade_sec", "end_fade_sec", "rhythm_notes"],
    "additionalProperties": False,
}


def plan_path(out: Path) -> Path:
    return out / "media" / "edit" / "edit_plan.json"


def auto_cut(out: Path, s: dict, still: bool = False) -> dict:
    """기본 규칙: 생성 클립 앞의 정지·모핑 구간을 조금 자르고, 대사가 다 들리는 길이를 확보한다."""
    d = float(s["duration_sec"])
    want = max(d, needed_seconds(out, s))
    L = None if still else clip_seconds(out, s["shot_id"])
    uw = s.get("usable_window") if not still else None  # 샷 리스트의 사전 기본값 (생성 기술감독, 6단계 생성 전 게이트)
    head = float(uw[0]) if uw else ED["trim_head_sec"]
    cin = head if L and L - want >= head else (max(0.0, L - want) if (uw and L) else 0.0)
    note = f"usable_window {uw[0]}~{uw[1]}초를 넘음 — 끝 프레임을 늘려 이어 붙임" if uw and len(uw) > 1 and cin + want > float(uw[1]) else ""
    fg = s.get("fg") or {}
    if fg.get("join") == "dissolve" and fg.get("move") in ("in", "frame"):  # v0.5.13 전경 흐림 속 짧은 디졸브 (PD 결정)
        return {"shot_id": s["shot_id"], "in_sec": round(cin, 2), "out_sec": round(cin + want, 2), "transition": "dissolve",
                "transition_sec": 0.4, "audio_offset_sec": 0.0, "drop": False,
                "reason": "; ".join(x for x in (note, "전경 프레임 전환 — 흐린 전경 속 디졸브") if x)}
    return {"shot_id": s["shot_id"], "in_sec": round(cin, 2), "out_sec": round(cin + want, 2), "transition": "cut",
            "transition_sec": 0.0, "audio_offset_sec": 0.0, "drop": False, "reason": note}


def auto_plan(out: Path, sl: dict | None = None) -> dict:
    sl = sl or _shotlist(out)
    return {"cuts": [auto_cut(out, s) for s in sl["shots"]], "start_fade_sec": ED["start_fade_sec"],
            "end_fade_sec": ED["end_fade_sec"], "rhythm_notes": "기본 규칙 (편집감독 검토 전)", "_by": "auto"}


def _sanitize(c: dict, L: float | None) -> dict:
    c = dict(c)
    c["in_sec"] = max(0.0, float(c.get("in_sec", 0)))
    if L:
        c["in_sec"] = min(c["in_sec"], max(0.0, L - 0.5))
    c["out_sec"] = max(float(c.get("out_sec", 0)), c["in_sec"] + 0.5)
    c["transition"] = c.get("transition") if c.get("transition") in ("cut", "dissolve", "dip") else "cut"
    c["transition_sec"] = 0.0 if c["transition"] == "cut" else min(max(float(c.get("transition_sec") or 0.5), 0.2), 2.0)
    c["audio_offset_sec"] = min(max(float(c.get("audio_offset_sec") or 0), -2.0), 2.0)
    c["drop"] = bool(c.get("drop"))
    return c


def timeline_cuts(out: Path, sl: dict, still_only: bool = False) -> tuple[list[dict], dict]:
    """assemble이 쓰는 최종 컷 목록 (순서·쓸 구간·전환·타임라인 시작). still_only(애니매틱)면 편집안 없이 샷 리스트 길이 그대로."""
    plan = {} if still_only else (json.loads(plan_path(out).read_text(encoding="utf-8")) if plan_path(out).exists() else {})
    by_id = {c["shot_id"]: c for c in plan.get("cuts", [])}
    cuts, t = [], 0.0
    for s in media.cut_shots(sl):
        if still_only:
            c = {"shot_id": s["shot_id"], "in_sec": 0.0, "out_sec": float(s["duration_sec"]), "transition": "cut",
                 "transition_sec": 0.0, "audio_offset_sec": 0.0, "drop": False, "reason": ""}
            L = None
        else:
            L = clip_seconds(out, s["shot_id"]) if not s.get("skip_video") else None
            c = _sanitize(by_id.get(s["shot_id"]) or auto_cut(out, s, still=bool(s.get("skip_video"))), L)
        if c["drop"]:
            continue
        c["dur"] = round(c["out_sec"] - c["in_sec"], 3)
        if cuts:
            prev = cuts[-1]
            if c["transition"] == "dissolve":  # 겹치는 길이는 두 컷 중 짧은 쪽의 절반을 넘지 않게
                c["transition_sec"] = min(c["transition_sec"], prev["dur"] / 2, c["dur"] / 2)
                t -= c["transition_sec"]
        else:
            c["transition"], c["transition_sec"] = "cut", 0.0
        c["start"] = round(t, 3)
        c["shot"] = s
        cuts.append(c)
        t += c["dur"]
    meta = {"start_fade_sec": 0.0 if still_only else float(plan.get("start_fade_sec", ED["start_fade_sec"])),
            "end_fade_sec": 0.0 if still_only else float(plan.get("end_fade_sec", ED["end_fade_sec"])),
            "total": round(t, 3), "has_plan": bool(plan)}
    return cuts, meta


def edit_input(out: Path, sl: dict) -> str:
    """편집감독이 읽을 표 (클립 길이·대사 길이·장르 편집 관례·기본 편집안·최종 컷 검수 노트)."""
    import genres
    rows = ["| 컷 | 씬 | 등급 | 역할 | 기법 | 샷 길이 | 클립 길이 | 대사 | 감정 | 끝 프레임 | 다음 컷 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    shots = media.cut_shots(sl)
    for i, s in enumerate(shots):
        L = clip_seconds(out, s["shot_id"])
        nxt = shots[i + 1]["shot_id"] if i + 1 < len(shots) else "-"
        rows.append(f"| {s['shot_id']} | {s['scene']} | {s['tier']}{' (정지)' if s.get('skip_video') else ''} | {s.get('shot_role', 'main')} | {' '.join(s.get('techniques') or [])} | {s['duration_sec']} | "
                    f"{f'{L:.2f}' if L else '-'} | {voice_seconds(out, s):.1f}초: {' / '.join(d['line'] for d in s.get('dialogue', []))} | "
                    f"{s.get('emotion', '')} | {s.get('end_frame', '')}{' · 전경 ' + s['fg']['move'] + '(' + s['fg']['element'] + ')' if s.get('fg') else ''} | {nxt} |")
    text = ["# 편집 입력", "", "프레임: `media/frames/<컷>_a|b|c.jpg` (클립의 시작·중간·끝)", "", *rows, "",
            *([genres.editing_brief(out), ""] if genres.editing_brief(out) else []),
            "## 기본 편집안 (auto)", "```json", json.dumps(auto_plan(out, sl)["cuts"], ensure_ascii=False, indent=1), "```"]
    fr = out / "media" / "qc" / "final_first.json"
    if fr.exists():
        notes = [n for n in json.loads(fr.read_text(encoding="utf-8")).get("notes", [])
                 if n.get("action") in ("trim", "extend", "reorder", "keep")]
        if notes:
            text += ["", "## 최종 컷 검수 노트 (편집으로 해결)", *[f"- {n['shot_id']} {n['action']}: {n['detail']}" for n in notes]]
    return "\n".join(text) + "\n"


def plan(out: Path, auto: bool = False, dry_run: bool = False) -> dict:
    """편집안 작성 (PD 배분 kind=edit_plan, 기본 Claude). 세션 모드에서 Claude 담당이면 llm.NeedsClaude."""
    import llm
    sl = _shotlist(out)
    base = auto_plan(out, sl)
    if auto or dry_run:
        data = base
    else:
        inp = edit_input(out, sl)
        (out / "media" / "edit").mkdir(parents=True, exist_ok=True)
        (out / "media" / "edit" / "edit_input.md").write_text(inp, encoding="utf-8")
        content = [{"type": "text", "text": (
            "[편집안] 당신은 편집감독입니다. 생성된 클립으로 러프컷의 편집안을 만드세요.\n"
            "- in_sec/out_sec: 클립에서 쓸 구간. 시작의 정지·모핑, 끝의 어색한 동작은 자릅니다. 대사(필요 길이)가 잘리지 않게, 감정 컷은 여운을 남깁니다. "
            "클립보다 길게 잡으면 마지막 프레임이 멈춰 보이니 꼭 필요할 때만.\n"
            "- transition: 기본 cut. dissolve는 시간 경과·회상, dip은 막이 바뀔 때만.\n"
            "- audio_offset_sec: 대화 장면의 J컷(음수)으로 컷을 매끄럽게. 대사가 다음 컷 위로 넘치는 L컷은 자동입니다. 선행은 12~24프레임(-0.5~-1.0초)이 기준입니다(ED098).\n"
            "- 기법 열의 ED 코드는 샷 리스트에서 정한 연결 의도입니다(ED103 컷 온 액션: 동작 중간에서 자르기, ED104 스매시 컷, ED097 매치 컷, ST110 정보 지연). "
            "생성 클립 끝의 0.5초 정지(S2 끝점 정지)는 핸들이므로 out_sec에서 잘라 화면에 남기지 않습니다(움직임이 멈춘 채 끝나는 컷 제외).\n"
            "- drop: 이야기에 필요 없는 컷만. 커버리지 컷(역할 reaction·insert·cutaway)은 대사 사이를 덮거나 리듬을 조절할 때 쓰고, 필요 없으면 빼도 된다.\n"
            "모든 컷을 cuts에 순서대로 넣습니다. 최종 컷 검수 노트가 있으면 반영합니다.\n\n"
            f"{profile_text('editor', include_qc=False)}\n\n{inp}")}]
        n = 0
        for s in sl["shots"]:  # 쓸 구간 선택이 의미 있는 컷(클립에 여유가 있는 컷)만 프레임을 붙인다
            L = clip_seconds(out, s["shot_id"])
            if L and L - float(s["duration_sec"]) >= 0.8 and n < 30:
                for f in media._video_frames(out, s["shot_id"])[::2]:
                    content += [{"type": "text", "text": f.stem}, media._image_block(f)]
                    n += 1
        data = llm.structured(content, EDIT_SCHEMA, "edit_plan", out, "edit", role="editor", max_tokens=12000)
        if not data:
            data = base
    save_plan(out, data)
    return data


def save_plan(out: Path, data: dict) -> None:
    data.setdefault("_by", "?")
    data["saved_at"] = datetime.now().isoformat(timespec="seconds")
    p = plan_path(out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    write_plan_doc(out)


def write_plan_doc(out: Path) -> None:
    sl = _shotlist(out)
    data = json.loads(plan_path(out).read_text(encoding="utf-8"))
    cuts, meta = timeline_cuts(out, sl)
    dropped = [c["shot_id"] for c in data.get("cuts", []) if c.get("drop")]
    tr = sum(1 for c in cuts if c["transition"] != "cut")
    jc = sum(1 for c in cuts if c["audio_offset_sec"] < 0)
    lines = ["# 편집안", "", f"(작성: {data.get('_by', '?')}) · 전체 {meta['total']:.1f}초 · 컷 {len(cuts)}개 · "
             f"평균 컷 길이 {meta['total'] / max(1, len(cuts)):.1f}초 · 전환 {tr} · J컷 {jc}" + (f" · 뺀 컷 {', '.join(dropped)}" if dropped else ""),
             "", f"리듬: {data.get('rhythm_notes', '')}", "",
             "| 컷 | 시작 | 길이 | 쓸 구간 | 전환 | 대사 오프셋 | 이유 |", "|---|---|---|---|---|---|---|"]
    lines += [f"| {c['shot_id']} | {c['start']:.2f} | {c['dur']:.2f} | {c['in_sec']:.2f}–{c['out_sec']:.2f} | "
              f"{c['transition']}{'' if c['transition'] == 'cut' else ' %.1fs' % c['transition_sec']} | "
              f"{c['audio_offset_sec']:+.1f} | {c.get('reason', '')} |" for c in cuts]
    (out / "18_편집안.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def show(out: Path) -> None:
    cuts, meta = timeline_cuts(out, _shotlist(out))
    print(f"편집안 {'있음' if meta['has_plan'] else '없음(기본 규칙)'} · 전체 {meta['total']:.1f}초 · 컷 {len(cuts)}개")
    for c in cuts:
        print(f"  {c['shot_id']:<10} {c['start']:7.2f}s  {c['dur']:5.2f}s  [{c['in_sec']:.2f}–{c['out_sec']:.2f}]  "
              f"{c['transition']:<8} 대사 {c['audio_offset_sec']:+.1f}")


def main() -> None:
    ap = argparse.ArgumentParser(description="편집감독: 애니매틱 리뷰·편집안")
    ap.add_argument("command", choices=["timing", "animatic", "plan", "show"])
    ap.add_argument("out_dir")
    ap.add_argument("--auto", action="store_true", help="plan: LLM 없이 기본 규칙으로")
    a = ap.parse_args()
    out = Path(a.out_dir)
    if a.command == "timing":
        print(timing(out)[1])
    elif a.command == "animatic":
        animatic_review(out)
    elif a.command == "plan":
        d = plan(out, auto=a.auto)
        print(f"편집안: 컷 {len(d['cuts'])}개 ({d.get('_by')}) → 18_편집안.md")
    else:
        show(out)


if __name__ == "__main__":
    main()
