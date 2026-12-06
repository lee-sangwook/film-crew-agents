"""스토리 분석 (v0.4.3): 작가·감독·PD가 이야기를 같은 말로 분석하고, 그 분석이 샷 리스트까지 이어지게 한다.

근거: library/story_analysis.json
  - devices: Cinematique ST110~ST121(스토리텔링 기법)마다 분석 질문·심는 곳·회수하는 곳·관련 편집 규칙(EDT)·Kling 블록(KB)·리텐션 지점
  - checks: SA-01~10 스토리 분석 체크리스트(기획→스토리→시나리오→비주얼 단계별)
  - user_sections: 사용자가 따로 정리한 스토리 분석 자료 (`python story.py import <파일>`로 붙인다, 여러 작품 공통 내용만)

흐름:
  1단계 회의 시작 → 00_스토리분석.md (작품 폴더로 복사, 회의 맥락·crew-* 서브에이전트가 읽음)
  02_트리트먼트·04_시나리오 → 맨 끝에 '## 스토리 장치' 표 (| ST 코드 | 장치 | 심는 씬 | 회수·효과 씬 | 메모 |)
  6단계 샷 리스트 → 심는 씬·회수 씬의 컷 techniques에 그 ST 코드
  애니매틱 → `python story.py check <폴더>` → 27_스토리점검.md (크레딧 없음)

  python story.py export <폴더>             00_스토리분석.md
  python story.py show                     요약 (회의 맥락에 들어가는 글)
  python story.py check <폴더>              스토리 장치표 ↔ 샷 리스트 점검 → 27_스토리점검.md
  python story.py import <파일> [--title]   사용자 스토리 분석 자료(.md .txt .csv .xlsx .json)를 라이브러리에 붙임
  python story.py remove <제목>             붙인 자료 빼기
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
LIB = ROOT / "library" / "story_analysis.json"
DOC = "00_스토리분석.md"
CHECK_DOC = "27_스토리점검.md"
TABLE_HEAD = "## 스토리 장치"
MAX_USER = 20000  # 사용자 섹션 하나의 최대 글자 수
PHASE_KO = {"concept": "1 기획", "story": "2 스토리", "script": "4 시나리오", "visual": "6 비주얼"}
ROLE_KO = {"writer": "작가", "director": "감독", "pd": "PD", "dop": "카메라"}


def load() -> dict:
    return json.loads(LIB.read_text(encoding="utf-8"))


def _save(d: dict) -> None:
    LIB.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _name(code: str) -> str:
    try:
        import cine
        return cine.name_of(code)
    except Exception:
        return code


def _desc(code: str) -> dict:
    try:
        import cine
        return cine.get(code) or {}
    except Exception:
        return {}


# ---------------------------------------------------------------- 문서
def export(out: Path) -> Path:
    d = load()
    L = ["# 스토리 분석 가이드", "",
         "library/story_analysis.json에서 복사. 작가·감독·PD가 이야기를 ST 코드(Cinematique 스토리텔링 기법)로 분석하고, "
         "그 장치가 시나리오 → 샷 리스트 → 편집까지 이어지게 한다. 회의 결정·장르 가이드가 우선이고, 아래는 점검 질문이다.", "",
         "## 스토리 장치 (ST110~ST121)",
         "| 코드 | 장치 | 단계·담당 | 분석 질문 | 심는 곳 | 회수·효과 | 편집·생성 연결 | 컷 표시 | 리텐션 |",
         "|---|---|---|---|---|---|---|---|---|"]
    for x in d["devices"]:
        L.append(f"| {x['code']} | {_name(x['code'])} | {PHASE_KO.get(x['phase'], x['phase'])} · {ROLE_KO.get(x['role'], x['role'])} | "
                 f"{x['question']} | {x['plant']} | {x['payoff']} | {', '.join(x.get('links', [])) or '-'} | {x['shot_hint']} | {x.get('retention') or '-'} |")
    L += ["", "## 스토리 분석 체크리스트 (SA)", "| 코드 | 단계 | 점검 | 담당 |", "|---|---|---|---|"]
    L += [f"| {c['code']} | {PHASE_KO.get(c['phase'], c['phase'])} | {c['check']} | {ROLE_KO.get(c['who'], c['who'])} |" for c in d["checks"]]
    L += ["", "## 스토리 장치표 쓰는 법",
          f"02_트리트먼트.md와 04_시나리오.md 맨 끝에 `{TABLE_HEAD}` 제목과 이 표를 둔다 (씬은 씬 리스트 번호, 여러 개는 쉼표):", "",
          d["table_format"], "|---|---|---|---|---|",
          "| ST111 | (예) 초반에 비춘 소품 | 2 | 9 | 회수 때 같은 소품 이름 |", "",
          "- 복선(ST111)·모티프(ST118)는 회수·효과 씬이 반드시 있다. 회수 씬은 심는 씬보다 뒤.",
          "- 6단계 샷 리스트에서 심는 씬·회수 씬의 컷 `techniques`에 그 ST 코드를 넣는다 → 애니매틱 때 `27_스토리점검.md`가 확인.",
          "- 리텐션 가설(01_기획안의 첫 3초·15초·중간·마지막)마다 어떤 장치로 붙잡는지 메모 칸에 적는다.", ""]
    for s in d.get("user_sections", []):
        body = re.sub(r"(?m)^(#{1,4}) ", lambda m: "#" * (len(m.group(1)) + 2) + " ", s["text"].strip())  # 자료의 제목을 이 문서 아래 단계로
        L += [f"## 사용자 자료: {s['title']}", f"_(출처 `{s['source']}`, {s['imported']} 가져옴 — 여러 작품 공통 자료)_", "", body, ""]
    p = out / DOC
    p.write_text("\n".join(L) + "\n", encoding="utf-8")
    return p


def brief() -> str:
    d = load()
    L = ["## 스토리 분석 (00_스토리분석.md 요약 — 장치는 ST 코드로 말한다)"]
    L += [f"- {x['code']} {_name(x['code'])}: {x['question']}" for x in d["devices"]]
    L.append("- 체크: " + " / ".join(f"{c['code']} {c['check']}" for c in d["checks"]))
    L.append(f"- 02_트리트먼트·04_시나리오 끝에 `{TABLE_HEAD}` 표 {d['table_format']} — 복선·모티프는 회수 씬까지, "
             "6단계에서 그 씬 컷의 techniques에 같은 ST 코드.")
    us = d.get("user_sections", [])
    if us:
        budget = 3000
        for s in us:
            t = s["text"].strip()
            L.append(f"- 사용자 자료 「{s['title']}」: " + (t[:budget] + ("…(전문은 00_스토리분석.md)" if len(t) > budget else "")))
            budget = max(500, budget - len(t))
    return "\n".join(L)


def guide_text(out: Path) -> str:
    """회의 맥락용 (작품 폴더에 00_스토리분석.md가 있을 때만)."""
    return brief() if (out / DOC).exists() else ""


# ---------------------------------------------------------------- 스토리 장치표 ↔ 샷 리스트 점검 (크레딧 없음)
_SCENE_RE = re.compile(r"\d+")


def _scenes(cell: str) -> list[int]:
    return [int(n) for n in _SCENE_RE.findall(cell or "")]


def parse_table(text: str) -> list[dict]:
    """'## 스토리 장치' 아래 표의 행. 표가 없으면 []."""
    i = text.find(TABLE_HEAD)
    if i < 0:
        return []
    rows = []
    for line in text[i:].splitlines()[1:]:
        if line.startswith("#"):
            break
        if not line.strip().startswith("|"):
            if rows:
                break
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        m = re.match(r"ST\d{3}", cells[0].upper()) if cells else None
        if not m:
            continue
        cells += [""] * (5 - len(cells))
        rows.append({"code": m.group(0), "device": cells[1], "plant": _scenes(cells[2]), "payoff": _scenes(cells[3]),
                     "plant_raw": cells[2], "payoff_raw": cells[3], "memo": cells[4]})
    return rows


def _scene_no(v) -> int | None:
    m = _SCENE_RE.search(str(v))
    return int(m.group(0)) if m else None


def check(out: Path, write: bool = True) -> dict:
    src = next((f for f in ("04_시나리오.md", "02_트리트먼트.md") if (out / f).exists() and parse_table((out / f).read_text(encoding="utf-8"))), None)
    rows = parse_table((out / src).read_text(encoding="utf-8")) if src else []
    issues: list[tuple[str, str, str]] = []
    if not src:
        issues.append(("(작품)", "SA-05", f"04_시나리오.md·02_트리트먼트.md에 '{TABLE_HEAD}' 표가 없습니다 — 스토리 장치를 ST 코드로 정리하세요"))
    known = {x["code"] for x in load()["devices"]}
    for r in rows:
        c = r["code"]
        if c not in known:
            issues.append((c, "코드", f"스토리 장치(ST110~ST121)가 아닌 코드 — {r['device']}"))
        if c in ("ST111", "ST118") and not r["payoff"]:
            issues.append((c, "SA-05", f"'{r['device']}' 회수·효과 씬이 없습니다 (심는 씬 {r['plant_raw'] or '-'})"))
        if r["plant"] and r["payoff"] and max(r["payoff"]) < min(r["plant"]):
            issues.append((c, "SA-05", f"'{r['device']}' 회수 씬({r['payoff_raw']})이 심는 씬({r['plant_raw']})보다 앞"))
    sl_path = out / "06_샷리스트.json"
    covered = []
    if sl_path.exists() and rows:
        shots = json.loads(sl_path.read_text(encoding="utf-8"))["shots"]
        by_scene: dict[int, list[dict]] = {}
        for s in shots:
            n = _scene_no(s.get("scene"))
            if n is not None:
                by_scene.setdefault(n, []).append(s)
        for r in (r for r in rows if r["code"] in known):
            for kind, scenes in (("심는", r["plant"]), ("회수", r["payoff"])):
                for n in scenes:
                    if n not in by_scene:
                        issues.append((r["code"], "SA-09", f"'{r['device']}' {kind} 씬 {n}이 샷 리스트에 없습니다"))
                        continue
                    hit = [s["shot_id"] for s in by_scene[n] if r["code"] in [t.upper() for t in s.get("techniques") or []]]
                    if hit:
                        covered.append((r["code"], kind, n, hit))
                    else:
                        issues.append((r["code"], "SA-09", f"'{r['device']}' {kind} 씬 {n}의 컷에 {r['code']}가 없습니다 — "
                                                           f"그 장치를 보여 줄 컷의 techniques에 넣으세요"))
    if write:
        L = [f"# 스토리 점검 (스토리 장치표 ↔ 샷 리스트, {datetime.now():%Y-%m-%d %H:%M})", "",
             f"기준: `{src or '(표 없음)'}`의 '{TABLE_HEAD}' 표, `06_샷리스트.json`의 techniques. 크레딧이 들지 않는 점검이다.", "",
             "## 장치표", "| ST 코드 | 장치 | 심는 씬 | 회수·효과 씬 | 메모 |", "|---|---|---|---|---|"]
        L += [f"| {r['code']}{'' if _name(r['code']) == r['code'] else ' ' + _name(r['code'])} | {r['device']} | {r['plant_raw']} | {r['payoff_raw']} | {r['memo']} |" for r in rows] or ["| - | - | - | - | - |"]
        L += ["", f"## 문제 {len(issues)}건", "| 대상 | 기준 | 내용 |", "|---|---|---|"]
        L += [f"| {a} | {b} | {c} |" for a, b, c in issues] or ["| - | - | 문제 없음 |"]
        if covered:
            L += ["", "## 컷에 이어진 장치", "| ST 코드 | 구분 | 씬 | 컷 |", "|---|---|---|---|"]
            L += [f"| {c} | {k} | {n} | {', '.join(h)} |" for c, k, n, h in covered]
        (out / CHECK_DOC).write_text("\n".join(L) + "\n", encoding="utf-8")
    return {"source": src, "rows": len(rows), "warnings": len(issues), "issues": issues, "covered": len(covered)}


# ---------------------------------------------------------------- 사용자 자료 가져오기 (여러 작품 공통만)
def _md_table(rows: list[list[str]]) -> str:
    rows = [[str(c or "").replace("\n", " ").replace("|", "/").strip() for c in r] for r in rows if any(str(c or "").strip() for c in r)]
    if not rows:
        return ""
    w = max(len(r) for r in rows)
    rows = [r + [""] * (w - len(r)) for r in rows]
    return "\n".join(["| " + " | ".join(rows[0]) + " |", "|" + "---|" * w] + ["| " + " | ".join(r) + " |" for r in rows[1:]])


def _read(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".md", ".txt"):
        return path.read_text(encoding="utf-8")
    if ext == ".csv":
        return _md_table(list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig")))))
    if ext == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list) and data and all(isinstance(x, dict) for x in data):
            keys = list(dict.fromkeys(k for x in data for k in x))
            return _md_table([keys] + [[x.get(k, "") for k in keys] for x in data])
        return "```json\n" + json.dumps(data, ensure_ascii=False, indent=2) + "\n```"
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        parts = []
        for ws in wb.worksheets:
            t = _md_table([list(r) for r in ws.iter_rows(values_only=True)])
            if t:
                parts.append(f"### {ws.title}\n\n{t}")
        return "\n\n".join(parts)
    raise SystemExit(f"지원하지 않는 형식: {ext} (.md .txt .csv .json .xlsx)")


def import_file(path: Path, title: str | None = None) -> dict:
    text = _read(path).strip()
    if not text:
        raise SystemExit("내용이 비어 있습니다")
    if len(text) > MAX_USER:
        print(f"  ⚠ {len(text)}자 → 앞 {MAX_USER}자만 (나머지는 따로 나눠 가져오세요)")
        text = text[:MAX_USER]
    d = load()
    title = title or path.stem
    entry = {"title": title, "source": path.name, "imported": datetime.now().strftime("%Y-%m-%d"), "text": text}
    d["user_sections"] = [s for s in d.get("user_sections", []) if s["title"] != title] + [entry]
    _save(d)
    codes = sorted(set(re.findall(r"ST\d{3}", text)))
    print(f"가져옴: 「{title}」 {len(text)}자" + (f" · 언급된 ST 코드 {', '.join(codes)}" if codes else "")
          + f" → {LIB.relative_to(ROOT)} (작품 폴더에는 `python story.py export <폴더>`로 다시 복사)")
    return entry


def remove(title: str) -> None:
    d = load()
    left = [s for s in d.get("user_sections", []) if s["title"] != title]
    if len(left) == len(d.get("user_sections", [])):
        raise SystemExit(f"없는 자료: {title}")
    d["user_sections"] = left
    _save(d)
    print(f"뺌: 「{title}」")


def main() -> None:
    ap = argparse.ArgumentParser(description="스토리 분석 (ST 코드·체크리스트·스토리 장치표 점검)")
    ap.add_argument("command", choices=["export", "show", "check", "import", "remove"])
    ap.add_argument("target", nargs="?", help="작품 폴더 · 가져올 파일 · 뺄 제목")
    ap.add_argument("--title")
    a = ap.parse_args()
    if a.command == "show":
        print(brief())
        return
    if not a.target:
        ap.error("대상이 필요합니다")
    if a.command == "export":
        print("작성:", export(Path(a.target)))
    elif a.command == "check":
        r = check(Path(a.target))
        print(f"{CHECK_DOC}: 장치 {r['rows']}개 · 컷 연결 {r['covered']} · 문제 {r['warnings']}건")
        for x in r["issues"][:20]:
            print("  -", " · ".join(x))
    elif a.command == "import":
        import_file(Path(a.target), a.title)
    else:
        remove(a.target)


if __name__ == "__main__":
    main()
