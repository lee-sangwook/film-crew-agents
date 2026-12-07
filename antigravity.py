"""Antigravity 실행자 (v0.4.6): 사용자 PC의 Google Antigravity가 Kling AI 생성(MCP)과 영상 1차 검수를 맡는다.

Antigravity는 PC의 데스크톱 프로그램이라 파이프라인이 직접 호출하지 못한다. 그래서 파일로 주고받는다.
  파이프라인 → media/antigravity/<작업>.md·.json (작업 지시서) + media/handoff.md → 사용자가 Antigravity에서 /kling-generate 또는 /video-qc
  → Antigravity가 결과 파일(영상·검수 JSON)을 작품 폴더에 저장 → `python pipeline.py --out <폴더>` 다시 실행

켜는 곳은 PC마다 따로다(이 저장소에 커밋되지 않는 local_settings.json). 켜지 않은 PC에서는 예전처럼 기존 에이전트가 맡는다
(Kling 생성: 세션 Claude가 MCP로, 영상 1차 검수: llm 배분대로 MiniMax·Gemini·Claude).

  python antigravity.py enable [--roles kling,video_qc]    이 PC에서 켜기 (Antigravity가 설치되고 Kling MCP가 연결된 PC에서만)
  python antigravity.py disable                            이 PC에서 끄기
  python antigravity.py status [<폴더>]                     켜짐 여부·역할, 작품의 대기 중인 Antigravity 작업
환경 변수 STORY_FACTORY_ANTIGRAVITY=1/0 이 있으면 파일보다 우선한다.

역할:
  kling     MCP 작업 중 service가 kling인 것(기본 배정: 핵심 컷 영상 video_key)을 Antigravity가 Kling MCP로 생성
  video_qc  영상 큐레이션 루프의 1차 QC(클립 프레임 vs 기준 이미지·샷 리스트)를 Antigravity가 판정.
            재생성(retake) 판정은 크레딧이 드는 핵심 결정이라 MiniMax·Gemini 1차 판정과 같이 Claude가 확정한다.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
LOCAL = ROOT / "local_settings.json"
ROLES = ("kling", "video_qc")


def settings() -> dict:
    try:
        return json.loads(LOCAL.read_text(encoding="utf-8")).get("antigravity", {}) if LOCAL.exists() else {}
    except json.JSONDecodeError:
        return {}


def active(role: str) -> bool:
    env = os.environ.get("STORY_FACTORY_ANTIGRAVITY")
    s = settings()
    if env is not None and env.strip() != "":
        on = env.strip().lower() in ("1", "true", "yes", "on")
    else:
        on = bool(s.get("enabled"))
    return on and role in s.get("roles", list(ROLES))


def _save(d: dict) -> None:
    full = json.loads(LOCAL.read_text(encoding="utf-8")) if LOCAL.exists() else {}
    full["antigravity"] = d
    LOCAL.write_text(json.dumps(full, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def enable(roles: list[str]) -> None:
    bad = [r for r in roles if r not in ROLES]
    if bad:
        raise SystemExit(f"알 수 없는 역할: {', '.join(bad)} (가능: {', '.join(ROLES)})")
    _save({"enabled": True, "roles": roles, "since": datetime.now().isoformat(timespec="seconds")})
    print(f"이 PC에서 Antigravity 사용: {', '.join(roles)} ({LOCAL.name}, git에 올라가지 않음)")


def disable() -> None:
    _save({**settings(), "enabled": False})
    print("이 PC에서 Antigravity 끔 — 기존 에이전트가 맡습니다")


def _dir(out: Path) -> Path:
    d = out / "media" / "antigravity"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------- Kling 생성
def split_jobs(jobs: list[dict]) -> tuple[list[dict], list[dict]]:
    """(Antigravity가 맡을 Kling 작업, 나머지). 역할이 꺼져 있으면 모두 나머지."""
    if not active("kling"):
        return [], jobs
    return [j for j in jobs if j.get("service") == "kling"], [j for j in jobs if j.get("service") != "kling"]


def kling_task(out: Path, stage: str, jobs: list[dict]) -> Path:
    d = _dir(out)
    (d / f"kling_{stage}.json").write_text(json.dumps({"stage": stage, "created": datetime.now().isoformat(timespec="seconds"),
                                                      "jobs": jobs}, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = "\n".join(f"| {j['name']} | {j.get('tool', '')} | {j.get('params', {}).get('model', '')} | {j.get('params', {}).get('duration', '')} | "
                     f"{j.get('start_image') or '-'} | `{j['target']}` |" for j in jobs)
    p = d / f"kling_{stage}.md"
    p.write_text(f"""# Antigravity 작업: Kling 생성 — {stage} {len(jobs)}건

작품 폴더: `{out.as_posix()}` (이 폴더 밖의 파일은 읽거나 고치지 않는다)
작업 목록(프롬프트·파라미터 전문): `media/antigravity/kling_{stage}.json` — 워크플로 `/kling-generate`

| 이름 | 도구 | 모델 | 길이(초) | 첫 프레임 | 저장 위치 |
|---|---|---|---|---|---|
{rows}

## 순서
1. Kling MCP `query_membership_and_credits`로 잔액 확인 → `python credits.py balance {out.as_posix()} kling <잔액>`
2. `python credits.py check {out.as_posix()} kling <작업당 예상> --stage-total <합계>` — exit 2(⛔)면 멈추고 사용자에게 알림, exit 3(✋)이면 합계를 보여 주고 승인 후 진행.
   Kling은 견적 도구가 없다: credit_policy.json price_table의 kling 값(없으면 첫 1건만 시험 후 잔액 차이로 확인)
3. 작업마다: `start_image`를 `file_upload`로 올리고, `tool`(image_to_video 등)에 `prompt`·`params`를 **고치지 않고 그대로** 넣어 생성.
   프롬프트는 Cinematique S2 규칙으로 이미 정리돼 있다(동작·무빙만, 끝 0.5초 정지). 외형·조명 묘사를 덧붙이지 않는다.
4. 결과를 `target` 경로로 내려받고, 잔액을 다시 확인해 `python credits.py record {out.as_posix()} kling <이름> <실제 차감> --balance-after <잔액> --job-id <id>`
5. 실패·이상(빈 결과, 콘텐츠 차단)은 다시 제출하지 말고 이 파일 아래에 적고 사용자에게 알린다.
6. 유료 결제·충전·플랜 변경은 절대 하지 않는다. 결과를 눈으로 보고 재생성하지 않는다(검수는 파이프라인 루프가 한다).

끝나면 사용자에게: Claude 쪽에서 `python pipeline.py --out {out.as_posix()}` 다시 실행.
""", encoding="utf-8")
    return p


# ---------------------------------------------------------------- 영상 1차 QC
def video_qc_task(out: Path, stage: str, names: list[str]) -> Path:
    import media
    import curate
    from roles import ROLES as R
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    shots = {s["shot_id"]: s for s in sl["shots"]}
    for n in names:  # 시작·중간·끝 프레임 (Antigravity가 이미지로 본다)
        try:
            media._video_frames(out, n)
        except Exception as e:
            print(f"  프레임 추출 실패 {n}: {e}")
    refs = {n: [] for n in names}
    for name, kind, el, v in media.references(sl):
        f = media._find_any(out / "media" / "images", name)
        if not f:
            continue
        for n in names:
            s = shots.get(n, {})
            used = el["name"] in s.get("characters", []) + s.get("props", []) or el["name"] == s.get("location")
            if used:
                refs[n].append(f.relative_to(out).as_posix())
    blocks = []
    for n in names:
        s = shots.get(n, {})
        blocks.append(f"""### {n} (씬 {s.get('scene')}, {s.get('tier')}, {s.get('shot_role', '')})
- 프레임: `media/frames/{n}_a.jpg` · `_b.jpg` · `_c.jpg` (영상: `media/video/{n}.mp4`)
- 기준 이미지: {', '.join(f'`{r}`' for r in refs[n][:6]) or '(없음)'}
- 의도: {s.get('summary', '')} · 감정 {s.get('emotion', '')}
- 동작(영어): {s.get('performance', '')} · 카메라: {s.get('camera', '')} · 끝 프레임: {s.get('end_frame', '')}
- 화면 방향: {s.get('blocking', '')}""")
    checks = " / ".join(R["techsup"]["qc"] + R["dop"]["qc"][:2] + R["casting"]["qc"][:2])
    rf = curate.review_path(out, "video").relative_to(out).as_posix()
    p = _dir(out) / "video_qc.md"
    p.write_text(f"""# Antigravity 작업: 영상 1차 QC — {stage} {len(names)}컷

작품 폴더: `{out.as_posix()}` (이 폴더 밖의 파일은 읽거나 고치지 않는다) — 워크플로 `/video-qc`

컷마다 프레임 3장을 기준 이미지·샷 리스트 의도와 비교한다:
얼굴·헤어·의상·장소·소품 일관성, 모핑·왜곡·손가락, 프롬프트의 동작과 카메라 무빙(한 축)이 보이는지, 끝 프레임이 의도와 맞는지, 화면 방향(180도 축), 화면 속 깨진 글자.
체크리스트: {checks}

{(chr(10) * 2).join(blocks)}

## 결과 쓰는 법
`{rf}`(JSON 배열)에 컷마다 한 항목을 **추가**한다(다른 컷 항목은 그대로 둔다):
`{{"name": "<컷>", "verdict": "pass" | "retake", "issues": ["한국어 문제 설명"], "prompt_fix": "영어 보완 문구(retake일 때)", "by": "antigravity"}}`
- 재생성은 크레딧이 든다: 화면에 실제로 남을 문제만 retake. 편집으로 잘라 쓸 수 있는 시작·끝의 짧은 흔들림은 pass + issues에 메모.
- retake 판정은 Claude가 확정한다(파이프라인이 자동으로 넘긴다). 직접 재생성하지 않는다.

끝나면 사용자에게: Claude 쪽에서 `python pipeline.py --out {out.as_posix()}` 다시 실행.
""", encoding="utf-8")
    return p


def status(out: Path | None) -> None:
    s = settings()
    env = os.environ.get("STORY_FACTORY_ANTIGRAVITY")
    print(f"이 PC: {'켜짐' if s.get('enabled') else '꺼짐'} · 역할 {', '.join(s.get('roles', [])) or '-'}"
          + (f" · 환경 변수 STORY_FACTORY_ANTIGRAVITY={env}" if env else ""))
    print(f"  kling 생성 → {'Antigravity' if active('kling') else '기존 (세션 Claude + MCP)'}")
    print(f"  영상 1차 QC → {'Antigravity' if active('video_qc') else '기존 (llm 배분: MiniMax·Gemini·Claude)'}")
    if out:
        d = out / "media" / "antigravity"
        for p in sorted(d.glob("kling_*.json")) if d.exists() else []:
            jobs = json.loads(p.read_text(encoding="utf-8"))["jobs"]
            left = [j["name"] for j in jobs if not (out / j["target"]).exists()]
            print(f"  {p.stem}: {len(jobs)}건 중 남은 {len(left)}" + (f" ({', '.join(left)})" if left else ""))


def main() -> None:
    ap = argparse.ArgumentParser(description="Antigravity 실행자 (Kling 생성·영상 1차 QC)")
    ap.add_argument("command", choices=["enable", "disable", "status"])
    ap.add_argument("out_dir", nargs="?")
    ap.add_argument("--roles", default=",".join(ROLES))
    a = ap.parse_args()
    if a.command == "enable":
        enable([r.strip() for r in a.roles.split(",") if r.strip()])
    elif a.command == "disable":
        disable()
    else:
        status(Path(a.out_dir) if a.out_dir else None)


if __name__ == "__main__":
    main()
