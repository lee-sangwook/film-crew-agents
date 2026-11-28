"""6단계 후반: 샷 리스트(06_샷리스트.json)로 이미지·영상·음성을 견적 내고, 내보내고, 생성한다.

  python media.py estimate output/20261128_1200           # 비용 견적만
  python media.py export   output/20261128_1200           # 서비스별 프롬프트 CSV 내보내기
  python media.py generate output/20261128_1200 --what images
  python media.py generate output/20261128_1200 --what video --tier general --limit 3
  python media.py generate output/20261128_1200 --what voice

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
    style = shotlist["style_prompt"]
    looks = {c["name"]: c["visual_prompt"] for c in shotlist["characters"]}

    def full_prompt(s: dict, key: str) -> str:
        who = "; ".join(f"{n}: {looks[n]}" for n in s["characters"] if n in looks)
        return f"{s[key]}. {who}. {style}".strip()

    with (exp / "콘티_이미지_프롬프트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "등급", "설명", "image_prompt"])
        for s in shotlist["shots"]:
            w.writerow([s["shot_id"], s["tier"], s["summary"], full_prompt(s, "image_prompt")])

    with (exp / "영상_프롬프트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "등급", "배정 서비스", "길이(초)", "video_prompt"])
        for s in shotlist["shots"]:
            w.writerow([s["shot_id"], s["tier"], video_provider_for(s), s["duration_sec"], full_prompt(s, "video_prompt")])

    with (exp / "대사_녹음대본.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "인물", "대사", "목소리 설정"])
        voices = {c["name"]: c["voice"] for c in shotlist["characters"]}
        for s in shotlist["shots"]:
            for d in s["dialogue"]:
                w.writerow([s["shot_id"], d["character"], d["line"], voices.get(d["character"], "")])

    with (exp / "사운드_큐시트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot_id", "효과음", "음악 큐"])
        for s in shotlist["shots"]:
            w.writerow([s["shot_id"], s["sfx"], s["music_cue"]])

    with (exp / "캐릭터_시트_프롬프트.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["인물", "visual_prompt", "목소리"])
        for c in shotlist["characters"]:
            w.writerow([c["name"], f"character reference sheet, front / side / back views, neutral grey background. "
                                   f"{c['visual_prompt']}. {style}", c["voice"]])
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
def generate(out_dir: Path, shotlist: dict, what: str, tier: str | None, limit: int | None) -> None:
    media = out_dir / "media" / what
    media.mkdir(parents=True, exist_ok=True)
    shots = [s for s in shotlist["shots"] if not tier or s["tier"] == tier][: limit or None]
    style = shotlist["style_prompt"]
    looks = {c["name"]: c["visual_prompt"] for c in shotlist["characters"]}

    # 이번 실행분 견적
    jobs, cost = [], 0.0
    if what == "images":
        p = PROVIDERS[ROUTING["character_sheet"]]
        for c in shotlist["characters"]:
            prompt = (f"character reference sheet, front / side / back views, neutral grey background. "
                      f"{c['visual_prompt']}. {style}")
            jobs.append(("sheet_" + c["name"], ROUTING["character_sheet"], prompt, None))
            cost += p["usd_per_image"]
        p = PROVIDERS[ROUTING["storyboard_image"]]
        for s in shots:
            who = "; ".join(looks[n] for n in s["characters"] if n in looks)
            jobs.append((s["shot_id"], ROUTING["storyboard_image"], f"{s['image_prompt']}. {who}. {style}", None))
            cost += p["usd_per_image"]
    elif what == "video":
        for s in shots:
            pname = video_provider_for(s)
            p = PROVIDERS[pname]
            secs = _clip_seconds(p, s["duration_sec"])
            who = "; ".join(looks[n] for n in s["characters"] if n in looks)
            jobs.append((s["shot_id"], pname, f"{s['video_prompt']}. {who}. {style}", secs))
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


def main() -> None:
    ap = argparse.ArgumentParser(description="샷 리스트 기반 이미지·영상·음성 견적/내보내기/생성")
    ap.add_argument("command", choices=["estimate", "export", "generate"])
    ap.add_argument("out_dir", help="main.py 결과 폴더")
    ap.add_argument("--what", choices=["images", "video", "voice"])
    ap.add_argument("--tier", choices=["key", "general"])
    ap.add_argument("--limit", type=int, help="앞에서부터 N개 샷만 (시험용)")
    ap.add_argument("--retakes", type=int, help="견적용 재생성 횟수 (기본: 설정값)")
    a = ap.parse_args()

    out = Path(a.out_dir)
    shotlist = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    if a.command == "estimate":
        print_estimate(estimate(shotlist, a.retakes))
    elif a.command == "export":
        export(out, shotlist)
    else:
        if not a.what:
            raise SystemExit("--what images|video|voice 를 지정하세요.")
        generate(out, shotlist, a.what, a.tier, a.limit)


if __name__ == "__main__":
    main()
