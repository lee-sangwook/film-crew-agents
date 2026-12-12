"""컷 목적별 제작 방식 + 드래프트 → 최종 (v0.5.6).

두 작품을 비교해 보니, 연출이 자연스러웠던 쪽은 대사 컷을 '소리 포함 영상'(대사·동기 효과음을 영상과 함께 생성 → 입 모양·호흡·리듬이
연기와 맞음)으로 만들었고, 부자연스러웠던 쪽은 무음 영상 + 후반 더빙, 정지 리액션 컷 다수, 한 클립을 여러 편집 컷으로 쪼개 쓰는 방식이었다.
그래서 컷마다 목적에 맞는 제작 방식(production)을 정하고, 비싼 컷은 싸게 미리 보고(드래프트) 통과한 것만 고해상도로 확정한다.

방식 (샷의 `production` 필드, 없으면 classify가 정함)
  hero      핵심 컷(정점·얼굴·썸네일). Seedance 2.5 드래프트(480p) → 감독·편집 검토 → 같은 작업을 최종 해상도로 확정(draft_job_id)
  dialogue  화면에 말하는 얼굴이 보이는 일반 컷. 소리 포함 생성(대사·립싱크·동기 효과음) — 저가 모델이라 드래프트 없이 바로
  motion    대사 없는 인물 동작 컷. 저가 모델, 동기 효과음만
  insert    손·소품·화면 인서트. 같은 계열의 무음 생성
  longtake  (명시할 때만) 첫·끝·중간 키프레임으로 이어지는 긴 동작·원테이크 — Kling 4.0, 소리 없음, 씬 단위로만
  still     공간 설정·의도한 정지. 콘티 이미지 + 후반 푸시(크레딧 0) — 비율 상한(max_still_ratio)
  reuse     이미 만든 클립의 구간 재사용(`reuse_of`) — 크레딧 0
  offscreen 소리로 대신하는 컷(audio_replace, v0.5.2) — 크레딧 0

  python production.py report <폴더>                           방식 배정·견적·자연스러움 경고 → 28_제작방식.md
  python production.py drafts <폴더>                           드래프트 현황·만료일 → 29_드래프트검토.md (프레임 추출)
  python production.py decide <폴더> <컷> approve|redraft [--fix "영어 보완 문구"]
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
MODES = ("hero", "dialogue", "motion", "insert", "longtake", "still", "reuse", "offscreen")
FREE = ("still", "reuse", "offscreen")
MODE_KO = {"hero": "핵심(드래프트→최종)", "dialogue": "대사·립싱크", "motion": "동작", "insert": "인서트", "longtake": "긴 동작·원테이크",
           "still": "정지+후반 푸시", "reuse": "재사용", "offscreen": "소리로 대체"}
ROUTE = {"hero": "video_hero", "dialogue": "video_dialogue", "motion": "video_motion", "insert": "video_insert",
         "longtake": "video_longtake"}  # longtake는 명시할 때만 (v0.5.7, 첫·끝·중간 키프레임으로 이어지는 긴 동작)
DEFAULTS = {"enabled": True, "draft_modes": ["hero"], "draft_expiry_days": 7, "max_still_ratio": 0.15, "native_audio": True,
            "retake_factor": 1.4}


def cfg() -> dict:
    c = json.loads((ROOT / "media_config.json").read_text(encoding="utf-8")).get("production", {})
    return {**DEFAULTS, **{k: v for k, v in c.items() if not k.startswith("_")}}


_OUT: Path | None = None  # report(out)가 정하면 작품 credit_policy.json 덮어쓰기(modelcheck apply 포함)를 따른다


def prices() -> dict:
    if _OUT is not None:
        import credits
        return credits.policy(_OUT).get("production_prices", {})
    return json.loads((ROOT / "credit_policy.json").read_text(encoding="utf-8")).get("production_prices", {})


# ---------------------------------------------------------------- 분류
def speakers_on_screen(shot: dict) -> list[str]:
    chars = set(shot.get("characters") or [])
    return list(dict.fromkeys(d["character"] for d in shot.get("dialogue") or []
                              if d.get("character") in chars and not d.get("offscreen") and (d.get("line") or "").strip()))


def classify(shot: dict) -> str:
    if shot.get("production") in MODES:
        return shot["production"]
    if shot.get("reuse_of"):
        return "reuse"
    if shot.get("audio_replace"):
        return "offscreen"
    if shot.get("skip_video") or shot.get("still_ok"):
        return "still"
    if shot.get("tier") == "key":
        return "hero"
    if speakers_on_screen(shot):
        return "dialogue"
    if shot.get("shot_role") == "insert" or not shot.get("characters"):
        return "insert"
    return "motion"


def is_free(shot: dict) -> bool:
    return classify(shot) in FREE


# ---------------------------------------------------------------- 영상 프롬프트 (소리·속도 — 실제 제작에서 검증된 문구)
def audio_block(sl: dict, shot: dict) -> tuple[str, bool]:
    """(프롬프트에 덧붙일 문구, generate_audio). 화면 속 화자의 대사는 영상과 함께 생성해 입 모양·호흡을 맞춘다."""
    mode = classify(shot)
    parts = ["Real-time natural speed, no slow motion", "Keep the exact start frame composition"]
    if mode in ("insert", "longtake") or not cfg()["native_audio"]:
        return ". ".join(parts + ["No speech, no music"]) + ".", False
    voices = {c["name"]: c.get("voice", "") for c in sl.get("characters", [])}
    on = set(speakers_on_screen(shot))
    lines = []
    for d in shot.get("dialogue") or []:
        if d.get("character") in on:
            v = voices.get(d["character"], "")
            lines.append(f'{d["character"]}{" (" + v + ")" if v else ""} says "{d["line"].strip()}"'
                         + (f", {d['delivery']}" if d.get("delivery") else ""))
    sfx = (shot.get("sfx") or "").strip()
    sync = f"synchronized on-screen sounds ({sfx})" if sfx and sfx.lower() not in ("none", "없음", "-") else "synchronized on-screen sounds"
    if lines:
        parts += ["Dialogue, in this order: " + "; then ".join(lines),
                  f"Audio: only the spoken lines and {sync}. No music, no background score, no other voices"]
    else:
        parts += [f"No speech. Audio: only {sync}. No music, no background score"]
    return ". ".join(parts) + ".", True


def voice_refs(out: Path, shot: dict) -> list[str]:
    """v0.5.7 소리 포함 생성의 목소리 일관성: 화면 속 화자마다 음성 오디션에서 확정한 목소리 샘플
    (media/casting/voice/<인물>__<확정 id>.mp3)을 audio_references로 넘겨 컷마다 목소리가 바뀌지 않게 한다."""
    import casting
    picked = casting.project_voices(out)
    refs = []
    for name in speakers_on_screen(shot):
        vid = picked.get(name)
        f = out / "media" / "casting" / "voice" / f"{name}__{vid}.mp3"
        if vid and f.exists():
            refs.append(f.relative_to(out).as_posix())
    return refs


# ---------------------------------------------------------------- 스타일 고정 (v0.5.7)
# 이미지·영상 모델은 작품 안에서 바꾸지 않는다: 같은 작품에서 모델(계열)이 바뀌면 질감·색·얼굴이 컷마다 튄다.
# 첫 생성 때 쓴 모델을 media/pd/style_lock.json에 적고, 이후 배정이 바뀌어도 그 작품은 잠근 모델로 만든다.
LOCK_ROUTES = ("reference_image", "storyboard_image", "video_hero_draft", "video_hero", "video_dialogue", "video_motion",
               "video_insert", "video_general", "video_key")


def lock_path(out: Path) -> Path:
    return out / "media" / "pd" / "style_lock.json"


def style_lock(out: Path) -> dict:
    p = lock_path(out)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def record_lock(out: Path, job: dict) -> None:
    """생성이 처음 기록될 때(credits.py record) 그 라우트의 서비스·모델을 이 작품에 고정한다."""
    route = job.get("route")
    if route not in LOCK_ROUTES:
        return
    lk = style_lock(out)
    if route in lk:
        return
    lk[route] = {"service": job["service"], "model": job["params"].get("model", ""), "tool": job["tool"],
                 "at": datetime.now().isoformat(timespec="seconds"), "first": job["name"]}
    p = lock_path(out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(lk, ensure_ascii=False, indent=1), encoding="utf-8")


def unlock(out: Path, routes: list[str]) -> None:
    lk = style_lock(out)
    for r in routes:
        lk.pop(r, None)
    lock_path(out).write_text(json.dumps(lk, ensure_ascii=False, indent=1), encoding="utf-8")


def lock_route(out: Path, route: str, r: dict) -> dict:
    """route의 배정을 작품 잠금과 맞춘다. 잠긴 뒤 배정이 바뀌었으면 잠근 모델로 되돌리고 경고한다."""
    have = style_lock(out).get(route) if route in LOCK_ROUTES else None
    if not have:
        return r
    cur = {"service": r["service"], "model": r.get("model", "")}
    if (have["service"], have["model"]) != (cur["service"], cur["model"]):
        print(f"  ⚠ 스타일 고정: {route}는 이 작품에서 {have['service']}/{have['model']}로 만들어 왔습니다 — 배정({cur['service']}/{cur['model']}) 대신 그대로 씁니다. "
              f"바꾸려면 사용자 승인 뒤 `python modelcheck.py unlock {out.as_posix()} {route}` (이미 만든 컷은 다시 만들어야 질감이 맞음)")
        return {**r, "service": have["service"], "model": have["model"], "tool": have["tool"],
                "params": {k: v for k, v in r.get("params", {}).items() if k not in ("variant",)} if have["model"] != r.get("model") else r.get("params", {})}
    return r


# ---------------------------------------------------------------- 견적
def _cost(key: str, secs: float) -> float:
    p = prices()
    per5 = p.get(key)
    return round((per5 or 0) * max(secs, 4) / 5, 1)


def estimate(sl: dict) -> dict:
    c = cfg()
    rf = float(c["retake_factor"])
    hero_final = c.get("hero_final_resolution", "1080p")
    rows = {m: {"n": 0, "sec": 0.0, "credits": 0.0} for m in MODES}
    naive = 0.0
    for s in sl["shots"]:
        m, sec = classify(s), float(s.get("duration_sec") or 5)
        r = rows[m]
        r["n"] += 1
        r["sec"] += sec
        if m == "hero":
            draft = "hero" in c["draft_modes"]
            # 드래프트는 재시도 배수만큼, 최종은 통과한 1번만
            r["credits"] += (_cost("seedance_2_5_draft_480p", sec) * rf + _cost(f"seedance_2_5_{hero_final}", sec)) if draft \
                else _cost(f"seedance_2_5_{hero_final}", sec) * rf
        elif m in ROUTE:
            r["credits"] += _cost({"dialogue": "seedance_2_0_mini_720p_audio", "motion": "seedance_2_0_mini_720p_audio",
                                   "insert": "seedance_2_0_mini_720p_silent", "longtake": "kling_4_0_1080p"}[m], sec) * rf
        if m not in FREE:
            naive += _cost(f"seedance_2_5_{hero_final}", sec) * rf  # 비교: 모든 생성 컷을 최종 해상도로 바로
    total = round(sum(r["credits"] for r in rows.values()), 1)
    return {"rows": rows, "total": total, "naive_all_final": round(naive, 1), "hero_final": hero_final}


# ---------------------------------------------------------------- 자연스러움 점검
def _group(shot: dict) -> str:
    if shot.get("episode") is not None:
        return f"EP{shot['episode']}"
    sc = str(shot.get("scene_label") or shot.get("scene", ""))
    return "EP" + sc.split("-")[0] if "-" in sc else "전체"


def lint(sl: dict) -> list[tuple[str, str, str]]:
    c = cfg()
    out: list[tuple[str, str, str]] = []
    groups: dict[str, list[dict]] = {}
    for s in sl["shots"]:
        groups.setdefault(_group(s), []).append(s)
        m = classify(s)
        on = speakers_on_screen(s)
        if on and m in ("still", "insert", "reuse"):
            out.append((s["shot_id"], "립싱크", f"화면 속 {', '.join(on)}이(가) 말하는데 '{MODE_KO[m]}' — 입이 안 움직이거나 다른 말을 함. "
                                                  "dialogue로 바꾸거나 대사를 offscreen(화면 밖 J/L컷)으로"))
        if on and re.search(r"더빙|dub", json.dumps(s.get("dialogue"), ensure_ascii=False) + (s.get("sfx") or ""), re.I):
            out.append((s["shot_id"], "후반 더빙", "입이 보이는 대사를 후반 더빙하면 입 모양·호흡이 어긋남 — 그 언어로 영상과 함께 생성하거나, "
                                                "화자를 등지게·부채로 가리게 하는 건 의도한 개그 컷에만"))
        if m == "longtake" and on:
            out.append((s["shot_id"], "긴 동작 + 대사", "longtake(Kling 4.0)는 소리 없이 만든다 — 화면 속 대사가 있으면 dialogue로"))
        if m == "still" and (s.get("performance") or "").strip() and s.get("tier") == "key":
            out.append((s["shot_id"], "정지 핵심 컷", "연기 디렉션이 있는 핵심 컷이 정지 컷 — 연기가 사라짐"))
    by_scene: dict = {}
    for s in sl["shots"]:
        if classify(s) not in FREE:
            by_scene.setdefault(s.get("scene"), set()).add("kling" if classify(s) == "longtake" else "seedance")
    for sc, fams in by_scene.items():
        if len(fams) > 1:
            out.append((f"(씬 {sc})", "모델 섞임", "한 씬에 Kling 긴 동작 컷과 Seedance 컷이 섞임 — 질감·색이 컷마다 달라 보임. 씬 전체를 한 계열로"))
    for g, shots in groups.items():
        n = len(shots)
        st = [s for s in shots if classify(s) == "still"]
        if n >= 5 and len(st) / n > c["max_still_ratio"]:
            out.append((f"({g})", "정지 컷 비율", f"{len(st)}/{n}컷 = {len(st) / n:.0%} > 상한 {c['max_still_ratio']:.0%} — "
                                                f"움직임이 끊겨 보임. 리액션은 짧은 motion 컷(저가 모델)으로, 정지는 공간 설정·의도한 정점 홀드만"))
        reused: dict[str, int] = {}
        for s in shots:
            if s.get("reuse_of"):
                reused[s["reuse_of"]] = reused.get(s["reuse_of"], 0) + 1
        for src, k in reused.items():
            if k >= 2:
                out.append((src, "재사용 반복", f"한 클립을 {k + 1}번 이상 씀 — 같은 동작이 반복돼 보임"))
    return out


def report(out: Path, write: bool = True) -> dict:
    global _OUT
    _OUT = out
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    e, issues = estimate(sl), lint(sl)
    if write:
        L = [f"# 제작 방식 (컷 목적별, {datetime.now():%Y-%m-%d %H:%M})", "",
             "컷마다 목적에 맞는 제작 방식으로 크레딧을 배분한다. 핵심 컷은 Seedance 2.5 드래프트(480p)로 먼저 보고, 통과한 것만 최종 해상도로 확정한다.",
             f"견적은 `credit_policy.json` production_prices(Higgsfield 견적 도구 기준, 5초당) × 재시도 배수 {cfg()['retake_factor']}의 추정치다.", "",
             "| 방식 | 컷 | 초 | 예상 크레딧 | 만드는 법 |", "|---|---|---|---|---|"]
        import credits
        R = credits.policy(out)["mcp_routing"]

        def mdl(route: str) -> str:
            r = R.get(route) or {}
            ps = r.get("params", {})
            return f"{r.get('model', '?')} {ps.get('resolution', '')}".strip()
        how = {"hero": f"{mdl('video_hero_draft')} 드래프트 480p → 검토 → {mdl('video_hero')} 확정",
               "dialogue": f"{mdl('video_dialogue')} 소리 포함(대사·립싱크)", "motion": f"{mdl('video_motion')} 동기 효과음",
               "insert": f"{mdl('video_insert')} 무음", "longtake": f"{mdl('video_longtake')} 키프레임 이어 붙임(무음)",
               "still": "콘티 + 후반 푸시",
               "reuse": "기존 클립 구간", "offscreen": "화면 밖 소리 + 리액션 컷"}
        L += [f"| {MODE_KO[m]} | {r['n']} | {r['sec']:.0f} | {r['credits']:.0f} | {how[m]} |" for m, r in e["rows"].items() if r["n"]]
        L += ["", f"**합계 약 {e['total']:.0f}크레딧** — 비교: 생성 컷 전부를 {e['hero_final']}로 바로 만들면 약 {e['naive_all_final']:.0f}", "",
              f"## 자연스러움 점검 {len(issues)}건", "| 대상 | 기준 | 내용 |", "|---|---|---|"]
        L += [f"| {a} | {b} | {c} |" for a, b, c in issues] or ["| - | - | 문제 없음 |"]
        L += ["", "방식을 바꾸려면 샷의 `production`(생성 기술감독·PD)을 고친다. 재사용은 `reuse_of`, 소리 대체는 `audio_replace`."]
        (out / "28_제작방식.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    return {**e, "issues": issues}


# ---------------------------------------------------------------- 드래프트
def drafts_path(out: Path) -> Path:
    return out / "media" / "video" / "drafts" / "drafts.json"


def load_drafts(out: Path) -> dict:
    p = drafts_path(out)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _save_drafts(out: Path, d: dict) -> None:
    p = drafts_path(out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def sync_drafts(out: Path) -> dict:
    """mcp_jobs/video_draft.json에서 끝난 드래프트의 job_id·시각을 drafts.json으로 옮긴다."""
    d = load_drafts(out)
    jp = out / "media" / "mcp_jobs" / "video_draft.json"
    if jp.exists():
        for j in json.loads(jp.read_text(encoding="utf-8")).get("jobs", []):
            if (out / j["target"]).exists():
                e = d.setdefault(j["name"], {})
                if j.get("job_id") and e.get("job_id") != j["job_id"]:
                    e.update(job_id=j["job_id"], made=datetime.now().isoformat(timespec="seconds"), verdict=None, fix=e.get("fix", ""))
                e.setdefault("made", datetime.now().isoformat(timespec="seconds"))
    _save_drafts(out, d)
    return d


def expired(e: dict) -> bool:
    try:
        return datetime.now() - datetime.fromisoformat(e["made"]) > timedelta(days=cfg()["draft_expiry_days"])
    except Exception:
        return False


def needs_draft(out: Path, shot: dict) -> bool:
    if classify(shot) not in cfg()["draft_modes"]:
        return False
    e = load_drafts(out).get(shot["shot_id"], {})
    f = out / "media" / "video" / "drafts" / f"{shot['shot_id']}.mp4"
    return not f.exists() or e.get("verdict") == "redraft" or expired(e)


def approved_job(out: Path, shot_id: str) -> str | None:
    e = load_drafts(out).get(shot_id, {})
    return e.get("job_id") if e.get("verdict") == "approve" and e.get("job_id") and not expired(e) else None


def undecided(out: Path, sl: dict) -> list[str]:
    d = sync_drafts(out)
    return [s["shot_id"] for s in sl["shots"] if classify(s) in cfg()["draft_modes"]
            and (out / "media" / "video" / "drafts" / f"{s['shot_id']}.mp4").exists() and not d.get(s["shot_id"], {}).get("verdict")]


def decide(out: Path, shot_id: str, verdict: str, fix: str = "") -> None:
    d = load_drafts(out)
    e = d.setdefault(shot_id, {})
    e.update(verdict=verdict, fix=fix, decided=datetime.now().isoformat(timespec="seconds"))
    if verdict == "redraft":  # 다음 드래프트 작업이 새로 만들도록 기존 파일을 옮긴다
        f = out / "media" / "video" / "drafts" / f"{shot_id}.mp4"
        if f.exists():
            rej = f.parent / "rejected"
            rej.mkdir(exist_ok=True)
            f.rename(rej / f"{shot_id}_{datetime.now():%m%d%H%M}.mp4")
        e.pop("job_id", None)
    _save_drafts(out, d)
    print(f"{shot_id}: {verdict}" + (f" — {fix}" if fix else ""))


def _frames(out: Path, shot_id: str, src: Path) -> None:
    """드래프트의 시작·중간·끝 프레임 → media/frames/<컷>_draft_a|b|c.jpg (ffmpeg 없으면 건너뜀)."""
    import shutil
    import subprocess
    if not shutil.which("ffmpeg"):
        return
    try:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                                   capture_output=True, text=True, check=True).stdout.strip())
    except Exception:
        return
    fd = out / "media" / "frames"
    fd.mkdir(parents=True, exist_ok=True)
    for tag, t in (("a", 0.3), ("b", dur / 2), ("c", max(dur - 0.3, 0))):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1",
                        str(fd / f"{shot_id}_draft_{tag}.jpg")], check=False)


def draft_sheet(out: Path) -> Path:
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    d = sync_drafts(out)
    rows = []
    for s in sl["shots"]:
        if classify(s) not in cfg()["draft_modes"]:
            continue
        f = out / "media" / "video" / "drafts" / f"{s['shot_id']}.mp4"
        e = d.get(s["shot_id"], {})
        if f.exists():
            _frames(out, s["shot_id"], f)
        until = (datetime.fromisoformat(e["made"]) + timedelta(days=cfg()["draft_expiry_days"])).strftime("%m-%d") if e.get("made") else "-"
        rows.append(f"| {s['shot_id']} | {s.get('summary', '')[:40]} | {'있음' if f.exists() else '없음'} | {e.get('verdict') or '대기'} | "
                    f"{until}{' ⚠만료' if e.get('made') and expired(e) else ''} | {e.get('fix', '')} |")
    p = out / "29_드래프트검토.md"
    p.write_text("\n".join([
        f"# 드래프트 검토 ({datetime.now():%Y-%m-%d %H:%M})", "",
        "핵심 컷은 Seedance 2.5 드래프트(480p)로 먼저 만든다. 감독·편집감독이 연기·무빙·리듬·대사 타이밍을 보고 approve 또는 redraft를 정한다.",
        "approve한 드래프트만 같은 작업을 최종 해상도로 확정한다(draft_job_id, 드래프트 길이 전체가 과금 — 7일 안에).",
        "화질(480p 흐림)은 판정 기준이 아니다. 얼굴·손 모양, 동작, 시선, 컷 연결, 대사 입 모양을 본다.", "",
        "| 컷 | 내용 | 드래프트 | 판정 | 확정 기한 | 보완 |", "|---|---|---|---|---|---|", *rows, "",
        "판정: `python production.py decide <폴더> <컷> approve` · `python production.py decide <폴더> <컷> redraft --fix \"<영어 보완 문구>\"`"]) + "\n",
        encoding="utf-8")
    return p


def main() -> None:
    ap = argparse.ArgumentParser(description="컷 목적별 제작 방식·드래프트 → 최종")
    ap.add_argument("cmd", choices=["report", "drafts", "decide"])
    ap.add_argument("out")
    ap.add_argument("shot", nargs="?")
    ap.add_argument("verdict", nargs="?", choices=["approve", "redraft"])
    ap.add_argument("--fix", default="")
    a = ap.parse_args()
    out = Path(a.out)
    if a.cmd == "report":
        r = report(out)
        print(f"28_제작방식.md: 합계 약 {r['total']:.0f}크레딧 (전부 최종 해상도 직행이면 {r['naive_all_final']:.0f}) · 경고 {len(r['issues'])}건")
        for x in r["issues"][:15]:
            print("  -", " · ".join(x))
    elif a.cmd == "drafts":
        print("작성:", draft_sheet(out))
    else:
        if not (a.shot and a.verdict):
            ap.error("decide <폴더> <컷> approve|redraft")
        decide(out, a.shot, a.verdict, a.fix)


if __name__ == "__main__":
    main()
