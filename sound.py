"""사운드 트랙: 음향 감독의 사운드 플랜 → 배경음(앰비언스)·효과음·음악 생성 또는 웹 수동 → 스템별 믹스.

  python sound.py plan     output/내작품          # 06_사운드플랜.json/.md (음향 감독이 작성)
  python sound.py estimate output/내작품          # 사운드 생성 견적
  python sound.py export   output/내작품          # 웹 수동 생성 시트 (Suno·MiniMax 웹·ElevenLabs 웹)
  python sound.py generate output/내작품 [--only music|ambience|sfx] [--yes] [--budget 30]
  python sound.py import   output/내작품 --from ~/Downloads   # 파일명: M1.mp3 / scene_3.mp3 / S03-02_1.mp3
  python sound.py spot     output/내작품          # 스파팅: 효과음을 화면 움직임에 프레임 단위로 맞춤 → 19_사운드스파팅.md
  python sound.py mix      output/내작품          # 스템 4개(대사·배경음·효과음·음악) + 믹스 (post.py master가 자동 사용)

트랙 구조
- 배경음: 씬마다 하나를 씬 길이만큼 반복해 깐다 → AI 영상의 컷 단절감을 소리로 이어 준다
- 효과음: 컷 안의 특정 시점(offset, 생성 클립 시작 기준)에 놓는 단발 소리. 스파팅이 화면 움직임 피크에 맞추고,
  편집안에서 잘린 구간(in/out)을 반영해 타임라인 위치를 정한다
- 씬 전환: 다음 씬 배경음을 컷보다 먼저 들인다(프리랩, sound.ambience_prelap_sec)
- 음악: 큐(M1, M2 …) 단위로 시작 컷~끝 컷에 걸쳐 깔고 페이드 인/아웃. 대사가 나오면 자동으로 낮춘다(더킹)
생성 경로 (media_config.json의 routing.music / ambience / sfx)
- 음악: minimax_music(API, ※ 2026-08-20 이후 신규 가입 불가) · elevenlabs_music(API, 형식 미확인) · manual_suno(웹 수동)
- 배경음·효과음: elevenlabs_sfx(API) · manual_sfx(웹 수동)
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import requests

import media
from roles import profile_text
import genres

CFG = media.CONFIG
SND = {"dialogue_db": 0, "ambience_db": -24, "sfx_db": -8, "music_db": -12, "ambience_loop_sec": 20,
       "duck_music_ratio": 8, "duck_ambience_ratio": 3, "crossfade_sec": 1.0, "ambience_prelap_sec": 0.8,
       "spot_window_sec": 0.75, **CFG.get("sound", {})}
ROUTE = {"music": "manual_suno", "ambience": "elevenlabs_sfx", "sfx": "elevenlabs_sfx", **CFG.get("routing", {})}


def _dir(out: Path, kind: str) -> Path:
    d = out / "media" / "sound" / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------- 사운드 플랜
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "ambience": {
            "type": "array",
            "items": {"type": "object", "properties": {
                "scene": {"type": "integer"},
                "description_ko": {"type": "string"},
                "prompt_en": {"type": "string", "description": "끊김 없이 반복 가능한 배경음 묘사 (영어)"},
                "gain_db": {"type": "number", "description": "기본 대비 가감 (보통 0, 조용한 씬 -4 등)"}},
                "required": ["scene", "description_ko", "prompt_en", "gain_db"], "additionalProperties": False},
        },
        "sfx": {
            "type": "array",
            "items": {"type": "object", "properties": {
                "shot_id": {"type": "string"},
                "offset_sec": {"type": "number", "description": "생성 클립 시작부터 몇 초 뒤 (행동 시점, 스파팅이 화면 움직임에 다시 맞춤)"},
                "description_ko": {"type": "string"},
                "prompt_en": {"type": "string", "description": "단발 효과음 묘사 (영어)"},
                "duration_sec": {"type": "number"}},
                "required": ["shot_id", "offset_sec", "description_ko", "prompt_en", "duration_sec"],
                "additionalProperties": False},
        },
        "music_cues": {
            "type": "array",
            "items": {"type": "object", "properties": {
                "cue_id": {"type": "string", "description": "M1, M2 …"},
                "start_shot": {"type": "string"}, "end_shot": {"type": "string"},
                "description_ko": {"type": "string", "description": "이 음악이 하는 일 (감정·서사 기능)"},
                "mood": {"type": "string"}, "tempo_bpm": {"type": "integer"},
                "instrumentation": {"type": "string"},
                "intensity": {"type": "string", "enum": ["low", "mid", "high"]},
                "prompt_en": {"type": "string", "description": "음악 생성 프롬프트 (영어, 연주곡, 장르·악기·템포·분위기)"},
                "fade_in_sec": {"type": "number"}, "fade_out_sec": {"type": "number"},
                "hit_points": {"type": "array", "description": "음악 악센트를 맞출 화면 사건 (음악감독, 0~3개)",
                               "items": {"type": "object", "properties": {
                                   "shot_id": {"type": "string"}, "offset_sec": {"type": "number", "description": "그 컷 시작부터 몇 초"},
                                   "what": {"type": "string", "description": "사건 (한국어)"}},
                                   "required": ["shot_id", "offset_sec", "what"], "additionalProperties": False}}},
                "required": ["cue_id", "start_shot", "end_shot", "description_ko", "mood", "tempo_bpm", "instrumentation",
                             "intensity", "prompt_en", "fade_in_sec", "fade_out_sec", "hit_points"],
                "additionalProperties": False},
        },
        "silence": {
            "type": "array", "description": "의도적으로 음악을 비우는 구간",
            "items": {"type": "object", "properties": {"shot_id": {"type": "string"}, "reason": {"type": "string"}},
                      "required": ["shot_id", "reason"], "additionalProperties": False},
        },
        "theme": {"type": "string", "description": "작품 전체 음악 테마·사운드 모티프 (한국어)"},
        "mix_notes": {"type": "string"},
    },
    "required": ["ambience", "sfx", "music_cues", "silence", "theme", "mix_notes"],
    "additionalProperties": False,
}


def plan(out: Path, dry_run: bool = False) -> dict:
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    if dry_run:
        scenes = sorted({s["scene"] for s in sl["shots"]})
        data = {"ambience": [{"scene": n, "description_ko": "도시 저녁 소음", "prompt_en": "quiet city street at dusk, distant traffic",
                              "gain_db": 0} for n in scenes],
                "sfx": [{"shot_id": s["shot_id"], "offset_sec": 1.0, "description_ko": s.get("sfx", ""),
                         "prompt_en": s.get("sfx", "") or "footsteps", "duration_sec": 2} for s in sl["shots"][:2]],
                "music_cues": [{"cue_id": "M1", "start_shot": sl["shots"][0]["shot_id"], "end_shot": sl["shots"][-1]["shot_id"],
                                "description_ko": "그리움의 테마", "mood": "nostalgic", "tempo_bpm": 70, "instrumentation": "piano, strings",
                                "intensity": "low", "prompt_en": "nostalgic solo piano with soft strings, 70 bpm, instrumental",
                                "fade_in_sec": 2, "fade_out_sec": 3,
                                "hit_points": [{"shot_id": sl["shots"][-1]["shot_id"], "offset_sec": 1.0, "what": "마지막 컷의 정지"}]}],
                "silence": [], "theme": "피아노 한 대의 그리움", "mix_notes": "대사 우선"}
    else:
        import qc
        bible = (out / "06_비주얼사운드_바이블.md").read_text(encoding="utf-8")[:20000] if (out / "06_비주얼사운드_바이블.md").exists() else ""
        shots = "\n".join(f"{s['shot_id']} 씬{s['scene']} {s['duration_sec']}초 [{s.get('emotion', '')}] {s['summary']} / "
                          f"대사: {' / '.join(d['line'] for d in s.get('dialogue', []))} / 효과음 메모: {s.get('sfx', '')} / "
                          f"음악 메모: {s.get('music_cue', '')}" for s in sl["shots"])
        content = [{"type": "text", "text": (
            f"[사운드 플랜 작성 — 음향 감독(배경음·효과음)과 음악감독(음악 큐) 공동]\n{profile_text('sound', include_qc=False)}\n\n"
            f"{profile_text('composer', include_qc=False)}\n\n"
            "샷 리스트와 비주얼·사운드 바이블(+ 장르 관례)을 보고 사운드 플랜을 만드세요.\n"
            "- ambience: 모든 씬마다 하나. 공간의 소리 지문, 반복해도 티 나지 않는 묘사.\n"
            "- sfx: 화면 속 행동·사물의 단발 소리만 (배경음과 겹치지 않게). 컷마다 0~3개, offset은 행동 시점.\n"
            "- hit_points: 큐마다 음악 악센트를 맞출 화면 사건 0~3개(문이 닫힘, 고백의 첫마디 등, 컷 기준 초).\n"
            "- music_cues: 감정 곡선을 따라 2~6개. 각 큐는 시작 컷과 끝 컷, 서사 기능, 연주곡 프롬프트(보컬 없음). "
            "작품 테마 선율·악기를 큐 사이에 반복해 통일감을 준다. 모든 장면에 음악을 깔지 말고 침묵(silence)도 설계한다.\n"
            "- 음악 큐 프롬프트는 영어로 장르·편성(악기)·템포 BPM·조성/분위기·구조(intro → build → climax → outro)·instrumental, no vocals를 담는다. "
            "theme에는 작품 테마 선율의 성격과 주 악기를 쓴다. 장르 관례와 다르게 가면 mix_notes에 이유를 적는다.\n"
            "- 생성 비용을 아끼기 위해 큐 수는 꼭 필요한 만큼만.\n\n"
            f"{genres.music_brief(out)}\n\n"
            f"## 바이블\n{bible}\n\n## 샷 리스트\n{shots}")}]
        import llm
        data = llm.structured(content, PLAN_SCHEMA, "sound_plan", out, "sound", role="sound", max_tokens=12000)
        if not data:
            raise SystemExit("사운드 플랜을 만들지 못했습니다.")
    (out / "06_사운드플랜.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    md = ["# 사운드 플랜", "", f"테마: {data['theme']}", "", "## 음악 큐", "| 큐 | 구간 | 기능 | 분위기·템포·악기 | 강도 | 페이드 |",
          "|---|---|---|---|---|---|"]
    md += [f"| {c['cue_id']} | {c['start_shot']} → {c['end_shot']} | {c['description_ko']} | {c['mood']}, {c['tempo_bpm']}bpm, "
           f"{c['instrumentation']} | {c['intensity']} | {c['fade_in_sec']}s / {c['fade_out_sec']}s |" for c in data["music_cues"]]
    hits = [f"- {c['cue_id']}: {h['shot_id']} +{h['offset_sec']}s {h['what']}" for c in data["music_cues"] for h in c.get("hit_points", [])]
    if hits:
        md += ["", "## 히트 포인트 (음악 악센트)", *hits]
    md += ["", "## 침묵 구간", *([f"- {x['shot_id']}: {x['reason']}" for x in data["silence"]] or ["- 없음"]),
           "", "## 배경음 (씬별)", *[f"- 씬 {a['scene']}: {a['description_ko']}" for a in data["ambience"]],
           "", "## 효과음", *[f"- {x['shot_id']} +{x['offset_sec']}s: {x['description_ko']}" for x in data["sfx"]],
           "", "## 믹스 메모", data["mix_notes"]]
    (out / "06_사운드플랜.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"사운드 플랜: 음악 큐 {len(data['music_cues'])} · 배경음 {len(data['ambience'])} · 효과음 {len(data['sfx'])} → 06_사운드플랜.md")
    return data


def load_plan(out: Path) -> dict | None:
    p = out / "06_사운드플랜.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ---------------------------------------------------------------- 타임라인
def timeline(out: Path, sl: dict) -> dict[str, tuple[float, float, int]]:
    """shot_id → (시작초, 길이, 씬). 편집표가 있으면 그것을, 없으면 샷 리스트 순서대로 계산."""
    p = out / "media" / "편집표.csv"
    tl, t = {}, 0.0
    if p.exists():
        with p.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                mm, ss = r["시작"].split(":")
                tl[r["shot_id"]] = (int(mm) * 60 + float(ss), float(r["길이(초)"]), int(r["씬"]))
        return tl
    for s in media.cut_shots(sl):
        tl[s["shot_id"]] = (t, float(s["duration_sec"]), s["scene"])
        t += s["duration_sec"]
    return tl


def source_in(out: Path) -> dict[str, float]:
    """shot_id → 편집안에서 쓰기 시작한 클립 지점(초). 효과음 offset(클립 기준)을 타임라인으로 옮길 때 쓴다."""
    p = out / "media" / "편집표.csv"
    if not p.exists():
        return {}
    with p.open(encoding="utf-8-sig") as f:
        return {r["shot_id"]: float(r.get("소스 in") or 0) for r in csv.DictReader(f)}


def cue_span(c: dict, tl: dict) -> tuple[float, float]:
    a = tl.get(c["start_shot"])
    b = tl.get(c["end_shot"])
    if not a or not b:
        return 0.0, 0.0
    return a[0], max(b[0] + b[1] - a[0], 0.0)


def hit_times(c: dict, tl: dict) -> list[float]:
    """음악 큐의 히트 포인트를 큐 시작 기준 초로 (v0.4.0). 생성 프롬프트에 넣어 악센트 위치를 맞춘다."""
    st, length = cue_span(c, tl)
    res = []
    for h in c.get("hit_points", []):
        a = tl.get(h["shot_id"])
        if a:
            t = a[0] + float(h["offset_sec"]) - st
            if 0 <= t <= length:
                res.append(round(t, 1))
    return sorted(res)


def scene_spans(tl: dict) -> dict[int, tuple[float, float]]:
    spans: dict[int, list[float]] = {}
    for st, d, sc in tl.values():
        x = spans.setdefault(sc, [st, st + d])
        x[0], x[1] = min(x[0], st), max(x[1], st + d)
    return {k: (v[0], v[1] - v[0]) for k, v in spans.items()}


# ---------------------------------------------------------------- 생성 작업
def jobs(out: Path, only: str | None = None) -> list[dict]:
    pl = load_plan(out) or {}
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    tl = timeline(out, sl)
    js = []
    if only in (None, "music"):
        for c in pl.get("music_cues", []):
            _, length = cue_span(c, tl)
            hits = hit_times(c, tl)
            js.append({"kind": "music", "name": c["cue_id"], "provider": ROUTE["music"], "seconds": max(length, 10),
                       "prompt": f"{c['prompt_en']}. instrumental, no vocals. mood: {c['mood']}, {c['tempo_bpm']} bpm, "
                                 f"{c['instrumentation']}. {pl.get('theme', '')}"
                                 + (f" Strong musical accents (hits) at {', '.join(f'{t:.1f}s' for t in hits)} from the start." if hits else "")})
    if only in (None, "ambience"):
        for a in pl.get("ambience", []):
            js.append({"kind": "ambience", "name": f"scene_{a['scene']}", "provider": ROUTE["ambience"],
                       "seconds": SND["ambience_loop_sec"],
                       "prompt": f"seamless loopable background ambience, no music, no voices: {a['prompt_en']}"})
    if only in (None, "sfx"):
        counter: dict[str, int] = {}
        for x in pl.get("sfx", []):
            counter[x["shot_id"]] = counter.get(x["shot_id"], 0) + 1
            js.append({"kind": "sfx", "name": f"{x['shot_id']}_{counter[x['shot_id']]}", "provider": ROUTE["sfx"],
                       "seconds": max(0.5, x["duration_sec"]), "prompt": f"single sound effect, no music: {x['prompt_en']}"})
    for j in js:
        j["path_stem"] = _dir(out, j["kind"]) / j["name"]
        p = media.PROVIDERS.get(j["provider"], {})
        j["manual"] = p.get("api") == "manual"
        j["usd"] = p.get("usd_per_generation", 0) + j["seconds"] / 60 * p.get("usd_per_minute", 0)
    return js


def plan_cost(out: Path) -> float:
    return round(sum(j["usd"] for j in jobs(out) if not j["manual"] and not media._find_any(j["path_stem"].parent, j["name"])), 2)


def _gen(j: dict) -> bytes:
    p = media.PROVIDERS[j["provider"]]
    api = p["api"]
    if api == "elevenlabs":
        return media.gen_sfx(j["provider"], j["prompt"], min(j["seconds"], p.get("max_seconds", 22)))
    if api == "minimax_music":
        r = requests.post(f"{p['base_url']}/music_generation", timeout=600,
                          headers={"Authorization": f"Bearer {media._key(p)}", "Content-Type": "application/json"},
                          json={"model": p["model"], "prompt": j["prompt"][:2000], "is_instrumental": True,
                                "audio_setting": {"sample_rate": 44100, "bitrate": 256000, "format": "mp3"}})
        r.raise_for_status()
        data = r.json()
        base = data.get("base_resp", {})
        if base.get("status_code", 0) != 0:
            raise RuntimeError(base)
        audio = (data.get("data") or {}).get("audio") or (data.get("data") or {}).get("audio_url")
        if not audio:
            raise RuntimeError(f"응답에 오디오가 없습니다: {str(data)[:200]}")
        if audio.startswith("http"):
            return requests.get(audio, timeout=300).content
        return bytes.fromhex(audio)
    if api == "elevenlabs_music":  # ※ 형식을 공식 문서로 확인하지 못함
        r = requests.post(f"{p['base_url']}/music", timeout=600,
                          headers={"xi-api-key": media._key(p), "Content-Type": "application/json"},
                          json={"prompt": j["prompt"], "music_length_ms": int(min(j["seconds"], p.get("max_seconds", 300)) * 1000)})
        r.raise_for_status()
        return r.content
    raise ValueError(f"자동 생성할 수 없는 경로: {j['provider']}")


def generate(out: Path, only: str | None = None, assume_yes: bool = False, budget: float | None = None,
             workers: int = 3) -> dict:
    js = [j for j in jobs(out, only) if not media._find_any(j["path_stem"].parent, j["name"])]
    manual = [j for j in js if j["manual"]]
    auto = [j for j in js if not j["manual"]]
    cost = sum(j["usd"] for j in auto)
    res = {"done": 0, "failed": [], "manual": [j["name"] for j in manual], "usd": 0.0}
    print(f"\n사운드 생성: 자동 {len(auto)}건 (예상 {cost:.2f}달러) · 웹 수동 {len(manual)}건")
    if manual:
        export(out)
        print("  웹 수동 대상은 media/export/manual/sound_*.csv를 보고 만든 뒤 `python sound.py import <폴더> --from <다운로드>`")
    if not auto:
        return res
    if budget is not None and media.ledger(out)["spent_usd"] + cost > budget:
        raise media.BudgetExceeded(f"예산 초과: 지금까지 {media.ledger(out)['spent_usd']:.2f} + 사운드 {cost:.2f} > {budget:.2f}달러")
    if not assume_yes and input("실행할까요? (y/N) ").strip().lower() != "y":
        return res
    lock = threading.Lock()

    def run(j):
        last = None
        for attempt in range(3):
            try:
                path = j["path_stem"].with_suffix(".mp3")
                path.write_bytes(_gen(j))
                return j, None
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(5 * (attempt + 1))
        return j, last

    by_provider: dict[str, float] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for fut in as_completed([pool.submit(run, j) for j in auto]):
            j, err = fut.result()
            with lock:
                if err:
                    print(f"  ✗ {j['kind']} {j['name']}: {err}")
                    res["failed"].append(j["name"])
                else:
                    print(f"  ✓ {j['kind']} {j['name']}")
                    res["done"] += 1
                    res["usd"] += j["usd"]
                    by_provider[j["provider"]] = by_provider.get(j["provider"], 0) + j["usd"]
    media._ledger_add(out, "sound", res["done"], res["usd"], by_provider, len(res["failed"]))
    return res


# ---------------------------------------------------------------- 웹 수동 시트·가져오기
def export(out: Path) -> None:
    exp = out / "media" / "export" / "manual"
    exp.mkdir(parents=True, exist_ok=True)
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    tl = timeline(out, sl)
    pl = load_plan(out) or {}
    with (exp / "sound_music.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["저장할 파일명", "큐", "구간", "필요 길이(초)", "서사 기능", "Suno 스타일 (Style of Music)", "프롬프트 (MiniMax·ElevenLabs 웹)"])
        for c in pl.get("music_cues", []):
            _, L = cue_span(c, tl)
            style = f"{c['mood']}, {c['instrumentation']}, {c['tempo_bpm']} bpm, instrumental, cinematic score"
            w.writerow([f"{c['cue_id']}.mp3", c["cue_id"], f"{c['start_shot']}→{c['end_shot']}", round(L, 1),
                        c["description_ko"], style[:200], c["prompt_en"]])
    with (exp / "sound_ambience_sfx.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["저장할 파일명", "종류", "길이(초)", "설명", "프롬프트"])
        for a in pl.get("ambience", []):
            w.writerow([f"scene_{a['scene']}.mp3", "배경음(반복용)", SND["ambience_loop_sec"], a["description_ko"], a["prompt_en"]])
        counter: dict[str, int] = {}
        for x in pl.get("sfx", []):
            counter[x["shot_id"]] = counter.get(x["shot_id"], 0) + 1
            w.writerow([f"{x['shot_id']}_{counter[x['shot_id']]}.mp3", "효과음", x["duration_sec"], x["description_ko"], x["prompt_en"]])
    (exp / "sound_가이드.md").write_text("\n".join([
        "# 사운드 웹 수동 생성 가이드", "",
        "- **음악 (Suno)**: Custom 모드 → Instrumental 켜기 → `Style of Music`에 스타일 칸, 제목에 큐 이름. "
        "필요 길이보다 길게 만들어도 믹스에서 잘라 페이드 처리합니다. 짧으면 반복합니다.",
        "- **음악 (MiniMax·Hailuo 웹, ElevenLabs Music 웹)**: 프롬프트 칸을 그대로 붙여 넣기, 연주곡(보컬 없음)으로.",
        "- **배경음·효과음 (ElevenLabs Sound Effects 웹 등)**: 프롬프트와 길이를 넣고 생성.",
        "- 저장 파일명을 표의 이름으로 맞춘 뒤: `python sound.py import <결과폴더> --from <다운로드폴더>`",
        "- 상업적 이용 조건(특히 음악 서비스의 무료 요금제)은 각 서비스 약관을 확인하세요."]) + "\n", encoding="utf-8")


def import_files(out: Path, src: Path) -> int:
    js = jobs(out)
    exts = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
    files = sorted([f for f in src.iterdir() if f.suffix.lower() in exts], key=lambda f: f.stat().st_mtime)
    names = sorted(js, key=lambda j: -len(j["name"]))
    n = 0
    for f in files:
        nf = media._norm(f.stem)
        j = next((j for j in names if media._norm(j["name"]) and media._norm(j["name"]) in nf), None)
        if j:
            dst = j["path_stem"].with_suffix(f.suffix.lower())
            for old in j["path_stem"].parent.glob(f"{media.glob_escape(j['name'])}.*"):
                old.unlink()
            shutil.copy2(f, dst)
            print(f"  {f.name} → {dst.relative_to(out)}")
            n += 1
    print(f"사운드 가져오기 {n}건")
    return n


# ---------------------------------------------------------------- 스파팅
def _motion_curve(clip: Path, t0: float, length: float) -> list[tuple[float, float]]:
    """클립의 [t0, t0+length] 구간에서 프레임 간 밝기 변화량(YDIF) — 움직임·충격의 크기."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t0):.3f}", "-t", f"{length:.3f}",
                        "-i", str(clip), "-vf", "scale=160:-2,signalstats,metadata=print:key=lavfi.signalstats.YDIF:file=-",
                        "-f", "null", "-"], capture_output=True, text=True)
    pts, curve = None, []
    for line in r.stdout.splitlines():
        if "pts_time:" in line:
            try:
                pts = float(line.rsplit("pts_time:", 1)[1].split()[0])
            except ValueError:
                pts = None
        elif "YDIF=" in line and pts is not None:
            curve.append((max(0.0, t0) + pts, float(line.split("=", 1)[1])))
    return curve


def spot_time(clip: Path, planned: float, window: float) -> tuple[float, str]:
    """계획 시점 ±window 안에서 움직임이 갑자기 커지는 순간(YDIF 상승 최대)으로 맞춘다. 뚜렷한 피크가 없으면 계획 그대로."""
    curve = _motion_curve(clip, planned - window, window * 2)
    if len(curve) < 4:
        return planned, "계획 (움직임 분석 불가)"
    rises = [(curve[i][0], curve[i][1] - curve[i - 1][1]) for i in range(1, len(curve))]
    vals = [r for _, r in rises]
    mu = sum(vals) / len(vals)
    sd = (sum((v - mu) ** 2 for v in vals) / len(vals)) ** 0.5
    thr = max(mu + 1.5 * sd, 1.0)
    onsets = [(t, r) for t, r in rises if r > thr]  # 충격은 '시작' 프레임에 소리가 붙어야 한다 → 뚜렷한 상승 중 계획에 가장 가까운 것
    if sd > 0 and onsets:
        t, _ = min(onsets, key=lambda x: abs(x[0] - planned))
        return round(t, 3), "움직임 시작"
    return planned, "계획 (뚜렷한 움직임 없음)"


def spot(out: Path) -> dict:
    """편집된 타임라인 기준으로 효과음 위치를 확정한다 → media/sound/spotting.json, 19_사운드스파팅.md (크레딧 없음)."""
    pl = load_plan(out)
    if not pl:
        return {}
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    tl, ins = timeline(out, sl), source_in(out)
    res, counter = {}, {}
    for x in pl.get("sfx", []):
        sid = x["shot_id"]
        counter[sid] = counter.get(sid, 0) + 1
        name = f"{sid}_{counter[sid]}"
        if sid not in tl:
            res[name] = {"shot_id": sid, "planned": x["offset_sec"], "spotted": None, "timeline": None, "method": "컷이 편집에서 빠짐"}
            continue
        st, d, _ = tl[sid]
        cin = ins.get(sid, 0.0)
        clip = media._find_any(out / "media" / "video", sid)
        t_src, how = (spot_time(clip, x["offset_sec"], SND["spot_window_sec"]) if clip else (x["offset_sec"], "계획 (정지 화면)"))
        rel = t_src - cin
        note = ""
        if rel < 0 or rel > d - 0.1:  # 편집에서 잘린 구간의 소리 → 컷 안으로 당긴다
            note = " · 잘린 구간이라 컷 안으로 당김"
            rel = min(max(rel, 0.0), max(0.0, d - 0.3))
        res[name] = {"shot_id": sid, "planned": x["offset_sec"], "spotted": t_src, "timeline": round(st + rel, 3),
                     "method": how + note, "what": x.get("description_ko", "")}
    p = _dir(out, "") / "spotting.json"
    p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    moved = [k for k, v in res.items() if v["spotted"] is not None and abs(v["spotted"] - v["planned"]) >= 1 / 24]
    lines = ["# 사운드 스파팅", "", f"효과음 {len(res)}개 · 화면 움직임에 맞춰 옮김 {len(moved)}개 (24fps 기준 1프레임 이상)", "",
             "| 효과음 | 컷 | 내용 | 계획(클립 초) | 스파팅 | 타임라인 | 방법 |", "|---|---|---|---|---|---|---|"]
    lines += [f"| {k} | {v['shot_id']} | {v.get('what', '')} | {v['planned']:.2f} | "
              f"{'' if v['spotted'] is None else '%.2f' % v['spotted']} | {'' if v['timeline'] is None else '%.2f' % v['timeline']} | "
              f"{v['method']} |" for k, v in res.items()]
    (out / "19_사운드스파팅.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"스파팅: 효과음 {len(res)}개 중 {len(moved)}개를 화면 움직임에 맞춤 → 19_사운드스파팅.md")
    return res


# ---------------------------------------------------------------- 믹스
def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-800:])


def _stem(dst: Path, total: float, items: list[tuple[Path, float, float, float, float, float, bool]]) -> Path | None:
    """items: (파일, 시작초, 길이, 게인dB, 페이드인, 페이드아웃, 반복여부) → total 길이의 스템 wav."""
    if not items:
        return None
    ins = ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    fl, labels = [], ["[0:a]"]
    for i, (f, st, L, gain, fi, fo, loop) in enumerate(items, 1):
        ins += (["-stream_loop", "-1"] if loop else []) + ["-i", str(f)]
        L = max(0.1, min(L, total - st))
        fade = f",afade=t=in:d={min(fi, L / 3):.2f}" if fi > 0 else ""
        fade += f",afade=t=out:st={max(0, L - fo):.2f}:d={min(fo, L / 2):.2f}" if fo > 0 else ""
        ms = int(st * 1000)
        fl.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={L:.3f},asetpts=PTS-STARTPTS"
                  f"{fade},volume={gain}dB,adelay={ms}|{ms}[x{i}]")
        labels.append(f"[x{i}]")
    fl.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=first[out]")
    _run(["ffmpeg", "-y", "-loglevel", "error", *ins, "-filter_complex", ";".join(fl), "-map", "[out]",
          "-t", f"{total:.3f}", str(dst)])
    return dst


def mix(out: Path) -> Path | None:
    m = out / "media"
    rough = m / "rough_cut.mp4"
    if not rough.exists():
        raise SystemExit("러프컷이 없습니다 (media/rough_cut.mp4).")
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    pl = load_plan(out)
    if not pl:
        return None
    tl = timeline(out, sl)
    total = max((st + d for st, d, _ in tl.values()), default=0.0)  # 디졸브로 겹치면 길이 합이 아님
    stems = _dir(out, "stems")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(rough), "-vn", "-ac", "2", "-ar", "48000", str(stems / "dialogue.wav")])
    xf, pre = SND["crossfade_sec"], SND["ambience_prelap_sec"]
    amb_items = []
    for a in pl.get("ambience", []):
        f = media._find_any(m / "sound" / "ambience", f"scene_{a['scene']}")
        span = scene_spans(tl).get(a["scene"])
        if f and span:  # 프리랩: 씬 시작보다 먼저 들어와(J컷) 소리가 장면 전환을 이끈다. 첫 씬은 제외
            st = max(0.0, span[0] - (pre if span[0] > 0 else 0) - xf / 2)
            fin = max(xf, span[0] - st)
            amb_items.append((f, st, span[1] + (span[0] - st) + xf / 2, SND["ambience_db"] + a.get("gain_db", 0), fin, xf, True))
    spots = json.loads((_dir(out, "") / "spotting.json").read_text(encoding="utf-8")) if (_dir(out, "") / "spotting.json").exists() else {}
    ins = source_in(out)
    sfx_items, counter = [], {}
    for x in pl.get("sfx", []):
        counter[x["shot_id"]] = counter.get(x["shot_id"], 0) + 1
        name = f"{x['shot_id']}_{counter[x['shot_id']]}"
        f = media._find_any(m / "sound" / "sfx", name)
        if f and x["shot_id"] in tl:
            st, d, _ = tl[x["shot_id"]]
            sp = spots.get(name, {})
            at = sp["timeline"] if sp.get("timeline") is not None else \
                st + min(max(x["offset_sec"] - ins.get(x["shot_id"], 0.0), 0.0), max(0, d - 0.3))
            sfx_items.append((f, at, max(0.3, x["duration_sec"]), SND["sfx_db"], 0.02, 0.15, False))
    silent = {x["shot_id"] for x in pl.get("silence", [])}
    mus_items = []
    for c in pl.get("music_cues", []):
        f = media._find_any(m / "sound" / "music", c["cue_id"])
        st, L = cue_span(c, tl)
        if f and L > 0 and c["start_shot"] not in silent:
            mus_items.append((f, st, L, SND["music_db"], c["fade_in_sec"], c["fade_out_sec"], True))
    amb = _stem(stems / "ambience.wav", total, amb_items)
    sfx = _stem(stems / "sfx.wav", total, sfx_items)
    mus = _stem(stems / "music.wav", total, mus_items)
    if not (amb or sfx or mus):
        print("  사운드 파일이 아직 없어 대사만 사용합니다.")
        return None
    ins = ["-i", str(stems / "dialogue.wav")]
    fl = [f"[0:a]volume={SND['dialogue_db']}dB,asplit=3[dlg][k1][k2]"]
    mixl = ["[dlg]"]
    idx = 1
    if amb:
        ins += ["-i", str(amb)]
        fl.append(f"[{idx}:a][k1]sidechaincompress=threshold=0.05:ratio={SND['duck_ambience_ratio']}:attack=50:release=600[ambd]")
        mixl.append("[ambd]")
        idx += 1
    else:
        fl.append("[k1]anullsink")
    if sfx:
        ins += ["-i", str(sfx)]
        mixl.append(f"[{idx}:a]")
        idx += 1
    if mus:
        ins += ["-i", str(mus)]
        fl.append(f"[{idx}:a][k2]sidechaincompress=threshold=0.03:ratio={SND['duck_music_ratio']}:attack=20:release=500[musd]")
        mixl.append("[musd]")
    else:
        fl.append("[k2]anullsink")
    fl.append(f"{''.join(mixl)}amix=inputs={len(mixl)}:normalize=0:duration=first[mix]")
    dst = m / "mix.wav"
    _run(["ffmpeg", "-y", "-loglevel", "error", *ins, "-filter_complex", ";".join(fl), "-map", "[mix]", str(dst)])
    print(f"사운드 믹스: 배경음 {len(amb_items)} · 효과음 {len(sfx_items)} · 음악 큐 {len(mus_items)} → {dst} "
          f"(스템: {stems})")
    return dst


def main() -> None:
    ap = argparse.ArgumentParser(description="사운드 트랙")
    ap.add_argument("command", choices=["plan", "estimate", "export", "generate", "import", "spot", "mix"])
    ap.add_argument("out_dir")
    ap.add_argument("--only", choices=["music", "ambience", "sfx"])
    ap.add_argument("--from", dest="src")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--budget", type=float)
    a = ap.parse_args()
    out = Path(a.out_dir)
    if a.command == "plan":
        plan(out)
    elif a.command == "estimate":
        js = jobs(out, a.only)
        for kind in ("music", "ambience", "sfx"):
            k = [j for j in js if j["kind"] == kind]
            print(f"{kind}: {len(k)}건 (자동 {sum(1 for j in k if not j['manual'])}, 수동 {sum(1 for j in k if j['manual'])}) "
                  f"{sum(j['usd'] for j in k if not j['manual']):.2f}달러")
    elif a.command == "export":
        export(out)
        print(f"내보내기: {out / 'media' / 'export' / 'manual'}")
    elif a.command == "generate":
        generate(out, a.only, a.yes, a.budget)
    elif a.command == "import":
        if not a.src:
            raise SystemExit("--from <폴더>")
        import_files(out, Path(a.src).expanduser())
    elif a.command == "spot":
        spot(out)
    else:
        mix(out)


if __name__ == "__main__":
    main()
