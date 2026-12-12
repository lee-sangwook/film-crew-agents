"""모델 점검 (v0.5.6): 프리프로덕션(3단계)에서 서비스별 최신 모델·기능·단가를 확인하고, 컷 목적별 배정(production 방식)을 최신 모델로 다시 맞춘다.

생성 서비스의 모델은 몇 주 단위로 바뀐다(새 버전, 드래프트 모드, 소리 포함 생성, 해상도, 단가). 예전 배정을 그대로 쓰면
더 싸고 좋은 모델을 놓치거나, 사라진 모델 이름으로 작업이 실패한다. 그래서 제작 전에 한 번 확인한다.

흐름 (story-factory 마스터 = 세션 Claude가 MCP 도구로 조회, 크레딧 0 — 견적 도구만 쓰고 생성하지 않는다)
  1. python modelcheck.py brief <폴더>            조회 체크리스트 (서비스별로 부를 도구와 적을 항목) → media/pd/model_check_todo.md
  2. 세션 Claude가 각 서비스의 목록·견적 도구로 조회해 JSON으로 저장 → python modelcheck.py import <폴더> <json>
  3. python modelcheck.py review <폴더>           지금 배정(credit_policy mcp_routing) vs 최신 목록 → 00_모델점검.md
     (사라진 모델, 같은 계열의 새 버전, 새 기능, 컷 목적별 추천과 5초당 단가)
  4. 생성 기술감독(crew-techsup)이 프리프로덕션 회의에서 00_모델점검.md로 배정안을 내고, PD가 결정, 사용자 승인 뒤
     python modelcheck.py apply <폴더> video_hero=seedance_2_5 ...   → 작품의 credit_policy.json(작품 폴더)에만 반영
  5. 생성을 시작하면 처음 쓴 이미지·영상 모델이 작품에 고정된다(media/pd/style_lock.json, v0.5.7 스타일 일관성).
     그 뒤 배정을 바꾸려면 사용자 승인 뒤 python modelcheck.py unlock <폴더> <용도> — 이미 만든 컷은 다시 만들어야 질감이 맞는다

조회 결과 JSON (항목마다):
  {"service": "higgsfield", "id": "seedance_2_5", "type": "video", "resolutions": ["480p","720p","1080p"], "durations": [4, 30],
   "audio": true, "draft": true, "start_frame": true, "end_frame": true, "references": 30, "price_5s": {"480p_draft": 15, "720p": 35, "1080p": 80},
   "notes": "draft=true → 480p, draft_job_id로 7일 안에 확정"}
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).parent
DOC = "00_모델점검.md"
STALE_DAYS = 14

# 서비스별 조회 방법 (MCP 도구 이름은 바뀔 수 있다 — 없으면 그 서비스의 목록·계정 도구를 찾는다)
HOWTO = {
    "higgsfield": "models_explore(action=list, type=video|image) → 쓸 후보마다 models_explore(action=get) 파라미터, estimate_video_cost / estimate_image_cost로 5초·1장 단가(생성 안 함)",
    "kling": "who_am_i(mcpVersion·모델 인자 형식) → skill_catalog / 각 생성 도구 설명의 model 목록. 단가 견적 도구가 없으므로 credit_policy price_table 실측값",
    "runway": "도구 설명의 model 목록(generate_video 등)과 credit_policy price_table. 필요하면 get_skill로 모델 안내",
    "minimax": "API 문서(공식)에서 영상·음성 모델 이름 확인 — 조회 도구 없음. 바뀐 게 확실하지 않으면 '확인 못 함'으로 적는다",
}
# 컷 목적별로 필요한 기능 (production.py 방식)
NEEDS = {
    "video_hero": {"start_frame": True, "min_res": "1080p", "prefer": ["draft", "audio"]},
    "video_dialogue": {"start_frame": True, "audio": True, "min_res": "720p"},
    "video_motion": {"start_frame": True, "min_res": "720p"},
    "video_insert": {"start_frame": True, "min_res": "720p"},
    "video_longtake": {"start_frame": True, "min_res": "1080p", "prefer": ["end_frame"]},
    "storyboard_image": {"type": "image"},
    "reference_image": {"type": "image"},
}
RES_ORDER = ["480p", "540p", "720p", "768", "768p", "1080p", "4k"]


def _pd(out: Path) -> Path:
    d = out / "media" / "pd"
    d.mkdir(parents=True, exist_ok=True)
    return d


def catalog_path(out: Path) -> Path:
    return _pd(out) / "model_catalog.json"


def load_catalog(out: Path) -> dict:
    p = catalog_path(out)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def routing(out: Path) -> dict:
    import credits
    return credits.policy(out)["mcp_routing"]


# ---------------------------------------------------------------- 1. 체크리스트
def brief(out: Path) -> Path:
    R = routing(out)
    services = sorted({r["service"] for r in R.values()} | {"higgsfield"})
    L = [f"# 모델 점검 체크리스트 ({date.today()}) — 프리프로덕션", "",
         "생성은 하지 않는다. 목록·견적 도구만 쓴다(크레딧 0). 유료 결제·플랜 변경 금지.", "",
         "## 지금 배정", "| 용도 | 서비스 | 모델 | 파라미터 |", "|---|---|---|---|"]
    L += [f"| {k} | {r['service']} | {r.get('model', '')} | {json.dumps(r.get('params', {}), ensure_ascii=False)} |" for k, r in R.items()]
    L += ["", "## 서비스별 조회"]
    L += [f"- **{s}**: {HOWTO.get(s, '그 서비스의 모델 목록 도구')}" for s in services]
    L += ["", "## 적을 것 (항목마다)", "service, id, type, resolutions, durations, audio(소리 포함 생성), draft(저해상도 미리보기 → 확정), "
          "start_frame·end_frame, references(참조 이미지 수), price_5s(해상도별 5초 단가), notes(새 기능·제약)", "",
          "영상은 지금 배정된 모델 계열과 그 새 버전, 그리고 각 서비스의 기본(추천) 모델을 빠짐없이. 이미지는 콘티·기준 이미지용 상위 2~3개.",
          f"저장 → `python modelcheck.py import {out.as_posix()} <json>` → `python modelcheck.py review {out.as_posix()}`"]
    p = _pd(out) / "model_check_todo.md"
    p.write_text("\n".join(L) + "\n", encoding="utf-8")
    return p


# ---------------------------------------------------------------- 2. 가져오기
def import_catalog(out: Path, src: Path) -> dict:
    data = json.loads(src.read_text(encoding="utf-8"))
    items = data["models"] if isinstance(data, dict) else data
    bad = [i for i, m in enumerate(items) if not (m.get("service") and m.get("id"))]
    if bad:
        raise SystemExit(f"service·id가 없는 항목: {bad}")
    cat = {"checked": datetime.now().isoformat(timespec="seconds"), "models": items}
    catalog_path(out).write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"모델 목록 {len(items)}개 저장 ({', '.join(sorted({m['service'] for m in items}))})")
    return cat


# ---------------------------------------------------------------- 3. 비교
def family(model_id: str) -> tuple[str, tuple[int, ...], str]:
    """'seedance_2_5_flash' → ('seedance', (2, 5), 'flash'), 'kling-video-v3_0_turbo' → ('kling', (3, 0), 'turbo')."""
    s = model_id.lower().replace("-", "_")
    m = re.search(r"(\d+(?:[._]\d+)*)", s)
    if not m:
        return s, (), ""
    head = re.sub(r"_?v$", "", s[: m.start()].rstrip("_")).replace("_video", "").strip("_") or s
    ver = tuple(int(x) for x in re.split(r"[._]", m.group(1)))
    return head.split("_")[0], ver, s[m.end():].strip("_")


def _res_ok(m: dict, need: str) -> bool:
    rs = [str(r).lower() for r in m.get("resolutions", [])]
    if not rs:
        return True
    rank = {r: i for i, r in enumerate(RES_ORDER)}
    return max(rank.get(r, 0) for r in rs) >= rank.get(need, 0)


def _price(m: dict, res: str | None = None) -> float | None:
    p = m.get("price_5s") or {}
    if not p:
        return None
    if res and res in p:
        return float(p[res])
    vals = [float(v) for k, v in p.items() if "draft" not in k]
    return min(vals) if vals else None


def review(out: Path, write: bool = True) -> dict:
    cat = load_catalog(out)
    if not cat:
        raise SystemExit(f"모델 목록이 없습니다 — 먼저 `python modelcheck.py brief {out}` 후 조회·import")
    models = cat["models"]
    age = (datetime.now() - datetime.fromisoformat(cat["checked"])).days
    R = routing(out)
    by_id = {(m["service"], m["id"]): m for m in models}
    rows, recs, warn = [], [], []
    for key, r in R.items():
        mid = r.get("model", "")
        cur = by_id.get((r["service"], mid))
        fam, ver, var = family(mid)
        newer = [m for m in models if m["service"] == r["service"] and family(m["id"])[0] == fam and family(m["id"])[1] > ver]
        state = "확인됨" if cur else ("목록에 없음(이름 변경·종료 확인)" if any(m["service"] == r["service"] for m in models) else "조회 안 함")
        if not cur and state.startswith("목록에 없음"):
            warn.append(f"{key}: {r['service']} `{mid}`가 최신 목록에 없습니다")
        rows.append((key, r["service"], mid, state, ", ".join(m["id"] for m in newer) or "-"))
        need = NEEDS.get(key)
        if not need:
            continue
        cands = []
        for m in models:
            if need.get("type", "video") != m.get("type", "video"):
                continue
            if need.get("start_frame") and m.get("start_frame") is False:
                continue
            if need.get("audio") and not m.get("audio"):
                continue
            if need.get("min_res") and not _res_ok(m, need["min_res"]):
                continue
            score = sum(1 for f in need.get("prefer", []) if m.get(f))
            cands.append((-score, _price(m, need.get("min_res")) or 9e9, m))
        cands.sort(key=lambda x: (x[0], x[1]))
        if cands:
            best = cands[0][2]
            if (best["service"], best["id"]) != (r["service"], mid):
                recs.append((key, f"{r['service']}/{mid}", f"{best['service']}/{best['id']}", _price(best, need.get("min_res")),
                             ", ".join(f for f in ("draft", "audio", "start_frame", "end_frame") if best.get(f)), best.get("notes", "")))
    if write:
        L = [f"# 모델 점검 (프리프로덕션, {date.today()})", "",
             f"조회: {cat['checked'][:16]} ({age}일 전){' ⚠ ' + str(STALE_DAYS) + '일이 지나 다시 조회 권장' if age > STALE_DAYS else ''}. "
             "생성 기술감독이 이 문서로 컷 목적별 배정안을 내고 PD가 결정한다. 바꾸는 것은 사용자 승인 뒤 `modelcheck.py apply`(이 작품에만).", ""]
        if warn:
            L += ["## ⚠ 지금 배정에서 사라진 모델", *[f"- {w}" for w in warn], ""]
        L += ["## 지금 배정 vs 최신", "| 용도 | 서비스 | 모델 | 상태 | 같은 계열 새 버전 |", "|---|---|---|---|---|"]
        L += [f"| {a} | {b} | `{c}` | {d} | {e} |" for a, b, c, d, e in rows]
        L += ["", "## 컷 목적별 추천 (필요 기능을 갖춘 것 중 선호 기능 → 단가 순)", "| 용도 | 지금 | 추천 | 5초 단가 | 기능 | 메모 |", "|---|---|---|---|---|---|"]
        L += [f"| {a} | {b} | **{c}** | {d if d is not None else '?'} | {e} | {f} |" for a, b, c, d, e, f in recs] or ["| - | - | 지금 배정 유지 | | | |"]
        L += ["", "## 조회한 모델", "| 서비스 | 모델 | 종류 | 해상도 | 길이 | 소리 | 드래프트 | 첫·끝 프레임 | 5초 단가 | 메모 |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        L += [f"| {m['service']} | `{m['id']}` | {m.get('type', 'video')} | {'/'.join(map(str, m.get('resolutions', [])))} | "
              f"{'~'.join(map(str, m.get('durations', [])))} | {'O' if m.get('audio') else '-'} | {'O' if m.get('draft') else '-'} | "
              f"{'O' if m.get('start_frame') else '-'}/{'O' if m.get('end_frame') else '-'} | "
              f"{', '.join(f'{k} {v}' for k, v in (m.get('price_5s') or {}).items())} | {m.get('notes', '')} |" for m in models]
        L += ["", "드래프트가 있는 모델은 핵심 컷(hero)을 저해상도로 먼저 보고 통과한 것만 확정한다(production.py). "
              "소리 포함 생성 모델은 화면 속 화자의 대사 컷(dialogue)에 — 후반 더빙보다 입 모양·호흡이 자연스럽다."]
        (out / DOC).write_text("\n".join(L) + "\n", encoding="utf-8")
    return {"rows": rows, "recommend": recs, "warnings": warn, "age_days": age}


# ---------------------------------------------------------------- 4. 반영 (사용자 승인 뒤, 작품에만)
def apply(out: Path, pairs: list[str]) -> None:
    cat = {(m["service"], m["id"]): m for m in load_catalog(out).get("models", [])}
    p = out / "credit_policy.json"
    local = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    R = local.setdefault("mcp_routing", {})
    base = routing(out)
    for pair in pairs:
        key, _, target = pair.partition("=")
        svc, _, mid = target.rpartition("/")
        svc = svc or base.get(key, {}).get("service", "higgsfield")
        if (svc, mid) not in cat:
            raise SystemExit(f"조회한 목록에 없는 모델: {svc}/{mid}")
        m = cat[(svc, mid)]
        b = base.get(key, {})
        tool = "generate_image" if m.get("type") == "image" else b.get("tool", "generate_video")
        params = dict(b.get("params", {}))
        if (svc, mid) != (b.get("service"), b.get("model")):
            params.pop("variant", None)  # 모델 고유 값은 버린다 (해상도·소리·드래프트 같은 공통 값만 유지)
            if params.get("resolution") and m.get("resolutions") and params["resolution"] not in map(str, m["resolutions"]):
                params["resolution"] = str(m["resolutions"][-1])
            if "generate_audio" in params and not m.get("audio"):
                params.pop("generate_audio")
            if "draft" in params and not m.get("draft"):
                params.pop("draft")
        route = {**R.get(key, {}), "service": svc, "model": mid, "tool": tool, "params": params}
        if m.get("durations"):
            route["durations"] = m["durations"]
        R[key] = route
        import production
        if key in production.style_lock(out):
            print(f"  ⚠ {key}는 이 작품에서 이미 {production.style_lock(out)[key]['model']}로 만들기 시작해 잠겨 있습니다 — "
                  f"`python modelcheck.py unlock {out.as_posix()} {key}` 전에는 반영되지 않습니다 (스타일 일관성)")
        print(f"{key} → {svc}/{mid} {json.dumps(params, ensure_ascii=False)} (파라미터는 models_explore get으로 한 번 더 확인)")
    local.setdefault("_note", "작품 전용 덮어쓰기 (modelcheck.py apply). 저장소의 credit_policy.json은 그대로")
    p.write_text(json.dumps(local, ensure_ascii=False, indent=1), encoding="utf-8")


def guide_text(out: Path) -> str:
    """회의 맥락용 요약 (작품에 00_모델점검.md가 있을 때만): 경고와 컷 목적별 추천만."""
    if not (out / DOC).exists():
        return ""
    t = (out / DOC).read_text(encoding="utf-8")
    keep = [ln for ln in t.splitlines() if ln.startswith("- ") or ln.startswith("조회:") or
            (ln.startswith("| video_") or ln.startswith("| storyboard") or ln.startswith("| reference")) and "**" in ln]
    return ("## 모델 점검 (00_모델점검.md — 프리프로덕션에서 조회한 최신 모델·기능·단가)\n" + "\n".join(keep[:14]) +
            "\n모델·해상도·드래프트·소리 포함 생성 여부는 이 문서를 근거로 말하고, 배정 변경은 사용자 승인 뒤 modelcheck.py apply로만.")


def main() -> None:
    ap = argparse.ArgumentParser(description="프리프로덕션 모델 점검 (최신 모델·기능·단가)")
    ap.add_argument("cmd", choices=["brief", "import", "review", "apply", "unlock"])
    ap.add_argument("out")
    ap.add_argument("args", nargs="*")
    a = ap.parse_args()
    out = Path(a.out)
    if a.cmd == "brief":
        print("작성:", brief(out))
    elif a.cmd == "import":
        import_catalog(out, Path(a.args[0]))
    elif a.cmd == "review":
        r = review(out)
        print(f"{DOC}: 추천 {len(r['recommend'])}건 · 사라진 모델 {len(r['warnings'])}건 · 조회 {r['age_days']}일 전")
        for x in r["recommend"]:
            print(f"  - {x[0]}: {x[1]} → {x[2]} (5초 {x[3]})")
    elif a.cmd == "unlock":  # 사용자 승인 뒤에만: 이미 만든 컷과 질감이 달라진다
        import production
        production.unlock(out, a.args)
        print(f"잠금 해제: {', '.join(a.args)} — 다음 생성부터 지금 배정으로. 이미 만든 컷은 다시 만들어야 질감이 맞습니다")
    else:
        apply(out, a.args)


if __name__ == "__main__":
    main()
