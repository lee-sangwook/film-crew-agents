"""배급 패키지: 플랫폼별 마스터(16:9·9:16·1:1), 엔딩 고지 카드, 썸네일, 제목·설명·태그, 자막 파일, 체크섬.

  python deliver.py output/내작품
  → media/deliver/<플랫폼>/ 에 영상·썸네일·자막·메타데이터, 14_배급패키지.md

자막은 각 화면비에 맞게 다시 입힌다(16:9 자막을 잘라 쓰지 않음). AI 생성 고지는 qc.py compliance 결과(disclosure.json)를 쓴다.
업로드는 각 플랫폼에서 직접 합니다 (AI·합성 콘텐츠 표기 설정을 켜는 것 포함).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import media
import qc

ED = {"width": 1280, "height": 720, "fps": 24, "font": "Noto Sans KR", "font_size": 22, **media.CONFIG.get("edit", {})}
DV = {"formats": ["youtube_16x9", "shorts_9x16", "feed_1x1"], "vertical_mode": "blur_pad", "end_card": True,
      "end_card_sec": 3, "fontfile": "", "subtitle_langs": ["en", "ja", "zh"], **media.CONFIG.get("deliver", {})}
LANG_NAME = {"en": "English", "ja": "日本語", "zh": "简体中文", "es": "Español", "vi": "Tiếng Việt", "th": "ไทย", "id": "Bahasa Indonesia"}
FORMATS = {
    "youtube_16x9": (1920, 1080, ["YouTube"]),
    "shorts_9x16": (1080, 1920, ["YouTube Shorts", "Instagram Reels", "TikTok"]),
    "feed_1x1": (1080, 1080, ["Instagram 피드", "Facebook"]),
}


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-800:])


def _fontfile() -> str:
    """한글 글리프가 있는 폰트 파일. 설정(deliver.fontfile) → 이름이 맞는 한글 폰트 → 아무 한글 폰트 순."""
    if DV.get("fontfile") and Path(DV["fontfile"]).exists():
        return DV["fontfile"]
    r = subprocess.run(["fc-list", ":lang=ko", "file", "family"], capture_output=True, text=True)
    fonts = [ln.split(":")[0].strip() for ln in r.stdout.splitlines() if ln.strip()]
    named = [ln.split(":")[0].strip() for ln in r.stdout.splitlines() if ED["font"].lower() in ln.lower()]
    for f in named + sorted(fonts, key=lambda x: ("unifont" in x.lower(), x)):
        if Path(f).exists():
            return f
    return ""


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’").replace("%", "\\%")


def end_card(out: Path, title: str, disclosure: str, w: int, h: int) -> Path:
    fps = ED["fps"]
    dst = out / "media" / "deliver" / f"_endcard_{w}x{h}.mp4"
    ff = _fontfile()
    font = f":fontfile='{ff}'" if ff else ""
    big, small = int(h * 0.05 if w >= h else w * 0.06), int(h * 0.025 if w >= h else w * 0.032)
    vf = (f"drawtext=text='{_esc(title)}'{font}:fontcolor=white:fontsize={big}:x=(w-tw)/2:y=h*0.42,"
          f"drawtext=text='{_esc(disclosure[:60])}'{font}:fontcolor=0xBBBBBB:fontsize={small}:x=(w-tw)/2:y=h*0.55")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r={fps}:d={DV['end_card_sec']}",
          "-f", "lavfi", "-t", str(DV["end_card_sec"]), "-i", "anullsrc=r=48000:cl=stereo",
          "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(dst)])
    return dst


def render_format(out: Path, key: str, title: str, disclosure: str) -> Path:
    w, h, _ = FORMATS[key]
    m = out / "media"
    src = m / "master_nosub.mp4" if (m / "master_nosub.mp4").exists() else m / "rough_cut.mp4"
    d = m / "deliver" / key
    d.mkdir(parents=True, exist_ok=True)
    if w / h > 1.5:
        fit = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    elif DV["vertical_mode"] == "crop":
        fit = f"scale=-2:{h},crop={w}:{h},setsar=1"
    else:  # 원본 화면을 자르지 않고, 흐린 확대본을 배경으로 깐다
        fit = (f"split=2[bg][fg];[bg]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=20:2[bg2];"
               f"[fg]scale={w}:-2[fg2];[bg2][fg2]overlay=(W-w)/2:(H-h)/2,setsar=1")
    srt = m / "subtitles.srt"
    vf = fit
    if srt.exists() and srt.stat().st_size > 0:
        fs = int(ED["font_size"] * (1.0 if w > h else 1.25))
        mv = 40 if w > h else int(h * 0.12 / (h / 288))  # 세로형은 화면 아래 UI를 피해 더 위로
        style = f"FontName={ED['font']},FontSize={fs},Outline=2,Shadow=0,BorderStyle=1,MarginV={mv}"
        vf += f",subtitles='{srt.as_posix()}':charenc=UTF-8:force_style='{style}'"
    body = d / "_body.mp4"
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]", "-map", "0:a",
          "-r", str(ED["fps"]), "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(body)])
    final = d / f"{out.name}_{key}.mp4"
    if DV["end_card"]:
        card = end_card(out, title, disclosure, w, h)
        _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(body), "-i", str(card), "-filter_complex",
              "[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]",
              "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", str(final)])
        body.unlink()
    else:
        body.rename(final)
    if srt.exists():
        shutil.copy(srt, d / f"{out.name}.ko.srt")
    return final


PACK_SCHEMA = {
    "type": "object",
    "properties": {
        "thumbnail_frames": {"type": "array", "items": {"type": "string"}, "description": "썸네일로 쓸 프레임 이름 1~3개 (좋은 순)"},
        "thumbnail_text": {"type": "string", "description": "썸네일에 올릴 한국어 문구 (12자 이내)"},
        "title_ko": {"type": "string", "description": "유튜브 제목 (60자 이내, 후킹)"},
        "title_en": {"type": "string"},
        "description_ko": {"type": "string", "description": "설명란 (로그라인 + 크레딧 + AI 생성 고지 포함)"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "short_caption_ko": {"type": "string", "description": "쇼츠·릴스·틱톡 캡션 (2줄 이내)"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["thumbnail_frames", "thumbnail_text", "title_ko", "title_en", "description_ko", "tags",
                 "short_caption_ko", "hashtags"],
    "additionalProperties": False,
}


def thumb_candidates(out: Path) -> list[tuple[str, Path]]:
    """썸네일 후보 프레임 (핵심 컷 위주, 컷마다 2장)."""
    import csv
    m = out / "media"
    with (m / "편집표.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    pick = [r for r in rows if r["등급"] == "key"] or rows
    times = []
    for r in pick[:12]:
        mm, ss = r["시작"].split(":")
        st, d = int(mm) * 60 + float(ss), float(r["길이(초)"])
        times += [(f"{r['shot_id']}_a", st + d * 0.35), (f"{r['shot_id']}_b", st + d * 0.7)]
    src = m / "master_nosub.mp4" if (m / "master_nosub.mp4").exists() else m / "rough_cut.mp4"
    return qc._frames_at(src, times, m / "deliver" / "_thumb_candidates")


def final_frames(out: Path) -> list[tuple[str, Path]]:
    """최종 컷 검수용: 컷별 시작·끝 프레임."""
    import csv
    m = out / "media"
    video = m / "master.mp4" if (m / "master.mp4").exists() else m / "rough_cut.mp4"
    with (m / "편집표.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    times = []
    for r in rows:
        mm, ss = r["시작"].split(":")
        st, d = int(mm) * 60 + float(ss), float(r["길이(초)"])
        times += [(f"{r['shot_id']}_in", st + 0.15), (f"{r['shot_id']}_out", st + d - 0.2)]
    return qc._frames_at(video, times, m / "final_frames")


def package_meta(out: Path, disclosure: dict) -> dict:
    """썸네일 프레임·제목·설명·태그. 세션(구독) 모드에서는 Claude가 쓴 metadata_draft.json을, 아니면 API로 만든다."""
    import csv
    import os
    m = out / "media"
    import llm
    draft = m / "deliver" / "metadata_draft.json"
    if draft.exists() or (os.environ.get("FILMCREW_SESSION") and llm.route("metadata", "deliver", "pd", out) != "minimax"):
        if not draft.exists():
            raise llm.NeedsClaude("metadata")
        data = json.loads(draft.read_text(encoding="utf-8"))
        data["_frames"] = {p.stem: str(p) for p in sorted((m / "deliver" / "_thumb_candidates").glob("*.jpg"))}
        return data
    sl = json.loads((out / "06_샷리스트.json").read_text(encoding="utf-8"))
    with (m / "편집표.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    pick = [r for r in rows if r["등급"] == "key"] or rows
    times = []
    for r in pick[:12]:
        mm, ss = r["시작"].split(":")
        st, d = int(mm) * 60 + float(ss), float(r["길이(초)"])
        times += [(f"{r['shot_id']}_a", st + d * 0.35), (f"{r['shot_id']}_b", st + d * 0.7)]
    src = m / "master_nosub.mp4" if (m / "master_nosub.mp4").exists() else m / "rough_cut.mp4"
    frames = qc._frames_at(src, times, m / "deliver" / "_thumb_candidates")
    plan = (out / "05_최종기획안.md").read_text(encoding="utf-8")[:12000] if (out / "05_최종기획안.md").exists() else ""
    content = [{"type": "text", "text": (
        "당신은 이 작품의 PD로서 배급 패키지를 만듭니다. 최종 기획안과 후보 프레임을 보고, 클릭을 부르지만 내용을 속이지 않는 "
        "썸네일 프레임과 문구, 제목, 설명, 태그, 숏폼 캡션을 쓰세요. 설명란에는 아래 AI 생성 고지를 반드시 포함합니다.\n\n"
        f"AI 생성 고지: {disclosure.get('disclosure_ko', 'AI 생성 영상입니다.')}\n\n## 최종 기획안\n{plan}\n\n"
        f"## 샷 요약\n" + "\n".join(f"{s['shot_id']}: {s['summary']} ({s.get('emotion', '')})" for s in sl["shots"][:60]))}]
    for label, p in frames:
        content += [{"type": "text", "text": label}, media._image_block(p)]
    data = llm.structured(content, PACK_SCHEMA, "metadata", out, "deliver", role="pd") or {}
    if data:
        draft.write_text(json.dumps({k: v for k, v in data.items() if not k.startswith("_")}, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    data["_frames"] = {label: str(p) for label, p in frames}
    return data


LOCALIZE_SCHEMA = {
    "type": "object",
    "properties": {
        "lines": {"type": "array", "items": {"type": "string"}, "description": "자막 줄 번역 (입력과 같은 개수·순서)"},
        "title": {"type": "string"}, "description": {"type": "string"}, "short_caption": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["lines", "title", "description", "short_caption", "hashtags"],
}


def localize(out: Path, meta: dict, langs: list[str] | None = None) -> list[Path]:
    """해외 배급용: 자막(.srt)과 제목·설명·캡션·해시태그를 언어별로 번역 (PD 배분: MiniMax). 타이밍은 원본 그대로."""
    import llm
    langs = DV.get("subtitle_langs", []) if langs is None else langs
    srt = out / "media" / "subtitles.srt"
    if not langs or not srt.exists():
        return []
    blocks = [b for b in srt.read_text(encoding="utf-8").strip().split("\n\n") if b.strip()]
    heads = [b.split("\n")[:2] for b in blocks]
    texts = [" / ".join(b.split("\n")[2:]) for b in blocks]
    dd = out / "media" / "deliver"
    made, loc = [], {}
    for lg in langs:
        dst = dd / f"{out.name}.{lg}.srt"
        if dst.exists() and dst.stat().st_mtime >= srt.stat().st_mtime:
            made.append(dst)
            continue
        prompt = (f"한국어 숏폼 드라마의 자막과 배급 문구를 {LANG_NAME.get(lg, lg)}로 옮기세요. 직역보다 그 언어권 시청자에게 "
                  "자연스러운 구어체로, 자막 한 줄은 짧게(화면에서 2초 안에 읽히게). 고유명사는 일관되게. "
                  "lines는 입력 자막과 같은 개수·순서. 설명(description)에는 AI 생성 고지를 그 언어로 꼭 포함.\n\n"
                  f"## 제목\n{meta.get('title_ko', '')}\n## 설명\n{meta.get('description_ko', '')}\n"
                  f"## 숏폼 캡션\n{meta.get('short_caption_ko', '')}\n## 해시태그\n{' '.join(meta.get('hashtags', []))}\n\n"
                  "## 자막 (번호: 내용)\n" + "\n".join(f"{i + 1}: {t}" for i, t in enumerate(texts)))
        try:
            d = llm.structured(prompt, LOCALIZE_SCHEMA, "translate", out, "deliver", max_tokens=12000)
        except llm.NeedsClaude:
            print(f"  {lg} 번역: MiniMax를 쓸 수 없고 Claude API 키도 없어 건너뜀")
            continue
        if not d or len(d["lines"]) != len(texts):
            print(f"  {lg} 번역: 줄 수가 맞지 않아 건너뜀")
            continue
        dst.write_text("\n\n".join("\n".join(h + [t.replace(" / ", "\n")]) for h, t in zip(heads, d["lines"])) + "\n",
                       encoding="utf-8")
        loc[lg] = {k: d[k] for k in ("title", "description", "short_caption", "hashtags")}
        made.append(dst)
        print(f"  자막·문구 번역: {lg} ({d.get('_by')})")
    if loc:
        p = dd / "localized_metadata.json"
        prev = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        p.write_text(json.dumps({**prev, **loc}, ensure_ascii=False, indent=2), encoding="utf-8")
    return made


def thumbnail(out: Path, frame: Path, text: str, w: int, h: int, name: str) -> Path:
    dst = out / "media" / "deliver" / name
    ff = _fontfile()
    font = f":fontfile='{ff}'" if ff else ""
    size = int(min(w, h) * 0.11)
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
          f"drawtext=text='{_esc(text)}'{font}:fontsize={size}:fontcolor=white:borderw={max(3, size // 12)}:"
          f"bordercolor=black:x=(w-tw)/2:y=h*{0.78 if w > h else 0.70}")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(frame), "-vf", vf, "-frames:v", "1", "-q:v", "2", str(dst)])
    return dst


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dme_stems(out: Path) -> dict[str, Path]:
    """v0.4.0 음향 감독: 사운드 스템을 방송·배급 관례대로 대사(D)·음악(M)·효과(E = 배경음 + 효과음) 세 개로 묶는다."""
    src = out / "media" / "sound" / "stems"
    dst = out / "media" / "deliver" / "stems"
    if not (src / "dialogue.wav").exists():
        return {}
    dst.mkdir(parents=True, exist_ok=True)
    res = {}
    shutil.copy2(src / "dialogue.wav", dst / "D_dialogue.wav")
    res["D 대사"] = dst / "D_dialogue.wav"
    if (src / "music.wav").exists():
        shutil.copy2(src / "music.wav", dst / "M_music.wav")
        res["M 음악"] = dst / "M_music.wav"
    fx = [p for p in (src / "ambience.wav", src / "sfx.wav") if p.exists()]
    if len(fx) == 1:
        shutil.copy2(fx[0], dst / "E_effects.wav")
    elif fx:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *sum((["-i", str(p)] for p in fx), []),
                        "-filter_complex", f"amix=inputs={len(fx)}:normalize=0:duration=longest", str(dst / "E_effects.wav")], check=False)
    if (dst / "E_effects.wav").exists():
        res["E 효과(배경음+효과음)"] = dst / "E_effects.wav"
    return res


def deliver(out: Path) -> Path:
    m = out / "media"
    dd = m / "deliver"
    dd.mkdir(parents=True, exist_ok=True)
    disc_p = dd / "disclosure.json"
    disclosure = json.loads(disc_p.read_text(encoding="utf-8")) if disc_p.exists() else {
        "disclosure_ko": "이 영상은 AI로 생성한 장면을 포함합니다.", "disclosure_en": "This video contains AI-generated scenes.",
        "platform_labels": [], "rating_note": ""}
    if not disc_p.exists():
        print("  ※ 컴플라이언스 점검(qc.py compliance)을 하지 않아 기본 AI 고지 문구를 씁니다.")
    meta = package_meta(out, disclosure)
    title = meta.get("title_ko") or out.name
    outputs = {}
    for key in DV["formats"]:
        print(f"  렌더링: {key}")
        outputs[key] = render_format(out, key, title, disclosure["disclosure_ko"])
    thumbs = []
    frames = meta.get("_frames", {})
    for i, label in enumerate((meta.get("thumbnail_frames") or list(frames))[:3], 1):
        if label in frames:
            thumbs.append(thumbnail(out, Path(frames[label]), meta.get("thumbnail_text", ""), 1280, 720, f"thumbnail_{i}_16x9.jpg"))
            if i == 1:
                thumbs.append(thumbnail(out, Path(frames[label]), meta.get("thumbnail_text", ""), 1080, 1920, "thumbnail_1_9x16.jpg"))
    subs = localize(out, meta)
    stems = dme_stems(out)
    meta_out = {k: v for k, v in meta.items() if not k.startswith("_")}
    meta_out["disclosure"] = disclosure
    (dd / "metadata.json").write_text(json.dumps(meta_out, ensure_ascii=False, indent=2), encoding="utf-8")
    files = [p for p in dd.rglob("*") if p.is_file() and not p.name.startswith("_") and "_thumb_candidates" not in p.parts]
    (dd / "checksums.sha256").write_text("".join(f"{_sha256(p)}  {p.relative_to(dd)}\n" for p in files if p.name != "checksums.sha256"),
                                         encoding="utf-8")
    lines = ["# 배급 패키지", "", f"폴더: `media/deliver/`", "", "## 영상", "| 형식 | 플랫폼 | 파일 |", "|---|---|---|"]
    for key, p in outputs.items():
        lines.append(f"| {key} | {', '.join(FORMATS[key][2])} | `{p.relative_to(out)}` |")
    if stems:
        lines += ["", "## 사운드 스템 (D/M/E — 재더빙·현지화·재믹스용, 길이·시작점 동일)",
                  *[f"- {k}: `{p.relative_to(out)}`" for k, p in stems.items()]]
    lines += ["", "## 썸네일", *[f"- `{t.relative_to(out)}`" for t in thumbs], "",
              "## 메타데이터", f"- 제목: {meta.get('title_ko', '')}", f"- Title: {meta.get('title_en', '')}",
              f"- 태그: {', '.join(meta.get('tags', []))}", f"- 숏폼 캡션: {meta.get('short_caption_ko', '')}",
              f"- 해시태그: {' '.join(meta.get('hashtags', []))}", "", "### 설명란", meta.get("description_ko", ""), "",
              "## 업로드 체크리스트",
              "- [ ] 플랫폼의 AI·합성 콘텐츠 표기 설정 켜기: " + ("; ".join(f"{p['platform']}: {p['setting']}" for p in
                                                             disclosure.get("platform_labels", [])) or "각 플랫폼 정책 확인"),
              "- [ ] 자막 파일(.ko.srt) 업로드 (화면 자막이 있어도 검색·접근성을 위해 권장)",
              *([f"- [ ] 다국어 자막 업로드: {', '.join(p.name for p in subs)} · 언어별 제목·설명: "
                 "`media/deliver/localized_metadata.json`"] if subs else []),
              "- [ ] `11_기술QC.md`, `12_컴플라이언스.md`가 통과 상태인지 확인",
              "- [ ] 음악을 외부 서비스로 만들었다면 그 서비스의 상업적 이용 조건 확인",
              f"- [ ] 연령 적합성: {disclosure.get('rating_note', '')}"]
    (out / "14_배급패키지.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"배급 패키지: {dd} · {out / '14_배급패키지.md'}")
    return dd


def main() -> None:
    ap = argparse.ArgumentParser(description="배급 패키지")
    ap.add_argument("out_dir")
    ap.add_argument("--frames", action="store_true", help="최종 컷 검수용 프레임만 추출 (media/final_frames)")
    ap.add_argument("--candidates", action="store_true", help="썸네일 후보 프레임만 추출")
    a = ap.parse_args()
    out = Path(a.out_dir)
    if a.frames:
        print("\n".join(str(p) for _, p in final_frames(out)))
    elif a.candidates:
        print("\n".join(str(p) for _, p in thumb_candidates(out)))
    else:
        deliver(out)


if __name__ == "__main__":
    main()
