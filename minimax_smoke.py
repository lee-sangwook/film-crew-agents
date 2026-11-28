"""MiniMax 실전 스모크 테스트 — 가장 싼 요청 몇 개로 API 형식·인증·다운로드를 확인한다.

  python minimax_smoke.py            # 음성 → 이미지 → 영상(768P 6초) 순서로, 각 단계 전 확인
  python minimax_smoke.py --only voice
  python minimax_smoke.py --yes      # 확인 없이

예상 비용(공개 가격 기준 추정): 음성 1문장 < 0.01달러, 이미지 1장 약 0.01달러, 영상 6초 약 0.19달러.
결과: output/_minimax_smoke/ (파일 + 요청·응답 기록 log.json)
키: 환경 변수 MINIMAX_API_KEY. 클라우드 환경의 Network secrets(api.minimax.io)로 등록했다면
    키가 요청에 자동으로 붙으므로 MINIMAX_API_KEY는 아무 값(예: proxy)이어도 된다.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import requests

import media

OUT = Path("output/_minimax_smoke")
LOG: list[dict] = []


def log(step: str, **kw) -> None:
    LOG.append({"step": step, "at": time.strftime("%H:%M:%S"), **kw})
    (OUT / "log.json").write_text(json.dumps(LOG, ensure_ascii=False, indent=2), encoding="utf-8")


def ask(msg: str, yes: bool) -> bool:
    return yes or input(f"{msg} 진행할까요? (y/N) ").strip().lower() == "y"


def check_auth() -> bool:
    """가장 싼 확인: 빈 TTS 요청으로 인증 오류인지, 형식 오류인지 본다(과금 없음)."""
    p = media.PROVIDERS["minimax_tts"]
    try:
        r = requests.post(f"{p['base_url']}/t2a_v2", timeout=30,
                          headers={"Authorization": f"Bearer {media._key(p)}", "Content-Type": "application/json"},
                          json={"model": p["model"], "text": ""})
    except requests.RequestException as e:
        print(f"✗ 접속 실패: {e}\n  네트워크 허용(api.minimax.io)을 확인하세요.")
        log("auth", ok=False, error=str(e))
        return False
    body = r.text[:300]
    base = {}
    try:
        base = r.json().get("base_resp", {})
    except Exception:  # noqa: BLE001
        pass
    code = base.get("status_code")
    msg = base.get("status_msg", "")
    auth_bad = r.status_code in (401, 403) or code in (1004, 2049) or "invalid api key" in msg.lower()
    print(("✗ 인증 실패" if auth_bad else "✓ 인증 통과(빈 요청이라 형식 오류는 정상)") + f" — HTTP {r.status_code} {code} {msg}")
    log("auth", ok=not auth_bad, http=r.status_code, base_resp=base, body=body)
    return not auth_bad


def voice(yes: bool) -> None:
    if not ask("[1/3] 음성: 한국어 한 문장 (약 0.01달러 미만)", yes):
        return
    p = media.PROVIDERS["minimax_tts"]
    t = time.time()
    try:
        audio = media.gen_voice("minimax_tts", "아직 여기 있구먼. 오늘도 아무도 안 오네.", p["default_voice_id"])
        f = OUT / "voice.mp3"
        f.write_bytes(audio)
        print(f"✓ 음성 {len(audio):,}바이트 → {f} ({time.time() - t:.1f}초)")
        log("voice", ok=True, file=str(f), bytes=len(audio), voice_id=p["default_voice_id"])
    except Exception as e:  # noqa: BLE001
        detail = getattr(getattr(e, "response", None), "text", "")[:500]
        print(f"✗ 음성 실패: {e} {detail}\n  voice_id가 틀렸다면 media_config.json의 default_voice_id를 콘솔의 음성 목록으로 바꾸세요.")
        log("voice", ok=False, error=str(e), detail=detail)


def image(yes: bool) -> Path | None:
    if not ask("[2/3] 이미지: 콘티 1장 (약 0.01달러)", yes):
        return None
    t = time.time()
    try:
        url = media.gen_image("minimax_image", "cinematic still, an old red public phone booth on a quiet Seoul street "
                                               "corner at dusk, warm sodium streetlight, 35mm film look")
        f = OUT / "image.png"
        media._download(url, f)
        print(f"✓ 이미지 → {f} ({time.time() - t:.1f}초)")
        log("image", ok=True, file=str(f), url_host=url.split("/")[2] if url.startswith("http") else "")
        return f
    except Exception as e:  # noqa: BLE001
        detail = getattr(getattr(e, "response", None), "text", "")[:500]
        print(f"✗ 이미지 실패: {e} {detail}")
        log("image", ok=False, error=str(e), detail=detail)
        return None


def video(yes: bool, first: Path | None) -> None:
    p = media.PROVIDERS["minimax_hailuo_fast"]
    secs = 6
    usd = secs * p["usd_per_second"]
    mode = "image-to-video (방금 만든 이미지를 첫 프레임으로)" if first else "text-to-video"
    if not ask(f"[3/3] 영상: {p['model']} {p['resolution']} {secs}초, {mode} (약 {usd:.2f}달러, 1~5분 소요)", yes):
        return
    t = time.time()
    try:
        url = media.gen_video("minimax_hailuo_fast", "slow push-in on the phone booth, an old man steps inside and "
                                                     "lifts the receiver. Camera: medium shot, slow push-in", secs, first,
                              None)
        f = OUT / "video.mp4"
        media._download(url, f)
        print(f"✓ 영상 → {f} ({time.time() - t:.0f}초)")
        log("video", ok=True, file=str(f), seconds=secs, mode=mode, url_host=url.split("/")[2] if url.startswith("http") else "")
    except Exception as e:  # noqa: BLE001
        detail = getattr(getattr(e, "response", None), "text", "")[:500]
        print(f"✗ 영상 실패: {e} {detail}")
        log("video", ok=False, error=str(e), detail=detail)


def main() -> None:
    ap = argparse.ArgumentParser(description="MiniMax 실전 스모크 테스트")
    ap.add_argument("--only", choices=["auth", "voice", "image", "video"])
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MINIMAX_API_KEY", "proxy")  # Network secrets를 쓰면 프록시가 실제 키로 바꿔 넣는다
    if not check_auth() or a.only == "auth":
        return
    first = None
    if a.only in (None, "voice"):
        voice(a.yes)
    if a.only in (None, "image"):
        first = image(a.yes)
    if a.only in (None, "video"):
        video(a.yes, first if a.only is None else None)
    print(f"\n기록: {OUT / 'log.json'}")


if __name__ == "__main__":
    main()
