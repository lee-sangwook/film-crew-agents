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
import time
from datetime import datetime
from pathlib import Path

import requests

CONFIG = json.loads((Path(__file__).parent / "media_config.json").read_text(encoding="utf-8"))
PROVIDERS = CONFIG["providers"]
ROUTING = CONFIG["routing"]


# ---------------------------------------------------------------- 프롬프트 조립
def build_prompt(shotlist: dict, shot: dict, kind: str) -> str:
    """샷 하나의 최종 생성 프롬프트. kind = 'image' | 'video'.
    순서: 주체·행동(+무빙) → 카메라 → 조명 → 인물·장소·소품 고정 묘사 → 공통 스타일.
    고정 묘사를 매 컷 똑같이 붙여 인물·공간·소품 일관성을 지킨다."""
    looks = {c["name"]: c["visual_prompt"] for c in shotlist.get("characters", [])}
    places = {l["name"]: l["visual_prompt"] for l in shotlist.get("locations", [])}
    things = {p["name"]: p["visual_prompt"] for p in shotlist.get("props", [])}
    parts = [shot["video_prompt"] if kind == "video" else shot["image_prompt"]]
    if shot.get("camera"):
        parts.append(f"Camera: {shot['camera']}" if kind == "video" else
                     "Framing: " + shot["camera"].split(",")[0])
    if shot.get("lighting"):
        parts.append(f"Lighting: {shot['lighting']}")
    who = [f"{n}: {looks[n]}" for n in shot.get("characters", []) if n in looks]
    if who:
        parts.append("Characters — " + "; ".join(who))
    if shot.get("location") in places:
        parts.append(f"Location: {places[shot['location']]}")
    props = [things[n] for n in shot.get("props", []) if n in things]
    if props:
        parts.append("Props: " + "; ".join(props))
    parts.append(shotlist.get("style_prompt", ""))
    return ". ".join(x.strip().rstrip(".") for x in parts if x and x.strip()) + "."


def negative(shotlist: dict) -> str:
    return shotlist.get("negative_prompt", "text, watermark, logo, distorted face, extra fingers")


def location_ref_prompt(shotlist: dict, l: dict) -> str:
    return ("establishing wide shot of an empty location, no people, clear view of the whole space and its landmark details, "
            f"neutral daylight. {l['visual_prompt']}. {shotlist.get('style_prompt', '')}")


def prop_ref_prompt(shotlist: dict, p: dict) -> str:
    return ("product reference shot of a single object, centered, front and three-quarter view, "
            f"flat even lighting, neutral grey background. {p['visual_prompt']}. {shotlist.get('style_prompt', '')}")


def sheet_prompt(shotlist: dict, c: dict) -> str:
    return ("character reference sheet, front view, three-quarter view, side view and back view of the same person, "
            "full body and face close-up, flat even lighting with no shadows, neutral 18% grey background. "
            f"{c['visual_prompt']}. {shotlist.get('style_prompt', '')}")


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
    rows.append(("캐릭터 시트", ROUTING["character_sheet"], len(shotlist["characters"]) * 3,
                 len(shotlist["characters"]) * 3 * sheet["usd_per_image"]))
    n_ref = len(shotlist.get("locations", [])) + len(shotlist.get("props", []))
    rows.append(("장소·소품 기준 이미지", ROUTING["character_sheet"], n_ref * 2, n_ref * 2 * sheet["usd_per_image"]))
    rows.append(("콘티 이미지", ROUTING["storyboard_image"], len(shots) * 2,
                 len(shots) * 2 * img["usd_per_image"]))
    for tier in ("general", "key"):
        pname = ROUTING[f"video_{tier}"]
        p = PROVIDERS[pname]
        tier_shots = [s for s in shots if s["tier"] == tier]
        secs = sum(_clip_seconds(p, s["duration_sec"]) for s in tier_shots)
        rows.append((f"영상 ({'핵심' if tier == 'key' else '일반'} 컷 {len(tier_shots)}개 × 재생성 {retakes}회)",
                     pname, secs * retakes, secs * retakes * p["usd_per_second"]))
    chars = sum(len(d["line"]) for s in shots for d in s["dialogue"])
    rows.append(("대사 음성 (재생성 2회)", ROUTING["voice"], chars * 2,
                 chars * 2 / 1_000_000 * tts["usd_per_million_chars"]))

    total = sum(r[3] for r in rows)
    final_sec = sum(s["duration_sec"] for s in shots)
    return {"rows": rows, "total": total, "final_seconds": final_sec}


def print_estimate(est: dict) -> None:
    print(f"\n완성 영상 길이(샷 합계): 약 {est['final_seconds'] // 60}분 {est['final_seconds'] % 60}초")
    print(f"{'항목':<40}{'서비스':<24}{'수량':>10}{'USD':>10}")
    for name, prov, qty, usd in est["rows"]:
        print(f"{name:<40}{prov:<24}{qty:>10,}{usd:>10.2f}")
    print(f"{'합계':<74}{est['total']:>10.2f}  (약 {est['total'] * 1400:,.0f}원, 1달러=1,400원)")
    print("※ 단가는 media_config.json의 추정값입니다. 실제 청구액은 각 사 콘솔에서 확인하세요.")


# ---------------------------------------------------------------- 내보내기
def export(out_dir: Path, shotlist: dict) -> None:
    exp = out_dir / "media" / "export"
    exp.mkdir(parents=True, exist_ok=True)
    neg = negative(shotlist)

    with (exp / "콘티_이미지_프롬프트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "등급", "감정", "설명", "image_prompt", "negative_prompt"])
        for s in shotlist["shots"]:
            w.writerow([s["shot_id"], s["tier"], s.get("emotion", ""), s["summary"],
                        build_prompt(shotlist, s, "image"), neg])

    with (exp / "영상_프롬프트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "등급", "배정 서비스", "길이(초)", "감정", "연속성 메모", "video_prompt", "negative_prompt"])
        for s in shotlist["shots"]:
            w.writerow([s["shot_id"], s["tier"], video_provider_for(s), s["duration_sec"], s.get("emotion", ""),
                        s.get("continuity", ""), build_prompt(shotlist, s, "video"), neg])

    with (exp / "대사_녹음대본.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "인물", "대사", "말투·감정", "목소리 설정"])
        voices = {c["name"]: c["voice"] for c in shotlist["characters"]}
        for s in shotlist["shots"]:
            for d in s["dialogue"]:
                w.writerow([s["shot_id"], d["character"], d["line"], d.get("delivery", ""), voices.get(d["character"], "")])

    with (exp / "사운드_큐시트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "효과음", "음악 큐"])
        for s in shotlist["shots"]:
            w.writerow([s["shot_id"], s["sfx"], s["music_cue"]])

    with (exp / "캐릭터_시트_프롬프트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["인물", "visual_prompt", "목소리"])
        for c in shotlist["characters"]:
            w.writerow([c["name"], sheet_prompt(shotlist, c), c["voice"]])

    with (exp / "장소_소품_기준.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["구분", "이름", "고정 묘사"])
        for l in shotlist.get("locations", []):
            w.writerow(["장소", l["name"], l["visual_prompt"]])
        for p in shotlist.get("props", []):
            w.writerow(["소품", p["name"], p["visual_prompt"]])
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


def gen_video(pname: str, prompt: str, seconds: int) -> str:
    p = PROVIDERS[pname]
    if p["api"] == "manual":
        raise ValueError("manual")
    h = {"Authorization": f"Bearer {_key(p)}", "Content-Type": "application/json"}
    base = p["base_url"]

    if p["api"] == "minimax":
        r = requests.post(f"{base}/video_generation", headers=h, timeout=60, json={
            "model": p["model"], "prompt": prompt, "duration": seconds, "resolution": p["resolution"]})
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
        r = requests.post(f"{base}/services/aigc/video-generation/video-synthesis",
                          headers={**h, "X-DashScope-Async": "enable"}, timeout=60, json={
                              "model": p["model"], "input": {"prompt": prompt},
                              "parameters": {"size": p["size"], "duration": seconds}})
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
        r = requests.post(f"{base}/contents/generations/tasks", headers=h, timeout=60, json={
            "model": p["model"], "content": [{"type": "text", "text": text}]})
        r.raise_for_status()
        task = r.json()["id"]

        def check():
            o = requests.get(f"{base}/contents/generations/tasks/{task}", headers=h, timeout=60).json()
            if o.get("status") in ("failed", "cancelled"):
                raise RuntimeError(o)
            return o.get("status") == "succeeded", (o.get("content") or {}).get("video_url")
        return _poll(check)
    raise ValueError(pname)


def gen_voice(pname: str, text: str, voice_id: str) -> bytes:
    p = PROVIDERS[pname]
    h = {"Authorization": f"Bearer {_key(p)}", "Content-Type": "application/json"}
    r = requests.post(f"{p['base_url']}/t2a_v2", headers=h, timeout=120, json={
        "model": p["model"], "text": text, "stream": False, "language_boost": p["language_boost"],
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
def generate(out_dir: Path, shotlist: dict, what: str, tier: str | None, limit: int | None,
             retake_only: bool = False) -> None:
    media = out_dir / "media" / what
    media.mkdir(parents=True, exist_ok=True)
    shots = [s for s in shotlist["shots"] if not tier or s["tier"] == tier]
    fixes: dict[str, str] = {}
    if retake_only:
        rv = out_dir / "media" / "review.json"
        if not rv.exists():
            raise SystemExit("review.json이 없습니다. 먼저 `review`를 실행하세요.")
        fixes = {r["name"]: r["prompt_fix"] for r in json.loads(rv.read_text(encoding="utf-8"))
                 if r["verdict"] == "retake"}
        shots = [s for s in shots if s["shot_id"] in fixes]
        shotlist = {**shotlist,
                    "characters": [c for c in shotlist["characters"] if "sheet_" + c["name"] in fixes],
                    "locations": [l for l in shotlist.get("locations", []) if "loc_" + l["name"] in fixes],
                    "props": [x for x in shotlist.get("props", []) if "prop_" + x["name"] in fixes]}
    shots = shots[: limit or None]

    def fix(name: str, prompt: str) -> str:
        return f"{prompt} {fixes[name]}" if fixes.get(name) else prompt
    # 이번 실행분 견적
    jobs, cost = [], 0.0
    if what == "images":
        p = PROVIDERS[ROUTING["character_sheet"]]
        for c in shotlist["characters"]:
            prompt = fix("sheet_" + c["name"], sheet_prompt(shotlist, c))
            jobs.append(("sheet_" + c["name"], ROUTING["character_sheet"], prompt, None))
            cost += p["usd_per_image"]
        for l in shotlist.get("locations", []):
            jobs.append(("loc_" + l["name"], ROUTING["character_sheet"], fix("loc_" + l["name"], location_ref_prompt(shotlist, l)), None))
            cost += p["usd_per_image"]
        for x in shotlist.get("props", []):
            jobs.append(("prop_" + x["name"], ROUTING["character_sheet"], fix("prop_" + x["name"], prop_ref_prompt(shotlist, x)), None))
            cost += p["usd_per_image"]
        p = PROVIDERS[ROUTING["storyboard_image"]]
        for s in shots:
            jobs.append((s["shot_id"], ROUTING["storyboard_image"], fix(s["shot_id"], build_prompt(shotlist, s, "image")), None))
            cost += p["usd_per_image"]
    elif what == "video":
        for s in shots:
            pname = video_provider_for(s)
            p = PROVIDERS[pname]
            secs = _clip_seconds(p, s["duration_sec"])
            jobs.append((s["shot_id"], pname, fix(s["shot_id"], build_prompt(shotlist, s, "video")), secs))
            cost += secs * p["usd_per_second"]
    elif what == "voice":
        p = PROVIDERS[ROUTING["voice"]]
        for s in shots:
            for i, d in enumerate(s["dialogue"], 1):
                jobs.append((f"{s['shot_id']}_{i:02d}_{d['character']}", ROUTING["voice"], d["line"], d["character"]))
                cost += len(d["line"]) / 1_000_000 * p["usd_per_million_chars"]

    manual = [j for j in jobs if PROVIDERS[j[1]]["api"] == "manual"]
    jobs = [j for j in jobs if PROVIDERS[j[1]]["api"] != "manual"]
    print(f"\n이번 실행: {what} {len(jobs)}건, 예상 비용 약 {cost:.2f}달러 (약 {cost * 1400:,.0f}원)")
    if manual:
        print(f"수동 처리 {len(manual)}건은 `export`의 영상_프롬프트.csv를 이용하세요.")
    if not jobs or input("실행할까요? (y/N) ").strip().lower() != "y":
        print("취소했습니다.")
        return

    manifest_path = out_dir / "media" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
    for name, pname, prompt, extra in jobs:
        print(f"  · {name} ({pname}) …", end=" ", flush=True)
        try:
            if what == "images":
                path = media / f"{name}.png"
                _download(gen_image(pname, prompt), path)
            elif what == "video":
                path = media / f"{name}.mp4"
                _download(gen_video(pname, prompt, extra), path)
            else:
                vid = CONFIG["voices"].get(extra, PROVIDERS[pname]["default_voice_id"])
                path = media / f"{name}.mp3"
                path.write_bytes(gen_voice(pname, prompt, vid))
            print("완료")
            manifest.append({"name": name, "provider": pname, "file": str(path.relative_to(out_dir)),
                             "prompt": prompt, "at": datetime.now().isoformat(timespec="seconds")})
        except Exception as e:  # 한 건 실패해도 나머지는 계속
            print(f"실패: {e}")
            manifest.append({"name": name, "provider": pname, "error": str(e)})
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    with (out_dir / "비용.md").open("a", encoding="utf-8") as f:
        f.write(f"- {datetime.now():%Y-%m-%d %H:%M} {what} {len(jobs)}건, 예상 {cost:.2f}달러\n")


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
                },
                "required": ["name", "verdict", "issues", "prompt_fix"],
                "additionalProperties": False,
            },
        },
        "overall": {"type": "string", "description": "전체 총평 (톤 통일성, 인물 일관성, 다음 단계 권고)"},
    },
    "required": ["items", "overall"],
    "additionalProperties": False,
}


def _media_type(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


def review(out_dir: Path, shotlist: dict, batch: int = 12) -> None:
    import base64

    import anthropic

    from roles import ROLES

    img_dir = out_dir / "media" / "images"
    files = sorted(img_dir.glob("*.*")) if img_dir.exists() else []
    if not files:
        raise SystemExit("검수할 이미지가 없습니다. 먼저 `generate --what images`를 실행하세요.")
    shots = {s["shot_id"]: s for s in shotlist["shots"]}
    checks = "\n".join(f"[{ROLES[k]['name']}] " + " / ".join(ROLES[k]["qc"])
                        for k in ("director", "casting", "art", "dop", "gaffer", "location"))
    sheets = [f for f in files if f.stem.startswith("sheet_")]

    client = anthropic.Anthropic()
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
            "손·얼굴 왜곡, 화면 속 이상한 글자·로고, 감정 목표가 화면에 보이는가.")}]
        # 일관성 비교용으로 캐릭터 시트를 매 묶음 앞에 붙임
        for f in sheets[:4] if chunk is not sheets else []:
            data = f.read_bytes()
            content += [{"type": "text", "text": f"[기준 캐릭터 시트] {f.stem}"},
                        {"type": "image", "source": {"type": "base64", "media_type": _media_type(data),
                                                     "data": base64.b64encode(data).decode()}}]
        for f in chunk:
            data = f.read_bytes()
            s = shots.get(f.stem)
            desc = (f"[검수 대상] {f.stem} — {s['summary']} / 감정: {s.get('emotion', '')} / "
                    f"카메라: {s.get('camera', '')} / 조명: {s.get('lighting', '')} / 인물: {', '.join(s['characters'])} / "
                    f"연속성: {s.get('continuity', '')}") if s else f"[검수 대상] {f.stem}"
            content += [{"type": "text", "text": desc},
                        {"type": "image", "source": {"type": "base64", "media_type": _media_type(data),
                                                     "data": base64.b64encode(data).decode()}}]
        print(f"검수 중: {i + 1}~{i + len(chunk)} / {len(files)}")
        resp = client.beta.messages.create(
            model="claude-opus-5-5", max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": REVIEW_SCHEMA}},
            messages=[{"role": "user", "content": content}],
        )
        if resp.stop_reason != "end_turn":
            print(f"  이 묶음은 검수가 완료되지 않았습니다 (stop_reason={resp.stop_reason}).")
            continue
        data = json.loads(next(b.text for b in resp.content if b.type == "text"))
        results += data["items"]
        overall.append(data["overall"])

    retakes = [r for r in results if r["verdict"] == "retake"]
    lines = ["# 콘티 검수 결과", "", f"검수 {len(results)}장 · 통과 {len(results) - len(retakes)} · 재생성 {len(retakes)}", "",
             "## 총평", *overall, "", "## 재생성 목록"]
    for r in retakes:
        lines += [f"### {r['name']}", *[f"- {x}" for x in r["issues"]], f"- 프롬프트 보완: `{r['prompt_fix']}`", ""]
    (out_dir / "07_콘티검수.md").write_text("\n".join(lines), encoding="utf-8")
    (out_dir / "media" / "review.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장: {out_dir / '07_콘티검수.md'} (재생성 {len(retakes)}장)")


# ---------------------------------------------------------------- 엘리먼트별 일관성 체크
ELEMENT_ATTRS = {
    "character": ["얼굴 (이목구비·얼굴형)", "헤어 (길이·색·스타일)", "나이·체형", "의상 (같은 씬 구간 기준)", "고유 특징 (흉터·안경·액세서리)"],
    "location": ["공간 구조 (창·문 위치, 높이)", "재질·마감", "랜드마크 소품", "색감·시대감"],
    "prop": ["형태·크기", "색", "재질", "상태 (낡음·파손 정도, 이야기상 변화 반영)"],
}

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
        "reference_fix": {"type": "string", "description": "기준 묘사(visual_prompt)를 보강할 영어 문구 제안, 없으면 빈 문자열"},
    },
    "required": ["shots", "drift", "reference_fix"],
    "additionalProperties": False,
}


def _image_block(path: Path) -> dict:
    import base64
    data = path.read_bytes()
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


def consistency(out_dir: Path, shotlist: dict, include_video: bool = False, batch: int = 10) -> None:
    import anthropic

    img_dir = out_dir / "media" / "images"
    elements = (
        [("character", c["name"], c["visual_prompt"], "sheet_" + c["name"]) for c in shotlist["characters"]]
        + [("location", l["name"], l["visual_prompt"], "loc_" + l["name"]) for l in shotlist.get("locations", [])]
        + [("prop", x["name"], x["visual_prompt"], "prop_" + x["name"]) for x in shotlist.get("props", [])]
    )
    kind_ko = {"character": "인물", "location": "장소", "prop": "소품"}
    client = anthropic.Anthropic()
    report = ["# 엘리먼트별 일관성 체크", "",
              "점수: 5 = 기준 이미지와 동일, 3 = 눈에 띄게 다름, 1 = 다른 대상으로 보임", ""]
    retakes: dict[str, list[str]] = {}

    for kind, name, desc, ref_stem in elements:
        field = {"character": "characters", "location": "location", "prop": "props"}[kind]
        related = [s for s in shotlist["shots"]
                   if (s.get("location") == name if field == "location" else name in s.get(field, []))]
        ref = _find(img_dir, ref_stem)
        targets = []
        for s in related:
            img = _find(img_dir, s["shot_id"])
            if img:
                targets.append((s, s["shot_id"], img))
            if include_video:
                for f in _video_frames(out_dir, s["shot_id"]):
                    targets.append((s, f.stem, f))
        report += [f"## {kind_ko[kind]}: {name}", f"기준 묘사: {desc}", ""]
        if not ref or not targets:
            report += ["(기준 이미지 또는 검사할 이미지가 없어 건너뜀)", ""]
            print(f"건너뜀: {kind_ko[kind]} {name}")
            continue
        attrs = ELEMENT_ATTRS[kind]
        schema = json.loads(json.dumps(CONSISTENCY_SCHEMA))
        schema["properties"]["shots"]["items"]["properties"]["scores"]["items"]["properties"]["attribute"]["enum"] = attrs
        rows, drifts, ref_fixes = [], [], []
        for i in range(0, len(targets), batch):
            chunk = targets[i:i + batch]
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
            for s, label, path in chunk:
                content += [{"type": "text", "text": f"[검사 대상] {label} — 씬 {s['scene']}, {s['summary']} / "
                                                     f"연속성 메모: {s.get('continuity', '')}"},
                            _image_block(path)]
            print(f"일관성 검사: {kind_ko[kind]} {name} ({i + 1}~{i + len(chunk)} / {len(targets)})")
            resp = client.beta.messages.create(
                model="claude-opus-5-5", max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                output_config={"effort": "high", "format": {"type": "json_schema", "schema": schema}},
                messages=[{"role": "user", "content": content}],
            )
            if resp.stop_reason != "end_turn":
                print(f"  완료되지 않음 (stop_reason={resp.stop_reason})")
                continue
            data = json.loads(next(b.text for b in resp.content if b.type == "text"))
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
    # 재생성 목록을 review.json에 합쳐 `generate --retake-only`로 바로 쓰이게 함
    rv = out_dir / "media" / "review.json"
    items = json.loads(rv.read_text(encoding="utf-8")) if rv.exists() else []
    by_name = {x["name"]: x for x in items}
    for shot_id, fixes in retakes.items():
        x = by_name.setdefault(shot_id, {"name": shot_id, "verdict": "retake", "issues": [], "prompt_fix": ""})
        x["verdict"] = "retake"
        x["issues"].append("엘리먼트 일관성 불일치")
        x["prompt_fix"] = " ".join(dict.fromkeys(filter(None, [x["prompt_fix"], *fixes])))
    rv.write_text(json.dumps(list(by_name.values()), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장: {out_dir / '08_엘리먼트일관성.md'} (재생성 대상 {len(retakes)}컷 → review.json에 반영)")


def main() -> None:
    ap = argparse.ArgumentParser(description="샷 리스트 기반 이미지·영상·음성 견적/내보내기/생성")
    ap.add_argument("command", choices=["estimate", "export", "generate", "review", "consistency"])
    ap.add_argument("out_dir", help="main.py 결과 폴더")
    ap.add_argument("--what", choices=["images", "video", "voice"])
    ap.add_argument("--tier", choices=["key", "general"])
    ap.add_argument("--limit", type=int, help="앞에서부터 N개 샷만 (시험용)")
    ap.add_argument("--retakes", type=int, help="견적용 재생성 횟수 (기본: 설정값)")
    ap.add_argument("--include-video", action="store_true", help="consistency: 생성된 영상의 시작·중간·끝 프레임도 검사 (ffmpeg 필요)")
    ap.add_argument("--retake-only", action="store_true", help="review에서 retake 판정된 것만 보완 프롬프트로 다시 생성")
    a = ap.parse_args()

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
    else:
        if not a.what:
            raise SystemExit("--what images|video|voice 를 지정하세요.")
        generate(out, shotlist, a.what, a.tier, a.limit, a.retake_only)


if __name__ == "__main__":
    main()
