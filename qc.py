"""QC: 기술 검수, 최종 컷 검수(Claude가 완성본 프레임을 보고 판단), 컴플라이언스(권리·정책·AI 생성 표기).

  python qc.py tech       output/내작품   # 11_기술QC.md  — 규격·검은 화면·멈춤·무음·음량·자막 가독성
  python qc.py final      output/내작품   # 13_최종컷검수.md — 흐름·리듬·컷 연결·첫 3초·자막 가독성
  python qc.py compliance output/내작품   # 12_컴플라이언스.md + media/deliver/disclosure.json
※ 컴플라이언스 결과는 위험 신호를 찾는 사전 점검이며 법률 자문이 아닙니다.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

import media
from elements import element_book
from roles import ROLES

ED = {"width": 1280, "height": 720, "fps": 24, "loudness_lufs": -14, "true_peak_db": -1.5, **media.CONFIG.get("edit", {})}
MODEL = "claude-opus-5-5"


def _probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True)
    return json.loads(out.stdout or "{}")


def _detect(path: Path, af: str | None = None, vf: str | None = None) -> str:
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path)]
    if vf:
        cmd += ["-vf", vf]
    if af:
        cmd += ["-af", af]
    cmd += ["-f", "null", "-"]
    return subprocess.run(cmd, capture_output=True, text=True).stderr


def _intervals(log: str, key: str) -> list[tuple[float, float]]:
    starts = [float(x) for x in re.findall(rf"{key}_start:\s*([\d.]+)", log)]
    ends = [float(x) for x in re.findall(rf"{key}_end:\s*([\d.]+)", log)]
    return list(zip(starts, ends + [float("nan")] * (len(starts) - len(ends))))


def _still_ranges(out: Path) -> list[tuple[float, float, str]]:
    p = out / "media" / "편집표.csv"
    if not p.exists():
        return []
    import csv
    res = []
    with p.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            mm, ss = r["시작"].split(":")
            st = int(mm) * 60 + float(ss)
            if r["소스 종류"] != "영상":
                res.append((st, st + float(r["길이(초)"]), r["shot_id"]))
    return res


# ---------------------------------------------------------------- 기술 QC
def tech(out: Path) -> str:
    """반환: pass | warn | fail"""
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg가 필요합니다.")
    m = out / "media"
    target = m / "master.mp4" if (m / "master.mp4").exists() else m / "rough_cut.mp4"
    if not target.exists():
        raise SystemExit("검사할 영상이 없습니다 (master.mp4 또는 rough_cut.mp4).")
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    results: list[tuple[str, str, str]] = []  # (상태, 항목, 내용)

    def add(ok: str, item: str, detail: str) -> None:
        results.append((ok, item, detail))

    info = _probe(target)
    v = next((s for s in info.get("streams", []) if s["codec_type"] == "video"), None)
    a = next((s for s in info.get("streams", []) if s["codec_type"] == "audio"), None)
    dur = float(info.get("format", {}).get("duration", 0))
    planned = sum(s["duration_sec"] for s in media.cut_shots(sl))
    if v:
        num, den = (v.get("r_frame_rate", "0/1").split("/") + ["1"])[:2]
        fps = float(num) / float(den or 1)
        add("pass" if (v["width"], v["height"]) == (ED["width"], ED["height"]) else "fail", "해상도",
            f"{v['width']}x{v['height']} (목표 {ED['width']}x{ED['height']})")
        add("pass" if abs(fps - ED["fps"]) < 0.01 else "fail", "프레임레이트", f"{fps:.3f} (목표 {ED['fps']})")
        add("pass" if v.get("codec_name") == "h264" and v.get("pix_fmt") == "yuv420p" else "warn", "코덱",
            f"{v.get('codec_name')} / {v.get('pix_fmt')} (권장 h264 / yuv420p)")
    else:
        add("fail", "영상 트랙", "없음")
    add("pass" if a else "fail", "오디오 트랙", f"{a.get('codec_name')} {a.get('sample_rate')}Hz {a.get('channels')}ch" if a else "없음")
    add("pass" if abs(dur - planned) <= 1.0 else "warn", "길이", f"{dur:.1f}초 (샷 리스트 합계 {planned}초)")

    stills = _still_ranges(out)

    def in_still(a0: float, b0: float) -> str | None:
        return next((sid for s0, s1, sid in stills if a0 >= s0 - 0.2 and (b0 != b0 or b0 <= s1 + 0.2)), None)

    blacks = _intervals(_detect(target, vf="blackdetect=d=0.5:pix_th=0.10"), "black")
    add("pass" if not blacks else "warn", "검은 화면", ", ".join(f"{x:.1f}~{y:.1f}초" for x, y in blacks) or "없음")
    freezes = [(x, y) for x, y in _intervals(_detect(target, vf="freezedetect=n=0.003:d=2"), "freeze")
               if not in_still(x, y)]
    add("pass" if not freezes else "warn", "멈춘 화면 (의도한 정지 화면 컷 제외)",
        ", ".join(f"{x:.1f}~{y:.1f}초" for x, y in freezes) or "없음")
    if a:
        sil = _intervals(_detect(target, af="silencedetect=n=-50dB:d=2"), "silence")
        add("pass" if not sil else "warn", "무음 구간 (2초 이상)", ", ".join(f"{x:.1f}~{y:.1f}초" for x, y in sil) or "없음")
        log = _detect(target, af=f"loudnorm=I={ED['loudness_lufs']}:TP={ED['true_peak_db']}:print_format=json")
        js = json.loads(log[log.rfind("{"):log.rfind("}") + 1] or "{}")
        if js:
            li, tp = float(js["input_i"]), float(js["input_tp"])
            add("pass" if abs(li - ED["loudness_lufs"]) <= 1.5 else "warn", "통합 음량", f"{li:.1f} LUFS (목표 {ED['loudness_lufs']})")
            add("pass" if tp <= ED["true_peak_db"] + 0.5 else "fail", "트루 피크", f"{tp:.1f} dBTP (상한 {ED['true_peak_db']})")

    srt = m / "subtitles.srt"
    if srt.exists():
        cues = re.findall(r"(\d\d):(\d\d):(\d\d),(\d{3}) --> (\d\d):(\d\d):(\d\d),(\d{3})\n(.+?)(?:\n\n|\Z)", srt.read_text(encoding="utf-8"), re.S)
        issues = []
        prev_end = 0.0
        for c in cues:
            st = int(c[0]) * 3600 + int(c[1]) * 60 + int(c[2]) + int(c[3]) / 1000
            en = int(c[4]) * 3600 + int(c[5]) * 60 + int(c[6]) + int(c[7]) / 1000
            text = c[8].strip()
            chars = len(text.replace(" ", ""))
            if en - st < 0.8:
                issues.append(f"너무 짧음({en - st:.1f}초): {text[:12]}")
            if chars / max(0.1, en - st) > 12:  # 한국어 권장 초당 글자 수 약 12자 이하
                issues.append(f"읽기 속도 빠름({chars / (en - st):.0f}자/초): {text[:12]}")
            if max(len(x) for x in text.splitlines()) > 20:
                issues.append(f"한 줄이 김(20자 초과): {text[:12]}")
            if st < prev_end - 0.01:
                issues.append(f"자막 겹침: {text[:12]}")
            prev_end = en
        add("pass" if not issues else "warn", f"자막 ({len(cues)}개)", "; ".join(issues[:8]) or "이상 없음")
    else:
        add("warn", "자막", "subtitles.srt 없음")

    clip_issues = []
    for s in sl["shots"]:
        f = media._find_any(m / "video", s["shot_id"])
        if f:
            ci = _probe(f)
            cv = next((x for x in ci.get("streams", []) if x["codec_type"] == "video"), None)
            cd = float(ci.get("format", {}).get("duration", 0))
            if not cv:
                clip_issues.append(f"{s['shot_id']}: 영상 트랙 없음")
            elif cd + 0.3 < s["duration_sec"]:
                clip_issues.append(f"{s['shot_id']}: 소스 {cd:.1f}초 < 계획 {s['duration_sec']}초 (마지막 프레임으로 늘림)")
    add("pass" if not clip_issues else "warn", "개별 클립", "; ".join(clip_issues[:8]) or "이상 없음")

    status = "fail" if any(r[0] == "fail" for r in results) else "warn" if any(r[0] == "warn" for r in results) else "pass"
    icon = {"pass": "✅", "warn": "⚠️", "fail": "❌"}
    lines = [f"# 기술 QC — {icon[status]} {status.upper()}", "", f"대상: {target.relative_to(out)}", "",
             "| 상태 | 항목 | 결과 |", "|---|---|---|", *[f"| {icon[o]} | {i} | {d} |" for o, i, d in results]]
    (out / "11_기술QC.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"기술 QC: {status} → {out / '11_기술QC.md'}")
    return status


# ---------------------------------------------------------------- 프레임 추출
def _frames_at(video: Path, times: list[tuple[str, float]], folder: Path) -> list[tuple[str, Path]]:
    folder.mkdir(parents=True, exist_ok=True)
    res = []
    for label, t in times:
        dst = folder / f"{label}.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", "scale=640:-2", str(dst)], check=False)
        if dst.exists():
            res.append((label, dst))
    return res


def _claude(content: list, schema: dict, max_tokens: int = 16000) -> dict | None:
    import anthropic
    resp = anthropic.Anthropic().beta.messages.create(
        model=MODEL, max_tokens=max_tokens, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": content}])
    if resp.stop_reason != "end_turn":
        print(f"  응답이 완료되지 않았습니다 (stop_reason={resp.stop_reason}).")
        return None
    return json.loads(next(b.text for b in resp.content if b.type == "text"))


# ---------------------------------------------------------------- 최종 컷 검수
FINAL_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer", "description": "완성도 1~10"},
        "hook": {"type": "string", "description": "첫 3초 평가"},
        "ending": {"type": "string", "description": "마지막 컷·여운 평가"},
        "pacing": {"type": "string", "description": "흐름·리듬 평가"},
        "emotion": {
            "type": "array", "description": "핵심 컷과 감정 목표가 약한 컷의 감정 목표 달성도",
            "items": {"type": "object", "properties": {
                "shot_id": {"type": "string"}, "score": {"type": "integer", "description": "1~5 (5=한눈에 읽힘)"},
                "note": {"type": "string"}},
                "required": ["shot_id", "score", "note"], "additionalProperties": False},
        },
        "retention": {
            "type": "array", "description": "기획의 리텐션 가설 지점마다(없으면 첫 3초·15초·중간·마지막) 관객을 붙잡는 정도",
            "items": {"type": "object", "properties": {
                "sec": {"type": "number", "description": "완성본 기준 시점(초)"}, "point": {"type": "string"},
                "score": {"type": "integer", "description": "1~5 (5=이탈 없음)"}, "note": {"type": "string"}},
                "required": ["sec", "point", "score", "note"], "additionalProperties": False},
        },
        "gates": {
            "type": "array", "description": "Cinematique 품질 게이트(CHK-…) 판정 — 아래 목록의 모든 코드. 실측값이 있으면 그대로 따른다",
            "items": {"type": "object", "properties": {
                "code": {"type": "string"}, "result": {"type": "string", "enum": ["PASS", "FAIL", "NA"]}, "note": {"type": "string"}},
                "required": ["code", "result", "note"], "additionalProperties": False},
        },
        "notes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "shot_id": {"type": "string"},
                    "issue": {"type": "string", "enum": ["continuity", "screen_direction", "color_jump", "pacing",
                                                         "story_clarity", "subtitle", "visual_defect", "lip_sync", "other"]},
                    "detail": {"type": "string"},
                    "action": {"type": "string", "enum": ["trim", "extend", "reorder", "regenerate", "recolor", "keep"]},
                    "prompt_fix": {"type": "string", "description": "regenerate일 때 영어 보완 문구"},
                },
                "required": ["shot_id", "issue", "detail", "action", "prompt_fix"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["score", "hook", "ending", "pacing", "emotion", "retention", "gates", "notes"],
    "additionalProperties": False,
}


def retention_hypothesis(out: Path) -> str:
    """기획안(최종 > v1)의 '리텐션 가설' 섹션과 품질 기준·오프닝 섹션 (v0.4.0). 없으면 빈 문자열."""
    import re
    for name in ("05_최종기획안.md", "01_기획안_v1.md"):
        p = out / name
        if not p.exists():
            continue
        t = p.read_text(encoding="utf-8")
        parts = [m.group(0).strip() for m in re.finditer(r"(?ms)^#{2,3}\s*[^\n]*(리텐션|품질 기준|오프닝)[^\n]*\n.*?(?=^#{1,3}\s|\Z)", t)]
        if parts:
            return f"## 기획의 품질 기준·리텐션 가설 ({name})\n" + "\n\n".join(parts)[:4000]
    return ""


def gate_brief(out: Path) -> str:
    """v0.4.5 Cinematique 품질 게이트 목록 + 실측(26_품질게이트.md, cine.gates)을 검수 지시에 넣는다."""
    import cine
    gs = cine.load().get("gates", [])
    if not gs:
        return ""
    L = ["## 품질 게이트 (gates에 코드마다 PASS/FAIL/NA)", *[f"- {g['code']} {g['domain']}: {g['check']} — 합격: {g['pass']}" for g in gs]]
    try:
        r = cine.gates(out, write=True)
        L.append(f"- 실측: CHK-CLP-01 끝 0.5초 정지 {r['CHK-CLP-01']}"
                 + (f" (정지 안 된 컷: {', '.join(c['shot_id'] for c in r['clips'] if c['end_hold'] is False)})" if r['CHK-CLP-01'] == 'FAIL' else "")
                 + f" · CHK-COL-02 흑레벨 {r['CHK-COL-02']}"
                 + (f" (씬 {', '.join(str(c['scene']) for c in r['black'] if not c['ok'])})" if r['CHK-COL-02'] == 'FAIL' else ""))
    except Exception as e:  # 실측 실패는 검수를 막지 않는다
        L.append(f"- 실측 건너뜀: {e}")
    return "\n".join(L)


def final_review(out: Path) -> dict | None:
    import csv
    m = out / "media"
    video = m / "master.mp4" if (m / "master.mp4").exists() else m / "rough_cut.mp4"
    with (m / "편집표.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    times = []
    for r in rows:
        mm, ss = r["시작"].split(":")
        st, d = int(mm) * 60 + float(ss), float(r["길이(초)"])
        times += [(f"{r['shot_id']}_in", st + 0.15), (f"{r['shot_id']}_out", st + d - 0.2)]
    frames = _frames_at(video, times, m / "final_frames")
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    shots = {s["shot_id"]: s for s in sl["shots"]}
    checks = "\n".join(f"[{ROLES[k]['name']}] " + " / ".join(ROLES[k]["qc"])
                       for k in ("pd", "director", "editor", "dop", "gaffer", "sound", "composer", "techsup", "ad"))
    import genres
    gq = genres.qc_questions(out)
    if gq:
        checks += "\n[장르] " + " / ".join(gq)
    content = [{"type": "text", "text": (
        "당신은 PD·감독·카메라 감독·조연출로 구성된 최종 시사 팀입니다. 아래는 완성본의 컷별 시작/끝 프레임과 편집 정보입니다. "
        "컷이 이어질 때 화면 방향(180도 축, 인물 좌우 위치, 시선 매칭, 이동 방향 — 샷 리스트 blocking과 비교), 동작 연결, 점프컷, "
        "색감 튐, 인물·의상 연속성, 흐름과 리듬, 이야기 전달, 화면 자막 가독성, "
        "첫 3초 후킹과 마지막 여운을 평가하고 컷별 조치를 제안하세요. 문제가 없는 컷은 notes에 넣지 않습니다.\n"
        "결함만 보지 말고 핵심 컷과 감정이 약한 컷은 emotion에 감정 목표 달성도(1~5)를 매깁니다. "
        "편집으로 풀 수 있는 문제(늘어짐·급함·컷 포인트)는 regenerate가 아니라 trim/extend/reorder로 제안합니다(재생성보다 싸다).\n"
        "retention에는 기획의 리텐션 가설 지점마다(가설이 없으면 첫 3초·15초·중간·마지막) 관객이 남을지 1~5로 매기고, 품질 기준 레퍼런스에서 가져오기로 한 것이 보이는지 note에 씁니다.\n\n"
        f"검수 기준:\n{checks}\n\n{retention_hypothesis(out)}\n\n{gate_brief(out)}")}]
    for label, path in frames:
        sid = label.rsplit("_", 1)[0]
        s = shots.get(sid, {})
        if label.endswith("_in"):
            content.append({"type": "text", "text": f"[{sid}] 씬 {s.get('scene')} · {s.get('summary', '')} · 감정: "
                                                      f"{s.get('emotion', '')} · 방향: {s.get('blocking', '')} · 대사: {' / '.join(d['line'] for d in s.get('dialogue', []))}"})
        content += [{"type": "text", "text": label}, media._image_block(path)]
    # Gemini용: 프레임 대신 완성본 영상 전체(소리 포함) + 편집표 타임코드
    table = "\n".join(f"{r['shot_id']} {r['시작']} ({r['길이(초)']}초) · 씬 {shots.get(r['shot_id'], {}).get('scene')} · "
                      f"{shots.get(r['shot_id'], {}).get('summary', '')} · 대사: "
                      f"{' / '.join(d['line'] for d in shots.get(r['shot_id'], {}).get('dialogue', []))}" for r in rows)
    gem = [{"type": "text", "text": content[0]["text"].replace(
        "아래는 완성본의 컷별 시작/끝 프레임과 편집 정보입니다.",
        "아래는 완성본 영상 전체(소리 포함)와 편집표입니다. 편집표의 시작 시각으로 컷을 구분해 shot_id를 정확히 쓰세요. "
        "컷 안의 움직임 끊김·모핑, 립싱크, 대사·효과음·음악 균형, 컷 길이 리듬도 함께 봅니다.") + f"\n\n## 편집표\n{table}"},
           {"type": "video", "path": str(video)}]
    import llm
    qd = m / "qc"
    qd.mkdir(parents=True, exist_ok=True)
    first = qd / "final_first.json"
    if first.exists() and first.stat().st_mtime >= video.stat().st_mtime:
        data = json.loads(first.read_text(encoding="utf-8"))  # 1차 결과 재사용 (결정만 남은 경우)
    else:
        data = llm.structured(content, FINAL_SCHEMA, "final_first", out, "final_review", gemini_content=gem)
        if not data:
            return None
        first.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    regen_ids = {n["shot_id"] for n in data["notes"] if n["action"] == "regenerate"}
    if regen_ids and data.get("_by") in ("minimax", "gemini") and llm.route("final_decision", "final_review", "pd", out) == "claude":
        extra = []
        for label, path in frames:
            if label.rsplit("_", 1)[0] in regen_ids:
                extra += [{"type": "text", "text": label}, media._image_block(path)]
        dec = llm.decide(data, f"최종 컷 검수 1차 결과 중 재생성 제안 {len(regen_ids)}컷({', '.join(sorted(regen_ids))})을 "
                               "실제로 다시 만들지 결정한다 (불필요하면 action을 keep/trim 등으로 바꿈).",
                         FINAL_SCHEMA, "final_decision", out, "final_review", extra=extra)  # 세션 모드면 NeedsClaude
        if dec:
            data = dec
    lines = [f"# 최종 컷 검수 — {data['score']}/10", "", f"(판정: {data.get('_by', '?')})", "", f"- 첫 3초: {data['hook']}", f"- 엔딩: {data['ending']}",
             f"- 흐름: {data['pacing']}", ""]
    if data.get("emotion"):
        avg = sum(e["score"] for e in data["emotion"]) / len(data["emotion"])
        lines += [f"## 감정 목표 달성도 (평균 {avg:.1f} / 5)", "| 컷 | 감정 목표 | 달성도 | 메모 |", "|---|---|---|---|",
                  *[f"| {e['shot_id']} | {shots.get(e['shot_id'], {}).get('emotion', '')} | {e['score']} | {e['note']} |"
                    for e in sorted(data["emotion"], key=lambda e: e["score"])], ""]
    if data.get("retention"):
        lines += ["## 리텐션 가설 점검", "| 시점 | 지점 | 붙잡는 정도 | 메모 |", "|---|---|---|---|",
                  *[f"| {r['sec']:g}초 | {r['point']} | {r['score']} / 5 | {r['note']} |" for r in sorted(data["retention"], key=lambda r: r["sec"])], ""]
    if data.get("gates"):
        fails = [g for g in data["gates"] if g["result"] == "FAIL"]
        lines += [f"## 품질 게이트 (Cinematique CHK — 실패 {len(fails)})", "| 코드 | 판정 | 메모 |", "|---|---|---|",
                  *[f"| {g['code']} | {g['result']} | {g['note']} |" for g in data["gates"]], ""]
    lines += ["| 컷 | 문제 | 내용 | 조치 |", "|---|---|---|---|"]
    lines += [f"| {n['shot_id']} | {n['issue']} | {n['detail']} | {n['action']} |" for n in data["notes"]]
    (out / "13_최종컷검수.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    regen = [n for n in data["notes"] if n["action"] == "regenerate"]
    if regen:  # 영상 재생성 대상으로 review_video.json에 기록 (이미지 검수 기록과 따로)
        rv = m / "review_video.json"
        rv.write_text(json.dumps([{"name": n["shot_id"], "verdict": "retake", "issues": [n["detail"]],
                                   "prompt_fix": n["prompt_fix"], "by": data.get("_by")} for n in regen],
                                 ensure_ascii=False, indent=2),
                      encoding="utf-8")
    print(f"최종 컷 검수: {data['score']}/10, 조치 {len(data['notes'])}건 (재생성 {len(regen)}) → {out / '13_최종컷검수.md'}")
    return data


# ---------------------------------------------------------------- 컴플라이언스
COMPLIANCE_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["pass", "needs_fix", "block"]},
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": ["real_person_likeness", "trademark_logo", "copyrighted_work",
                                                            "music_rights", "sensitive_content", "minors", "misinformation",
                                                            "platform_policy", "other"]},
                    "where": {"type": "string", "description": "shot_id, 씬 번호 또는 문서"},
                    "detail": {"type": "string"},
                    "fix": {"type": "string"},
                    "severity": {"type": "string", "enum": ["low", "medium", "high"]},
                },
                "required": ["category", "where", "detail", "fix", "severity"],
                "additionalProperties": False,
            },
        },
        "disclosure_ko": {"type": "string", "description": "영상 설명란·엔딩에 넣을 AI 생성 고지 문구 (한국어)"},
        "disclosure_en": {"type": "string"},
        "platform_labels": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"platform": {"type": "string"}, "setting": {"type": "string",
                                                                           "description": "업로드 시 켜야 할 AI·합성 콘텐츠 표기 설정"}},
                "required": ["platform", "setting"],
                "additionalProperties": False,
            },
        },
        "rating_note": {"type": "string", "description": "연령 적합성 메모"},
    },
    "required": ["verdict", "issues", "disclosure_ko", "disclosure_en", "platform_labels", "rating_note"],
    "additionalProperties": False,
}


def compliance(out: Path, confirm_always: bool = False) -> dict | None:
    """1차 점검(MiniMax) → 문제가 있거나 confirm_always면 Claude가 판정을 확정 (세션 모드면 NeedsClaude)."""
    import llm
    m = out / "media"
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    script = (out / "04_시나리오.md").read_text(encoding="utf-8")[:60000] if (out / "04_시나리오.md").exists() else ""
    content = [{"type": "text", "text": (
        "당신은 영상 배급 전 컴플라이언스 검토 담당입니다. 법률 자문이 아니라 위험 신호를 찾는 사전 점검입니다. "
        "시나리오, 엘리먼트 북, 샷 리스트, 대표 화면을 보고 다음을 확인하세요: 실존 인물(유명인 포함)과 닮은 얼굴·이름, "
        "실제 브랜드·로고·상표 노출, 기존 작품의 캐릭터·장면·대사 차용, 음악 권리(사용한 음악 큐의 출처), "
        "폭력·혐오·성적 표현 등 민감 요소, 미성년자 묘사, 실제 사건·인물에 대한 오해 소지, 플랫폼 정책. "
        "AI로 만든 사실적인 영상이므로 플랫폼별 AI·합성 콘텐츠 표기 방법과 설명란 고지 문구를 제안하세요. "
        "high 심각도 문제가 있으면 block, 고치면 되는 문제는 needs_fix.\n\n"
        f"## 시나리오\n{script}\n\n## 엘리먼트 북\n{element_book(sl)}\n\n"
        "## 샷 리스트\n" + "\n".join(f"{s['shot_id']} 씬{s['scene']}: {s['summary']} / 음악: {s.get('music_cue', '')}"
                                    for s in sl["shots"]))}]
    imgs = sorted((m / "final_frames").glob("*_in.jpg"))[:20] or sorted((m / "images").glob("S*.png"))[:20]
    for f in imgs:
        content += [{"type": "text", "text": f.stem}, media._image_block(f)]
    qd = m / "qc"
    qd.mkdir(parents=True, exist_ok=True)
    first = qd / ("compliance_first_final.json" if confirm_always else "compliance_first.json")
    if first.exists():
        data = json.loads(first.read_text(encoding="utf-8"))
    else:
        data = llm.structured(content, COMPLIANCE_SCHEMA, "compliance_first", out, "compliance")
        if not data:
            return None
        first.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    need = confirm_always or data["verdict"] != "pass" or data["issues"]
    if data.get("_by") == "minimax" and need and llm.route("compliance_decision", "compliance", "pd", out) == "claude":
        dec = llm.decide(data, "컴플라이언스 1차 점검 결과를 확인해 판정(pass/needs_fix/block)과 문제 목록, 고지 문구를 확정한다. "
                               "놓친 위험이 있으면 추가한다.", COMPLIANCE_SCHEMA, "compliance_decision", out, "compliance",
                         extra=content)
        if dec:
            data = dec
    first.unlink(missing_ok=True)
    (m / "deliver").mkdir(parents=True, exist_ok=True)
    (m / "deliver" / "disclosure.json").write_text(json.dumps({k: data[k] for k in (
        "disclosure_ko", "disclosure_en", "platform_labels", "rating_note")}, ensure_ascii=False, indent=2), encoding="utf-8")
    icon = {"pass": "✅ 통과", "needs_fix": "⚠️ 수정 필요", "block": "⛔ 배급 보류"}
    lines = [f"# 컴플라이언스 사전 점검 — {icon[data['verdict']]}", "", f"(판정: {data.get('_by', '?')}) ※ 법률 자문이 아닌 위험 신호 점검입니다. "
             "상업 배급 전에는 전문가 확인을 권합니다.", "", "| 심각도 | 분류 | 위치 | 내용 | 조치 |", "|---|---|---|---|---|"]
    lines += [f"| {i['severity']} | {i['category']} | {i['where']} | {i['detail']} | {i['fix']} |" for i in data["issues"]]
    lines += ["", "## AI 생성 고지", f"- 한국어: {data['disclosure_ko']}", f"- English: {data['disclosure_en']}", "",
              "## 플랫폼 표기 설정", *[f"- {p['platform']}: {p['setting']}" for p in data["platform_labels"]], "",
              f"## 연령 적합성\n{data['rating_note']}"]
    (out / "12_컴플라이언스.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"컴플라이언스: {data['verdict']} (문제 {len(data['issues'])}건) → {out / '12_컴플라이언스.md'}")
    return data


def main() -> None:
    ap = argparse.ArgumentParser(description="QC")
    ap.add_argument("command", choices=["tech", "final", "compliance"])
    ap.add_argument("out_dir")
    a = ap.parse_args()
    out = Path(a.out_dir)
    {"tech": tech, "final": final_review, "compliance": compliance}[a.command](out)


if __name__ == "__main__":
    main()
