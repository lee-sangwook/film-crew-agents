"""Codex(다른 계열 모델) 교차 검수: 시나리오 최종고와 컴플라이언스 판정에 2차 의견을 붙인다.

왜: 같은 모델이 쓰고 같은 모델이 검수하면 맹점도 같다. 다른 계열 모델의 의견을 붙여 놓친 것을 찾는다.
원칙 (credit_policy.json의 "llm.codex")
- 의견만 남긴다: 판정·원고를 바꾸지 않는다. 받아들일지는 Claude(PD)가 정한다.
- 유료 과금 금지: `codex login`이 ChatGPT 구독 로그인일 때만 부른다. API 키 로그인(종량제)이면 부르지 않고,
  OPENAI_API_KEY·CODEX_API_KEY는 Codex에 넘기지 않는다.
- 고유성: Codex는 현재 프로젝트 폴더만 읽기 전용(-s read-only, -C <폴더>)으로 열고, 세션 기록을 남기지 않는다(--ephemeral).
- 쓸 수 없으면(설치 안 됨·로그인 안 됨·한도·오류) 조용히 건너뛴다. 제작은 멈추지 않는다.

CLI
  python crosscheck.py script <폴더>        04_시나리오.md → 04_시나리오_교차검수.md
  python crosscheck.py compliance <폴더>    12_컴플라이언스.md 아래에 '교차 검수 (Codex)' 절을 붙임
  python crosscheck.py status [<폴더>]
종료 코드: 0 성공 · 4 Codex를 쓸 수 없음(건너뜀)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
MARK = "<!-- crosscheck:codex -->"
RANK = {"pass": 0, "needs_fix": 1, "block": 2}


class CodexUnavailable(RuntimeError):
    pass


SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer", "description": "완성도 1~10"},
        "overall": {"type": "string", "description": "총평 (한국어, 3~5문장)"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "scene": {"type": "string", "description": "씬 번호 또는 '전체'"},
                    "category": {"type": "string", "enum": ["structure", "character", "dialogue", "pacing", "logic",
                                                            "production_feasibility", "format", "other"]},
                    "detail": {"type": "string"},
                    "suggestion": {"type": "string"},
                    "severity": {"type": "string", "enum": ["low", "medium", "high"]},
                },
                "required": ["scene", "category", "detail", "suggestion", "severity"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["score", "overall", "strengths", "issues"],
    "additionalProperties": False,
}

COMPLIANCE_CROSS_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["pass", "needs_fix", "block"], "description": "교차 검수자 본인의 판정"},
        "agrees": {"type": "boolean", "description": "1차 판정에 동의하는지"},
        "missed": {
            "type": "array",
            "description": "1차 판정이 놓친 위험",
            "items": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": ["real_person_likeness", "trademark_logo", "copyrighted_work",
                                                            "music_rights", "sensitive_content", "minors", "misinformation",
                                                            "platform_policy", "other"]},
                    "where": {"type": "string"}, "detail": {"type": "string"}, "fix": {"type": "string"},
                    "severity": {"type": "string", "enum": ["low", "medium", "high"]},
                },
                "required": ["category", "where", "detail", "fix", "severity"],
                "additionalProperties": False,
            },
        },
        "overstated": {
            "type": "array",
            "description": "과하다고 보는 1차 지적",
            "items": {"type": "object", "properties": {"where": {"type": "string"}, "reason": {"type": "string"}},
                      "required": ["where", "reason"], "additionalProperties": False},
        },
        "summary": {"type": "string"},
    },
    "required": ["verdict", "agrees", "missed", "overstated", "summary"],
    "additionalProperties": False,
}


# ---------- 정책·사용 가능 여부 ----------
def policy(out: Path | None = None) -> dict:
    import llm
    return llm.policy(out).get("codex", {})


def _env() -> dict:
    env = dict(os.environ)
    for k in ("OPENAI_API_KEY", "CODEX_API_KEY"):  # 종량제 키로 새지 않게
        env.pop(k, None)
    return env


def _ledger(out: Path) -> Path:
    import llm
    return llm._ledger_path(out)


def _calls(out: Path) -> list:
    try:
        return [c for c in json.loads(_ledger(out).read_text(encoding="utf-8"))["calls"] if c.get("backend") == "codex"]
    except Exception:
        return []


def available(out: Path | None = None) -> tuple[bool, str]:
    c = policy(out)
    if not c.get("enabled"):
        return False, "정책에서 꺼짐 (llm.codex.enabled=false)"
    exe = shutil.which("codex")
    if not exe:
        return False, "codex CLI 없음 (npm i -g @openai/codex → codex login)"
    if c.get("require_chatgpt_login", True):
        try:
            r = subprocess.run([exe, "login", "status"], capture_output=True, text=True, timeout=30, env=_env())
            st = (r.stdout + r.stderr).strip()
        except Exception as e:
            return False, f"로그인 확인 실패: {type(e).__name__}"
        if "chatgpt" not in st.lower():
            return False, f"ChatGPT 구독 로그인이 아님 ({st.splitlines()[0] if st else '상태 없음'}) — `codex login`으로 로그인"
    if out and c.get("max_calls_per_project") and len(_calls(out)) >= c["max_calls_per_project"]:
        return False, f"작품당 호출 한도 {c['max_calls_per_project']}회 도달"
    return True, "ok"


def _record(out: Path, kind: str, ok: bool, note: str = "") -> None:
    p = _ledger(out)
    try:
        led = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        led = {"calls": []}
    led["calls"].append({"at": datetime.now().isoformat(timespec="seconds"), "backend": "codex", "kind": f"crosscheck_{kind}",
                         "phase": kind, "role": "crosscheck", "model": policy(out).get("model") or "default", "ok": ok,
                         "input_tokens": 0, "output_tokens": 0, **({"note": note} if note else {})})
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(led, ensure_ascii=False, indent=2), encoding="utf-8")


def ask(out: Path, kind: str, prompt: str, schema: dict, images: list[Path] | None = None) -> dict:
    """codex exec 한 번 (읽기 전용·현재 프로젝트 폴더만). 쓸 수 없으면 CodexUnavailable."""
    ok, why = available(out)
    if not ok:
        raise CodexUnavailable(why)
    c = policy(out)
    qd = out / "media" / "qc"
    qd.mkdir(parents=True, exist_ok=True)
    sch, last = qd / f"_codex_{kind}_schema.json", qd / f"_codex_{kind}_last.txt"
    sch.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
    last.unlink(missing_ok=True)
    cmd = [shutil.which("codex"), "exec", "-s", "read-only", "--skip-git-repo-check", "--ephemeral",
           "-C", str(out.resolve()), "--output-schema", str(sch), "-o", str(last), "--color", "never"]
    if c.get("model"):
        cmd += ["-m", c["model"]]
    cmd.append("-")  # 프롬프트는 stdin
    for img in (images or [])[:8]:
        cmd += ["-i", str(img)]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                           timeout=c.get("timeout_sec", 900), env=_env())
    except subprocess.TimeoutExpired:
        _record(out, kind, False, "timeout")
        raise CodexUnavailable("시간 초과")
    finally:
        sch.unlink(missing_ok=True)
    text = last.read_text(encoding="utf-8") if last.exists() else ""
    last.unlink(missing_ok=True)
    try:
        data = json.loads(text[text.index("{"): text.rindex("}") + 1])
    except ValueError:
        tail = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["응답 없음"]
        _record(out, kind, False, tail[0][:200])
        raise CodexUnavailable(f"JSON 응답을 받지 못함 (종료 코드 {r.returncode}): {tail[0][:200]}")
    if not all(k in data for k in schema["required"]):
        _record(out, kind, False, "schema")
        raise CodexUnavailable("응답 형식이 스키마와 다름")
    _record(out, kind, True)
    return data


# ---------- 시나리오 ----------
def script(out: Path) -> dict:
    src = out / "04_시나리오.md"
    if not src.exists():
        raise CodexUnavailable("04_시나리오.md 없음")
    brief = ""
    for name in ("01_기획안_v1.md", "02_트리트먼트.md"):
        if (out / name).exists():
            brief += f"\n\n## {name}\n" + (out / name).read_text(encoding="utf-8")[:12000]
    prompt = (
        "당신은 외부 각본 검토자(스크립트 닥터)입니다. 이 작품 팀과는 다른 시각으로 아래 시나리오 최종고를 읽고, "
        "구조·인물 동기·대사·리듬·논리적 구멍·AI 영상 생성으로 만들기 어려운 장면(제작 가능성)·형식을 검토하세요. "
        "칭찬보다 놓친 문제를 찾는 것이 목적입니다. 씬 번호를 정확히 쓰고, 고칠 방향은 구체적으로(한국어). "
        "다른 파일을 찾아 읽지 말고 아래 내용만으로 판단하세요.\n"
        f"{brief}\n\n## 04_시나리오.md (검토 대상)\n" + src.read_text(encoding="utf-8")[:80000])
    d = ask(out, "script", prompt, SCRIPT_SCHEMA)
    sev = {"high": "🔴", "medium": "🟠", "low": "⚪"}
    lines = [f"# 시나리오 교차 검수 (Codex) — {d['score']}/10", "",
             "※ 다른 계열 모델의 2차 의견입니다. 원고는 바뀌지 않았고, 반영 여부는 PD(Claude)가 정합니다.", "",
             f"## 총평\n{d['overall']}", "", "## 좋은 점", *[f"- {s}" for s in d["strengths"]], "",
             "## 지적", "| 심각도 | 씬 | 분류 | 내용 | 제안 |", "|---|---|---|---|---|"]
    order = {"high": 0, "medium": 1, "low": 2}
    lines += [f"| {sev[i['severity']]} {i['severity']} | {i['scene']} | {i['category']} | {i['detail']} | {i['suggestion']} |"
              for i in sorted(d["issues"], key=lambda x: order[x["severity"]])]
    (out / "04_시나리오_교차검수.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    hi = sum(1 for i in d["issues"] if i["severity"] == "high")
    print(f"시나리오 교차 검수: {d['score']}/10, 지적 {len(d['issues'])}건(high {hi}) → {out / '04_시나리오_교차검수.md'}")
    return d


# ---------- 컴플라이언스 ----------
def compliance(out: Path) -> dict:
    rep = out / "12_컴플라이언스.md"
    if not rep.exists():
        raise CodexUnavailable("12_컴플라이언스.md 없음")
    first = rep.read_text(encoding="utf-8").split(MARK)[0].rstrip()
    head = first.splitlines()[0] if first else ""
    claude_verdict = "block" if "배급 보류" in head else "needs_fix" if "수정 필요" in head else "pass"
    import qc
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8")) if (out / "06_샷리스트.json").exists() else {"shots": []}
    scr = (out / "04_시나리오.md").read_text(encoding="utf-8")[:60000] if (out / "04_시나리오.md").exists() else ""
    book = qc.element_book(sl) if sl.get("shots") else ""
    prompt = (
        "당신은 외부 컴플라이언스 교차 검토자입니다. 법률 자문이 아니라 위험 신호 점검입니다. 아래 1차 판정을 그대로 믿지 말고 "
        "시나리오·엘리먼트 북·샷 리스트·대표 화면을 직접 보고, 실존 인물 닮음, 상표·로고, 기존 작품 차용, 음악 권리, 민감 요소, "
        "미성년자, 오해 소지, 플랫폼 정책(AI 합성 콘텐츠 표기 포함)에서 1차 판정이 놓친 위험(missed)과 과한 지적(overstated)을 찾으세요. "
        "verdict는 당신 자신의 판정입니다. 다른 파일을 찾아 읽지 말고 아래 내용만으로 판단하세요(한국어).\n\n"
        f"## 1차 판정 (12_컴플라이언스.md)\n{first}\n\n## 시나리오\n{scr}\n\n## 엘리먼트 북\n{book}\n\n## 샷 리스트\n"
        + "\n".join(f"{s['shot_id']} 씬{s['scene']}: {s['summary']} / 음악: {s.get('music_cue', '')}" for s in sl["shots"]))
    m = out / "media"
    imgs = sorted((m / "final_frames").glob("*_in.jpg"))[:8] or sorted((m / "images").glob("S*.png"))[:8]
    d = ask(out, "compliance", prompt, COMPLIANCE_CROSS_SCHEMA, images=imgs)
    d["first_verdict"] = claude_verdict
    d["stricter"] = RANK[d["verdict"]] > RANK[claude_verdict]
    icon = {"pass": "✅ 통과", "needs_fix": "⚠️ 수정 필요", "block": "⛔ 배급 보류"}
    lines = [MARK, "", f"## 교차 검수 (Codex) — {icon[d['verdict']]} · 1차 판정에 {'동의' if d['agrees'] else '이견'}", "",
             "※ 다른 계열 모델의 2차 의견입니다. 위 판정은 바뀌지 않았고, 반영 여부는 PD(Claude)가 정합니다.", "",
             d["summary"], ""]
    if d["missed"]:
        lines += ["**놓친 위험**", "", "| 심각도 | 분류 | 위치 | 내용 | 조치 |", "|---|---|---|---|---|",
                  *[f"| {i['severity']} | {i['category']} | {i['where']} | {i['detail']} | {i['fix']} |" for i in d["missed"]], ""]
    if d["overstated"]:
        lines += ["**과하다고 본 지적**", *[f"- {o['where']}: {o['reason']}" for o in d["overstated"]], ""]
    rep.write_text(first + "\n\n" + "\n".join(lines), encoding="utf-8")
    (m / "qc").mkdir(parents=True, exist_ok=True)
    (m / "qc" / "crosscheck_compliance.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"컴플라이언스 교차 검수: {d['verdict']} (1차 {claude_verdict}, 놓친 위험 {len(d['missed'])}건) → {rep}")
    return d


def status(out: Path | None = None) -> str:
    ok, why = available(out)
    c = policy(out)
    line = (f"Codex 교차 검수: {'사용 가능' if ok else '사용 안 함'} — {why}\n"
            f"  담당 {', '.join(c.get('use_for', []))} · 작품당 {c.get('max_calls_per_project')}회")
    if out:
        calls = _calls(out)
        line += f"\n  이 작품: 성공 {sum(1 for x in calls if x['ok'])}회 / 실패 {sum(1 for x in calls if not x['ok'])}회"
    return line


def main() -> None:
    ap = argparse.ArgumentParser(description="Codex 교차 검수")
    ap.add_argument("command", choices=["script", "compliance", "status"])
    ap.add_argument("out", nargs="?")
    a = ap.parse_args()
    out = Path(a.out) if a.out else None
    if a.command == "status":
        print(status(out))
        return
    if not out:
        ap.error("폴더를 지정하세요")
    try:
        (script if a.command == "script" else compliance)(out)
    except CodexUnavailable as e:
        print(f"⚠ Codex 교차 검수 건너뜀: {e}", file=sys.stderr)
        sys.exit(4)


if __name__ == "__main__":
    main()
