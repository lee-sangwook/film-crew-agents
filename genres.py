"""장르 가이드 (v0.3.1): library/genres.json의 장르별 카메라·조명·색·미술·음악·사운드·편집·연기 관례를
작품에 적용한다. 작품 폴더에 00_장르가이드.md를 써 두면 회의(MiniMax·Claude 크루)·사운드 플랜·편집안·QC가 함께 읽는다.

  python genres.py list                                 장르 목록
  python genres.py show <장르>                          장르 한 개의 가이드
  python genres.py suggest <폴더>                       개요·기획안에서 장르 추천 (키워드)
  python genres.py set <폴더> <주 장르> [--secondary 보조,보조]   작품 장르 지정 → project.json + 00_장르가이드.md

장르는 규칙이 아니라 출발점이다. 주 장르 하나에 보조 장르(포맷 포함, 예: short_vertical)를 섞는다.
가이드 섹션의 우선순위: 회의 결정(00_결정사항) > 콘셉트 문서 > 장르 가이드.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).parent
LIB = ROOT / "library" / "genres.json"
DOC = "00_장르가이드.md"
SECTIONS = [("camera", "카메라 (촬영감독)", ["shots", "movement", "lens", "angles", "composition", "prompt"]),
            ("lighting", "조명 (조명감독)", ["style", "contrast", "color_temp", "setups", "prompt"]),
            ("color", "색감·그레이드 (조명감독·컬러리스트)", ["palette", "saturation", "grade", "prompt"]),
            ("art", "미술·의상 (미술감독)", ["design", "costume", "texture", "props"]),
            ("music", "음악 (음악감독)", ["role", "instrumentation", "tempo_bpm", "harmony", "silence", "prompt"]),
            ("sound", "사운드 (음향 감독)", ["design"]),
            ("editing", "편집 (편집감독)", ["asl_sec", "rhythm", "transitions"])]
KEY_KO = {"shots": "샷 구성", "movement": "무빙", "lens": "렌즈·심도", "angles": "앵글", "composition": "구도",
          "prompt": "프롬프트 어휘", "style": "스타일", "contrast": "대비(키:필)", "color_temp": "색온도", "setups": "셋업",
          "palette": "팔레트", "saturation": "채도", "grade": "그레이드", "design": "공간·디자인", "costume": "의상",
          "texture": "질감", "props": "소품", "role": "음악의 역할", "instrumentation": "편성", "tempo_bpm": "템포(BPM)",
          "harmony": "화성", "silence": "침묵 설계", "asl_sec": "평균 컷 길이(초)", "rhythm": "리듬", "transitions": "전환"}


def load() -> dict:
    return json.loads(LIB.read_text(encoding="utf-8"))


def _resolve(key: str, g: dict) -> str:
    k = key.strip().lower()
    if k in g:
        return k
    for gid, v in g.items():
        if key.strip() in v.get("aliases", []) or k in [a.lower() for a in v.get("aliases", [])]:
            return gid
    raise SystemExit(f"모르는 장르: {key} (python genres.py list)")


def project_genres(out: Path) -> list[str]:
    """작품에 지정된 장르 [주, 보조...]. 없으면 []."""
    p = out / "project.json"
    if not p.exists():
        return []
    g = json.loads(p.read_text(encoding="utf-8")).get("genre") or {}
    return [x for x in [g.get("primary")] + list(g.get("secondary", [])) if x]


def specs(out: Path) -> list[dict]:
    lib = load()["genres"]
    return [dict(lib[g], id=g) for g in project_genres(out) if g in lib]


def guide_text(out: Path) -> str:
    """회의 맥락에 넣을 장르 가이드 본문 (없으면 빈 문자열)."""
    p = out / DOC
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _fmt(v) -> str:
    if isinstance(v, list):
        return "–".join(map(str, v)) if all(isinstance(x, (int, float)) for x in v) else ", ".join(map(str, v))
    return str(v)


def render(gid: str, spec: dict, level: str = "##") -> list[str]:
    L = [f"{level} {spec['name']} (`{gid}`)", "", spec.get("summary", ""), ""]
    for key, title, fields in SECTIONS:
        sec = spec.get(key, {})
        if not sec:
            continue
        L.append(f"{level}# {title}")
        for f in fields:
            if f in sec:
                v = _fmt(sec[f])
                L.append(f"- {KEY_KO.get(f, f)}: `{v}`" if f == "prompt" else f"- {KEY_KO.get(f, f)}: {v}")
        L.append("")
    if spec.get("cinematique"):  # v0.4.5 시네마틱 사전(00_시네마틱사전.md) 코드 추천 — 룩 바이블·기법 코드의 출발점
        import cine
        ko = {"styles": "장르 룩 GS", "luts": "마스터 LUT", "film_stocks": "필름 스톡", "lenses": "렌즈", "lighting": "조명 LT", "composition": "구도 CP"}
        L.append(f"{level}# 시네마틱 사전 추천 코드")
        L += [f"- {ko.get(k, k)}: " + ", ".join(f"{c} {cine.name_of(c)}" for c in v) for k, v in spec["cinematique"].items()]
        L.append("")
    if spec.get("performance"):
        L += [f"{level}# 연기 (감독)", f"- {spec['performance']}", ""]
    if spec.get("avoid"):
        L += [f"{level}# 피할 것", *[f"- {a}" for a in spec["avoid"]], f"- 네거티브 프롬프트: `{spec.get('negative', '')}`", ""]
    if spec.get("qc"):
        L += [f"{level}# 장르 QC 질문", *[f"- {q}" for q in spec["qc"]], ""]
    return L


def write_guide(out: Path) -> Path:
    data, sp = load(), specs(out)
    if not sp:
        raise SystemExit("장르가 지정되지 않았습니다: python genres.py set <폴더> <장르>")
    prim = sp[0]
    L = ["# 장르 가이드", "",
         f"주 장르: **{prim['name']}**" + (f" · 보조: {', '.join(s['name'] for s in sp[1:])}" if sp[1:] else ""), "",
         "> 장르 관례는 출발점이다. 우선순위: 회의 결정(00_결정사항) > 콘셉트·연출 문서 > 이 가이드.",
         "> 관례를 일부러 비틀 때는 이유를 회의에서 말한다. 주 장르가 기본 톤, 보조 장르는 해당 항목만 섞는다.", "",
         "## 생성 프롬프트 공통 원칙", *[f"- {r}" for r in data.get("_prompt_rules", [])], ""]
    for s in sp:
        L += render(s["id"], s)
    L += ["## 출처", *[f"- {u}" for u in data.get("_sources", [])], ""]
    p = out / DOC
    p.write_text("\n".join(L), encoding="utf-8")
    return p


def set_genre(out: Path, primary: str, secondary: list[str] | None = None) -> Path:
    g = load()["genres"]
    prim = _resolve(primary, g)
    sec = [s for s in (_resolve(x, g) for x in (secondary or []) if x.strip()) if s != prim]
    p = out / "project.json"
    info = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"id": out.name, "title": out.name}
    info["genre"] = {"primary": prim, "secondary": list(dict.fromkeys(sec))}
    p.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return write_guide(out)


def suggest(out: Path) -> list[tuple[str, int]]:
    """개요·기획안·회의록 앞부분의 키워드로 장르 점수. 개요와 기획안(01_)을 크게 본다.
    '숏폼 드라마'·'K-드라마'처럼 '드라마'가 형식을 뜻하는 경우가 많아 drama는 다른 장르가 없을 때만 앞에 둔다."""
    import re
    g = load()["genres"]
    texts = []
    for name, w in (("01_기획안.md", 3), ("01_기획안_v1.md", 3), ("project.json", 3), ("회의록.md", 1)):
        p = out / name
        if p.exists():
            t = p.read_text(encoding="utf-8")
            if name == "회의록.md" and "## 프로젝트 개요" in t:  # 개요는 크게, 나머지 회의록은 앞부분만
                brief = t.split("## 프로젝트 개요", 1)[1].split("\n## ", 1)[0]
                texts.append((brief.lower(), 3))
                t = t[:8000]
            texts.append((t[:8000].lower(), w))
    score = {}
    for gid, v in g.items():
        s = 0
        for t, w in texts:
            if gid == "drama":  # 형식으로서의 '드라마' 빼기
                t = re.sub(r"(숏폼|세로|숏|마이크로|웹|k-?|케이)\s*드라마", " ", t)
            s += sum(t.count(a.lower()) * w for a in v.get("aliases", []))
        if s:
            score[gid] = s
    order = sorted(score.items(), key=lambda x: -x[1])
    if len(order) > 1 and order[0][0] == "drama":
        others = [x for x in order if x[0] not in ("drama", "short_vertical", "cinematic")]
        if others and others[0][1] * 2 >= order[0][1]:
            order.remove(others[0])
            order.insert(0, others[0])
    return order


def ensure(out: Path) -> list[str]:
    """장르가 아직 없으면 키워드 추천 1위(없으면 cinematic)로 지정하고 가이드를 쓴다. 이미 있으면 가이드만 최신으로."""
    if project_genres(out):
        write_guide(out)
        return project_genres(out)
    res = suggest(out)
    lib = load()["genres"]
    prim = res[0][0] if res else "cinematic"
    sec = [g for g, _ in res[1:3] if g == "short_vertical"]  # 포맷은 보조로 함께
    if prim == "short_vertical":
        prim, sec = (res[1][0] if len(res) > 1 else "drama"), ["short_vertical"]
    set_genre(out, prim, [x for x in sec if x in lib])
    return project_genres(out)


# ---- 다른 단계가 쓰는 요약값 -------------------------------------------------

def music_brief(out: Path) -> str:
    """사운드 플랜·음악 프롬프트용 한 덩어리 (없으면 빈 문자열)."""
    lines = []
    for s in specs(out):
        m, so = s.get("music", {}), s.get("sound", {})
        lines.append(f"- {s['name']}: 역할 {m.get('role', '')} / 편성 {m.get('instrumentation', '')} / 템포 {_fmt(m.get('tempo_bpm', ''))} BPM / "
                     f"화성 {m.get('harmony', '')} / 침묵 {m.get('silence', '')} / 사운드 {so.get('design', '')} / 예시 프롬프트 `{m.get('prompt', '')}`")
    return ("## 장르 음악·사운드 관례 (주 장르 우선, 작품 결정이 더 우선)\n" + "\n".join(lines)) if lines else ""


def editing_brief(out: Path) -> str:
    lines = [f"- {s['name']}: 평균 컷 길이 {_fmt(s['editing'].get('asl_sec', ''))}초, 리듬 {s['editing'].get('rhythm', '')}, 전환 {s['editing'].get('transitions', '')}"
             for s in specs(out) if s.get("editing")]
    return ("## 장르 편집 관례\n" + "\n".join(lines)) if lines else ""


def asl_range(out: Path) -> tuple[float, float] | None:
    sp = specs(out)
    r = sp[0].get("editing", {}).get("asl_sec") if sp else None
    return (float(r[0]), float(r[1])) if r else None


def qc_questions(out: Path) -> list[str]:
    return [q for s in specs(out) for q in s.get("qc", [])]


def look(out: Path) -> dict | None:
    """마스터링용 장르 룩: 주 장르 값 (보조 장르는 섞지 않는다)."""
    sp = specs(out)
    return sp[0].get("color", {}).get("look") if sp else None


def look_filter(lk: dict | None, strength: float = 1.0) -> str:
    """eq(채도·대비·밝기) + colorbalance(따뜻함). 변화가 없으면 빈 문자열."""
    if not lk or strength <= 0:
        return ""
    sat = 1 + (lk.get("saturation", 1) - 1) * strength
    con = 1 + (lk.get("contrast", 1) - 1) * strength
    bri = lk.get("brightness", 0) * strength
    w = lk.get("warmth", 0) * strength
    parts = []
    if abs(sat - 1) > 1e-3 or abs(con - 1) > 1e-3 or abs(bri) > 1e-3:
        parts.append(f"eq=saturation={sat:.3f}:contrast={con:.3f}:brightness={bri:.3f}")
    if abs(w) > 1e-3:
        parts.append(f"colorbalance=rm={w:.3f}:bm={-w:.3f}:rh={w / 2:.3f}:bh={-w / 2:.3f}")
    return ",".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser(description="장르 가이드")
    ap.add_argument("command", choices=["list", "show", "suggest", "set"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("primary", nargs="?")
    ap.add_argument("--secondary", default="")
    a = ap.parse_args()
    data = load()
    g = data["genres"]
    if a.command == "list":
        for gid, v in g.items():
            print(f"{gid:15s} {v['name']}  — {', '.join(v['aliases'][:5])}")
    elif a.command == "show":
        if not a.arg:
            raise SystemExit("사용법: python genres.py show <장르>")
        gid = _resolve(a.arg, g)
        print("\n".join(render(gid, g[gid], "#")))
    elif a.command == "suggest":
        if not a.arg:
            raise SystemExit("사용법: python genres.py suggest <폴더>")
        res = suggest(Path(a.arg))
        if not res:
            print("키워드로 추천할 장르가 없습니다. 기본값: cinematic")
        for gid, s in res[:4]:
            print(f"{gid:15s} {g[gid]['name']} (점수 {s})")
    else:
        if not a.arg or not a.primary:
            raise SystemExit("사용법: python genres.py set <폴더> <주 장르> [--secondary 보조,보조]")
        out = Path(a.arg)
        p = set_genre(out, a.primary, a.secondary.split(","))
        print(f"장르 지정: {', '.join(project_genres(out))} → {p.name}")


if __name__ == "__main__":
    main()
