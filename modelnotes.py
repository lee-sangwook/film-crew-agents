"""생성 기술감독의 모델 노트 (v0.4.0): 모델별 프롬프트 문법·강점·약점을 여러 작품에 걸쳐 쌓고, 생성 프롬프트에 반영한다.

  python modelnotes.py show [모델]                    노트 보기 (모델 키: media_config 서비스 키 또는 MCP 모델 이름)
  python modelnotes.py export <폴더>                  작품 폴더에 00_모델노트.md (배정된 모델 + 노트) — 6단계 회의 전에, crew 에이전트가 읽도록
  python modelnotes.py candidates <폴더>              작품의 큐레이션 기록(재생성 사유·보완 문구)을 모델별로 모아 후보 → 24_모델노트후보.md
  python modelnotes.py add <모델> [--strength …] [--weakness …] [--tip …] [--suffix …] [--negative …] [--evidence …]
                                                      사용자가 승인한 후보만 library/model_notes.json에 추가 (CLAUDE.md 규칙)

생성할 때: 모델 노트의 prompt_suffix·negative_extra가 있으면 그 모델로 가는 프롬프트에 자동으로 붙는다 (media.generate, credits.plan).
작품 고유 내용(인물·줄거리·대사)은 노트에 넣지 않는다.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
LIB = ROOT / "library" / "model_notes.json"


def load() -> dict:
    return json.loads(LIB.read_text(encoding="utf-8")) if LIB.exists() else {"generic": {}, "models": {}}


def note(model: str) -> dict:
    return load().get("models", {}).get(model, {})


def apply_prompt(prompt: str, model: str) -> str:
    sfx = (note(model).get("prompt_suffix") or "").strip()
    return f"{prompt} {sfx}" if sfx and sfx not in prompt else prompt


def apply_negative(neg: str | None, model: str) -> str | None:
    extra = (note(model).get("negative_extra") or "").strip()
    if not extra:
        return neg
    return f"{neg}, {extra}" if neg else extra


def brief(models: list[str] | None = None) -> str:
    """회의·검수 맥락용 요약 (생성 기술감독)."""
    d = load()
    L = ["## 모델 노트 (library/model_notes.json — 생성 기술감독)"]
    for k, v in d.get("generic", {}).items():
        L.append(f"- 공통 {k}: 요령 {' / '.join(v.get('prompt_tips', []))} · 약점 {', '.join(v.get('weaknesses', []))}")
    for k, v in d.get("models", {}).items():
        if models and k not in models:
            continue
        L.append(f"- {k}{'' if v.get('verified') else ' (미검증)'}: 강점 {', '.join(v.get('strengths', []))} · 약점 {', '.join(v.get('weaknesses', []))}"
                 f" · 요령 {' / '.join(v.get('prompt_tips', []))}")
    return "\n".join(L)


def assigned(out: Path) -> list[tuple[str, str]]:
    """작품에 배정된 생성 모델 (용도, 모델 키): MCP 모드면 credit_policy의 mcp_routing, 아니면 media_config routing."""
    import credits
    import media
    pol = credits.policy(out)
    if pol.get("generation_mode") == "mcp":
        return [(k, v.get("model") or v.get("tool", "")) for k, v in pol.get("mcp_routing", {}).items() if isinstance(v, dict)]
    return list(media.ROUTING.items())


def export(out: Path) -> Path:
    pairs = assigned(out)
    L = ["# 모델 노트 (생성 기술감독)", "", "이 작품에 배정된 생성 모델과, 여러 작품에서 쌓은 모델별 프롬프트 요령·약점입니다 (library/model_notes.json에서 복사).", "",
         "## 배정된 모델", "| 용도 | 모델 |", "|---|---|", *[f"| {k} | {m} |" for k, m in pairs], "",
         brief([m for _, m in pairs]), ""]
    p = out / "00_모델노트.md"
    p.write_text("\n".join(L), encoding="utf-8")
    return p


def _provider_map(out: Path) -> dict[str, str]:
    """생성물 이름 → 모델 키 (API 매니페스트의 provider, MCP 작업 목록의 model)."""
    res = {}
    mf = out / "media" / "manifest.json"
    if mf.exists():
        for r in json.loads(mf.read_text(encoding="utf-8")):
            if r.get("provider"):
                res[r["name"]] = r["provider"]
    jd = out / "media" / "mcp_jobs"
    if jd.exists():
        for p in jd.glob("*.json"):
            try:
                for j in json.loads(p.read_text(encoding="utf-8")).get("jobs", []):
                    m = (j.get("params") or {}).get("model") or j.get("tool")
                    if m:
                        res[j["name"]] = m
            except (json.JSONDecodeError, AttributeError):
                continue
    return res


def candidates(out: Path) -> dict:
    cur = out / "media" / "curation.json"
    items = json.loads(cur.read_text(encoding="utf-8")).get("items", {}) if cur.exists() else {}
    pmap = _provider_map(out)
    stats: dict[str, dict] = {}
    for it in items.values():
        model = pmap.get(it["name"], "?")
        s = stats.setdefault(model, {"items": 0, "attempts": 0, "retakes": 0, "escalated": 0, "fixes": Counter(), "issues": Counter()})
        s["items"] += 1
        s["attempts"] += it.get("attempt", 1)
        for h in it.get("history", []):
            if h["event"] == "retake":
                s["retakes"] += 1
                if h.get("detail"):
                    s["issues"][h["detail"][:120]] += 1
            if h["event"] == "escalated":
                s["escalated"] += 1
        for f in it.get("fixes", []):
            s["fixes"][f[:160]] += 1
    L = ["# 모델 노트 후보", "", "이 작품의 큐레이션 기록을 모델별로 모은 것입니다. 여러 작품에 통할 것만 골라(작품 고유 내용 제외) 사용자 승인 후 "
         "`python modelnotes.py add <모델> --weakness … --tip … --suffix …`로 library에 추가합니다.", ""]
    for m, s in sorted(stats.items(), key=lambda x: -x[1]["items"]):
        rate = s["retakes"] / max(1, s["items"])
        L += [f"## {m}", f"- 생성 {s['items']}건 · 총 시도 {s['attempts']} · 재생성 {s['retakes']} (건당 {rate:.2f}) · 에스컬레이션 {s['escalated']}"]
        if s["issues"]:
            L += ["- 자주 나온 문제:", *[f"  - ({n}회) {t}" for t, n in s["issues"].most_common(5)]]
        if s["fixes"]:
            L += ["- 효과를 본 보완 문구 (prompt_suffix 후보):", *[f"  - ({n}회) `{t}`" for t, n in s["fixes"].most_common(5)]]
        known = note(m)
        if known:
            L.append(f"- 기존 노트: 약점 {', '.join(known.get('weaknesses', []))} · 요령 {' / '.join(known.get('prompt_tips', []))}")
        L.append("")
    if not stats:
        L.append("(큐레이션 기록이 없습니다)")
    (out / "24_모델노트후보.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"모델 노트 후보: 모델 {len(stats)}개 → 24_모델노트후보.md")
    return {k: {**v, "fixes": dict(v["fixes"]), "issues": dict(v["issues"])} for k, v in stats.items()}


def add(model: str, **kw) -> None:
    d = load()
    m = d.setdefault("models", {}).setdefault(model, {"strengths": [], "weaknesses": [], "prompt_tips": [],
                                                       "prompt_suffix": "", "negative_extra": "", "evidence": [], "verified": True})
    for key in ("strengths", "weaknesses", "prompt_tips", "evidence"):
        for x in kw.get(key) or []:
            if x and x not in m.setdefault(key, []):
                m[key].append(x if key != "evidence" else f"{date.today()}: {x}")
    for key in ("prompt_suffix", "negative_extra"):
        if kw.get(key) is not None:
            m[key] = kw[key]
    m["verified"] = True
    LIB.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"모델 노트 추가: {model}")


def main() -> None:
    ap = argparse.ArgumentParser(description="모델 노트")
    ap.add_argument("command", choices=["show", "candidates", "add", "export"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--strength", action="append")
    ap.add_argument("--weakness", action="append")
    ap.add_argument("--tip", action="append")
    ap.add_argument("--suffix")
    ap.add_argument("--negative")
    ap.add_argument("--evidence", action="append")
    a = ap.parse_args()
    if a.command == "show":
        print(json.dumps(note(a.arg), ensure_ascii=False, indent=2) if a.arg else brief())
    elif a.command == "export":
        if not a.arg:
            raise SystemExit("사용법: python modelnotes.py export <폴더>")
        print(f"모델 노트 → {export(Path(a.arg))}")
    elif a.command == "candidates":
        if not a.arg:
            raise SystemExit("사용법: python modelnotes.py candidates <폴더>")
        candidates(Path(a.arg))
    else:
        if not a.arg:
            raise SystemExit("사용법: python modelnotes.py add <모델> --tip …")
        add(a.arg, strengths=a.strength, weaknesses=a.weakness, prompt_tips=a.tip, prompt_suffix=a.suffix,
            negative_extra=a.negative, evidence=a.evidence)


if __name__ == "__main__":
    main()
