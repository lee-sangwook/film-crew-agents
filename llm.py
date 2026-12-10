"""PD의 LLM 배분: 기획 단계부터 MiniMax LLM과 Claude(구독 세션)를 나눠 쓴다.

원칙 (credit_policy.json의 "llm")
- 토론 발언·진행·초안처럼 양이 많은 일은 MiniMax, 작품의 질을 정하는 문서(시나리오·최종 기획안·
  바이블·샷 리스트)와 이미지 검수는 Claude. 배분은 PD가 정하는 모드(save/balanced/quality)로 바꾼다.
- 유료 과금 금지: MiniMax는 M Plan(sk-cp-) 키로만 쓴다. 정책의 plan_confirmed가
  true가 아니면 부르지 않고 Claude로 돌린다. 잔액 부족(1008)·인증 오류가 나면 그 즉시 Claude로 돌리고
  잠시 다시 부르지 않는다. 프로젝트·5시간 창 호출 한도를 넘기지 않는다.

CLI (구독 세션의 story-factory 마스터가 회의에서 쓴다)
  python llm.py plan <폴더> [--mode balanced]          PD 배분표 → media/pd/llm_plan.json
  python llm.py route <폴더> --kind discussion --phase concept --role writer   → minimax|claude
  python llm.py turn <폴더> --phase concept --role writer --instruction "..." [--doc 01_기획안_v1.md]
  python llm.py moderate <폴더> --phase concept --turns-left 3     → JSON (다음 발언자)
  python llm.py status [<폴더>]
  python llm.py ping                                   MiniMax 연결 확인 (짧은 호출 1회)
종료 코드: 0 성공 · 4 MiniMax를 쓸 수 없음(→ crew-* 서브에이전트/Claude로 진행)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).parent
KINDS = ["opening", "discussion", "moderator", "decision", "deliverable", "shotlist", "sound_plan",
         # 프로덕션·포스트·QC·배급: *_first = 1차 검토(대량), 나머지는 결정
         "review_first", "review", "consistency_first", "video_qc_first", "pd_credit",
         "final_first", "final_decision", "compliance_first", "compliance_decision",
         "metadata", "translate", "retake_prompt", "sequence_first",
         # v0.3.0 편집감독: 애니매틱 리뷰(감독·편집, 영상 전) · 편집안(쓸 구간·전환·J/L컷)
         "animatic_review", "edit_plan",
         # v0.4.0 핵심 컷 멀티 테이크 선택 (감독)
         "take_select"]


class MinimaxUnavailable(RuntimeError):
    pass


# ---------- 정책 ----------
def policy(out: Path | None = None) -> dict:
    import credits
    p = credits.policy(out) if out else json.loads((ROOT / "credit_policy.json").read_text(encoding="utf-8"))
    return p.get("llm", {})


def _status_path() -> Path:
    return ROOT / "output" / "_minimax_status.json"


def _usage_path() -> Path:
    return ROOT / "output" / "_minimax_usage.jsonl"


def _ledger_path(out: Path) -> Path:
    return out / "media" / "llm_ledger.json"


def _read_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


# ---------- 배분 (PD) ----------
def _match(sel: str, kind: str, phase: str, role: str) -> bool:
    parts = (sel.split(":") + ["*", "*"])[:3]
    return all(p in ("*", "", v) for p, v in zip(parts, (kind, phase, role)))


def route(kind: str, phase: str = "", role: str = "", out: Path | None = None, mode: str | None = None,
          skip: tuple = ()) -> str:
    """이 일을 누가 할지: 'minimax' · 'claude' · 'gemini'. 작품 폴더의 llm_plan.json(PD 결정)이 있으면 그걸 따른다.
    gemini는 영상을 통째로 보는 1차 검수(llm.gemini.use_for)만 맡고, 쓸 수 없으면 원래 배분으로 돌아간다."""
    pol = policy(out)
    if "gemini" not in skip and kind in pol.get("gemini", {}).get("use_for", []):
        import gemini
        if gemini.available(out)[0]:
            return "gemini"
    if out:
        plan = _read_json(out / "media" / "pd" / "llm_plan.json", None)
        if plan and not mode:
            mode = plan.get("mode")
            for ov in plan.get("overrides", []):  # PD가 개별로 바꾼 항목
                if _match(ov["select"], kind, phase, role):
                    return ov["backend"]
    m = pol.get("modes", {}).get(mode or pol.get("pd_mode", "balanced"), {})
    for backend in ("claude", "minimax"):
        if any(_match(s, kind, phase, role) for s in m.get(backend, [])):
            return backend
    return m.get("default", "claude")


def plan(out: Path, mode: str | None = None, overrides: list | None = None) -> dict:
    """PD 배분표: 회의 단계마다 발언·진행·산출물을 누가 맡는지와 예상 MiniMax 호출 수."""
    from crew import PHASES
    pol = policy(out)
    mode = mode or pol.get("pd_mode", "balanced")
    tmp = {"mode": mode, "overrides": overrides or []}
    rows, mm, cl = [], 0, 0

    def r(kind, ph="", role=""):
        b = route(kind, ph, role, mode=mode)
        for ov in tmp["overrides"]:
            if _match(ov["select"], kind, ph, role):
                b = ov["backend"]
        return b

    for ph in PHASES:
        row = {"phase": ph.key, "title": ph.title,
               "opening": {role: r("opening", ph.key, role) for role, _ in ph.opening},
               "discussion": r("discussion", ph.key), "moderator": r("moderator", ph.key),
               "decision": r("decision", ph.key, "pd"),
               "deliverable": {ph.deliverable[1]: r("deliverable", ph.key, ph.deliverable[0])} if ph.deliverable else {}}
        if ph.key == "visual":
            row["shotlist"] = r("shotlist", "visual", "ad")
            row["sound_plan"] = r("sound_plan", "visual", "sound")
        calls = list(row["opening"].values()) + [row["discussion"], row["moderator"]] * ph.free_turns + [row["decision"]] \
            + list(row["deliverable"].values()) + [row.get("shotlist"), row.get("sound_plan")]
        mm += sum(1 for c in calls if c == "minimax")
        cl += sum(1 for c in calls if c == "claude")
        rows.append(row)
    usable, why = available(out)
    data = {"mode": mode, "overrides": tmp["overrides"], "phases": rows,
            "estimate": {"minimax_calls_max": mm, "claude_calls_max": cl,
                         "project_cap": pol.get("minimax", {}).get("max_calls_per_project")},
            "minimax_ready": usable, "minimax_note": why,
            "decided_at": datetime.now().isoformat(timespec="seconds")}
    p = out / "media" / "pd" / "llm_plan.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def plan_text(data: dict) -> str:
    lines = [f"PD LLM 배분 — 모드 {data['mode']} (MiniMax 최대 {data['estimate']['minimax_calls_max']}회 · "
             f"Claude 최대 {data['estimate']['claude_calls_max']}회)"]
    for row in data["phases"]:
        op = ", ".join(f"{k}={v}" for k, v in row["opening"].items())
        dv = ", ".join(f"{k}={v}" for k, v in row["deliverable"].items())
        extra = "".join(f" · {k} {row[k]}" for k in ("shotlist", "sound_plan") if k in row)
        lines.append(f"- {row['title']}: 발언[{op}] · 토론 {row['discussion']} · 진행 {row['moderator']} · "
                     f"결정 {row['decision']} · 산출물[{dv}]{extra}")
    if not data["minimax_ready"]:
        lines.append(f"⚠ MiniMax 사용 불가 → 모두 Claude로 진행: {data['minimax_note']}")
    return "\n".join(lines)


# ---------- 사용 가능 여부·한도 ----------
def available(out: Path | None = None) -> tuple[bool, str]:
    mm = policy(out).get("minimax", {})
    if not mm.get("enabled", True):
        return False, "정책에서 꺼짐 (llm.minimax.enabled=false)"
    if not mm.get("plan_confirmed"):
        return False, ("M Plan(sk-cp-) 키 확인 전: 종량제 키로 과금될 수 있어 부르지 않음. "
                       "구독 키를 등록한 뒤 credit_policy.json의 llm.minimax.plan_confirmed를 true로")
    st = _read_json(_status_path(), {})
    if st.get("blocked_until", 0) > time.time():
        return False, f"최근 오류로 잠시 중지: {st.get('reason')} ({datetime.fromtimestamp(st['blocked_until']):%H:%M}까지)"
    now = time.time()
    window = [json.loads(l) for l in _usage_path().read_text(encoding="utf-8").splitlines()] if _usage_path().exists() else []
    recent = sum(1 for u in window if now - u["t"] < 5 * 3600)
    if mm.get("max_calls_per_5h") and recent >= mm["max_calls_per_5h"]:
        return False, f"5시간 창 호출 한도 {mm['max_calls_per_5h']}회 도달 (구독 할당량 보호)"
    if out:
        used = sum(1 for c in _read_json(_ledger_path(out), {"calls": []})["calls"]
                   if c.get("backend", "minimax") == "minimax")
        if mm.get("max_calls_per_project") and used >= mm["max_calls_per_project"]:
            return False, f"작품당 호출 한도 {mm['max_calls_per_project']}회 도달"
    return True, "ok"


def _block(reason: str, minutes: int) -> None:
    _status_path().parent.mkdir(parents=True, exist_ok=True)
    _status_path().write_text(json.dumps({"reason": reason, "blocked_until": time.time() + minutes * 60,
                                          "at": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False),
                              encoding="utf-8")


def _record(out: Path | None, meta: dict, usage: dict, ok: bool) -> None:
    rec = {"at": datetime.now().isoformat(timespec="seconds"), **meta, "ok": ok,
           "input_tokens": usage.get("input_tokens", 0), "output_tokens": usage.get("output_tokens", 0)}
    _usage_path().parent.mkdir(parents=True, exist_ok=True)
    with _usage_path().open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "ok": ok}) + "\n")
    if out:
        p = _ledger_path(out)
        led = _read_json(p, {"calls": []})
        led["calls"].append(rec)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(led, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- 호출 ----------
def chat(system: str, prompt: str | list, out: Path | None = None, meta: dict | None = None,
         max_tokens: int | None = None, fast: bool = False, dry_run: bool = False) -> str:
    """MiniMax(Anthropic 호환 엔드포인트) 한 번 호출. 쓸 수 없으면 MinimaxUnavailable."""
    meta = meta or {}
    if dry_run:
        return f"(MiniMax 모의 응답) {(prompt if isinstance(prompt, str) else '')[-60:]}"
    ok, why = available(out)
    if not ok:
        raise MinimaxUnavailable(why)
    mm = policy(out)["minimax"]
    model = mm.get("fast_model") if fast and mm.get("fast_model") else mm["model"]
    headers = {"content-type": "application/json", "anthropic-version": "2023-06-01"}
    key = os.environ.get("MINIMAX_API_KEY", "")
    if key and key != "proxy":  # 클라우드 환경 Network secret을 쓰면 키는 프록시가 붙인다
        headers["Authorization"] = f"Bearer {key}"
    body = {"model": model, "max_tokens": min(max_tokens or mm.get("max_output_tokens_per_call", 4000),
                                              mm.get("max_output_tokens_per_call", 8000)),
            "system": system, "messages": [{"role": "user", "content": prompt}]}  # 문자열 또는 text/image 블록 목록
    meta = {**meta, "model": model}
    try:
        r = requests.post(mm["base_url"].rstrip("/") + "/v1/messages", headers=headers, json=body, timeout=300)
    except requests.RequestException as e:
        _record(out, meta, {}, False)
        raise MinimaxUnavailable(f"연결 실패: {type(e).__name__}")
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code != 200 or data.get("type") == "error":
        msg = (data.get("error") or {}).get("message", r.text[:200])
        _record(out, meta, {}, False)
        if "1008" in msg or "balance" in msg:
            _block("잔액 부족(1008) — 종량제 잔액이 없어 과금 없이 거절됨. 구독 키가 아님", 12 * 60)
        elif r.status_code in (401, 403) or "1004" in msg:
            _block("인증 실패 — 키 확인 필요", 60)
        elif r.status_code == 429 or "1002" in msg or "limit" in msg.lower():
            _block("구독 할당량·속도 제한", 30)
        raise MinimaxUnavailable(f"MiniMax 오류 {r.status_code}: {msg}")
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    _record(out, meta, data.get("usage", {}), True)
    if data.get("stop_reason") == "max_tokens":
        text += "\n\n(※ 길이 제한으로 중간에 끊김)"
    return text


def chat_json(system: str, prompt: str | list, schema: dict, **kw) -> dict:
    """JSON만 돌려받는다 (MiniMax는 json_schema 강제 출력이 없어 지시 + 파싱, 실패 시 1회 재요청).
    prompt는 문자열 또는 Anthropic 형식 블록 목록(text/image)."""
    rule = ("\n\n출력은 아래 JSON 스키마를 따르는 JSON 객체 하나만. 설명·코드블록 없이.\n"
            + json.dumps(schema, ensure_ascii=False))
    blocks = [{"type": "text", "text": prompt}] if isinstance(prompt, str) else list(prompt)
    ask = blocks + [{"type": "text", "text": rule}]
    for _ in range(2):
        text = chat(system, ask, **kw)
        m = re.search(r"\{.*\}", text, re.S)
        try:
            obj = json.loads(m.group(0)) if m else None
            if isinstance(obj, dict) and all(k in obj for k in schema.get("required", [])):
                return obj
        except json.JSONDecodeError:
            pass
        ask = ask + [{"type": "text", "text": "(앞의 출력은 JSON이 아니었습니다. JSON 객체 하나만 다시 출력하세요.)"}]
    raise MinimaxUnavailable("JSON 형식 응답을 받지 못함")


class NeedsClaude(RuntimeError):
    """Claude 담당 일인데 API 키가 없다 → 구독 세션 Claude에게 넘긴다 (pipeline이 handoff)."""


def structured(content: list | str, schema: dict, kind: str, out: Path | None = None, stage: str = "",
               role: str = "", max_tokens: int = 16000, system: str = "", gemini_content: list | None = None) -> dict | None:
    """구조화(JSON) 작업 하나를 PD 배분표대로 처리한다:
    (영상 1차 검수면) Gemini → MiniMax → (안 되면) Claude API → (키 없으면) NeedsClaude.
    gemini_content: Gemini용 입력(영상 블록 {"type": "video", "path": ...} 포함). 없으면 content를 그대로 쓴다."""
    backend = route(kind, stage, role, out)
    if backend == "gemini":
        import gemini
        try:
            d = gemini.structured(gemini_content or content, schema, out=out, system=system,
                                  meta={"kind": kind, "phase": stage, "role": role}, max_tokens=max_tokens)
            d["_by"] = "gemini"
            return d
        except gemini.GeminiUnavailable as e:
            print(f"  ⚠ Gemini 사용 불가({kind}) → 프레임 검수로: {e}")
            backend = route(kind, stage, role, out, skip=("gemini",))
    if backend == "minimax":
        try:
            d = chat_json(system or "당신은 영상 제작 전문가입니다. 설명은 한국어, 생성 프롬프트는 영어.", content, schema,
                          out=out, meta={"kind": kind, "phase": stage, "role": role}, max_tokens=max_tokens)
            d["_by"] = "minimax"
            return d
        except MinimaxUnavailable as e:
            print(f"  ⚠ MiniMax 사용 불가({kind}) → Claude로: {e}")
    if os.environ.get("FILMCREW_SESSION") or not os.environ.get("ANTHROPIC_API_KEY"):
        raise NeedsClaude(kind)
    import qc
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
    if system:
        blocks = [{"type": "text", "text": system}] + blocks
    d = qc._claude(blocks, schema, max_tokens)
    if d is not None:
        d["_by"] = "claude"
    return d


def decide(draft: dict, question: str, schema: dict, kind: str, out: Path | None = None, stage: str = "",
           extra: list | None = None) -> dict | None:
    """핵심 결정: MiniMax 1차 결과(draft)를 Claude가 보고 확정한다 (배분표의 kind 담당을 따름)."""
    content = [{"type": "text", "text": (
        f"[핵심 결정] {question}\n아래는 1차 검토(MiniMax) 결과입니다. 틀렸거나 과하거나 놓친 것이 있으면 바로잡아 확정하세요. "
        "크레딧을 쓰는 결정(재생성)은 꼭 필요한 것만 남깁니다.\n\n## 1차 결과\n"
        + json.dumps({k: v for k, v in draft.items() if not k.startswith("_")}, ensure_ascii=False, indent=1))}]
    return structured(content + (extra or []), schema, kind, out, stage, role="pd")


def mixed_language(text: str) -> dict:
    """MiniMax 출력에 섞인 외국어 양: 한자/중국어 글자 수와 (괄호·코드 밖) 영어 단어 수."""
    t = text.strip()
    han = len(re.findall(r"[\u4e00-\u9fff]", t))
    latin = len(re.findall(r"(?<![A-Za-z])[A-Za-z]{3,}(?![A-Za-z])", re.sub(r"`[^`]*`|\([^)]*\)", "", t)))
    return {"han": han, "latin": latin, "hangul": len(re.findall(r"[\uac00-\ud7a3]", t))}


def looks_bad(text: str, out: Path | None = None) -> str:
    """MiniMax 출력을 버려야 하는 문제를 잡는다. 문제가 없으면 ''.
    빈 응답은 항상 버린다. 외국어 섞임은 정책 llm.minimax.quality.mixed_language가 "reject"일 때만 버리고,
    기본("accept")은 받아서 기록한 뒤 PD 결정·최종 문서(Claude)에서 한글로 정리한다(영어 원어 작품은 영어 섞임이 정상)."""
    t = text.strip()
    if len(t) < 20:
        return "빈 응답"
    q = policy(out).get("minimax", {}).get("quality", {})
    if q.get("mixed_language", "accept") != "reject":
        return ""
    m = mixed_language(t)
    if m["han"] > max(3, len(t) * 0.01):
        return f"한자/중국어 {m['han']}자"
    if m["hangul"] > 200 and m["latin"] > m["hangul"] / 25:
        return f"영어 단어 과다 {m['latin']}개"
    return ""


def mixed_note(text: str) -> str:
    """받아들인 MiniMax 출력에 붙일 표시 (한자가 섞였을 때만 — 영어는 작품 언어라 표시하지 않음)."""
    m = mixed_language(text)
    return f"(MiniMax 원문 · 한자 {m['han']}자 섞임 — PD 결정·최종 문서에서 한글로 정리)" if m["han"] > 3 else ""


# ---------- 회의 (구독 세션용) ----------
def _context(out: Path, limit: int = 60000) -> str:
    log = (out / "회의록.md").read_text(encoding="utf-8") if (out / "회의록.md").exists() else "(아직 없음)"
    if len(log) > limit:  # 개요는 남기고 최근 기록 위주로
        head = log.split("\n## ", 2)
        log = "\n## ".join(head[:2])[:4000] + "\n\n…(앞부분 생략)…\n\n" + log[-(limit - 4000):]
    import cine
    import genres
    g = genres.guide_text(out)
    c = cine.guide_text(out)  # v0.4.5 시네마틱 사전 요약 (6단계부터)
    import story
    st = story.guide_text(out)  # v0.4.7 스토리 분석 요약 (1단계부터)
    import modelcheck
    mc = modelcheck.guide_text(out)  # v0.5.6 모델 점검 요약 (3단계부터)
    return (g + "\n\n" if g else "") + (st + "\n\n" if st else "") + (c + "\n\n" if c else "") + (mc + "\n\n" if mc else "") + \
        "## 지금까지의 회의록 (개요 포함)\n" + log


def _append_log(out: Path, phase: str, role: str, kind: str, text: str, model: str) -> None:
    from roles import ROLES
    name = ROLES[role]["name"] if role in ROLES else role
    md = f"### [{name} 작성]\n\n{text}" if kind == "document" else (
        f"_(PD 진행: {text})_" if kind == "moderator" else f"**{name}**: {text}")
    with (out / "회의록.md").open("a", encoding="utf-8") as f:
        f.write("\n" + md + "\n")
    jl = out / "회의록.jsonl"
    seq = sum(1 for _ in jl.open(encoding="utf-8")) + 1 if jl.exists() else 1
    rec = {"seq": seq, "stage": phase, "kind": kind, "role": role, "speaker": name, "text": text,
           "at": datetime.now().isoformat(timespec="seconds"), "llm": model}
    with jl.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def turn(out: Path, phase: str, role: str, instruction: str, doc: str | None = None, dry_run: bool = False) -> str:
    from crew import SYSTEM_PROMPT, turn_prompt
    kind = "document" if doc else "turn"
    if doc:
        instruction += " 반드시 이번 단계의 'PD 결정 사항'(00_결정사항.md)을 그대로 반영하고, 결정과 다른 내용은 쓰지 않는다."
    text = chat(SYSTEM_PROMPT, _context(out) + "\n\n" + turn_prompt(role, instruction), out=out,
                meta={"kind": "deliverable" if doc else "discussion", "phase": phase, "role": role},
                max_tokens=16000 if doc else 3000, dry_run=dry_run)
    bad = "" if dry_run else looks_bad(text, out)
    if bad:  # 기록하지 않고 Claude로 넘긴다
        raise MinimaxUnavailable(f"출력 품질 문제({bad}) — 이 발언은 Claude로 다시 받으세요")
    note = "" if dry_run else mixed_note(text)
    if note:  # 받아서 기록하되, 회의록에 정리 대상이라고 표시
        text = f"{text}\n\n_{note}_"
    _append_log(out, phase, role, kind, text, "minimax")
    if doc:
        (out / doc).write_text(text, encoding="utf-8")
    return text


def moderate(out: Path, phase: str, turns_left: int, dry_run: bool = False) -> dict:
    from crew import MODERATOR_SCHEMA, PHASES, SYSTEM_PROMPT
    from roles import ROLES
    ph = next(p for p in PHASES if p.key == phase)
    instr = (f"[진행자 판단]\n당신은 회의 진행자인 PD입니다. 현재 단계: {ph.title} — 목표: {ph.goal}\n"
             f"남은 자유 발언 기회: {turns_left}회. 역할 키: {', '.join(ROLES)}.\n"
             "아직 해결되지 않은 쟁점이나 의견을 듣지 못한 부서를 고려해 다음 발언자와 질문을 정하세요. "
             "목표가 충분히 달성됐다면 wrap_up을 true로.")
    if dry_run:
        return {"wrap_up": turns_left <= 1, "next_speaker": "director", "directive": "모의 지명"}
    d = chat_json(SYSTEM_PROMPT, _context(out) + "\n\n" + instr, MODERATOR_SCHEMA, out=out,
                  meta={"kind": "moderator", "phase": phase, "role": "pd"}, max_tokens=1500, fast=True)
    if d.get("next_speaker") not in ROLES:
        d["next_speaker"] = "pd"
    return d


def status(out: Path | None = None) -> str:
    ok, why = available(out)
    mm = policy(out).get("minimax", {})
    lines = [f"MiniMax LLM: {'사용 가능' if ok else '사용 안 함'} — {why}",
             f"  모델 {mm.get('model')} / 빠른 모델 {mm.get('fast_model')} · 작품당 한도 {mm.get('max_calls_per_project')}회 · "
             f"5시간 한도 {mm.get('max_calls_per_5h')}회"]
    if out:
        calls = [c for c in _read_json(_ledger_path(out), {"calls": []})["calls"]
                 if c.get("backend", "minimax") == "minimax"]
        good = [c for c in calls if c["ok"]]
        by = {}
        for c in good:
            by[c.get("kind", "?")] = by.get(c.get("kind", "?"), 0) + 1
        lines.append(f"  이 작품: 성공 {len(good)}회 / 실패 {len(calls) - len(good)}회 · 입력 {sum(c['input_tokens'] for c in good):,} · "
                     f"출력 {sum(c['output_tokens'] for c in good):,} 토큰 · " + ", ".join(f"{k} {v}" for k, v in by.items()))
        jl = out / "회의록.jsonl"
        if jl.exists():
            recs = [json.loads(l) for l in jl.read_text(encoding="utf-8").splitlines() if l.strip()]
            spoken = [r for r in recs if r.get("kind") in ("turn", "document", "moderator")]
            mmn = sum(1 for r in spoken if r.get("llm") == "minimax")
            lines.append(f"  회의 발언·문서 {len(spoken)}건 중 MiniMax {mmn}건, Claude {len(spoken) - mmn}건")
    import crosscheck
    import gemini
    lines += [gemini.status(out), crosscheck.status(out)]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="PD의 LLM 배분 (MiniMax ↔ Claude)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan"); a.add_argument("out"); a.add_argument("--mode", choices=["decision", "save", "balanced", "quality"])
    a.add_argument("--override", action="append", default=[], help="kind:phase:role=backend (예: opening:story:writer=claude)")
    a = sub.add_parser("route"); a.add_argument("out"); a.add_argument("--kind", required=True, choices=KINDS)
    a.add_argument("--phase", default=""); a.add_argument("--role", default="")
    a = sub.add_parser("turn"); a.add_argument("out"); a.add_argument("--phase", required=True)
    a.add_argument("--role", required=True); a.add_argument("--instruction", required=True); a.add_argument("--doc")
    a.add_argument("--dry-run", action="store_true")
    a = sub.add_parser("moderate"); a.add_argument("out"); a.add_argument("--phase", required=True)
    a.add_argument("--turns-left", type=int, default=1); a.add_argument("--dry-run", action="store_true")
    a = sub.add_parser("status"); a.add_argument("out", nargs="?")
    sub.add_parser("ping")
    args = ap.parse_args()
    out = Path(args.out) if getattr(args, "out", None) else None
    try:
        if args.cmd == "plan":
            ovs = [{"select": s.split("=")[0], "backend": s.split("=")[1]} for s in args.override]
            print(plan_text(plan(out, args.mode, ovs)))
        elif args.cmd == "route":
            b = route(args.kind, args.phase, args.role, out)
            if b == "minimax" and not available(out)[0]:
                b = "claude"
            print(b)
        elif args.cmd == "turn":
            print(turn(out, args.phase, args.role, args.instruction, args.doc, args.dry_run))
        elif args.cmd == "moderate":
            print(json.dumps(moderate(out, args.phase, args.turns_left, args.dry_run), ensure_ascii=False))
        elif args.cmd == "status":
            print(status(out))
        elif args.cmd == "ping":
            print(chat("한국어로 짧게 답하세요.", "연결 확인: '확인'이라고만 답하세요.", max_tokens=400, fast=True))
    except MinimaxUnavailable as e:
        print(f"⚠ MiniMax 사용 불가 → Claude(crew-* 서브에이전트)로 진행: {e}", file=sys.stderr)
        sys.exit(4)


if __name__ == "__main__":
    main()
