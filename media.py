"""6단계 후반: 샷 리스트(06_샷리스트.json)로 이미지·영상·음성을 견적 내고, 내보내고, 생성한다.

  python media.py estimate output/20261128_1200           # 비용 견적만
  python media.py export   output/20261128_1200           # 서비스별 프롬프트 CSV 내보내기
  python media.py generate output/20261128_1200 --what images
  python media.py generate output/20261128_1200 --what video --tier general --limit 3
  python media.py generate output/20261128_1200 --what voice
  python media.py review   output/20261128_1200           # Claude가 콘티 이미지를 보고 검수 → 07_콘티검수.md
  python media.py consistency output/20261128_1200 [--include-video]   # 인물·장소·소품별 일관성 → 08_엘리먼트일관성.md

generate는 항상 견적을 먼저 보여 주고 y를 입력해야 실행합니다.
엔드포인트와 모델 ID는 media_config.json에 있으며, 공식 문서로 확인하지 못한 값이라 첫 사용 전에 확인이 필요합니다.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import requests

import modelnotes

CONFIG = json.loads((Path(__file__).parent / "media_config.json").read_text(encoding="utf-8"))
PROVIDERS = CONFIG["providers"]
ROUTING = CONFIG["routing"]

from elements import (SPEC, check_attributes, describe, element_book, elements_of, fixed_text,  # noqa: E402
                      references, shot_uses, variant_for, variant_text)


# ---------------------------------------------------------------- 프롬프트 조립

def is_b_shot(shot) -> bool:
    """v0.5.17 A·B 혼합 연출: gen == "B" 인 컷은 b_clip(여러 컷을 묶은 한 클립)으로 따로 생성한다."""
    return str(shot.get("gen", "")).upper() == "B"


def cut_version(version: str | None = None) -> str:
    """편집판: "15"(15세 편집본, 기본) 또는 "19"(19금 마스터). 인자가 없으면 환경변수 SF_CUT."""
    v = str(version or os.environ.get("SF_CUT") or "15")
    if v not in ("15", "19"):
        raise SystemExit(f"편집판은 15 또는 19입니다: {v}")
    return v


def cut_shots(shotlist: dict, version: str | None = None) -> list[dict]:
    """v0.5.12 편집판별 타임라인. 컷의 "cut"이 "19"면 19금 마스터 전용, "15"면 15+ 대체(15세 편집본 전용), 없으면 공통.
    생성·견적·검수는 모든 컷을 대상으로 하고, 타임라인(편집·러프컷·길이 검사)만 판에 맞는 컷으로 짠다."""
    drop = "15" if cut_version(version) == "19" else "19"
    return [s for s in shotlist["shots"] if s.get("cut") != drop]


def build_prompt(shotlist: dict, shot: dict, kind: str) -> str:
    """샷 하나의 최종 생성 프롬프트. kind = 'image' | 'video'.
    순서: 주체·행동(+무빙) → 카메라 → 조명 → 인물·장소·소품 고정 묘사 → 공통 스타일.
    고정 묘사를 매 컷 똑같이 붙여 인물·공간·소품 일관성을 지킨다."""
    scene = shot.get("scene")
    chars = {c["name"]: c for c in elements_of(shotlist, "character")}
    places = {l["name"]: l for l in elements_of(shotlist, "location")}
    things = {x["name"]: x for x in elements_of(shotlist, "prop")}
    import cine  # v0.4.5 Cinematique: S1(이미지)에는 정적 어휘만, 'NNmm'은 렌즈로 명시
    parts = [shot["video_prompt"] if kind == "video" else cine.strip_motion(shot["image_prompt"])]
    if kind == "video" and (shot.get("fg") or {}).get("move") not in ("in", "out"):
        import framing
        parts[0] = framing.natural_camera(shotlist, shot, parts[0])  # v0.5.14 영상 프롬프트 본문의 locked-off도
    parts += performance_parts(shot, kind)
    if shot.get("camera"):
        cam = shot["camera"]
        if kind == "video" and (shot.get("fg") or {}).get("move") in ("in", "out"):  # 전경 전환 컷은 옆 무빙이 유일한 축
            cam = re.sub(r",?\s*(locked-off|static camera|no camera movement)[^,]*", "", cam, flags=re.I)
        elif kind == "video":
            import framing
            cam = framing.natural_camera(shotlist, shot, cam)  # v0.5.14 자연스러운 연출
        parts.append(f"Camera: {cam}" if kind == "video" else
                     "Framing: " + shot["camera"].split(",")[0])
    if shot.get("lighting"):
        parts.append(f"Lighting: {shot['lighting']}")
    import framing  # v0.5.13 심도·보케(S1)와 전경 프레임(Shooting Through)
    if kind == "image" and framing.depth_line(shotlist, shot):
        parts.append("Depth: " + framing.depth_line(shotlist, shot))
    if framing.coverage_line(shotlist, shot, kind):
        parts.append("Coverage: " + framing.coverage_line(shotlist, shot, kind))
    if framing.natural_line(shotlist, shot, kind):
        parts.append("Naturalism: " + framing.natural_line(shotlist, shot, kind))
    if framing.fg_line(shot, kind):
        parts.append(("Foreground: " if kind == "image" else "Camera move: ") + framing.fg_line(shot, kind))
    if shot.get("onscreen_text"):  # v0.4.0 화면 속 글자는 후반 합성 — AI가 그리는 글자는 깨지므로 빈 자리만
        parts.append("Any sign, screen, note or page in frame is blank with no readable letters or writing")
    if shot.get("blocking"):  # 화면 방향을 프롬프트로 고정해 컷 연결(시선·이동 방향, 180도 축)을 지킨다
        parts.append(f"Screen direction: {shot['blocking']}")
    who = [f"{n}: {describe(chars[n], 'character', scene, shot)}" for n in shot.get("characters", []) if n in chars]
    if who:
        parts.append("Characters — " + "; ".join(who))
    if shot.get("location") in places:
        parts.append(f"Location: {describe(places[shot['location']], 'location', scene)}")
    props = [f"{n}: {describe(things[n], 'prop', scene)}" for n in shot.get("props", []) if n in things]
    if props:
        parts.append("Props: " + "; ".join(props))
    if kind == "image" and cine.cfg().get("look_in_image", True):
        parts.append(cine.look_line(shotlist))  # 룩 바이블(카메라·렌즈·필름 스톡·화면비)은 S1 키프레임에서 잠근다
    parts.append(shotlist.get("style_prompt", ""))
    text = cine.fix_terms(". ".join(x.strip().rstrip(".") for x in parts if x and x.strip()) + ".")
    return cine.end_hold(text) if kind == "video" else text


def performance_parts(shot: dict, kind: str) -> list[str]:
    """연기·시작/끝 프레임 (v0.3.0). 콘티 이미지는 영상의 첫 프레임이 되므로 start_frame 순간을 그리고,
    영상은 시작 → 행동 → 끝 상태를 따라가게 한다. 예전 샷 리스트(필드 없음)는 빈 목록."""
    if kind == "video":
        out = []
        if shot.get("performance"):
            out.append(f"Performance: {shot['performance']}")
        if shot.get("start_frame"):
            out.append(f"Opens on: {shot['start_frame']}")
        if shot.get("end_frame"):
            out.append(f"Ends on: {shot['end_frame']}")
        return out
    out = []
    if shot.get("start_frame"):
        out.append(f"Composition: {shot['start_frame']}")
    if shot.get("performance"):  # 이미지에는 시작 상태와 미세 표정만
        perf = shot["performance"]
        first = perf.split(",")[0]
        micro = perf.split("micro-expression:", 1)[1].strip() if "micro-expression:" in perf else ""
        out.append(f"Expression and pose: {first}" + (f"; {micro}" if micro else ""))
    return out


def negative(shotlist: dict, shot: dict | None = None) -> str:
    """공통 금지 요소. 컷의 `negative_exempt`(문구 목록)에 든 항목은 그 컷에서만 뺀다
    (v0.5.15 — 예: 조선 회상 컷은 'Korean women'·'hanbok on anyone other than …' 금지를 풀어야 한다)."""
    neg = shotlist.get("negative_prompt", "text, watermark, logo, distorted face, extra fingers")
    ex = {e.strip().lower() for e in (shot or {}).get("negative_exempt", []) if e.strip()}
    if not ex:
        return neg
    return ", ".join(t for t in (x.strip() for x in neg.split(",")) if t and t.lower() not in ex)


CHARACTER_SHEET_TEMPLATE = Path(__file__).resolve().parent / "library" / "prompts" / "character_sheet.txt"
CHARACTER_SHEET_LAYOUT_CHECK = CHARACTER_SHEET_TEMPLATE.with_name("character_sheet_layout_check.txt")  # v0.5.9 배치 검사 문구 (항상 끝에)
CHARACTER_SHEET_ASPECT = "16:9"  # 템플릿이 가로 3패널이라 작품 화면비와 상관없이 가로
CHARACTER_SHEET_PARAMS = {"model": "nano_banana_3", "aspect_ratio": CHARACTER_SHEET_ASPECT, "resolution": "2k",
                          "thinking_level": "high"}  # Higgsfield (v0.5.10 나노바나나 3, 배치 규칙 때문에 추론 높게)


def character_sheet_prompt(fixed: str, var: str = "", has_reference: bool = True, outfit_from_text: bool = False) -> str:
    """범용 캐릭터 시트 프롬프트 = 템플릿 원문 + 인물 식별용 설명.
    has_reference=False: 첨부할 기준 사진이 아직 없을 때 (텍스트 설명이 기준). outfit_from_text: 얼굴은 첨부 이미지, 의상은 텍스트 변형."""
    base = CHARACTER_SHEET_TEMPLATE.read_text(encoding="utf-8").strip()
    who = f"{fixed}{', wearing ' + var if var else ''}"
    notes = []
    if not has_reference:
        notes.append("NOTE — No reference image is attached for this sheet: treat the CHARACTER description below "
                     "as the single source of truth instead of an uploaded image.")
    elif outfit_from_text:
        notes.append("NOTE — The attached image fixes identity, face, skin tone and body only. For this sheet the hairstyle and the wardrobe "
                     "are the ones written in the CHARACTER description below; render them exactly, and ignore any hairstyle, jewelry, "
                     "make-up effects or clothing in the reference that the description does not mention.")
    check = CHARACTER_SHEET_LAYOUT_CHECK.read_text(encoding="utf-8").strip() if CHARACTER_SHEET_LAYOUT_CHECK.exists() else ""
    return "\n\n".join([base, *notes, f"CHARACTER (for identification): {who}.", *([check] if check else [])])


def ref_prompt(shotlist: dict, kind: str, el: dict, v: dict | None) -> str:
    """엘리먼트 기준 이미지 프롬프트. 고정 요소 + 해당 변형(의상·시간대·상태)."""
    if v and v.get("_expression"):  # v0.4.0 캐스팅의 표정 시트
        import casting
        return casting.expression_prompt(shotlist, el)
    if v and v.get("_reverse"):  # v0.4.0 리버스 앵글: 같은 장소를 반대 방향에서
        plan = el.get("floor_plan", "")
        return ("establishing wide shot of the same empty location seen from the opposite direction (reverse angle, camera turned 180 degrees), "
                f"no people. {fixed_text(el, kind)}{'. Floor plan: ' + plan if plan else ''}. {shotlist.get('style_prompt', '')}")
    style = shotlist.get("style_prompt", "")
    fixed, var = fixed_text(el, kind), variant_text(v, kind)
    if kind == "character":
        # v0.5.8 사용자 지정 범용 캐릭터 시트 템플릿 (library/prompts/character_sheet.txt).
        # 장면 스타일(style_prompt — 전경·깊이 레이어 등)은 회색 시트와 충돌하므로 붙이지 않는다.
        return character_sheet_prompt(fixed, var, has_reference=False)  # API 경로는 첨부 없음 (MCP는 credits.plan이 첨부)
    if kind == "location":
        # v0.5.15 작품 스타일이 특정 도시(예: 18세기 파리)를 말하면, 그 도시가 아닌 장소(조선 회상·폭풍의 강)까지
        # 그 도시로 그려졌다 → 장소 era에 스타일의 도시 이름이 없으면 필름 질감 문구만 붙인다.
        era = (el.get("attributes") or {}).get("era", "")
        city = next((c for c in ("Paris", "London", "Seoul", "Rome", "Vienna") if c in style), "")
        if city and city not in era:
            style = (f"not {city}: no {city} buildings, bridges or landmarks, nothing European unless described. "
                     "Shot on 35mm Kodak Vision3 film, fine organic grain and soft halation, 16:9 widescreen")
        return ("establishing wide shot of an empty location, no people, clear view of the whole space and its landmark details. "
                f"{fixed}{', ' + var if var else ', neutral daylight'}. {style}")
    # v0.5.15 소품 시트에 장면 스타일(인물·한복·캐스팅 문장)을 붙이면 짧은 소품 설명이 묻혀 인물 장면이 나왔다 → 붙이지 않는다
    return ("product reference shot of a single object, centered, front and three-quarter view, "
            f"flat even lighting, neutral grey background, the object only: no people, no hands, no faces, no room. "
            f"{fixed}{', condition: ' + var if var else ''}. Photographic, shot on 35mm film, fine grain")


def sheet_prompt(shotlist: dict, c: dict) -> str:  # 이전 버전 호환
    return ref_prompt(shotlist, "character", c, variant_for(c, "character", None))


# ---------------------------------------------------------------- 견적
def _clip_seconds(provider: dict, want: int) -> int:
    """원하는 길이를 그 모델이 지원하는 길이 중 가장 가까운 값으로 맞춘다."""
    durations = provider.get("durations", [want])
    return min(durations, key=lambda d: (abs(d - want), -d))


def video_provider_for(shot: dict) -> str:
    return ROUTING["video_key"] if shot["tier"] == "key" else ROUTING["video_general"]


def estimate(shotlist: dict, retakes: int | None = None) -> dict:
    retakes = retakes or CONFIG["retakes"]
    shots = shotlist["shots"]
    img = PROVIDERS[ROUTING["storyboard_image"]]
    sheet = PROVIDERS[ROUTING["character_sheet"]]
    tts = PROVIDERS[ROUTING["voice"]]

    rows = []
    n_ref = len(references(shotlist))
    rows.append(("엘리먼트 기준 이미지 (인물·장소·소품 × 변형, 재생성 2회)", ROUTING["character_sheet"], n_ref * 2,
                 n_ref * 2 * sheet["usd_per_image"]))
    rows.append(("콘티 이미지", ROUTING["storyboard_image"], len(shots) * 2,
                 len(shots) * 2 * img["usd_per_image"]))
    for tier in ("general", "key"):
        pname = ROUTING[f"video_{tier}"]
        p = PROVIDERS[pname]
        tier_shots = [s for s in shots if s["tier"] == tier and not s.get("skip_video") and not is_b_shot(s)]
        secs = sum(_clip_seconds(p, s["duration_sec"]) for s in tier_shots)
        rows.append((f"영상 ({'핵심' if tier == 'key' else '일반'} 컷 {len(tier_shots)}개 × 재생성 {retakes}회)",
                     pname, secs * retakes, secs * retakes * p["usd_per_second"]))
    chars = sum(len(d["line"]) for s in shots for d in s["dialogue"])
    rows.append(("대사 음성 (재생성 2회)", ROUTING["voice"], chars * 2,
                 chars * 2 / 1_000_000 * tts["usd_per_million_chars"]))

    total = sum(r[3] for r in rows)
    final_sec = sum(s["duration_sec"] for s in cut_shots(shotlist))
    return {"rows": rows, "total": total, "final_seconds": final_sec}


def print_estimate(est: dict) -> None:
    print(f"\n완성 영상 길이(샷 합계): 약 {est['final_seconds'] // 60}분 {est['final_seconds'] % 60}초")
    print(f"{'항목':<40}{'서비스':<24}{'수량':>10}{'USD':>10}")
    for name, prov, qty, usd in est["rows"]:
        print(f"{name:<40}{prov:<24}{qty:>10,}{usd:>10.2f}")
    print(f"{'합계':<74}{est['total']:>10.2f}  (약 {est['total'] * 1400:,.0f}원, 1달러=1,400원)")
    print("※ 단가는 media_config.json의 추정값입니다. 실제 청구액은 각 사 콘솔에서 확인하세요.")


# ---------------------------------------------------------------- 내보내기
def char_voice(c):
    """인물 목소리 설정: 스키마는 attributes.voice, 예전 샷 리스트는 최상위 voice."""
    return c.get("voice") or c.get("attributes", {}).get("voice", "")

def export(out_dir: Path, shotlist: dict) -> None:
    exp = out_dir / "media" / "export"
    exp.mkdir(parents=True, exist_ok=True)
    with (exp / "콘티_이미지_프롬프트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "등급", "감정", "설명", "image_prompt", "negative_prompt"])
        for s in shotlist["shots"]:
            w.writerow([s["shot_id"], s["tier"], s.get("emotion", ""), s["summary"],
                        build_prompt(shotlist, s, "image"), negative(shotlist, s)])

    with (exp / "영상_프롬프트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "등급", "배정 서비스", "길이(초)", "감정", "연속성 메모", "video_prompt", "negative_prompt"])
        for s in shotlist["shots"]:
            w.writerow([s["shot_id"], s["tier"], video_provider_for(s), s["duration_sec"], s.get("emotion", ""),
                        s.get("continuity", ""), build_prompt(shotlist, s, "video"), negative(shotlist, s)])

    with (exp / "대사_녹음대본.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "인물", "대사", "말투·감정", "목소리 설정"])
        voices = {c["name"]: char_voice(c) for c in shotlist["characters"]}
        for s in shotlist["shots"]:
            for d in s["dialogue"]:
                w.writerow([s["shot_id"], d["character"], d["line"], d.get("delivery", ""), voices.get(d["character"], "")])

    with (exp / "사운드_큐시트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "효과음", "음악 큐"])
        for s in shotlist["shots"]:
            w.writerow([s["shot_id"], s["sfx"], s["music_cue"]])

    with (exp / "엘리먼트_기준이미지_프롬프트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["기준 이미지", "구분", "이름", "변형", "적용 씬", "프롬프트"])
        for name, kind, el, v in references(shotlist):
            w.writerow([name, SPEC[kind]["ko"], el["name"], (v or {}).get("id", ""),
                        ", ".join(map(str, (v or {}).get("scenes", []))), ref_prompt(shotlist, kind, el, v)])
    (out_dir / "06_엘리먼트북.md").write_text(element_book(shotlist), encoding="utf-8")
    export_manual(out_dir, shotlist)
    print(f"내보내기 완료: {exp}")


# ---------------------------------------------------------------- API 어댑터
def _key(p: dict) -> str:
    k = os.environ.get(p["env_key"])
    if not k:
        raise SystemExit(f"환경 변수 {p['env_key']}가 없습니다.")
    return k


def _poll(fn, interval: int = 10, timeout: int = 900):
    start = time.time()
    while time.time() - start < timeout:
        done, result = fn()
        if done:
            return result
        time.sleep(interval)
    raise TimeoutError("생성 작업이 제한 시간 안에 끝나지 않았습니다.")


def gen_image(pname: str, prompt: str) -> str:
    p = PROVIDERS[pname]
    h = {"Authorization": f"Bearer {_key(p)}", "Content-Type": "application/json"}
    if p["api"] == "byteplus":
        r = requests.post(f"{p['base_url']}/images/generations", headers=h, timeout=300, json={
            "model": p["model"], "prompt": prompt, "size": p["size"], "response_format": "url"})
        r.raise_for_status()
        return r.json()["data"][0]["url"]
    if p["api"] == "minimax":
        r = requests.post(f"{p['base_url']}/image_generation", headers=h, timeout=300, json={
            "model": p["model"], "prompt": prompt, "aspect_ratio": p["aspect_ratio"], "response_format": "url", "n": 1})
        r.raise_for_status()
        return r.json()["data"]["image_urls"][0]
    raise ValueError(pname)


def _data_url(path: Path) -> str:
    import base64
    data = path.read_bytes()
    return f"data:{_media_type(data)};base64,{base64.b64encode(data).decode()}"


def gen_video(pname: str, prompt: str, seconds: int, first_frame: Path | None = None,
              negative_prompt: str | None = None) -> str:
    """first_frame이 있으면 image-to-video(콘티를 첫 프레임으로)로 생성한다. 인물·공간 일관성이 크게 좋아진다.
    ※ 각 사의 image-to-video 파라미터 이름은 공식 문서로 확인하지 못했다. media_config.json에서 조정."""
    p = PROVIDERS[pname]
    if p["api"] == "manual":
        raise ValueError("manual")
    h = {"Authorization": f"Bearer {_key(p)}", "Content-Type": "application/json"}
    base = p["base_url"]
    use_ff = first_frame is not None and p.get("first_frame", True)
    neg = negative_prompt if p.get("supports_negative") else None

    if p["api"] == "minimax":
        body = {"model": p["model"], "prompt": prompt, "duration": seconds, "resolution": p["resolution"]}
        if use_ff:
            body["first_frame_image"] = _data_url(first_frame)
        r = requests.post(f"{base}/video_generation", headers=h, timeout=120, json=body)
        r.raise_for_status()
        task = r.json()["task_id"]

        def check():
            q = requests.get(f"{base}/query/video_generation", headers=h, params={"task_id": task}, timeout=60).json()
            if q.get("status") == "Fail":
                raise RuntimeError(q)
            return q.get("status") == "Success", q.get("file_id")
        file_id = _poll(check)
        f = requests.get(f"{base}/files/retrieve", headers=h, params={"file_id": file_id}, timeout=60).json()
        return f["file"]["download_url"]

    if p["api"] == "dashscope":
        inp = {"prompt": prompt}
        if neg:
            inp["negative_prompt"] = neg
        params = {"duration": seconds}
        model = p["model"]
        if use_ff:
            inp["img_url"] = _data_url(first_frame)
            model = p.get("i2v_model", model)
            params["resolution"] = p.get("i2v_resolution", "720P")
        else:
            params["size"] = p["size"]
        r = requests.post(f"{base}/services/aigc/video-generation/video-synthesis",
                          headers={**h, "X-DashScope-Async": "enable"}, timeout=120, json={
                              "model": model, "input": inp, "parameters": params})
        r.raise_for_status()
        task = r.json()["output"]["task_id"]

        def check():
            o = requests.get(f"{base}/tasks/{task}", headers=h, timeout=60).json()["output"]
            if o["task_status"] in ("FAILED", "CANCELED"):
                raise RuntimeError(o)
            return o["task_status"] == "SUCCEEDED", o.get("video_url")
        return _poll(check)

    if p["api"] == "byteplus":
        text = f"{prompt} --resolution {p['resolution']} --duration {seconds}"
        content = [{"type": "text", "text": text}]
        if use_ff:
            content.append({"type": "image_url", "image_url": {"url": _data_url(first_frame)}})
        r = requests.post(f"{base}/contents/generations/tasks", headers=h, timeout=120, json={
            "model": p.get("i2v_model", p["model"]) if use_ff else p["model"], "content": content})
        r.raise_for_status()
        task = r.json()["id"]

        def check():
            o = requests.get(f"{base}/contents/generations/tasks/{task}", headers=h, timeout=60).json()
            if o.get("status") in ("failed", "cancelled"):
                raise RuntimeError(o)
            return o.get("status") == "succeeded", (o.get("content") or {}).get("video_url")
        return _poll(check)
    raise ValueError(pname)


def gen_sfx(pname: str, text: str, seconds: float) -> bytes:
    """효과음·앰비언스 생성 (ElevenLabs sound generation). ※ 공식 문서로 확인하지 못한 형식 — 설정에서 조정."""
    p = PROVIDERS[pname]
    r = requests.post(f"{p['base_url']}/sound-generation", timeout=180,
                      headers={"xi-api-key": _key(p), "Content-Type": "application/json"},
                      json={"text": text, "duration_seconds": max(0.5, min(seconds, p.get("max_seconds", 22)))})
    r.raise_for_status()
    return r.content


def spoken_line(d: dict) -> tuple[str, str | None]:
    """v0.5.18 실제로 말할 문장과 언어. line은 자막(한국어), dub은 원어 대사(예: 프랑스어).
    lang이 없으면 delivery 첫 단어(French·Korean·English)로 짐작한다."""
    text = (d.get("dub") or d["line"]).replace(" / ", " ").replace("/", " ").strip()
    lang = d.get("lang")
    if not lang:
        first = (d.get("delivery") or "").split(",")[0].strip()
        lang = first if first in ("French", "Korean", "English") else None
    return text, lang


def gen_voice(pname: str, text: str, voice_id: str, lang: str | None = None) -> bytes:
    p = PROVIDERS[pname]
    h = {"Authorization": f"Bearer {_key(p)}", "Content-Type": "application/json"}
    r = requests.post(f"{p['base_url']}/t2a_v2", headers=h, timeout=120, json={
        "model": p["model"], "text": text, "stream": False, "language_boost": lang or p["language_boost"],
        "voice_setting": {"voice_id": voice_id, "speed": 1, "vol": 1, "pitch": 0},
        "audio_setting": {"sample_rate": 32000, "bitrate": 128000, "format": "mp3", "channel": 1}})
    r.raise_for_status()
    return bytes.fromhex(r.json()["data"]["audio"])


def _download(url: str, path: Path) -> None:
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with path.open("wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)


# ---------------------------------------------------------------- 생성
class BudgetExceeded(RuntimeError):
    pass


def ledger(out_dir: Path) -> dict:
    """누적 지출 기록 (예상 단가 기준). 파이프라인 전체 예산 관리에 쓰인다."""
    p = out_dir / "media" / "ledger.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"spent_usd": 0.0, "entries": []}


def _ledger_add(out_dir: Path, what: str, n: int, usd: float, by_provider: dict | None = None,
                failed: int = 0, retake: bool = False) -> None:
    p = out_dir / "media" / "ledger.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    lg = ledger(out_dir)
    lg["spent_usd"] = round(lg["spent_usd"] + usd, 4)
    lg["entries"].append({"at": datetime.now().isoformat(timespec="seconds"), "what": what, "n": n, "usd": round(usd, 4),
                          "failed": failed, "retake": retake,
                          "by_provider": {k: round(v, 4) for k, v in (by_provider or {}).items()}})
    p.write_text(json.dumps(lg, ensure_ascii=False, indent=2), encoding="utf-8")


EXT = {"images": ".png", "video": ".mp4", "voice": ".mp3", "sfx": ".mp3"}


def generate(out_dir: Path, shotlist: dict, what: str, tier: str | None, limit: int | None,
             retake_only: bool = False, assume_yes: bool = False, budget: float | None = None,
             workers: int = 4, skip_existing: bool = True, plan_only: bool = False,
             only: set[str] | None = None, extra_fixes: dict[str, str] | None = None) -> dict:
    """생성 실행. 반환: {"done": n, "failed": [이름], "usd": 예상 비용, "manual": [이름]}
    - skip_existing: 이미 파일이 있으면 건너뜀 (중단 후 이어하기). retake_only일 때는 덮어씀.
    - budget: 누적 지출 + 이번 예상 비용이 이 값을 넘으면 실행하지 않고 BudgetExceeded.
    - workers: 동시에 보내는 생성 요청 수. 실패한 요청은 최대 3회까지 자동 재시도.
    - only: 이 이름(샷·기준 이미지)만 만든다 (큐레이션 루프의 웨이브). extra_fixes: 이름별로 프롬프트에 덧붙일 보완 문구."""
    media = out_dir / "media" / what
    media.mkdir(parents=True, exist_ok=True)
    shots = [s for s in shotlist["shots"] if not tier or s["tier"] == tier]
    fixes: dict[str, str] = {}
    if retake_only:
        rv = out_dir / "media" / ("review_video.json" if what == "video" else "review.json")
        if not rv.exists():
            raise SystemExit(f"{rv.name}이 없습니다. 먼저 검수를 실행하세요.")
        fixes = {r["name"]: r["prompt_fix"] for r in json.loads(rv.read_text(encoding="utf-8"))
                 if r["verdict"] == "retake"}
        shots = [s for s in shots if s["shot_id"] in fixes]
    if extra_fixes:
        fixes = {**extra_fixes, **{k: f"{extra_fixes.get(k, '')} {v}".strip() for k, v in fixes.items()}}
    if only is not None:
        shots = [s for s in shots if s["shot_id"] in only]

    shots = shots[: limit or None]

    def fix(name: str, prompt: str) -> str:
        return f"{prompt} {fixes[name]}" if fixes.get(name) else prompt
    # 이번 실행분 견적
    jobs, cost = [], 0.0
    if what == "images":
        p = PROVIDERS[ROUTING["character_sheet"]]
        for name, kind, el, v in references(shotlist):
            if (retake_only and name not in fixes) or (only is not None and name not in only):
                continue
            jobs.append((name, ROUTING["character_sheet"], modelnotes.apply_prompt(fix(name, ref_prompt(shotlist, kind, el, v)),
                                                                                  ROUTING["character_sheet"]), None))
            cost += p["usd_per_image"]
        p = PROVIDERS[ROUTING["storyboard_image"]]
        for s in shots:
            jobs.append((s["shot_id"], ROUTING["storyboard_image"],
                         modelnotes.apply_prompt(fix(s["shot_id"], build_prompt(shotlist, s, "image")), ROUTING["storyboard_image"]), None))
            cost += p["usd_per_image"]
    elif what == "video":
        prev_shot = {}
        for a_, b_ in zip(shotlist["shots"], shotlist["shots"][1:]):
            if a_["scene"] == b_["scene"]:
                prev_shot[b_["shot_id"]] = a_["shot_id"]
        for s in shots:
            if s.get("skip_video"):  # PD가 콘티 정지 화면으로 처리하기로 한 컷
                continue
            if is_b_shot(s):  # v0.5.17 B 방식(연기·대사 묶음 클립)은 여기서 만들지 않는다 — b_clip 단위로 따로 생성
                continue
            pname = video_provider_for(s)
            p = PROVIDERS[pname]
            secs = _clip_seconds(p, s["duration_sec"])
            first = _find(out_dir / "media" / "images", s["shot_id"]) if CONFIG.get("video_first_frame", True) else None
            prev = prev_shot.get(s["shot_id"]) if s.get("chain_from_previous") else None
            # 첫 프레임(콘티)이 외형을 잡아 주므로 프롬프트는 동작·무빙만 (v0.4.5 S2 분리 — 외형 재서술은 왜곡을 부른다)
            import cine
            if first and cine.cfg().get("i2v_motion_only", True):
                prompt = _motion_prompt(shotlist, s)
            elif first:  # 예전 방식: 외형 고정 묘사를 짧게 덧붙임
                prompt = _motion_prompt(shotlist, s) + " " + build_prompt(shotlist, s, "video").split(". Characters — ")[-1][:600]
            else:
                prompt = build_prompt(shotlist, s, "video")
            jobs.append((s["shot_id"], pname, modelnotes.apply_prompt(fix(s["shot_id"], prompt), pname),
                         (secs, first, modelnotes.apply_negative(negative(shotlist, s), pname), prev)))
            cost += secs * p["usd_per_second"]
    elif what == "sfx":
        pname = ROUTING.get("sfx", "elevenlabs_sfx")
        for s in shots:
            text = (s.get("sfx") or "").strip()
            if text and text.lower() not in ("none", "없음", "-"):
                jobs.append((s["shot_id"], pname, f"{text}. ambience for: {s['summary']}", float(s["duration_sec"])))
    elif what == "voice":
        p = PROVIDERS[ROUTING["voice"]]
        for s in shots:
            for i, d in enumerate(s["dialogue"], 1):
                text, lang = spoken_line(d)
                jobs.append((f"{s['shot_id']}_{i:02d}_{d['character']}", ROUTING["voice"], text, (d["character"], lang)))
                cost += len(text) / 1_000_000 * p["usd_per_million_chars"]

    def job_cost(j) -> float:
        name, pname, prompt, extra = j
        p = PROVIDERS[pname]
        if what == "images":
            return p.get("usd_per_image", 0)
        if what == "video":
            return extra[0] * p.get("usd_per_second", 0)
        if what == "sfx":
            return p.get("usd_per_generation", 0)
        return len(prompt) / 1_000_000 * p.get("usd_per_million_chars", 0)

    manual = [j for j in jobs if PROVIDERS[j[1]]["api"] == "manual"]
    jobs = [j for j in jobs if PROVIDERS[j[1]]["api"] != "manual"]
    if skip_existing and not retake_only:
        before = len(jobs)
        jobs = [j for j in jobs if not _find_any(media, j[0])]
        if before - len(jobs) and not plan_only:
            print(f"이미 만들어진 {before - len(jobs)}건은 건너뜁니다.")
    if manual:
        manual = [j for j in manual if not _find_any(media, j[0])]
    cost = sum(job_cost(j) for j in jobs)
    result = {"done": 0, "failed": [], "usd": 0.0, "manual": [j[0] for j in manual]}
    if not plan_only:
        print(f"\n이번 실행: {what} {len(jobs)}건, 예상 비용 약 {cost:.2f}달러 (약 {cost * 1400:,.0f}원)")
    if manual and not plan_only:
        print(f"수동(웹) 생성 대상 {len(manual)}건: `export`의 서비스별 시트로 만든 뒤 `import`로 가져오세요.")
    result["planned_usd"] = cost
    result["planned_jobs"] = len(jobs)
    if plan_only or not jobs:
        return result
    if budget is not None:
        spent = ledger(out_dir)["spent_usd"]
        if spent + cost > budget:
            raise BudgetExceeded(f"예산 초과: 지금까지 {spent:.2f} + 이번 {cost:.2f} > 상한 {budget:.2f}달러")
    if not assume_yes and input("실행할까요? (y/N) ").strip().lower() != "y":
        print("취소했습니다.")
        return result

    manifest_path = out_dir / "media" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
    lock = threading.Lock()

    def run(job):
        name, pname, prompt, extra = job
        path = media / f"{name}{EXT[what]}"
        last = None
        for attempt in range(3):
            try:
                if what == "images":
                    _download(gen_image(pname, prompt), path)
                elif what == "video":
                    secs, first, neg, prev = extra
                    if prev:  # 앞 컷 마지막 프레임에서 이어 찍기 (컷 사이 동작·위치 연결)
                        pv = _find_any(media, prev)
                        if pv:
                            lf = out_dir / "media" / "frames" / f"{prev}_last.png"
                            lf.parent.mkdir(parents=True, exist_ok=True)
                            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-sseof", "-0.1", "-i", str(pv),
                                            "-frames:v", "1", str(lf)], check=False)
                            first = lf if lf.exists() else first
                    _download(gen_video(pname, prompt, secs, first, neg), path)
                elif what == "sfx":
                    path.write_bytes(gen_sfx(pname, prompt, extra))
                else:
                    import casting  # 작품의 media/voices.json > (호환) 공통 설정 > 기본 목소리
                    who, lang = extra if isinstance(extra, tuple) else (extra, None)
                    vid = casting.voice_for(out_dir, who, pname)
                    path.write_bytes(gen_voice(pname, prompt, vid, lang))
                return job, path, None
            except requests.HTTPError as e:
                last = e
                code = e.response.status_code if e.response is not None else 0
                if code not in (408, 409, 429) and code < 500:
                    break  # 요청 자체가 잘못된 경우는 재시도하지 않음
            except (requests.ConnectionError, requests.Timeout, TimeoutError) as e:
                last = e
            except Exception as e:  # 생성 실패(콘텐츠 거절 등)
                last = e
                break
            time.sleep(5 * (attempt + 1))
        return job, None, last

    def waves(js):
        """이어 찍기 컷은 앞 컷이 끝난 뒤에 생성되도록 단계(wave)로 나눈다."""
        names = {j[0] for j in js}
        left, done_names = list(js), set()
        while left:
            wave = [j for j in left if not (what == "video" and j[3][3] in names and j[3][3] not in done_names)]
            if not wave:
                wave = left
            yield wave
            done_names |= {j[0] for j in wave}
            left = [j for j in left if j not in wave]

    for wave in waves(jobs):
      with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(run, j) for j in wave]
        for fut in as_completed(futures):
            job, path, err = fut.result()
            name, pname, prompt, _ = job
            with lock:
                if err is None:
                    print(f"  ✓ {name} ({pname})")
                    result["done"] += 1
                    result["usd"] += job_cost(job)
                    manifest.append({"name": name, "provider": pname, "file": str(path.relative_to(out_dir)),
                                     "prompt": prompt, "at": datetime.now().isoformat(timespec="seconds")})
                else:
                    print(f"  ✗ {name} ({pname}): {err}")
                    result["failed"].append(name)
                    manifest.append({"name": name, "provider": pname, "error": str(err),
                                     "at": datetime.now().isoformat(timespec="seconds")})
                manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    by_provider: dict[str, float] = {}
    for j in jobs:
        if j[0] not in result["failed"]:
            by_provider[j[1]] = by_provider.get(j[1], 0) + job_cost(j)
    _ledger_add(out_dir, what, result["done"], result["usd"], by_provider, len(result["failed"]), retake_only)
    with (out_dir / "비용.md").open("a", encoding="utf-8") as f:
        f.write(f"- {datetime.now():%Y-%m-%d %H:%M} {what} 성공 {result['done']} / 실패 {len(result['failed'])}, "
                f"예상 {result['usd']:.2f}달러 (누적 {ledger(out_dir)['spent_usd']:.2f})\n")
    return result


def _find_any(folder: Path, stem: str) -> Path | None:
    if not folder.exists():
        return None
    for f in folder.glob(f"{glob_escape(stem)}.*"):
        if f.stat().st_size > 0:
            return f
    return None


def glob_escape(s: str) -> str:
    return re.sub(r"([\[\]*?])", r"[\1]", s)


# ---------------------------------------------------------------- 검수 (Claude가 콘티 이미지를 직접 보고 판단)
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "이미지 이름 (shot_id 또는 sheet_인물)"},
                    "verdict": {"type": "string", "enum": ["pass", "retake"]},
                    "issues": {"type": "array", "items": {"type": "string"}},
                    "prompt_fix": {"type": "string", "description": "재생성 시 프롬프트에 더하거나 바꿀 영어 문구 (pass면 빈 문자열)"},
                    "emotion_score": {"type": "integer", "description": "감정 목표 달성도 1~5 (5=한눈에 읽힘). 기준 이미지는 0"},
                },
                "required": ["name", "verdict", "issues", "prompt_fix", "emotion_score"],
                "additionalProperties": False,
            },
        },
        "overall": {"type": "string", "description": "전체 총평 (톤 통일성, 인물 일관성, 다음 단계 권고)"},
    },
    "required": ["items", "overall"],
    "additionalProperties": False,
}


def _review_bytes(path: Path, max_side: int = 1600) -> bytes:
    """v0.5.14 검수용 이미지: 2k PNG(10MB 넘음)가 MiniMax 한도(10MB)에 걸려 검수가 통째로 넘어가던 문제 → 긴 변 1600px JPEG로."""
    data = path.read_bytes()
    try:
        from io import BytesIO

        from PIL import Image
        im = Image.open(BytesIO(data))
        if max(im.size) <= max_side and len(data) < 3_000_000:
            return data
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue()
    except Exception:
        return data


def _media_type(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


def review(out_dir: Path, shotlist: dict, batch: int = 12, only: set[str] | None = None,
           kind: str = "review_first") -> int:
    """콘티 검수. 기본은 1차 검수(PD 배분: MiniMax), kind='review'는 재생성 후보에 대한 핵심 결정(Claude).
    only를 주면 그 이미지만 검수하고 기존 review.json에 합친다."""
    import base64

    import llm

    from roles import ROLES

    img_dir = out_dir / "media" / "images"
    files = sorted(img_dir.glob("*.*")) if img_dir.exists() else []
    if only is not None:
        files = [f for f in files if f.stem in only]
    if not files:
        raise SystemExit("검수할 이미지가 없습니다. 먼저 `generate --what images`를 실행하세요.")
    shots = {s["shot_id"]: s for s in shotlist["shots"]}
    checks = "\n".join(f"[{ROLES[k]['name']}] " + " / ".join(ROLES[k]["qc"])
                        for k in ("director", "casting", "art", "dop", "gaffer", "location"))
    sheets = [f for f in files if f.stem.startswith("sheet_")]
    kind_ko = {"character": "인물", "location": "장소", "prop": "소품"}
    ref_desc = {n: f"{kind_ko[k]} '{el['name']}' 기준 이미지 — 엘리먼트 정의: "
                   f"{describe(el, k, v['scenes'][0] if v and v.get('scenes') else None)}"
                for n, k, el, v in references(shotlist)}

    results, overall = [], []
    for i in range(0, len(files), batch):
        chunk = files[i:i + batch]
        content = [{"type": "text", "text": (
            "당신은 감독·캐스팅 디렉터·미술감독·카메라 감독·조명감독·로케이션 디렉터로 구성된 검수팀입니다. "
            "아래 콘티 이미지들을 샷 리스트의 의도와 비교해 검수하세요. 영상 생성 비용을 쓰기 전 단계이므로, "
            "영상으로 만들었을 때 문제가 될 요소는 엄격하게 retake로 판정합니다.\n\n"
            f"공통 스타일: {shotlist.get('style_prompt', '')}\n금지 요소: {shotlist.get('negative_prompt', '')}\n\n"
            f"역할별 검수 기준:\n{checks}\n\n"
            "특히 확인: 인물이 캐릭터 시트와 같은 사람인가, 같은 씬의 빛과 색이 일치하는가, "
            "손·얼굴 왜곡, 화면 속 이상한 글자·로고, 감정 목표가 화면에 보이는가.\n"
            "결함만 보지 말고 컷마다 emotion_score(감정 목표 달성도 1~5)를 매기세요: 표정·자세·구도·빛이 감정 목표와 연기 지시(시작 상태)를 "
            "한눈에 전하면 5, 무표정·어긋난 감정이면 1~2. 핵심 컷(key)이 2점 이하면 결함이 없어도 retake로 하고, "
            "prompt_fix에 보이는 행동·표정으로 고칠 문구를 쓰세요. 기준 이미지는 0.")}]
        if all(f.stem in ref_desc for f in chunk):
            content[0]["text"] += ("\n\n이번 묶음은 기준 이미지(인물 시트·장소·소품)입니다. 이후 모든 콘티와 영상의 기준이 되므로, "
                                   "엘리먼트 정의(고정 요소·변형)와 다른 점, 얼굴·손 왜곡, 배경 잡물, 글자·로고, 조명이 구워진 그림자를 엄격하게 봅니다.")
        # 일관성 비교용으로 캐릭터 시트를 매 묶음 앞에 붙임 (기준 이미지만 검수할 때는 생략)
        for f in sheets[:4] if not all(c.stem in ref_desc for c in chunk) else []:
            data = _review_bytes(f)
            content += [{"type": "text", "text": f"[기준 캐릭터 시트] {f.stem}"},
                        {"type": "image", "source": {"type": "base64", "media_type": _media_type(data),
                                                     "data": base64.b64encode(data).decode()}}]
        for f in chunk:
            data = _review_bytes(f)
            s = shots.get(f.stem)
            desc = (f"[검수 대상] {f.stem} — {s['summary']} / 등급: {s.get('tier', '')} / 감정: {s.get('emotion', '')} / "
                    f"연기: {s.get('performance', '')} / 첫 프레임: {s.get('start_frame', '')} / "
                    f"카메라: {s.get('camera', '')} / 조명: {s.get('lighting', '')} / 인물: {', '.join(s['characters'])} / "
                    f"연속성: {s.get('continuity', '')}") if s else \
                f"[검수 대상] {f.stem} — {ref_desc[f.stem]}" if f.stem in ref_desc else f"[검수 대상] {f.stem}"
            content += [{"type": "text", "text": desc},
                        {"type": "image", "source": {"type": "base64", "media_type": _media_type(data),
                                                     "data": base64.b64encode(data).decode()}}]
        if kind == "review":
            content.insert(0, {"type": "text", "text": (
                "[핵심 결정] 아래 이미지들은 1차 검수에서 재생성 후보로 올라온 것입니다. 재생성은 크레딧을 쓰므로, "
                "영상으로 만들었을 때 실제로 문제가 될 때만 retake로 확정하고 사소한 문제는 pass로 돌리세요.")})
        print(f"검수 중({kind}): {i + 1}~{i + len(chunk)} / {len(files)}")
        data = llm.structured(content, REVIEW_SCHEMA, kind, out_dir, "qc")
        if not data:
            print("  이 묶음은 검수가 완료되지 않았습니다.")
            continue
        for it in data["items"]:
            it["by"] = data["_by"]
        results += data["items"]
        overall.append(data["overall"])

    rv_path = out_dir / "media" / "review.json"
    if only is not None and rv_path.exists():  # 일부만 다시 본 경우 기존 결과에 합친다
        merged = {x["name"]: x for x in json.loads(rv_path.read_text(encoding="utf-8"))}
        merged.update({x["name"]: x for x in results})
        results = list(merged.values())
    retakes = [r for r in results if r["verdict"] == "retake"]
    by = {}
    for r in results:
        by[r.get("by", "?")] = by.get(r.get("by", "?"), 0) + 1
    lines = ["# 콘티 검수 결과", "", f"검수 {len(results)}장 · 통과 {len(results) - len(retakes)} · 재생성 {len(retakes)} "
             f"(판정: " + ", ".join(f"{k} {v}" for k, v in by.items()) + ")", "",
             "## 총평", *overall, ""]
    scored = sorted((r for r in results if r.get("emotion_score") and r["name"] in shots), key=lambda r: r["emotion_score"])
    if scored:
        avg = sum(r["emotion_score"] for r in scored) / len(scored)
        lines += ["## 감정 목표 달성도", f"평균 {avg:.1f} / 5 (컷 {len(scored)}개)", "",
                  "| 컷 | 등급 | 감정 목표 | 달성도 |", "|---|---|---|---|",
                  *[f"| {r['name']} | {shots[r['name']].get('tier', '')} | {shots[r['name']].get('emotion', '')} | {r['emotion_score']} |"
                    for r in scored[:10]], ""]
    lines += ["## 재생성 목록"]
    for r in retakes:
        lines += [f"### {r['name']}", *[f"- {x}" for x in r["issues"]], f"- 프롬프트 보완: `{r['prompt_fix']}`", ""]
    (out_dir / "07_콘티검수.md").write_text("\n".join(lines), encoding="utf-8")
    (out_dir / "media" / "review.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장: {out_dir / '07_콘티검수.md'} (재생성 {len(retakes)}장)")
    return len(retakes)


# ---------------------------------------------------------------- 엘리먼트별 일관성 체크
CONSISTENCY_SCHEMA = {
    "type": "object",
    "properties": {
        "shots": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "검사 대상 이미지 이름 (shot_id)"},
                    "visible": {"type": "boolean", "description": "이 엘리먼트가 화면에서 확인 가능한가"},
                    "scores": {
                        "type": "array",
                        "description": "속성별 일치 점수 1~5 (5=기준과 동일)",
                        "items": {
                            "type": "object",
                            "properties": {"attribute": {"type": "string"}, "score": {"type": "integer"},
                                           "note": {"type": "string"}},
                            "required": ["attribute", "score", "note"],
                            "additionalProperties": False,
                        },
                    },
                    "verdict": {"type": "string", "enum": ["pass", "retake"]},
                    "prompt_fix": {"type": "string", "description": "재생성 시 더할 영어 문구 (pass면 빈 문자열)"},
                },
                "required": ["name", "visible", "scores", "verdict", "prompt_fix"],
                "additionalProperties": False,
            },
        },
        "drift": {"type": "string", "description": "컷이 진행되며 서서히 달라지는 경향(드리프트)이 있으면 설명, 없으면 빈 문자열"},
        "reference_fix": {"type": "string", "description": "기준 엘리먼트 정의(고정 요소·변형)를 보강할 영어 문구 제안, 없으면 빈 문자열"},
    },
    "required": ["shots", "drift", "reference_fix"],
    "additionalProperties": False,
}


def _image_block(path: Path) -> dict:
    import base64
    data = _review_bytes(path)
    return {"type": "image", "source": {"type": "base64", "media_type": _media_type(data),
                                        "data": base64.b64encode(data).decode()}}


def _find(folder: Path, stem: str) -> Path | None:
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        if (folder / f"{stem}{ext}").exists():
            return folder / f"{stem}{ext}"
    return None


def _video_frames(out_dir: Path, shot_id: str) -> list[Path]:
    """영상의 시작·중간·끝 프레임을 뽑는다 (ffmpeg 필요). 컷 안에서 얼굴이 변하는지도 잡기 위함."""
    import shutil
    import subprocess
    src = out_dir / "media" / "video" / f"{shot_id}.mp4"
    if not src.exists() or not shutil.which("ffmpeg"):
        return []
    fdir = out_dir / "media" / "frames"
    fdir.mkdir(parents=True, exist_ok=True)
    try:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                                   capture_output=True, text=True, check=True).stdout.strip())
    except Exception:
        return []
    frames = []
    for tag, t in (("a", 0.3), ("b", dur / 2), ("c", max(dur - 0.3, 0))):
        dst = fdir / f"{shot_id}_{tag}.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", str(dst)],
                       check=False)
        if dst.exists():
            frames.append(dst)
    return frames


def consistency(out_dir: Path, shotlist: dict, include_video: bool = False, batch: int = 10,
                only: set[str] | None = None, frames_only: bool = False, kind: str | None = None) -> int:
    """엘리먼트 일관성 1차 검사 (PD 배분: MiniMax). 불일치 컷은 review.json에 retake 후보로 들어가고,
    재생성 여부는 review 결정 단계(Claude)에서 확정된다."""
    import llm
    llm_kind = kind or ("video_qc_first" if include_video else "consistency_first")
    # 영상 1차 검수를 Gemini가 맡으면 프레임 3장 대신 컷 영상을 통째로 보낸다 (안 되면 프레임으로 돌아감)
    use_video = include_video and llm.route(llm_kind, "qc", "", out_dir) == "gemini"

    img_dir = out_dir / "media" / "images"
    # 기준 이미지(엘리먼트 × 변형)마다, 그 변형이 적용되는 씬의 컷들만 비교한다.
    elements = []
    for ref_stem, kind, el, v in references(shotlist):
        if v and v.get("_extra"):  # 표정 시트·리버스 앵글은 일관성 비교 기준으로 쓰지 않는다
            continue
        label = el["name"] + (f" ({SPEC[kind]['variant_label']}: {v['id']})" if v and len(el.get(SPEC[kind]["variants_key"], [])) > 1 else "")
        scene = (v or {}).get("scenes", [None])[0] if v and v.get("scenes") else None
        related = [s for s in shotlist["shots"] if shot_uses(s, kind, el["name"])
                   and variant_for(el, kind, s.get("scene"), s) is v]
        elements.append((kind, label, describe(el, kind, scene), ref_stem, related))
    kind_ko = {"character": "인물", "location": "장소", "prop": "소품"}
    report = ["# 엘리먼트별 일관성 체크", "",
              "점수: 5 = 기준 이미지와 동일, 3 = 눈에 띄게 다름, 1 = 다른 대상으로 보임", ""]
    retakes: dict[str, list[str]] = {}
    by_backend = "?"

    for kind, name, desc, ref_stem, related in elements:
        ref = _find(img_dir, ref_stem)
        targets = []
        for s in related:
            if only is not None and s["shot_id"] not in only:
                continue
            img = _find(img_dir, s["shot_id"])
            if img and not frames_only:
                targets.append((s, s["shot_id"], img))
            if include_video:
                vid = out_dir / "media" / "video" / f"{s['shot_id']}.mp4"
                if use_video and vid.exists():
                    targets.append((s, s["shot_id"], vid))
                else:
                    for f in _video_frames(out_dir, s["shot_id"]):
                        targets.append((s, f.stem, f))
        report += [f"## {kind_ko[kind]}: {name}", f"기준 묘사: {desc}", ""]
        if not ref or not targets:
            report += ["(기준 이미지 또는 검사할 이미지가 없어 건너뜀)", ""]
            print(f"건너뜀: {kind_ko[kind]} {name}")
            continue
        attrs = check_attributes(kind)
        schema = json.loads(json.dumps(CONSISTENCY_SCHEMA))
        schema["properties"]["shots"]["items"]["properties"]["scores"]["items"]["properties"]["attribute"]["enum"] = attrs
        rows, drifts, ref_fixes = [], [], []
        step = 3 if use_video else batch  # 영상은 요청 크기 제한 때문에 3컷씩
        for i in range(0, len(targets), step):
            chunk = targets[i:i + step]
            content = [
                {"type": "text", "text": (
                    f"당신은 연속성 담당 검수자입니다. 아래 첫 이미지는 {kind_ko[kind]} '{name}'의 기준 이미지이고, "
                    f"기준 묘사는 다음과 같습니다: {desc}\n"
                    f"이어지는 이미지들에서 이 {kind_ko[kind]}만 집중해서 기준과 비교하세요. 다른 요소는 평가하지 않습니다.\n"
                    f"속성별로 1~5점을 매기세요: {', '.join(attrs)}.\n"
                    "어느 속성이든 3점 이하이면 retake로 판정하고, 기준에 가깝게 되돌릴 영어 문구를 prompt_fix에 쓰세요. "
                    "의상은 같은 씬 구간 안에서만 비교하고, 이야기상 의도된 변화(연속성 메모에 적힌 것)는 감점하지 않습니다. "
                    "엘리먼트가 화면에서 확인되지 않으면 visible=false, verdict=pass로 두세요.")},
                {"type": "text", "text": f"[기준] {ref_stem}"}, _image_block(ref),
            ]
            gem = list(content)
            if any(p.suffix == ".mp4" for _, _, p in chunk):
                gem[0] = {"type": "text", "text": content[0]["text"] + (
                    "\n검사 대상은 컷 영상 전체입니다. 컷이 진행되는 동안 얼굴·헤어·의상·형태가 변하거나 녹아내리는지(모핑)도 보고, "
                    "한 순간이라도 기준과 달라지면 그 시점(초)을 note에 적으세요. name에는 컷 이름을 그대로 씁니다.")}
            for s, label, path in chunk:
                head = {"type": "text", "text": f"[검사 대상] {label} — 씬 {s['scene']}, {s['summary']} / "
                                                f"연속성 메모: {s.get('continuity', '')}"}
                if path.suffix == ".mp4":
                    gem += [head, {"type": "video", "path": str(path)}]
                    frames = _video_frames(out_dir, s["shot_id"])  # Gemini가 안 될 때 쓸 프레임
                    content += [b for f in frames for b in (
                        {"type": "text", "text": f"[검사 대상] {f.stem} — 씬 {s['scene']}, {s['summary']} / "
                                                 f"연속성 메모: {s.get('continuity', '')}"}, _image_block(f))]
                else:
                    gem += [head, _image_block(path)]
                    content += [head, _image_block(path)]
            print(f"일관성 검사: {kind_ko[kind]} {name} ({i + 1}~{i + len(chunk)} / {len(targets)})")
            data = llm.structured(content, schema, llm_kind, out_dir, "qc", gemini_content=gem)
            if not data:
                print("  완료되지 않음")
                continue
            by_backend = data["_by"]
            rows += data["shots"]
            if data["drift"]:
                drifts.append(data["drift"])
            if data["reference_fix"]:
                ref_fixes.append(data["reference_fix"])

        report += ["| 컷 | " + " | ".join(attrs) + " | 판정 |", "|---|" + "---|" * (len(attrs) + 1)]
        for r in rows:
            sc = {x["attribute"]: x["score"] for x in r["scores"]}
            cells = [str(sc.get(a, "-")) for a in attrs]
            mark = "—" if not r["visible"] else ("✅" if r["verdict"] == "pass" else "🔁 재생성")
            report.append(f"| {r['name']} | " + " | ".join(cells) + f" | {mark} |")
            if r["verdict"] == "retake" and r["visible"]:
                shot_id = r["name"].rsplit("_", 1)[0] if r["name"].endswith(("_a", "_b", "_c")) else r["name"]
                retakes.setdefault(shot_id, []).append(r["prompt_fix"])
                notes = "; ".join(f"{x['attribute']}: {x['note']}" for x in r["scores"] if x["score"] <= 3)
                report.append(f"|  ↳ {notes} |" + " |" * (len(attrs) + 1))
        visible = [r for r in rows if r["visible"]]
        if visible:
            avg = sum(x["score"] for r in visible for x in r["scores"]) / max(1, sum(len(r["scores"]) for r in visible))
            report.append(f"\n평균 일치도 {avg:.1f} / 5")
        if drifts:
            report += ["", "**드리프트**: " + " ".join(drifts)]
        if ref_fixes:
            report += ["", f"**기준 묘사 보강 제안**: `{' '.join(ref_fixes)}`"]
        report.append("")

    (out_dir / "08_엘리먼트일관성.md").write_text("\n".join(report), encoding="utf-8")
    # 재생성 목록을 검수 파일에 합쳐 `generate --retake-only`로 바로 쓰이게 함 (영상은 review_video.json — 트랙별로 따로)
    rv = out_dir / "media" / ("review_video.json" if include_video else "review.json")
    items = json.loads(rv.read_text(encoding="utf-8")) if rv.exists() else []
    by_name = {x["name"]: x for x in items}
    for shot_id, fixes in retakes.items():
        x = by_name.setdefault(shot_id, {"name": shot_id, "verdict": "retake", "issues": [], "prompt_fix": ""})
        x["verdict"] = "retake"
        x["by"] = by_backend
        x["issues"].append("엘리먼트 일관성 불일치")
        x["prompt_fix"] = " ".join(dict.fromkeys(filter(None, [x["prompt_fix"], *fixes])))
    rv.write_text(json.dumps(list(by_name.values()), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장: {out_dir / '08_엘리먼트일관성.md'} (재생성 대상 {len(retakes)}컷 → {rv.name}에 반영)")
    return len(retakes)


# ---------------------------------------------------------------- 웹 수동 생성 (구독 크레딧 활용)
MANUAL_SERVICES = {
    # 서비스: (지원 길이, 프롬프트 최대 글자, 제외 요소 칸 여부, 메모)
    "runway": ([5, 10], 1000, False, "Gen-4 계열: 첫 프레임에 콘티 이미지를 넣고 프롬프트는 동작과 카메라 무빙 위주로"),
    "kling": ([5, 10], 2500, True, "Image to Video에 콘티 이미지, Negative Prompt 칸에 제외 요소"),
    "hailuo": ([6, 10], 2000, False, "Image to Video에 콘티 이미지를 첫 프레임으로"),
}


def _motion_prompt(shotlist: dict, shot: dict) -> str:
    """첫 프레임(콘티)이 외형을 잡아 주므로, image-to-video에는 동작·무빙만 쓴다 (Cinematique S2, Kling KB2·KB4).
    외형·배경·조명을 다시 쓰면 얼굴·의상·배경이 흔들린다(KB1·KB3·KB5는 S1에서 잠금). media_config cine.i2v_motion_only=false면 예전처럼 조명·스타일도 붙인다."""
    import cine
    motion_only = cine.cfg().get("i2v_motion_only", True)
    parts = [shot["video_prompt"], *[x for x in performance_parts(shot, "video") if not x.startswith("Opens on")]]
    if shot.get("camera"):
        parts.append(f"Camera: {shot['camera']}")
    if shot.get("lighting") and not motion_only:
        parts.append(f"Lighting: {shot['lighting']}")
    parts.append("keep the exact appearance of the people, place, objects and lighting from the first frame")
    if not motion_only:
        parts.append(shotlist.get("style_prompt", ""))
    return cine.end_hold(cine.fix_terms(". ".join(x.strip().rstrip(".") for x in parts if x) + "."))


def export_manual(out_dir: Path, shotlist: dict) -> None:
    exp = out_dir / "media" / "export" / "manual"
    exp.mkdir(parents=True, exist_ok=True)
    img_dir = out_dir / "media" / "images"
    targets = [s for s in shotlist["shots"] if PROVIDERS[video_provider_for(s)]["api"] == "manual"] or shotlist["shots"]
    for svc, (durs, limit, has_neg, memo) in MANUAL_SERVICES.items():
        with (exp / f"{svc}.csv").open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            head = ["저장할 파일명", "shot_id", "등급", "길이(초)", "첫 프레임 이미지", "prompt"] + (["negative_prompt"] if has_neg else [])
            w.writerow(head)
            for s in targets:
                first = _find(img_dir, s["shot_id"])
                prompt = _motion_prompt(shotlist, s)[:limit]
                row = [f"{s['shot_id']}.mp4", s["shot_id"], s["tier"], min(durs, key=lambda d: abs(d - s["duration_sec"])),
                       str(first.relative_to(out_dir)) if first else "(콘티 이미지 없음: 텍스트로 생성)", prompt]
                w.writerow(row + ([negative(shotlist, s)] if has_neg else []))
    # 음악: 씬 단위 큐시트 (Suno 등). 대사 구간은 믹스에서 자동으로 낮아지므로 보컬 없는 연주곡 권장
    scenes: dict[int, list[dict]] = {}
    for s in shotlist["shots"]:
        scenes.setdefault(s["scene"], []).append(s)
    with (exp / "music_suno.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["저장할 파일명", "씬", "길이(초)", "감정 흐름", "음악 큐", "prompt"])
        for sc, ss in sorted(scenes.items()):
            cues = [x.get("music_cue", "") for x in ss if x.get("music_cue") and x["music_cue"].lower() not in ("none", "없음")]
            if not cues:
                continue
            emo = " → ".join(dict.fromkeys(x.get("emotion", "") for x in ss if x.get("emotion")))
            w.writerow([f"scene_{sc}.mp3", sc, sum(x["duration_sec"] for x in ss), emo, " / ".join(dict.fromkeys(cues)),
                        f"instrumental, no vocals, {', '.join(dict.fromkeys(cues))}, mood: {emo}, "
                        f"{shotlist.get('style_prompt', '')[:120]}"])
    guide = ["# 웹 수동 생성 가이드 (구독 크레딧 사용)", "",
             "1. 아래 서비스 중 하나의 CSV를 엽니다. 한 줄이 한 컷입니다.",
             "2. 각 서비스의 Image to Video 화면에 '첫 프레임 이미지'를 올리고 prompt를 붙여 넣습니다.",
             "3. 결과를 **'저장할 파일명'(예: S03-02.mp4)으로 저장**합니다. 이름만 맞으면 순서는 상관없습니다.",
             "4. `python media.py import <결과폴더> --from <다운로드폴더> --what video`로 가져옵니다.",
             "   파일명에 shot_id가 들어 있으면 자동으로 맞춰지고, 이름을 못 바꿨다면 `--order`로 컷 순서대로 배정할 수 있습니다.",
             "5. 이후 `consistency --include-video`, `assemble`이 웹에서 만든 영상에도 그대로 적용됩니다.", ""]
    for svc, (_, _, _, memo) in MANUAL_SERVICES.items():
        guide.append(f"- **{svc}**: `{svc}.csv` — {memo}")
    guide += ["- **음악 (Suno 등)**: `music_suno.csv` — 씬별 연주곡. `scene_<씬>.mp3`로 저장 → "
              "`python media.py import <결과폴더> --from <다운로드폴더> --what music`. 곡 하나로 전체를 깔려면 `main.mp3`.",
              "- **립싱크**: `lipsync.csv` — 대사가 있는 컷. Kling 등의 립싱크 기능에 영상과 대사 음성을 올리고 같은 파일명으로 저장 후 "
              "`import --what video`로 덮어쓰기."]
    guide.append(f"\n대상 컷: {len(targets)}개 (`media_config.json`의 `video_key`/`video_general`이 `manual_premium`인 컷, 없으면 전체)")
    with (exp / "lipsync.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["저장할 파일명", "shot_id", "영상", "대사 음성 파일", "대사"])
        for s in shotlist["shots"]:
            if s.get("dialogue") and not s.get("skip_video"):
                voices = sorted((out_dir / "media" / "voice").glob(f"{glob_escape(s['shot_id'])}_*.mp3")) \
                    if (out_dir / "media" / "voice").exists() else []
                w.writerow([f"{s['shot_id']}.mp4", s["shot_id"], f"media/video/{s['shot_id']}.mp4",
                            " + ".join(v.name for v in voices) or "(음성 생성 후)", " / ".join(d["line"] for d in s["dialogue"])])
    (exp / "가이드.md").write_text("\n".join(guide), encoding="utf-8")


def _norm(x: str) -> str:
    return re.sub(r"[^0-9a-z]", "", x.lower())


def import_files(out_dir: Path, shotlist: dict, src: Path, what: str = "video", by_order: bool = False) -> int:
    """웹에서 내려받은 파일을 shot_id 이름으로 media/<what>/에 복사한다."""
    dst = out_dir / "media" / what
    dst.mkdir(parents=True, exist_ok=True)
    audio = {".mp3", ".wav", ".m4a", ".aac", ".flac"}
    exts = {"video": {".mp4", ".mov", ".webm"}, "images": {".png", ".jpg", ".jpeg", ".webp"},
            "voice": audio, "sfx": audio, "music": audio}[what]
    files = sorted([f for f in src.iterdir() if f.suffix.lower() in exts], key=lambda f: f.stat().st_mtime)
    ids = ([f"scene_{n}" for n in sorted({s["scene"] for s in shotlist["shots"]})] + ["main"] if what == "music"
           else [s["shot_id"] for s in shotlist["shots"]])
    norm_ids = sorted(((_norm(i), i) for i in ids), key=lambda t: -len(t[0]))  # 긴 것부터 (S01-1 vs S01-10)
    manifest_path = out_dir / "media" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
    used, unmatched, n = set(), [], 0
    for f in files:
        nf = _norm(f.stem)
        hit = next((i for k, i in norm_ids if k and k in nf and i not in used), None)
        if hit:
            used.add(hit)
            target = dst / f"{hit}{f.suffix.lower()}"
            shutil.copy2(f, target)
            manifest.append({"name": hit, "provider": "manual", "file": str(target.relative_to(out_dir)),
                             "source": f.name, "at": datetime.now().isoformat(timespec="seconds")})
            n += 1
        else:
            unmatched.append(f)
    if by_order and unmatched:
        missing = [i for i in ids if i not in used and not _find_any(dst, i)]
        for f, i in zip(unmatched, missing):
            target = dst / f"{i}{f.suffix.lower()}"
            shutil.copy2(f, target)
            manifest.append({"name": i, "provider": "manual", "file": str(target.relative_to(out_dir)),
                             "source": f.name, "at": datetime.now().isoformat(timespec="seconds")})
            n += 1
        unmatched = unmatched[len(missing):]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"가져오기 {n}건 → {dst}")
    if unmatched:
        print(f"이름으로 맞추지 못한 파일 {len(unmatched)}개: {', '.join(f.name for f in unmatched[:5])}"
              + (" …" if len(unmatched) > 5 else "") + "  (파일명에 shot_id를 넣거나 --order 사용)")
    return n


def _duration(path: Path) -> float | None:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, check=True).stdout.strip()
        return float(out)
    except Exception:
        return None


def _ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(path: Path, cues: list[tuple[float, float, str, str]]) -> None:
    lines = []
    for i, (a, b, text, _who) in enumerate(cues, 1):
        lines += [str(i), f"{_ts(a)} --> {_ts(b)}", text, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- 러프컷 편집 (편집안 적용)
def _fmt_mmss(t: float) -> str:
    return f"{int(t // 60):02d}:{t % 60:05.2f}"


def _segment(src_vid: Path | None, img: Path | None, c: dict, ed: dict, grade_vf: str, fade_in: float, fade_out: float,
             dst: Path) -> str | None:
    """컷 하나를 화면만(소리 없이) 같은 규격으로 렌더링한다. 쓸 구간(in/out) → 규격 → 컬러 매칭 → 길이 맞춤 → 페이드."""
    W, H, F = ed["width"], ed["height"], ed["fps"]
    D = c["dur"]
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    cmd += (["-i", str(src_vid)] if src_vid else ["-loop", "1", "-framerate", str(F), "-i", str(img)])
    vf = []
    if src_vid and c["in_sec"] > 0:
        vf += [f"trim=start={c['in_sec']:.3f}", "setpts=PTS-STARTPTS"]
    vf += [f"scale={W}:{H}:force_original_aspect_ratio=decrease", f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2", "setsar=1", f"fps={F}"]
    if grade_vf:
        vf.append(grade_vf)
    vf += [f"tpad=stop_mode=clone:stop_duration={D:.3f}", f"trim=duration={D:.3f}", "setpts=PTS-STARTPTS"]
    if fade_in > 0:
        vf.append(f"fade=t=in:st=0:d={fade_in:.3f}")
    if fade_out > 0:
        vf.append(f"fade=t=out:st={max(0, D - fade_out):.3f}:d={fade_out:.3f}")
    vf.append("format=yuv420p")
    cmd += ["-vf", ",".join(vf), "-an", "-t", f"{D:.3f}", "-r", str(F), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-video_track_timescale", str(F * 512), str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return None if r.returncode == 0 else r.stderr.strip()[-300:]


def _join_video(segs: list[Path], cuts: list[dict], dst: Path, work: Path) -> None:
    """컷을 잇는다. dissolve가 없으면 다시 인코딩하지 않고 붙이고, 있으면 xfade로 겹친다."""
    if not any(c["transition"] == "dissolve" for c in cuts[1:]):
        lst = work / "concat.txt"
        lst.write_text("".join(f"file '{p.name}'\n" for p in segs), encoding="utf-8")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(dst)],
                       check=True)
        return
    ins, fl, cur = [], [], "[0:v]"
    for p in segs:
        ins += ["-i", str(p)]
    for i, c in enumerate(cuts[1:], 1):
        lab = f"[j{i}]"
        if c["transition"] == "dissolve":
            fl.append(f"{cur}[{i}:v]xfade=transition=fade:duration={c['transition_sec']:.3f}:offset={c['start']:.3f}{lab}")
        else:
            fl.append(f"{cur}[{i}:v]concat=n=2:v=1:a=0{lab}")
        cur = lab
    script = work / "join_filter.txt"
    script.write_text(";".join(fl), encoding="utf-8")
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *ins, "-filter_complex_script", str(script), "-map", cur,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(dst)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("컷 잇기 실패: " + r.stderr.strip()[-500:])


def _dialogue_track(items: list[tuple[Path, float]], total: float, dst: Path) -> None:
    ins = ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
    fl, labels = [], ["[0:a]"]
    for k, (f, st) in enumerate(items, 1):
        ins += ["-i", str(f)]
        ms = int(max(0.0, st) * 1000)
        fl.append(f"[{k}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms}[x{k}]")
        labels.append(f"[x{k}]")
    fl.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=first[a]")
    script = dst.with_suffix(".filter.txt")
    script.write_text(";".join(fl), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *ins, "-filter_complex_script", str(script), "-map", "[a]",
                    "-t", f"{total:.3f}", str(dst)], check=True)


def assemble(out_dir: Path, shotlist: dict, still_only: bool = False, name: str = "rough_cut.mp4") -> Path:
    """편집안(media/edit/edit_plan.json, 없으면 기본 규칙)대로 컷을 자르고 잇고, 대사를 타임라인에 얹어 러프컷을 만든다.
    - 쓸 구간(in/out)·전환(cut/dissolve/dip)·첫/끝 페이드, 컬러 매칭(media/grade/grade.json)을 컷마다 적용
    - 대사: 컷 시작 + 지연 + 오프셋(J컷은 음수). 컷보다 길면 다음 컷 위로 이어짐(L컷)
    still_only면 콘티 정지 화면과 샷 리스트 길이 그대로 애니매틱을 만든다.
    편집 프로그램(DaVinci·Premiere·CapCut)용 편집표 CSV도 함께 쓴다."""
    import edit as edit_mod
    if cut_version() == "19" and name.endswith(".mp4") and not name.endswith("_19.mp4"):
        name = name[:-4] + "_19.mp4"  # 19금 마스터는 15세 편집본 파일을 덮어쓰지 않는다
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg가 필요합니다.")
    ed = {"width": 1280, "height": 720, "fps": 24, "voice_delay": 0.5, **CONFIG.get("edit", {})}
    delay = ed["voice_delay"]
    media = out_dir / "media"
    work = media / ("animatic_edit" if still_only else "edit")
    work.mkdir(parents=True, exist_ok=True)
    grades = {}
    if not still_only:
        import grade as grade_mod
        grades = grade_mod.filters(out_dir)
    cuts, meta = edit_mod.timeline_cuts(out_dir, shotlist, still_only)
    usable = []
    for c in cuts:
        s = c["shot"]
        c["vid"] = None if (still_only or s.get("skip_video")) else _find_any(media / "video", s["shot_id"])
        c["img"] = _find(media / "images", s["shot_id"])
        if not c["vid"] and not c["img"]:
            print(f"  건너뜀 {s['shot_id']}: 영상·콘티 없음")
            continue
        usable.append(c)
    if not usable:
        raise SystemExit("이어 붙일 컷이 없습니다.")
    # 빠진 컷이 있으면 타임라인 시작을 다시 계산한다
    t = 0.0
    for i, c in enumerate(usable):
        if i == 0:
            c["transition"], c["transition_sec"] = "cut", 0.0
        if c["transition"] == "dissolve":
            c["transition_sec"] = min(c["transition_sec"], usable[i - 1]["dur"] / 2, c["dur"] / 2)
            t -= c["transition_sec"]
        c["start"] = round(t, 3)
        t += c["dur"]
    total = round(t, 3)
    segs = []
    for i, c in enumerate(usable):
        nxt = usable[i + 1] if i + 1 < len(usable) else None
        fade_in = meta["start_fade_sec"] if i == 0 else (c["transition_sec"] / 2 if c["transition"] == "dip" else 0.0)
        fade_out = meta["end_fade_sec"] if not nxt else (nxt["transition_sec"] / 2 if nxt["transition"] == "dip" else 0.0)
        fade_in, fade_out = min(fade_in, c["dur"] / 2), min(fade_out, c["dur"] / 2)
        seg = work / f"{c['shot_id']}.mp4"
        err = _segment(c["vid"], c["img"], c, ed, grades.get(c["shot_id"], ""), fade_in, fade_out, seg)
        if err:
            raise RuntimeError(f"컷 렌더링 실패 {c['shot_id']}: {err}")
        segs.append(seg)
    video_only = work / "_video.mp4"
    _join_video(segs, usable, video_only, work)

    # 대사: 타임라인에 직접 배치 (J컷·L컷)
    placements, cues, last_end, overlaps = [], [], 0.0, []
    for c in usable:
        s = c["shot"]
        voices = sorted((media / "voice").glob(f"{glob_escape(s['shot_id'])}_*.mp3")) if (media / "voice").exists() else []
        cursor = max(0.0, c["start"] + delay + c["audio_offset_sec"])
        if voices and cursor < last_end - 0.05:
            overlaps.append(s["shot_id"])
        for k, d in enumerate(s.get("dialogue", [])):
            v = voices[k] if k < len(voices) else None
            vd = (_duration(v) or max(1.0, len(d["line"]) * 0.18)) if v else max(1.0, len(d["line"]) * 0.18)
            if v:
                placements.append((v, cursor))
            end = min(cursor + vd, total)
            if cursor < total:
                cues.append((cursor, end, d["line"], d["character"]))
            cursor = end + (0 if v else 0.2)
        last_end = max(last_end, cursor)
    dlg = work / "_dialogue.wav"
    _dialogue_track(placements, total, dlg)
    out = media / name
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video_only), "-i", str(dlg), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", str(out)], check=True)
    if overlaps:
        print(f"  ⚠ 대사가 앞 컷 대사와 겹침: {', '.join(overlaps)} — 편집안의 audio_offset_sec·컷 길이를 확인하세요")
    if still_only:
        print(f"애니매틱: {out} (콘티 {len(segs)}컷, {total:.0f}초) — 영상 생성 전에 이야기 흐름과 길이를 확인하세요")
        return out
    with (media / "편집표.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "씬", "등급", "시작", "길이(초)", "소스", "소스 종류", "대사 파일", "효과음", "음악 큐",
                    "소스 in", "소스 out", "전환", "전환 길이", "대사 오프셋"])
        for c in usable:
            s = c["shot"]
            voices = sorted((media / "voice").glob(f"{glob_escape(s['shot_id'])}_*.mp3")) if (media / "voice").exists() else []
            w.writerow([s["shot_id"], s["scene"], s["tier"], _fmt_mmss(c["start"]), c["dur"],
                        str((c["vid"] or c["img"]).relative_to(out_dir)), "영상" if c["vid"] else "콘티 정지화면",
                        ", ".join(v.name for v in voices), s.get("sfx", ""), s.get("music_cue", ""),
                        c["in_sec"] if c["vid"] else 0, c["out_sec"] if c["vid"] else c["dur"], c["transition"],
                        c["transition_sec"], c["audio_offset_sec"]])
    write_srt(media / "subtitles.srt", cues)
    still = sum(1 for c in usable if not c["vid"])
    print(f"러프컷: {out} (컷 {len(segs)}개, {total:.1f}초, 정지화면 {still}컷, 편집안 {'적용' if meta['has_plan'] else '기본 규칙'}"
          f"{', 컬러 매칭 ' + str(len(grades)) + '컷' if grades else ''}) · 편집표: {media / '편집표.csv'}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="샷 리스트 기반 이미지·영상·음성 견적/내보내기/생성")
    ap.add_argument("command", choices=["estimate", "export", "generate", "review", "consistency", "import", "assemble"])
    ap.add_argument("out_dir", help="main.py 결과 폴더")
    ap.add_argument("--what", choices=["images", "video", "voice", "sfx", "music"])
    ap.add_argument("--tier", choices=["key", "general"])
    ap.add_argument("--limit", type=int, help="앞에서부터 N개 샷만 (시험용)")
    ap.add_argument("--retakes", type=int, help="견적용 재생성 횟수 (기본: 설정값)")
    ap.add_argument("--include-video", action="store_true", help="consistency: 생성된 영상의 시작·중간·끝 프레임도 검사 (ffmpeg 필요)")
    ap.add_argument("--from", dest="src", help="import: 내려받은 파일이 있는 폴더")
    ap.add_argument("--order", action="store_true", help="import: 이름으로 못 맞춘 파일을 컷 순서대로 배정")
    ap.add_argument("--yes", action="store_true", help="generate: 확인 질문 없이 실행")
    ap.add_argument("--budget", type=float, help="generate: 누적 예상 지출 상한(USD)")
    ap.add_argument("--workers", type=int, default=4, help="generate: 동시 요청 수")
    ap.add_argument("--retake-only", action="store_true", help="review에서 retake 판정된 것만 보완 프롬프트로 다시 생성")
    ap.add_argument("--cut", choices=["15", "19"], help="assemble·estimate: 편집판 (기본 15세 편집본, 19는 19금 마스터)")
    a = ap.parse_args()
    if a.cut:
        os.environ["SF_CUT"] = a.cut

    out = Path(a.out_dir)
    shotlist = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    if a.command == "estimate":
        print_estimate(estimate(shotlist, a.retakes))
    elif a.command == "export":
        export(out, shotlist)
    elif a.command == "review":
        review(out, shotlist)
    elif a.command == "consistency":
        consistency(out, shotlist, a.include_video)
    elif a.command == "import":
        if not a.src:
            raise SystemExit("--from <폴더>를 지정하세요.")
        import_files(out, shotlist, Path(a.src).expanduser(), a.what or "video", a.order)
    elif a.command == "assemble":
        assemble(out, shotlist)
    else:
        if not a.what:
            raise SystemExit("--what images|video|voice 를 지정하세요.")
        try:
            generate(out, shotlist, a.what, a.tier, a.limit, a.retake_only,
                     assume_yes=a.yes, budget=a.budget, workers=a.workers)
        except BudgetExceeded as e:
            raise SystemExit(str(e))


if __name__ == "__main__":
    main()
