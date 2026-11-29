"""Gemini로 영상을 통째로 보는 1차 검수 (video_qc_first · final_first).

왜: 기존 1차 검수는 컷마다 시작·중간·끝 프레임 3장만 본다. 그래서 컷 안의 움직임·얼굴 변형·립싱크·리듬을 놓친다.
Gemini는 영상(소리 포함)을 그대로 입력받으므로, 이 두 단계만 Gemini에 맡기고 나머지 배분은 그대로 둔다.

원칙 (credit_policy.json의 "llm.gemini")
- 유료 과금 금지: 결제 계정을 연결하지 않은 Google AI Studio 프로젝트의 키(무료 등급)로만 쓴다.
  정책의 free_tier_confirmed가 true가 아니면 부르지 않는다. 무료 등급 한도를 넘으면 429로 거절될 뿐 과금되지 않는다.
- 무료 등급 입력은 Google이 제품 개선에 쓸 수 있다(미공개 작품 유출 위험). 사용자가 확인하고 켜는 값이다.
- 429·인증 오류가 나면 잠시 멈추고 기존 경로(MiniMax 프레임 검수 → Claude)로 돌린다. 하루·작품 호출 한도를 지킨다.
- 현재 프로젝트 폴더의 파일만 보낸다. 올린 영상(Files API)은 검수가 끝나면 바로 지운다.

CLI
  python gemini.py status [<폴더>]
  python gemini.py ping                  모델 목록 조회로 키·접속 확인 (작품 내용은 보내지 않음)
키: 환경 변수 GEMINI_API_KEY, 또는 클라우드 환경 Network secret(x-goog-api-key 헤더를 프록시가 붙임).
종료 코드: 0 성공 · 4 Gemini를 쓸 수 없음
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).parent
API = "https://generativelanguage.googleapis.com"
INLINE_MAX_BYTES = 5 * 1024 * 1024  # 이보다 큰 영상은 Files API로 올린다 (요청 전체 20MB 제한)


class GeminiUnavailable(RuntimeError):
    pass


# ---------- 정책·상태 ----------
def policy(out: Path | None = None) -> dict:
    import llm
    return llm.policy(out).get("gemini", {})


def _status_path() -> Path:
    return ROOT / "output" / "_gemini_status.json"


def _usage_path() -> Path:
    return ROOT / "output" / "_gemini_usage.jsonl"


def _read_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def available(out: Path | None = None) -> tuple[bool, str]:
    g = policy(out)
    if not g.get("enabled"):
        return False, "정책에서 꺼짐 (llm.gemini.enabled=false)"
    if not g.get("free_tier_confirmed"):
        return False, ("무료 등급 확인 전: 결제 계정이 없는 AI Studio 프로젝트 키인지, 무료 등급 입력이 Google 제품 개선에 "
                       "쓰일 수 있다는 점을 확인한 뒤 credit_policy.json의 llm.gemini.free_tier_confirmed를 true로")
    st = _read_json(_status_path(), {})
    if st.get("blocked_until", 0) > time.time():
        return False, f"최근 오류로 잠시 중지: {st.get('reason')} ({datetime.fromtimestamp(st['blocked_until']):%H:%M}까지)"
    now = time.time()
    lines = _usage_path().read_text(encoding="utf-8").splitlines() if _usage_path().exists() else []
    today = sum(1 for l in lines if now - json.loads(l)["t"] < 24 * 3600)
    if g.get("max_calls_per_day") and today >= g["max_calls_per_day"]:
        return False, f"24시간 호출 한도 {g['max_calls_per_day']}회 도달 (무료 등급 보호)"
    if out:
        import llm
        calls = _read_json(llm._ledger_path(out), {"calls": []})["calls"]
        used = sum(1 for c in calls if c.get("backend") == "gemini")
        if g.get("max_calls_per_project") and used >= g["max_calls_per_project"]:
            return False, f"작품당 호출 한도 {g['max_calls_per_project']}회 도달"
    return True, "ok"


def _block(reason: str, minutes: int) -> None:
    _status_path().parent.mkdir(parents=True, exist_ok=True)
    _status_path().write_text(json.dumps({"reason": reason, "blocked_until": time.time() + minutes * 60,
                                          "at": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False),
                              encoding="utf-8")


def _record(out: Path | None, meta: dict, usage: dict, ok: bool) -> None:
    import llm
    _usage_path().parent.mkdir(parents=True, exist_ok=True)
    with _usage_path().open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "ok": ok}) + "\n")
    if out:
        p = llm._ledger_path(out)
        led = _read_json(p, {"calls": []})
        led["calls"].append({"at": datetime.now().isoformat(timespec="seconds"), "backend": "gemini", **meta, "ok": ok,
                             "input_tokens": usage.get("promptTokenCount", 0),
                             "output_tokens": usage.get("candidatesTokenCount", 0)})
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(led, ensure_ascii=False, indent=2), encoding="utf-8")


def _headers() -> dict:
    h = {}
    key = os.environ.get("GEMINI_API_KEY", "")
    if key and key != "proxy":  # 클라우드 환경 Network secret을 쓰면 키는 프록시가 붙인다
        h["x-goog-api-key"] = key
    return h


def _fail(r: requests.Response) -> str:
    try:
        msg = r.json().get("error", {}).get("message", r.text[:200])
    except Exception:
        msg = r.text[:200]
    if r.status_code == 429:
        _block("무료 등급 할당량·속도 제한(429)", 60)
    elif r.status_code in (401, 403):
        _block("인증 실패 — 키 확인 필요", 60)
    return f"Gemini 오류 {r.status_code}: {msg}"


# ---------- 영상 업로드 (Files API) ----------
def _upload(path: Path) -> dict:
    mime = mimetypes.guess_type(path.name)[0] or "video/mp4"
    size = path.stat().st_size
    r = requests.post(f"{API}/upload/v1beta/files", headers={
        **_headers(), "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
        "X-Goog-Upload-Header-Content-Length": str(size), "X-Goog-Upload-Header-Content-Type": mime,
        "Content-Type": "application/json"}, json={"file": {"display_name": path.name}}, timeout=60)
    url = r.headers.get("x-goog-upload-url")
    if r.status_code != 200 or not url:
        raise GeminiUnavailable(_fail(r))
    with path.open("rb") as f:
        r = requests.post(url, headers={"Content-Length": str(size), "X-Goog-Upload-Offset": "0",
                                        "X-Goog-Upload-Command": "upload, finalize"}, data=f, timeout=600)
    if r.status_code != 200:
        raise GeminiUnavailable(_fail(r))
    info = r.json()["file"]
    for _ in range(60):  # 영상 처리(PROCESSING → ACTIVE) 대기, 최대 5분
        if info.get("state") == "ACTIVE":
            return info
        if info.get("state") == "FAILED":
            raise GeminiUnavailable(f"영상 처리 실패: {path.name}")
        time.sleep(5)
        info = requests.get(f"{API}/v1beta/{info['name']}", headers=_headers(), timeout=30).json()
    raise GeminiUnavailable(f"영상 처리 시간 초과: {path.name}")


def _delete(name: str) -> None:
    try:
        requests.delete(f"{API}/v1beta/{name}", headers=_headers(), timeout=30)
    except requests.RequestException:
        pass


def _parts(content: list | str, uploaded: list[str]) -> list[dict]:
    """Anthropic 형식 블록(text/image) + {"type": "video", "path": ...} 블록 → Gemini parts."""
    if isinstance(content, str):
        return [{"text": content}]
    parts = []
    for b in content:
        if b["type"] == "text":
            parts.append({"text": b["text"]})
        elif b["type"] == "image":
            parts.append({"inlineData": {"mimeType": b["source"]["media_type"], "data": b["source"]["data"]}})
        elif b["type"] == "video":
            p = Path(b["path"])
            mime = mimetypes.guess_type(p.name)[0] or "video/mp4"
            if p.stat().st_size <= INLINE_MAX_BYTES:
                parts.append({"inlineData": {"mimeType": mime, "data": base64.b64encode(p.read_bytes()).decode()}})
            else:
                info = _upload(p)
                uploaded.append(info["name"])
                parts.append({"fileData": {"mimeType": info.get("mimeType", mime), "fileUri": info["uri"]}})
    return parts


def _strip(schema):
    """Gemini responseJsonSchema가 받지 않는 키를 뺀다 (설명·enum은 남긴다)."""
    if isinstance(schema, dict):
        return {k: _strip(v) for k, v in schema.items() if k not in ("additionalProperties",)}
    if isinstance(schema, list):
        return [_strip(x) for x in schema]
    return schema


# ---------- 호출 ----------
def structured(content: list | str, schema: dict, out: Path | None = None, meta: dict | None = None,
               system: str = "", max_tokens: int = 16000) -> dict:
    """JSON 결과 하나를 받는다. 쓸 수 없거나 실패하면 GeminiUnavailable (호출한 쪽이 기존 경로로 돌린다)."""
    ok, why = available(out)
    if not ok:
        raise GeminiUnavailable(why)
    g = policy(out)
    model = g.get("model", "gemini-flash-latest")
    meta = {**(meta or {}), "model": model}
    uploaded: list[str] = []
    try:
        try:
            parts = _parts(content, uploaded)
        except requests.RequestException as e:
            _record(out, meta, {}, False)
            raise GeminiUnavailable(f"업로드 실패: {type(e).__name__}")
        body = {"contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": _strip(schema),
                                     "maxOutputTokens": min(max_tokens, g.get("max_output_tokens_per_call", 16000))}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        url = f"{API}/v1beta/models/{model}:generateContent"
        try:
            r = requests.post(url, headers={**_headers(), "Content-Type": "application/json"}, json=body, timeout=600)
        except requests.RequestException as e:
            _record(out, meta, {}, False)
            raise GeminiUnavailable(f"연결 실패: {type(e).__name__}")
        if r.status_code == 400 and "responseJsonSchema" in r.text:  # 구버전 모델: 스키마는 지시문으로
            gc = body["generationConfig"]
            gc.pop("responseJsonSchema")
            parts.append({"text": "출력은 아래 JSON 스키마를 따르는 JSON 객체 하나만.\n" + json.dumps(schema, ensure_ascii=False)})
            r = requests.post(url, headers={**_headers(), "Content-Type": "application/json"}, json=body, timeout=600)
        if r.status_code != 200:
            _record(out, meta, {}, False)
            raise GeminiUnavailable(_fail(r))
        data = r.json()
        cand = (data.get("candidates") or [{}])[0]
        text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
        _record(out, meta, data.get("usageMetadata", {}), bool(text))
        if cand.get("finishReason") not in (None, "STOP"):
            raise GeminiUnavailable(f"응답이 완료되지 않음 (finishReason={cand.get('finishReason')})")
        m = re.search(r"\{.*\}", text, re.S)
        try:
            obj = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            obj = None
        if not isinstance(obj, dict) or not all(k in obj for k in schema.get("required", [])):
            raise GeminiUnavailable("JSON 형식 응답을 받지 못함")
        return obj
    finally:
        for name in uploaded:  # 작품 영상은 검수 뒤 바로 지운다
            _delete(name)


def ping() -> str:
    r = requests.get(f"{API}/v1beta/models", headers=_headers(), params={"pageSize": 200}, timeout=30)
    if r.status_code != 200:
        raise GeminiUnavailable(_fail(r))
    names = [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    want = policy().get("model", "gemini-flash-latest")
    mark = "✅ 정책 모델 사용 가능" if want in names else f"⚠ 정책 모델 '{want}'이 목록에 없음 — credit_policy.json에서 바꾸세요"
    flash = [n for n in names if "flash" in n][:8]
    return f"Gemini 연결 확인 · {mark}\n  flash 계열: {', '.join(flash) or '(없음)'}"


def status(out: Path | None = None) -> str:
    ok, why = available(out)
    g = policy(out)
    lines = [f"Gemini 영상 검수: {'사용 가능' if ok else '사용 안 함'} — {why}",
             f"  모델 {g.get('model')} · 담당 {', '.join(g.get('use_for', []))} · 작품당 {g.get('max_calls_per_project')}회 · "
             f"24시간 {g.get('max_calls_per_day')}회"]
    if out:
        import llm
        calls = [c for c in _read_json(llm._ledger_path(out), {"calls": []})["calls"] if c.get("backend") == "gemini"]
        good = [c for c in calls if c["ok"]]
        lines.append(f"  이 작품: 성공 {len(good)}회 / 실패 {len(calls) - len(good)}회")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="Gemini 영상 1차 검수")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("status"); a.add_argument("out", nargs="?")
    sub.add_parser("ping")
    args = ap.parse_args()
    try:
        if args.cmd == "status":
            print(status(Path(args.out) if args.out else None))
        else:
            print(ping())
    except (GeminiUnavailable, requests.RequestException) as e:
        print(f"⚠ Gemini 사용 불가: {e}", file=sys.stderr)
        sys.exit(4)


if __name__ == "__main__":
    main()
