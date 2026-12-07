"""시네마틱 사전 (v0.4.5, Cinematique 3단 프로덕션 파이프라인 — 사용자 제공 자료를 library로 옮긴 것).

S1 키프레임 고정(구도·조명·질감) → S2 비디오 모션(1축 무빙·단일 동작·끝 0.5초 정지) → S3 시퀀스 편집(축·J/L컷·LUT 마스터링)으로
단계를 나눠, 이미지 프롬프트에는 정적 어휘만, 영상 프롬프트에는 움직임만 쓰게 한다. 150개 기법(CW·LT·CP·ED·ST·FX·GS),
렌즈(LNS) 12종, 필름 스톡(FS) 5종, LUT 39종, 카메라(CAM) 78종, Kling 5블록, 편집 규칙(EDT), 품질 게이트(CHK)를 담는다.

  python cine.py import <xlsx>               사용자 시트(xlsx)를 library/cinematique.json으로 다시 변환 (시트를 고쳤을 때)
  python cine.py show [코드|카테고리]          예: show LT045 · show LNS · show LUT
  python cine.py export <폴더>                작품 폴더에 00_시네마틱사전.md (6단계 회의 전에, crew 에이전트가 읽도록)
  python cine.py lint <폴더>                  샷 리스트 점검 (S1/S2 분리, 1축 무빙, 35mm 표기, 룩 바이블, 기법 코드) → 25_시네마틱점검.md
  python cine.py gates <폴더>                 생성된 영상 실측 (끝 0.5초 정지, 흑레벨 일치) → 26_품질게이트.md · 최종 검수가 함께 읽음

작품 고유 내용(인물·줄거리·대사)은 library에 넣지 않는다 (CLAUDE.md).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent
LIB = ROOT / "library" / "cinematique.json"
DOC = "00_시네마틱사전.md"

CATEGORY_KO = {"CW": "카메라 워크", "LT": "조명", "CP": "구도", "ED": "편집", "ST": "스토리텔링", "FX": "광학·대기 효과", "GS": "장르·스타일"}

# S1(이미지)에서 빼야 하는 시간·동작 어휘 (Cinematique S1 제외 규칙)
MOTION_WORDS = [
    r"dolly[- ]?(in|out|zoom)?", r"push[- ]?in", r"pull[- ]?(back|out)", r"track(ing)?( shot)?", r"truck(ing)?", r"pan(s|ning)?( left| right)?",
    r"whip[- ]?pan", r"tilt(s|ing)?( up| down)?", r"zoom(s|ing)?( in| out)?", r"crane( up| down)?", r"jib", r"boom( up| down)?", r"orbit(s|ing)?",
    r"arc(s|ing)? (shot|around)", r"360", r"rack[- ]?focus", r"focus pull", r"slow[- ]?motion", r"steadicam follow", r"follow(s|ing)? shot",
    r"handheld (follow|movement|shake)", r"camera (moves|glides|drifts|rises|descends|pushes|pulls)", r"slowly (moves|glides|pushes)",
]
_MOTION_RE = re.compile(r"\b(" + "|".join(MOTION_WORDS) + r")\b", re.I)

# S2 카메라 축 (한 컷에 하나만)
AXES = {
    "dolly": r"dolly(?![- ]?zoom)|push[- ]?in|pull[- ]?(back|out)|move[sd]? (in|out|closer)",
    "track": r"track(ing)?|truck(ing)?|lateral|side[- ]?ways|follow",
    "pan": r"\bpan(s|ning)?\b|whip[- ]?pan",
    "tilt": r"\btilt",
    "zoom": r"\bzoom|dolly[- ]?zoom|vertigo",
    "crane": r"crane|jib|boom|rises|descends|pedestal",
    "orbit": r"orbit|\barc\b|360",
    "roll": r"\broll(s|ing)?\b|barrel",
}
STATIC_RE = re.compile(r"\b(static|locked[- ]?off|tripod|no camera movement|zero camera movement)\b", re.I)
END_HOLD_RE = re.compile(r"(hold(s|ing)? (still|steady)|steady hold|settles?|final \d+ frames|0\.5 ?s|comes? to rest)", re.I)
_MM_RE = re.compile(r"\b(\d{2,3})\s?mm\b(?!\s*(lens|prime|macro|anamorphic|spherical|film|movie film|cine lens|equivalent|f/|T\d))", re.I)


def load() -> dict:
    return json.loads(LIB.read_text(encoding="utf-8")) if LIB.exists() else {}


def cfg() -> dict:
    import media
    return {"end_hold": True, "end_hold_text": "the movement eases out and the camera holds still for the final 0.5 seconds",
            "i2v_motion_only": True, "look_in_image": True, **media.CONFIG.get("cine", {})}


# ---------------------------------------------------------------- 조회
def index() -> dict[str, dict]:
    d = load()
    res = {}
    for key in ("techniques", "lenses", "film_stocks", "luts", "cameras"):
        for r in d.get(key, []):
            res[r["code"].upper()] = {**r, "_kind": key}
    return res


def get(code: str) -> dict | None:
    return index().get((code or "").strip().upper())


def name_of(code: str) -> str:
    r = get(code)
    if not r:
        return code
    return r.get("name") or r.get("type") or f"{r.get('maker', '')} {r.get('model', '')}".strip()


def template(code: str, subject: str = "") -> str:
    r = get(code)
    if not r:
        return ""
    t = r.get("prompt", "")
    return t.replace("[Subject]", subject).replace("  ", " ").strip(" ,") if subject else t


# ---------------------------------------------------------------- 프롬프트 규칙
def fix_terms(text: str) -> str:
    """'35mm' 단독 표기를 렌즈로 명시 ('35mm lens'). 필름은 'shot on 35mm film'으로 따로 쓴다 (Cinematique 용어 규칙)."""
    if not text:
        return text
    def rep(m: re.Match) -> str:
        before = text[max(0, m.start() - 12):m.start()].lower()
        after = text[m.end():m.end() + 30].lower()
        if re.match(r"[\s\w-]{0,25}\b(film|stock|negative|celluloid)\b", after):  # 'shot on 35mm Kodak film' 그대로
            return m.group(0)
        if "on " in before[-4:] or "shot on" in before:  # 'shot on 35mm' → 필름
            return f"{m.group(1)}mm film"
        return f"{m.group(1)}mm lens"
    return _MM_RE.sub(rep, text)


def strip_motion(text: str) -> str:
    """S1(콘티 이미지)용: 쉼표·마침표로 나눈 구절 중 시간·동작 어휘가 든 구절을 뺀다."""
    if not text:
        return text
    parts = re.split(r"(?<=[,.;])\s+", text)
    kept = [p for p in parts if not _MOTION_RE.search(p)]
    return " ".join(kept).strip(" ,;") if kept else text


def axes_of(camera: str) -> list[str]:
    c = (camera or "").lower()
    if STATIC_RE.search(c):
        return []
    return [a for a, pat in AXES.items() if re.search(pat, c)]


# 복합 동작 (AGENT_DESIGN_PLAN PR 4) — 영상 모델이 한 클립에서 잘 못 버티는 조합. 카메라 한 축 + 피사체 동작 하나는 정상.
_ACTION_PARTS = {
    "손 디테일": r"\b(hands?|fingers?|grab(?:s|bing)?|grip(?:s|ping)?|picks? up|holds? up|types?|writes?|pours?|ties?|unlocks?|unbuttons?|presses?|taps?|flips?|dials?)\b",
    "시선 전환": r"\b(looks?|glances?|gazes?|stares?|eyes (?:dart|shift|move)|turns? (?:her|his|their) (?:head|gaze|eyes))\b",
    "이동": r"\b(walks?|runs?|steps?|crosses|enters|exits|sits? down|stands? up|leans?|kneels?|climbs?|jumps?)\b",
    "접촉": r"\b(hugs?|kiss(?:es)?|shakes? hands|touches|embraces?|pushes|pulls)\b",
}


def compound_action(shot: dict) -> list[str]:
    """video_prompt·camera에서 한 클립에 담기 어려운 동작 조합을 찾는다. 문제가 없으면 빈 목록.
    기준: 피사체 동작 요소 2가지 이상(손 디테일·시선 전환·이동·접촉), 손 디테일 + 카메라 무빙, 카메라 2축 이상."""
    vp = shot.get("video_prompt", "") or ""
    text = vp.lower()
    parts = [name for name, pat in _ACTION_PARTS.items() if re.search(pat, text)]
    axes = axes_of((shot.get("camera", "") or "") + " " + vp)
    why = []
    if len(parts) >= 2:
        why.append("피사체 동작 " + "+".join(parts))
    if "손 디테일" in parts and axes:
        why.append(f"손 디테일 + 카메라 무빙({', '.join(axes)})")
    if len(axes) > 1:
        why.append(f"카메라 {len(axes)}축")
    return why


def end_hold(prompt: str) -> str:
    c = cfg()
    if not c.get("end_hold") or END_HOLD_RE.search(prompt or ""):
        return prompt
    t = c["end_hold_text"].strip().rstrip(".")
    return f"{prompt.rstrip(' .')}. {t[:1].upper() + t[1:]}."


def look_line(sl: dict) -> str:
    """룩 바이블(S0, 작품 전체 잠금) → 콘티(S1) 프롬프트 한 줄: 카메라·렌즈·필름 스톡·화면비."""
    lb = sl.get("look_bible") or {}
    if not lb:
        return ""
    bits = []
    if lb.get("camera"):
        bits.append(f"shot on {lb['camera']}" if not lb["camera"].lower().startswith("shot on") else lb["camera"])
    if lb.get("lens"):
        bits.append(fix_terms(lb["lens"]))
    if lb.get("film_stock"):
        fs = lb["film_stock"]
        bits.append(fs if "film" in fs.lower() else f"{fs} film texture")
    if lb.get("aspect"):
        bits.append(f"{lb['aspect']} framing")
    return ", ".join(bits)


def lut_file(out: Path) -> Path | None:
    """룩 바이블의 LUT 코드(예: LUT-03)에 맞는 .cube 파일: 작품 폴더 media/luts/ > library/luts/ (사용자가 구한 파일을 둔다)."""
    try:
        sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    m = re.search(r"LUT-\d{2}", (sl.get("look_bible") or {}).get("lut", ""))
    if not m:
        return None
    for d in (out / "media" / "luts", ROOT / cfg().get("lut_dir", "library/luts")):
        for f in (d.glob(f"{m.group(0)}*.cube") if d.exists() else []):
            return f
    return None


# ---------------------------------------------------------------- 작품 폴더용 사전
def brief() -> str:
    """회의 맥락용 요약 (규칙 + 코드 목록). 템플릿 전문은 00_시네마틱사전.md."""
    d = load()
    if not d:
        return ""
    L = ["## 시네마틱 사전 요약 (library/cinematique.json — Cinematique 3단 파이프라인)", ""]
    for s in d.get("pipeline", []):
        L.append(f"- **{s['stage']} {s['name']}**: 통제 {s['controls']} · 제외 {s['exclude']} · 게이트 {s['gate']}")
    L.append("- 용어: " + " / ".join(f"{t['target']}: {t['rule']}" for t in d.get("terminology", []) if t.get("priority") in ("필수", "상")))
    L.append("- 편집 규칙: " + " / ".join(f"{e['id']} {e['rule']}" for e in d.get("edt", [])))
    L.append("")
    by = {}
    for t in d.get("techniques", []):
        by.setdefault(t["code"][:2], []).append(f"{t['code']} {t['name'].split(' (')[0]}")
    for k, items in by.items():
        L.append(f"- {k} {CATEGORY_KO.get(k, '')}: " + ", ".join(items))
    L.append("- 렌즈: " + ", ".join(f"{x['code']} {x['type'].split(' (')[0]} {x['focal'].split(' ')[0]}" for x in d.get("lenses", [])))
    L.append("- 필름 스톡: " + ", ".join(f"{x['code']} {x['name']}" for x in d.get("film_stocks", [])))
    L.append("- LUT: " + ", ".join(f"{x['code']} {x['name']}" for x in d.get("luts", [])))
    return "\n".join(L)


def export(out: Path) -> Path:
    d = load()
    L = ["# 시네마틱 사전 (Cinematique 3단 프로덕션 파이프라인)", "",
         "library/cinematique.json에서 복사. 카메라·조명·미술·편집·생성 기술감독이 코드로 기법을 고르고, 영어 템플릿을 프롬프트의 출발점으로 쓴다. "
         "장르 가이드·회의 결정이 우선이고, 템플릿의 [Subject]는 이 작품의 엘리먼트 이름으로 바꾼다.", ""]
    L += ["## 3단 파이프라인", "| 단계 | 통제 대상 | 포함 | 제외·주의 | 게이트 | 산출물 |", "|---|---|---|---|---|---|"]
    L += [f"| {s['stage']} {s['name']} | {s['controls']} | {s['include']} | {s['exclude']} | {s['gate']} | {s['output']} |" for s in d.get("pipeline", [])]
    L += ["", "## Kling 5블록 (생성 프롬프트 공식)", "| 블록 | 통제 | 단계 | 작성 공식 | 붕괴 방지 |", "|---|---|---|---|---|"]
    L += [f"| {b['id']} {b['name']} | {b['controls']} | {b['stage']} | {b['formula']} | {b['tip']} |" for b in d.get("kling_blocks", [])]
    L += ["", "## 편집 규칙 (EDT)", "| ID | 원칙 | 시점 | 지침 | 검증 |", "|---|---|---|---|---|"]
    L += [f"| {e['id']} | {e['rule']} | {e['when']} | {e['how']} | {e['gate']} |" for e in d.get("edt", [])]
    L += ["", "## 품질 게이트 (CHK)", "| 코드 | 영역 | 점검 | 단계 | 합격 기준 |", "|---|---|---|---|---|"]
    L += [f"| {g['code']} | {g['domain']} | {g['check']} | {g['stage']} | {g['pass']} |" for g in d.get("gates", [])]
    L += ["", "## 용어·표기 규칙", *[f"- **{t['target']}** ({t['priority']}): {t['rule']}" for t in d.get("terminology", [])], ""]
    by: dict[str, list] = {}
    for t in d.get("techniques", []):
        by.setdefault(t["code"][:2], []).append(t)
    for k, items in by.items():
        L += [f"## {k} {CATEGORY_KO.get(k, '')} ({len(items)})", "| 코드 | 기법 | 단계 | 조건 | 템플릿 | 주의 |", "|---|---|---|---|---|---|"]
        L += [f"| {t['code']} | {t['name']} | {t['stage']} | {t['desc']} | `{t['prompt']}` | {t['note']} |" for t in items]
        L.append("")
    L += ["## 렌즈 (LNS)", "| 코드 | 유형 | 초점거리 | 조리개·심도 | 쓰임 | 템플릿 |", "|---|---|---|---|---|---|"]
    L += [f"| {x['code']} | {x['type']} | {x['focal']} | {x['aperture']} | {x['use']} | `{x['prompt']}` |" for x in d.get("lenses", [])]
    L += ["", "## 필름 스톡 (FS)", "| 코드 | 스톡 | 색온도·용도 | 입자·계조 | 템플릿 |", "|---|---|---|---|---|"]
    L += [f"| {x['code']} | {x['name']} | {x['temp']} | {x['grain']} | `{x['prompt']}` |" for x in d.get("film_stocks", [])]
    L += ["", "## LUT (S3 마스터 룩, S1 톤 기준)", "| 코드 | 이름 | 색조·감마 | 권장 장르 | 템플릿 | 메모 |", "|---|---|---|---|---|---|"]
    L += [f"| {x['code']} | {x['name']} | {x['tone']} | {x['genre']} | `{x['prompt']}` | {x['note']} |" for x in d.get("luts", [])]
    L += ["", "## 카메라 (CAM)", "| 코드 | 기종 | 센서·포맷 | 애너모픽 | 템플릿 |", "|---|---|---|---|---|"]
    L += [f"| {x['code']} | {x['maker']} {x['model']} | {x['sensor']} | {x['anamorphic']} | `{x['prompt']}` |" for x in d.get("cameras", [])]
    if d.get("examples"):
        L += ["", "## 예시: 한 씬의 S1/S2/S3 프롬프트 (사전 예시, 이 작품 내용 아님)", "| 샷 | 역할 | S1 키프레임 | S2 모션 | S3 편집 |", "|---|---|---|---|---|"]
        L += [f"| {x['shot']} | {x['role']} | `{x['s1']}` | `{x['s2']}` | {x['s3']} |" for x in d["examples"]]
    p = out / DOC
    p.write_text("\n".join(L) + "\n", encoding="utf-8")
    return p


def guide_text(out: Path) -> str:
    """회의 맥락용 (작품 폴더에 사전이 있을 때만 요약을 넣는다)."""
    return brief() if (out / DOC).exists() else ""


# ---------------------------------------------------------------- 샷 리스트 점검 (크레딧 없음)
def lint(out: Path, write: bool = True) -> dict:
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    idx = index()
    rows, warn = [], 0
    if not sl.get("look_bible"):
        rows.append(("(작품)", "룩 바이블", "look_bible이 없습니다 — 카메라·렌즈·필름 스톡·LUT를 6단계에서 잠그세요"))
    lights: dict = {}
    for s in sl["shots"]:
        sid = s["shot_id"]
        img = s.get("image_prompt", "")
        m = _MOTION_RE.findall(img)
        if m:
            rows.append((sid, "S1 동작 어휘", f"image_prompt에 시간·동작 어휘 ({', '.join(sorted({x[0] for x in m}))}) — 콘티 생성 때 자동으로 뺍니다"))
        ax = axes_of(s.get("camera", "") + " " + s.get("video_prompt", ""))
        if len(ax) > 1:
            rows.append((sid, "S2 다축 무빙", f"카메라 축 {len(ax)}개 ({', '.join(ax)}) — 한 축만 남기세요 (CHK-CLP-02)"))
        ca = [w for w in compound_action(s) if not w.startswith("카메라")] if not s.get("skip_video") else []
        if ca:
            rows.append((sid, "S2 복합 동작", f"{'; '.join(ca)} — 컷을 나누거나 동작 하나만 남기세요 (생성 전 게이트)"))
        for f in ("camera", "image_prompt", "video_prompt"):
            if _MM_RE.search(s.get(f, "")):
                rows.append((sid, "35mm 표기", f"{f}의 'NNmm' 단독 표기 — 생성 때 'NNmm lens'로 바꿉니다 (필름은 'shot on 35mm film')"))
                break
        codes = s.get("techniques") or []
        bad = [c for c in codes if c.upper() not in idx]
        if bad:
            rows.append((sid, "기법 코드", f"사전에 없는 코드: {', '.join(bad)}"))
        if "techniques" in s and not codes:
            rows.append((sid, "기법 코드", "techniques가 비어 있습니다"))
        lights.setdefault(s["scene"], set()).add((s.get("lighting") or "").strip())
    for sc, ls in lights.items():
        if len(ls) > 1:
            rows.append((f"씬 {sc}", "KB5 조명 통일", f"같은 씬의 lighting 문구가 {len(ls)}가지 — 씬 기준 톤이 흔들리면 클립 연결 때 깜빡입니다"))
    warn = len(rows)
    if write:
        L = ["# 시네마틱 점검 (샷 리스트, 크레딧 없음)", "", "Cinematique 3단 규칙으로 샷 리스트를 본 결과입니다. 표기·동작 어휘는 생성 때 자동으로 고치고, "
             "다축 무빙·조명 불일치는 조연출·카메라·조명감독이 샷 리스트에서 고칩니다.", ""]
        lb = sl.get("look_bible") or {}
        if lb:
            L += ["## 룩 바이블 (S0 잠금)", *[f"- {k}: {v}" for k, v in lb.items() if v], f"- 콘티에 붙는 문구: `{look_line(sl)}`", ""]
        used: dict[str, int] = {}
        for s in sl["shots"]:
            for c in s.get("techniques") or []:
                used[c.upper()] = used.get(c.upper(), 0) + 1
        if used:
            L += ["## 쓰인 기법", *[f"- {c} {name_of(c)} × {n}" for c, n in sorted(used.items())], ""]
        L += ["## 점검 결과", "| 컷 | 항목 | 내용 |", "|---|---|---|", *[f"| {a} | {b} | {c} |" for a, b, c in rows]] if rows else ["## 점검 결과", "문제 없음"]
        (out / "25_시네마틱점검.md").write_text("\n".join(L) + "\n", encoding="utf-8")
        print(f"시네마틱 점검: {warn}건 → 25_시네마틱점검.md")
    return {"warnings": warn, "rows": rows}


# ---------------------------------------------------------------- 실측 품질 게이트 (ffmpeg만)
GW, GH = 64, 36


def _gray_frames(src: Path, start: float, dur: float, fps: int = 24) -> list[bytes]:
    cmd = ["ffmpeg", "-loglevel", "error", "-ss", f"{max(0.0, start):.3f}", "-t", f"{dur:.3f}", "-i", str(src),
           "-vf", f"fps={fps},scale={GW}:{GH},format=gray", "-f", "rawvideo", "-"]
    r = subprocess.run(cmd, capture_output=True, check=False)
    n = GW * GH
    data = r.stdout
    return [data[i:i + n] for i in range(0, len(data) - n + 1, n)]


def _motion(frames: list[bytes]) -> float | None:
    if len(frames) < 2:
        return None
    diffs = [sum(abs(a - b) for a, b in zip(f1, f2)) / len(f1) for f1, f2 in zip(frames, frames[1:])]
    return sum(diffs) / len(diffs)


def _black(frames: list[bytes]) -> float | None:
    px = sorted(b for f in frames for b in f[::3])
    return px[int(len(px) * 0.02)] if px else None


def gates(out: Path, write: bool = True) -> dict:
    """CHK-CLP-01 끝 0.5초 정지: 클립 마지막 0.5초 움직임이 전체 평균의 40% 이하인가.
    CHK-COL-02 흑레벨: 같은 씬 컷끼리 하위 2% 밝기 차이가 13(약 5%) 이내인가."""
    import media
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    rows, black = [], {}
    for s in sl["shots"]:
        v = media._find_any(out / "media" / "video", s["shot_id"])
        if not v or v.suffix.lower() not in (".mp4", ".mov", ".webm", ".mkv"):
            continue
        d = media._duration(v) or 0
        if d < 1.2:
            continue
        whole = _motion(_gray_frames(v, 0, d, fps=12))
        tail = _motion(_gray_frames(v, d - 0.5, 0.5, fps=12))
        b = _black(_gray_frames(v, d / 2, 0.1, fps=4))
        ok = None if whole is None or tail is None else (tail <= max(0.6, whole * 0.4))
        rows.append({"shot_id": s["shot_id"], "scene": s["scene"], "motion": round(whole or 0, 2), "tail": round(tail or 0, 2),
                     "end_hold": ok, "black": b})
        if b is not None:
            black.setdefault(s["scene"], []).append((s["shot_id"], b))
    col = []
    for sc, xs in black.items():
        if len(xs) > 1:
            lo, hi = min(x[1] for x in xs), max(x[1] for x in xs)
            col.append({"scene": sc, "min": lo, "max": hi, "ok": hi - lo <= 13, "shots": [x[0] for x in xs]})
    res = {"clips": rows, "black": col,
           "CHK-CLP-01": "NA" if not rows else ("PASS" if all(r["end_hold"] is not False for r in rows) else "FAIL"),
           "CHK-COL-02": "NA" if not col else ("PASS" if all(c["ok"] for c in col) else "FAIL")}
    if write:
        L = ["# 품질 게이트 실측 (ffmpeg, 크레딧 없음)", "", "Cinematique 품질 게이트 중 화면에서 잴 수 있는 두 항목입니다. 나머지(축·시선·컷 온 액션·J/L컷·룸톤·LUT)는 최종 검수가 판정합니다.", "",
             f"- CHK-CLP-01 클립 끝 0.5초 정지: **{res['CHK-CLP-01']}** (마지막 0.5초 움직임 ≤ 클립 평균의 40%)",
             f"- CHK-COL-02 흑레벨 일치: **{res['CHK-COL-02']}** (같은 씬 컷끼리 하위 2% 밝기 차 ≤ 13)", "",
             "## 클립별", "| 컷 | 씬 | 평균 움직임 | 끝 0.5초 | 정지 | 흑레벨 |", "|---|---|---|---|---|---|"]
        L += [f"| {r['shot_id']} | {r['scene']} | {r['motion']} | {r['tail']} | {'✓' if r['end_hold'] else ('⚠ 편집 때 끝을 잘라 쓰거나 재생성' if r['end_hold'] is False else '-')} | {r['black']} |" for r in rows]
        if col:
            L += ["", "## 씬별 흑레벨", "| 씬 | 최저 | 최고 | 판정 |", "|---|---|---|---|"]
            L += [f"| {c['scene']} | {c['min']} | {c['max']} | {'✓' if c['ok'] else '⚠ grade.py 컬러 매칭 기준 컷 확인'} |" for c in col]
        (out / "26_품질게이트.md").write_text("\n".join(L) + "\n", encoding="utf-8")
        print(f"품질 게이트 실측: 끝 정지 {res['CHK-CLP-01']} · 흑레벨 {res['CHK-COL-02']} → 26_품질게이트.md")
    return res


# ---------------------------------------------------------------- 시트 변환
def _rows(ws) -> list[list[str]]:
    return [["" if c is None else str(c).strip() for c in r] for r in ws.iter_rows(values_only=True)]


def _code_rows(ws, pattern: str) -> list[list[str]]:
    rx = re.compile(pattern)
    return [r for r in _rows(ws) if r and rx.match(r[0])]


def _section(ws, title_kw: str) -> list[list[str]]:
    rows, on, out = _rows(ws), False, []
    for r in rows:
        if r[0].startswith("["):
            if on:
                break
            on = title_kw in r[0]
            continue
        if on and any(r):
            out.append(r)
    return out[1:]  # 머리 행 제외


def import_xlsx(path: Path) -> dict:
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    sh = {ws.title: ws for ws in wb.worksheets}

    def pick(prefix):
        return next(ws for t, ws in sh.items() if t.startswith(prefix))

    tech = [dict(zip(["code", "category", "num", "name", "stage", "stage2", "desc", "prompt", "note"], r))
            for r in _code_rows(pick("02_"), r"^(CW|LT|CP|ED|ST|FX|GS)\d{3}$")]
    for t in tech:
        t.pop("num", None)
    d = {
        "_note": "Cinematique 3단 프로덕션 파이프라인 (사용자 제공 시트에서 변환: python cine.py import <xlsx>). 여러 작품에 공통인 촬영·조명·구도·편집·스토리텔링 기법 사전. "
                 "작품 고유 내용은 넣지 않는다.",
        "techniques": tech,
        "cameras": [dict(zip(["code", "maker", "model", "sensor", "format", "anamorphic", "stage", "prompt", "note"], r))
                    for r in _code_rows(pick("03_"), r"^CAM-[DA]\d{3}$")],
        "luts": [dict(zip(["code", "name", "family", "tone", "genre", "stage", "prompt", "note"], r))
                 for r in _code_rows(pick("04_"), r"^LUT-\d{2}$")],
        "film_stocks": [dict(zip(["code", "name", "maker", "spec", "temp", "grain", "stage", "prompt", "note"], r))
                        for r in _code_rows(pick("06_"), r"^FS-\d{3}$")],
        "lenses": [dict(zip(["code", "type", "focal", "aperture", "use", "stage", "prompt", "note"], r))
                   for r in _code_rows(pick("07_"), r"^LNS-\d{3}$")],
        "pipeline": [dict(zip(["stage", "name", "controls", "codes", "include", "exclude", "gate", "output"], r))
                     for r in _section(pick("01_"), "3단 프로덕션 파이프라인")],
        "kling_blocks": [dict(zip(["id", "name", "controls", "stage", "formula", "tip", "note", "links"], r))
                         for r in _section(pick("01_"), "Kling")],
        "edt": [dict(zip(["id", "rule", "when", "how", "gate", "links", "output", "priority"], r))
                for r in _section(pick("01_"), "EDT")],
        "gates": [dict(zip(["domain", "code", "check", "stage", "pass"], r[:5])) for r in _section(pick("05_"), "품질 게이트")],
        "terminology": [dict(zip(["item", "target", "current", "rule", "stage", "priority"], r))
                        for r in _section(pick("00_"), "용어 표준화")],
        "examples": [dict(zip(["shot", "role", "blocks", "s1", "s2", "s3", "spec"], r)) for r in _section(pick("05_"), "프롬프트 빌더")],
    }
    for k in ("pipeline", "kling_blocks", "edt", "gates", "terminology", "examples"):
        d[k] = [r for r in d[k] if any(r.values())]
    LIB.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("cinematique.json: " + ", ".join(f"{k} {len(v)}" for k, v in d.items() if isinstance(v, list)))
    return d


def main() -> None:
    ap = argparse.ArgumentParser(description="시네마틱 사전 (Cinematique)")
    ap.add_argument("command", choices=["import", "show", "export", "lint", "gates"])
    ap.add_argument("arg", nargs="?")
    a = ap.parse_args()
    if a.command == "import":
        if not a.arg:
            raise SystemExit("사용법: python cine.py import <xlsx>")
        import_xlsx(Path(a.arg))
    elif a.command == "show":
        q = (a.arg or "").upper()
        if not q:
            print(brief())
        elif get(q):
            print(json.dumps(get(q), ensure_ascii=False, indent=2))
        else:
            for c, r in index().items():
                if c.startswith(q):
                    print(f"{c}  {name_of(c)}")
    else:
        if not a.arg:
            raise SystemExit(f"사용법: python cine.py {a.command} <폴더>")
        out = Path(a.arg)
        if a.command == "export":
            print(f"시네마틱 사전 → {export(out)}")
        elif a.command == "lint":
            lint(out)
        else:
            gates(out)


if __name__ == "__main__":
    main()
