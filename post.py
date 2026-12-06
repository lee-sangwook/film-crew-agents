"""포스트프로덕션: 사운드 믹스(대사·효과음·음악 + 더킹), 색 보정(LUT), 자막 입히기, 음량 정규화, 편집 프로그램용 EDL.

  python post.py master output/내작품      # media/rough_cut.mp4 → media/master.mp4 (+ master_nosub.mp4)
  python post.py edl    output/내작품      # media/편집표.edl (DaVinci·Premiere에서 불러오기)

소리 소스
- 대사: 러프컷에 이미 들어 있음 (media/voice/)
- 효과음·앰비언스: media/sfx/<shot_id>.mp3  (media.py generate --what sfx, 또는 import --what sfx)
- 음악: media/music/scene_<씬번호>.mp3 (해당 씬 시작부터) 또는 media/music/main.mp3 (전체 깔기)
        Suno 등 웹에서 만든 뒤 import --what music. 대사가 나오면 자동으로 음악을 낮춘다(사이드체인 더킹).
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
from pathlib import Path

import media

ED = {"width": 1280, "height": 720, "fps": 24, "loudness_lufs": -14, "true_peak_db": -1.5,
      "sfx_gain_db": -10, "music_gain_db": -16, "burn_subtitles": True, "font": "Noto Sans KR",
      "font_size": 22, "lut": "", "grain": 0, "genre_look": 0.5, **media.CONFIG.get("edit", {})}


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-800:])


def _edit_rows(out: Path) -> list[dict]:
    p = out / "media" / "편집표.csv"
    if not p.exists():
        raise SystemExit("편집표가 없습니다. 먼저 러프컷(assemble)을 만드세요.")
    with p.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        mm, ss = r["시작"].split(":")
        r["start"] = int(mm) * 60 + float(ss)
        r["dur"] = float(r["길이(초)"])
        r["in"] = float(r.get("소스 in") or 0)
        r["transition"] = r.get("전환") or "cut"
        r["transition_sec"] = float(r.get("전환 길이") or 0)
    return rows


def onscreen_text_srt(out: Path) -> Path | None:
    """샷 리스트 onscreen_text를 편집표의 컷 시간에 맞춘 SRT로 (없으면 None). 정확한 위치 합성은 EDL로 편집 프로그램에서."""
    sl_p = out / "06_샷리스트.json"
    if not sl_p.exists():
        return None
    texts = {s["shot_id"]: (s.get("onscreen_text") or "").strip() for s in json.loads(sl_p.read_text(encoding="utf-8"))["shots"]}
    cues = [(r["start"] + 0.2, r["start"] + r["dur"] - 0.2, texts[r["shot_id"]], "")
            for r in _edit_rows(out) if texts.get(r["shot_id"]) and r["dur"] > 0.6]
    if not cues:
        return None
    p = out / "media" / "onscreen_text.srt"
    media.write_srt(p, cues)
    return p


def total_seconds(rows: list[dict]) -> float:
    """타임라인 전체 길이 (디졸브로 겹치는 구간이 있어 길이 합이 아니라 마지막 컷의 끝)."""
    return max((r["start"] + r["dur"] for r in rows), default=0.0)


def sound_mix(out: Path) -> Path | None:
    """사운드 플랜(06_사운드플랜.json)이 있으면 sound.py의 스템 믹스를, 없으면 컷별 효과음·음악 파일로 간단 믹스를 만든다."""
    if (out / "06_사운드플랜.json").exists():
        import sound
        return sound.mix(out)
    m = out / "media"
    rough = m / "rough_cut.mp4"
    rows = _edit_rows(out)
    total = total_seconds(rows)
    inputs, sfx_labels, music_labels, filters = ["-i", str(rough)], [], [], []
    idx = 1
    for r in rows:  # 효과음: 컷 시작 지점에 배치, 컷 길이로 자름
        f = media._find_any(m / "sfx", r["shot_id"])
        if f:
            inputs += ["-i", str(f)]
            ms = int(r["start"] * 1000)
            filters.append(f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,atrim=duration={r['dur']},"
                           f"volume={ED['sfx_gain_db']}dB,adelay={ms}|{ms}[s{idx}]")
            sfx_labels.append(f"[s{idx}]")
            idx += 1
    music = []
    scene_start = {}
    for r in rows:
        scene_start.setdefault(r["씬"], r["start"])
    for sc, st in scene_start.items():
        f = media._find_any(m / "music", f"scene_{sc}")
        if f:
            music.append((f, st))
    main = media._find_any(m / "music", "main")
    if main and not music:
        music.append((main, 0.0))
    for f, st in music:
        inputs += ["-stream_loop", "-1", "-i", str(f)] if f == main else ["-i", str(f)]
        ms = int(st * 1000)
        filters.append(f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume={ED['music_gain_db']}dB,"
                       f"adelay={ms}|{ms}[m{idx}]")
        music_labels.append(f"[m{idx}]")
        idx += 1
    if not sfx_labels and not music_labels:
        return None
    filters.insert(0, "[0:a]aresample=44100,aformat=channel_layouts=stereo" +
                   (",asplit=2[dlg][key]" if music_labels else "[dlg]"))
    chain = []
    if music_labels:
        chain.append(f"{''.join(music_labels)}amix=inputs={len(music_labels)}:normalize=0,atrim=duration={total}[mus]")
        chain.append("[mus][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked]")
    final = ["[dlg]"] + sfx_labels + (["[ducked]"] if music_labels else [])
    chain.append(f"{''.join(final)}amix=inputs={len(final)}:normalize=0:duration=first[mix]")
    mix = m / "mix.wav"
    _run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(filters + chain),
          "-map", "[mix]", "-t", str(total), "-ar", "44100", str(mix)])
    return mix


def _loudnorm(src: Path) -> str:
    """2패스 음량 정규화: 먼저 측정하고, 측정값으로 선형 보정한다 (짧은 숏폼에서도 목표 음량에 정확히 맞춤)."""
    I, TP = ED["loudness_lufs"], ED["true_peak_db"]
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(src), "-vn", "-af",
                          f"loudnorm=I={I}:TP={TP}:LRA=11:print_format=json", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    try:
        js = json.loads(log[log.rfind("{"):log.rfind("}") + 1])
        return (f"loudnorm=I={I}:TP={TP}:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:"
                f"measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:"
                f"linear=true,aresample=192000,alimiter=limit={10 ** ((TP - 1.5) / 20):.3f}:level=false,aresample=48000")
    # 4배 오버샘플링한 뒤 리미터를 목표보다 1.5dB 낮게 걸어 AAC 인코딩 후 트루 피크가 넘지 않게 한다
    except Exception:
        return f"loudnorm=I={I}:TP={TP}:LRA=11"


def master(out: Path) -> Path:
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg가 필요합니다.")
    m = out / "media"
    rough = m / "rough_cut.mp4"
    if not rough.exists():
        raise SystemExit("러프컷이 없습니다. 먼저 assemble을 실행하세요.")
    mix = sound_mix(out)
    vf = []
    import cine  # v0.4.1 룩 바이블의 마스터 LUT 코드에 맞는 .cube가 있으면 씬 전체에 하나만 (EDT-04)
    lut = ED["lut"] if ED.get("lut") and Path(ED["lut"]).exists() else cine.lut_file(out)
    if lut:  # 작품 전체 룩 (컷 간 색 맞춤은 grade.py가 러프컷 단계에서)
        vf.append(f"lut3d=file='{Path(lut).as_posix()}'")
    import genres  # v0.3.1 장르 룩: 주 장르의 채도·대비·밝기·따뜻함을 아주 약하게 (edit.genre_look 0 = 끔, 1 = 표 값 그대로)
    gl = "" if lut else genres.look_filter(genres.look(out), float(ED.get("genre_look", 0) or 0))
    if gl:
        vf.append(gl)
    ot = onscreen_text_srt(out)
    if ot:  # v0.4.0 화면 속 글자(간판·문자·편지)는 생성하지 않고 화면 위쪽에 합성 — 자막이 아니라 그림의 일부라 자막 없는 버전에도 들어간다
        style = (f"FontName={ED['font']},FontSize={int(ED['font_size'] * 0.9)},PrimaryColour=&H00FFFFFF,BackColour=&H80000000,"
                 "BorderStyle=3,Outline=6,Shadow=0,Alignment=6,MarginV=24")
        vf.append(f"subtitles='{ot.as_posix()}':charenc=UTF-8:force_style='{style}'")
    if ED.get("grain"):  # 필름 그레인: 생성 모델마다 다른 매끈함·질감을 하나로 묶는다 (권장 4~8)
        vf.append(f"noise=alls={int(ED['grain'])}:allf=t")
    norm = _loudnorm(mix or rough)
    try:  # 편집안의 마지막 페이드 아웃에 맞춰 소리도 함께 줄인다
        import edit
        end_fade = float(json.loads(edit.plan_path(out).read_text(encoding="utf-8")).get("end_fade_sec", 0)) \
            if edit.plan_path(out).exists() else 0.0
    except Exception:
        end_fade = 0.0
    if end_fade > 0:
        total = media._duration(rough) or 0
        if total > end_fade:
            norm += f",afade=t=out:st={total - end_fade:.3f}:d={end_fade:.3f}"
    base = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(rough)] + (["-i", str(mix)] if mix else [])
    amap = "1:a" if mix else "0:a"
    # 1) 자막 없는 마스터 (플랫폼에 자막 파일을 따로 올릴 때)
    nosub = m / "master_nosub.mp4"
    _run(base + (["-vf", ",".join(vf)] if vf else []) + ["-map", "0:v", "-map", amap, "-af", norm,
         "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(nosub)])
    final = m / "master.mp4"
    srt = m / "subtitles.srt"
    if ED.get("burn_subtitles") and srt.exists() and srt.stat().st_size > 0:
        style = (f"FontName={ED['font']},FontSize={ED['font_size']},PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
                 f"BorderStyle=1,Outline=2,Shadow=0,MarginV=36")
        sub = f"subtitles='{srt.as_posix()}':charenc=UTF-8:force_style='{style}'"
        _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(nosub), "-vf", sub, "-c:v", "libx264", "-crf", "18",
              "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "copy", str(final)])
    else:
        shutil.copy(nosub, final)
    print(f"마스터: {final} (자막 {'입힘' if final.stat().st_size != nosub.stat().st_size else '없음'}) · "
          f"자막 없는 버전: {nosub} · 음량 목표 {ED['loudness_lufs']} LUFS"
          + (" · 효과음·음악 믹스 포함" if mix else " · 효과음·음악 없음 (media/sfx, media/music)"))
    return final


def edl(out: Path) -> Path:
    """CMX3600 EDL. 편집 프로그램에서 media/ 폴더를 소스로 연결하면 컷 순서대로 배치된다."""
    rows = _edit_rows(out)
    fps = ED["fps"]

    def tc(sec: float) -> str:
        f = int(round(sec * fps))
        return f"{f // (3600 * fps):02d}:{f // (60 * fps) % 60:02d}:{f // fps % 60:02d}:{f % fps:02d}"

    lines = ["TITLE: " + out.name, "FCM: NON-DROP FRAME", ""]
    prev = None
    for i, r in enumerate(rows, 1):
        src = Path(r["소스"]).name
        reel = r["shot_id"].replace("-", "")[:8].ljust(8)
        start = 3600 + r["start"]  # 01:00:00:00부터
        s_in, s_out = r["in"], r["in"] + r["dur"]  # 편집안의 쓸 구간
        if r["transition"] == "dissolve" and prev:  # CMX3600 디졸브: 앞 컷 꼬리 0길이 + 다음 컷 D 이벤트
            f = int(round(r["transition_sec"] * fps))
            lines += [f"{i:03d}  {prev['reel']} V     C        {tc(prev['out'])} {tc(prev['out'])} {tc(start)} {tc(start)}",
                      f"{i:03d}  {reel} V     D    {f:03d} {tc(s_in)} {tc(s_out)} {tc(start)} {tc(start + r['dur'])}"]
        else:
            lines.append(f"{i:03d}  {reel} V     C        {tc(s_in)} {tc(s_out)} {tc(start)} {tc(start + r['dur'])}")
        lines += [f"* FROM CLIP NAME: {src}", f"* COMMENT: {r['shot_id']} 씬{r['씬']} {r['등급']}"
                  + (f" {r['transition']} {r['transition_sec']}s" if r["transition"] != "cut" else ""), ""]
        prev = {"reel": reel, "out": s_out}
    p = out / "media" / "편집표.edl"
    p.write_text("\n".join(lines), encoding="utf-8")
    print(f"EDL: {p}")
    return p


def main() -> None:
    ap = argparse.ArgumentParser(description="포스트프로덕션")
    ap.add_argument("command", choices=["master", "edl", "mix"])
    ap.add_argument("out_dir")
    a = ap.parse_args()
    out = Path(a.out_dir)
    {"master": master, "edl": edl, "mix": sound_mix}[a.command](out)


if __name__ == "__main__":
    main()
