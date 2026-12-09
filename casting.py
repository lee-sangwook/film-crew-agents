"""캐스팅 도구 (v0.4.0, 캐스팅 디렉터): 표정 시트 · 음성 오디션 · 작품별 목소리 지정.

  python casting.py expressions <폴더> <인물,인물…>       표정 시트 기준 이미지를 만들 인물 지정 (다음 이미지 생성 때 함께, 크레딧 추가)
  python casting.py expressions <폴더> --off               표정 시트 끄기
  python casting.py audition <폴더> --candidates id1,id2,id3 [--who 인물] [--yes]
                                                            인물마다 대표 대사 한 줄을 후보 목소리로 생성 → 22_음성오디션.md (사람이 듣고 고름)
  python casting.py pick <폴더> <인물> <voice_id>          작품의 인물 목소리 확정 → media/voices.json
  python casting.py voices <폴더>                          인물별 목소리 현황

목소리 우선순위: 작품의 media/voices.json > (이전 버전 호환) media_config.json voices > 서비스 기본 목소리.
작품마다 인물 이름이 다르므로 목소리 지정은 작품 폴더에 둔다(공통 설정 파일에 작품 인물을 넣지 않는다).
MCP 모드(구독 서비스)에서는 오디션도 credits.py 절차로: 같은 대사·후보 목소리로 만들어 media/casting/voice/<인물>__<후보>.mp3 에 저장.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import media

EMOTIONS = ["neutral", "quiet joy", "sadness holding back tears", "anger", "fear", "surprise"]


def _sl_path(out: Path) -> Path:
    return out / "06_샷리스트.json"


def voices_path(out: Path) -> Path:
    return out / "media" / "voices.json"


def project_voices(out: Path) -> dict:
    p = voices_path(out)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def voice_for(out: Path, character: str, pname: str) -> str:
    return (project_voices(out).get(character) or media.CONFIG.get("voices", {}).get(character)
            or media.PROVIDERS[pname]["default_voice_id"])


# ---------------------------------------------------------------- 표정 시트
def emotions_for(sl: dict, name: str) -> list[str]:
    """그 인물이 나오는 컷의 감정 목표 (한국어, 중복 제거) — 표정 시트에 장면 감정을 더한다."""
    seen = []
    for s in sl["shots"]:
        e = (s.get("emotion") or "").strip()
        if name in s.get("characters", []) and e and e not in seen:
            seen.append(e)
    return seen[:4]


def expression_prompt(sl: dict, el: dict) -> str:
    from elements import fixed_text
    extra = emotions_for(sl, el["name"])
    return ("facial expression sheet of the same person, 3x2 grid of head-and-shoulders close-ups, identical face, hair and lighting in every panel, "
            f"expressions: {', '.join(EMOTIONS)}" + (f"; also the story emotions (Korean): {', '.join(extra)}" if extra else "")
            + ". Subtle, realistic acting, no exaggerated cartoon faces. Flat even lighting, neutral 18% grey background, no text labels. "
            f"{fixed_text(el, 'character')}. {sl.get('style_prompt', '')}")


def set_expressions(out: Path, names: list[str] | None) -> None:
    p = _sl_path(out)
    sl = json.loads(p.read_text(encoding="utf-8"))
    known = {c["name"] for c in sl.get("characters", [])}
    if names:
        bad = [n for n in names if n not in known]
        if bad:
            raise SystemExit(f"샷 리스트에 없는 인물: {', '.join(bad)} (인물: {', '.join(sorted(known))})")
        sl["expression_sheets"] = names
    else:
        sl.pop("expression_sheets", None)
    p.write_text(json.dumps(sl, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"표정 시트: {', '.join(names) if names else '끔'} — 다음 이미지 생성(기준 이미지 웨이브)에서 expr_<인물>로 만듭니다")


# ---------------------------------------------------------------- 음성 오디션
def sample_line(sl: dict, name: str) -> tuple[str, str]:
    """대표 대사: 핵심 컷의 대사 > 가장 긴 대사."""
    lines = [(s["tier"] == "key", len(d["line"]), d["line"], d.get("delivery", ""))
             for s in sl["shots"] for d in s.get("dialogue", []) if d["character"] == name]
    if not lines:
        return "", ""
    best = sorted(lines, reverse=True)[0]
    return best[2], best[3]


def audition(out: Path, candidates: list[str], who: list[str] | None = None, assume_yes: bool = False) -> dict:
    sl = json.loads(_sl_path(out).read_text(encoding="utf-8"))
    pname = media.ROUTING["voice"]
    p = media.PROVIDERS[pname]
    chars = [c for c in sl.get("characters", []) if not who or c["name"] in who]
    jobs = []
    for c in chars:
        line, delivery = sample_line(sl, c["name"])
        if line:
            jobs += [(c, cand, line, delivery) for cand in candidates]
    cost = sum(len(j[2]) for j in jobs) / 1_000_000 * p.get("usd_per_million_chars", 0)
    print(f"음성 오디션: 인물 {len({j[0]['name'] for j in jobs})} × 후보 {len(candidates)} = {len(jobs)}건, 약 {cost:.3f}달러 ({pname})")
    d = out / "media" / "casting" / "voice"
    d.mkdir(parents=True, exist_ok=True)
    import credits
    if p.get("api") == "manual" or credits.policy(out).get("generation_mode") == "mcp":
        print("MCP·웹 서비스: credits.py 절차로 같은 대사를 후보 목소리마다 만들어 media/casting/voice/<인물>__<후보>.mp3 로 저장한 뒤 "
              "`python casting.py audition <폴더> --candidates …`를 다시 실행하면 문서만 만듭니다.")
    elif jobs and (assume_yes or input("생성할까요? (y/N) ").strip().lower() == "y"):
        for c, cand, line, _ in jobs:
            f = d / f"{c['name']}__{cand}.mp3"
            if f.exists():
                continue
            try:
                f.write_bytes(media.gen_voice(pname, line, cand))
                print(f"  ✓ {f.name}")
            except Exception as e:  # 후보 하나가 실패해도 나머지는 계속
                print(f"  ✗ {f.name}: {e}")
        media._ledger_add(out, "voice", len(jobs), cost, {pname: cost})
    write_doc(out, sl, candidates)
    return {"jobs": len(jobs), "usd": cost}


def write_doc(out: Path, sl: dict, candidates: list[str]) -> None:
    d = out / "media" / "casting" / "voice"
    cur = project_voices(out)
    lines = ["# 음성 오디션", "", "후보 파일을 들어 보고 `python casting.py pick <폴더> <인물> <voice_id>`로 확정합니다 (사람이 고름).", ""]
    for c in sl.get("characters", []):
        line, delivery = sample_line(sl, c["name"])
        if not line:
            continue
        files = sorted(d.glob(f"{c['name']}__*.mp3")) if d.exists() else []
        lines += [f"## {c['name']} — 설정: {media.char_voice(c)}", f"대사: \"{line}\" ({delivery})",
                  f"확정: {cur.get(c['name'], '(미정)')}", "", "| 후보 | 파일 |", "|---|---|"]
        lines += [f"| {f.stem.split('__', 1)[1]} | media/casting/voice/{f.name} |" for f in files] or [f"| {x} | (아직 없음) |" for x in candidates]
        lines.append("")
    (out / "22_음성오디션.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def pick(out: Path, name: str, voice_id: str) -> None:
    v = project_voices(out)
    v[name] = voice_id
    v["_updated"] = datetime.now().isoformat(timespec="seconds")
    voices_path(out).parent.mkdir(parents=True, exist_ok=True)
    voices_path(out).write_text(json.dumps(v, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{name}: {voice_id} (이미 만든 대사 음성이 있으면 `python pipeline.py --redo voice,…`로 다시)")


def main() -> None:
    ap = argparse.ArgumentParser(description="캐스팅 도구")
    ap.add_argument("command", choices=["expressions", "audition", "pick", "voices"])
    ap.add_argument("out_dir")
    ap.add_argument("a1", nargs="?")
    ap.add_argument("a2", nargs="?")
    ap.add_argument("--off", action="store_true")
    ap.add_argument("--candidates", default="")
    ap.add_argument("--who", default="")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    out = Path(a.out_dir)
    if a.command == "expressions":
        set_expressions(out, None if a.off else [x.strip() for x in (a.a1 or "").split(",") if x.strip()])
    elif a.command == "audition":
        cands = [x.strip() for x in a.candidates.split(",") if x.strip()] or media.CONFIG.get("voice_audition", {}).get("candidates", [])
        if not cands:
            raise SystemExit("후보 목소리가 없습니다: --candidates id1,id2 (또는 media_config.json voice_audition.candidates)")
        audition(out, cands, [x for x in a.who.split(",") if x] or None, a.yes)
    elif a.command == "pick":
        if not a.a1 or not a.a2:
            raise SystemExit("사용법: python casting.py pick <폴더> <인물> <voice_id>")
        pick(out, a.a1, a.a2)
    else:
        sl = json.loads(_sl_path(out).read_text(encoding="utf-8"))
        pname = media.ROUTING["voice"]
        for c in sl.get("characters", []):
            print(f"{c['name']}: {voice_for(out, c['name'], pname)}  ({media.char_voice(c)})")


if __name__ == "__main__":
    main()
