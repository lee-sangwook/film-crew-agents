"""검수 게이트 (v0.5.19): 시나리오 Google Docs 검수 → 확정 → 화별 3×3 스토리보드(9컷) 확인 → 제작.

1화 샘플에서 영상 품질·대본 어색함을 제작 뒤에야 알게 된 문제(사용자 지적)로 생긴 단계.
크레딧을 쓰는 제작(기준 이미지·콘티·영상) 전에 사람이 두 번 확인한다.

  시나리오 (04_시나리오.md ↔ Google Docs)
  python review_gate.py scenario export  <폴더>                  검수본 만들기 → media/review/04_시나리오_검수본.md
      → 세션 Claude가 Google Drive create_file(textContent=검수본, contentMimeType="text/markdown")로 Google 문서를 만든다
  python review_gate.py scenario link    <폴더> <문서 id> [--url <주소>]
  python review_gate.py scenario pull    <폴더> <내려받은 파일>   사용자가 고친 문서를 04_시나리오.md에 반영 (원본은 media/review/backup/)
      → Drive download_file_content(fileId, exportMimeType="text/markdown")로 받은 내용을 파일로 저장해 넘긴다
  python review_gate.py scenario confirm <폴더>                  사용자가 "확정"한 뒤에만

  스토리보드 (화별 9컷, 3×3 한 장)
  python review_gate.py storyboard plan     <폴더> --episode N   9컷 초안 → media/storyboard/E0N_beats.json (감독이 다듬음)
  python review_gate.py storyboard requests <폴더> --episode N   Higgsfield 요청(nano_banana_3 9건) → media/storyboard/E0N_requests.json
      → 세션 Claude가 generate_image_batch로 만들고 media/storyboard/E0N_p1.png … p9.png로 저장
  python review_gate.py storyboard tile     <폴더> --episode N   3×3 한 장 → media/storyboard/E0N_storyboard.png (번호·한 줄 설명)
  python review_gate.py storyboard approve  <폴더> --episode N   사용자가 흐름을 확인한 뒤에만

  python review_gate.py status <폴더>                            현황과 다음 할 일 (pipeline.py가 제작 전에 같은 검사를 함)

상태는 작품 폴더의 00_검수.json. 시나리오가 확정 뒤 바뀌면(pull·직접 수정) 확정과 스토리보드 승인이 풀린다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

STATE = "00_검수.json"
SCRIPT = "04_시나리오.md"
PANELS = 9
CELL_W, CELL_H, CAPTION_H, GAP = 640, 360, 84, 12
NOTE = ("> 검수본입니다. 고칠 곳은 문서에서 바로 고치거나 댓글을 다세요. 장면 머리(## N-k 장소 · 시간)와 "
        "`# N화` 줄의 형식은 그대로 두면 다시 가져올 때 씬이 맞습니다. 끝나면 Claude에게 \"시나리오 확정\"이라고 알려 주세요.\n\n")


# ---------------------------------------------------------------- 상태
def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def load(out: Path) -> dict:
    p = out / STATE
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    d.setdefault("scenario", {})
    d.setdefault("storyboard", {})
    return d


def save(out: Path, d: dict) -> None:
    (out / STATE).write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def script_sha(out: Path) -> str:
    p = out / SCRIPT
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else ""


def ep_key(n: int) -> str:
    return f"E{int(n):02d}"


def scenario_confirmed(out: Path, d: dict | None = None) -> bool:
    sc = (d or load(out))["scenario"]
    return bool(sc.get("confirmed_at")) and sc.get("sha") == script_sha(out)


def storyboard_approved(out: Path, episode: int, d: dict | None = None) -> bool:
    sb = (d or load(out))["storyboard"].get(ep_key(episode), {})
    return bool(sb.get("approved_at")) and sb.get("script_sha") == script_sha(out)


def episodes(out: Path) -> list[int]:
    """제작 대상 화: 화 샘플 폴더면 그 화, 아니면 샷 리스트(없으면 시나리오)에 나오는 화."""
    pj = out / "project.json"
    if pj.exists():
        ep = json.loads(pj.read_text(encoding="utf-8")).get("episode")
        if ep:
            return [int(ep)]
    sl = out / "06_샷리스트.json"
    if sl.exists():
        eps = {int(str(s.get("scene", "")).split("-")[0]) for s in json.loads(sl.read_text(encoding="utf-8")).get("shots", [])
               if re.match(r"^\d+-", str(s.get("scene", "")))}
        if eps:
            return sorted(eps)
    return sorted(split_episodes(out))


def gate_problems(out: Path) -> list[str]:
    """제작(크레딧) 전에 남은 검수. 빈 목록이면 통과."""
    d = load(out)
    probs = []
    if not (out / SCRIPT).exists():
        return [f"{SCRIPT}가 없습니다 (4단계 시나리오 회의 먼저)."]
    if not scenario_confirmed(out, d):
        sc = d["scenario"]
        if sc.get("confirmed_at"):
            probs.append("시나리오가 확정 뒤 바뀌었습니다 — Google 문서 검수 후 다시 확정")
        elif sc.get("doc_id"):
            probs.append(f"시나리오 Google 문서 검수 중 ({sc.get('url') or sc['doc_id']}) — 사용자 확정 대기")
        else:
            probs.append("시나리오를 Google 문서로 올려 검수받지 않았습니다 (scenario export → Drive create_file → link)")
        return probs
    for ep in episodes(out):
        if not storyboard_approved(out, ep, d):
            sb = d["storyboard"].get(ep_key(ep), {})
            img = out / "media" / "storyboard" / f"{ep_key(ep)}_storyboard.png"
            state = ("확정 뒤 시나리오가 바뀌어 다시 확인 필요" if sb.get("approved_at") else
                     "사용자 확인 대기" if img.exists() else "3×3 스토리보드 미작성")
            probs.append(f"{ep}화 스토리보드: {state}")
    return probs


# ---------------------------------------------------------------- 시나리오 ↔ Google Docs
def scenario_export(out: Path) -> Path:
    src = out / SCRIPT
    if not src.exists():
        raise SystemExit(f"{src}가 없습니다.")
    dst = out / "media" / "review" / "04_시나리오_검수본.md"
    dst.parent.mkdir(parents=True, exist_ok=True)
    text = src.read_text(encoding="utf-8")
    lines = text.split("\n", 1)
    dst.write_text(lines[0] + "\n\n" + NOTE + (lines[1] if len(lines) > 1 else ""), encoding="utf-8")
    title = _title(out)
    d = load(out)
    d["scenario"].update({"exported_at": _now(), "export_sha": script_sha(out)})
    save(out, d)
    print(f"검수본: {dst}\nGoogle 문서 제목: \"{title} — 시나리오 검수본 {datetime.now():%Y-%m-%d}\"\n"
          "→ Drive create_file(title, textContent=검수본 전문, contentMimeType=\"text/markdown\") → "
          f"python review_gate.py scenario link {out} <문서 id> --url <주소>")
    return dst


def _title(out: Path) -> str:
    pj = out / "project.json"
    return json.loads(pj.read_text(encoding="utf-8")).get("title", out.name) if pj.exists() else out.name


def scenario_link(out: Path, doc_id: str, url: str | None) -> None:
    d = load(out)
    d["scenario"].update({"doc_id": doc_id, "url": url or f"https://docs.google.com/document/d/{doc_id}/edit",
                          "linked_at": _now()})
    save(out, d)
    print(f"연결: {d['scenario']['url']}")


def _clean_pulled(text: str) -> str:
    """Google 문서 → markdown 내보내기의 흔한 군더더기를 정리한다 (검수 안내문, 이스케이프, 끝 공백)."""
    text = text.replace("\r\n", "\n").lstrip("\ufeff")
    text = text.replace(NOTE.strip(), "").replace(NOTE.strip().replace("`", "\\`"), "")
    text = re.sub(r"\\([#*_\-~>`\[\]().!|])", r"\1", text)
    text = re.sub(r"^> 검수본입니다\..*$\n?", "", text, flags=re.M)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def scenario_pull(out: Path, src: Path) -> bool:
    """사용자가 고친 문서를 04_시나리오.md에 반영. 바뀌었으면 True (확정·스토리보드 승인이 풀림)."""
    new = _clean_pulled(src.read_text(encoding="utf-8"))
    cur_p = out / SCRIPT
    cur = cur_p.read_text(encoding="utf-8") if cur_p.exists() else ""
    old_eps, new_eps = set(split_episodes_text(cur)), set(split_episodes_text(new))
    if cur and old_eps and not new_eps:
        raise SystemExit("가져온 문서에서 '# N화' 머리를 찾지 못했습니다 — 내보내기 형식(text/markdown)을 확인하세요. 반영하지 않았습니다.")
    d = load(out)
    if re.sub(r"\s+", " ", new).strip() == re.sub(r"\s+", " ", cur).strip():
        d["scenario"]["pulled_at"] = _now()
        save(out, d)
        print("바뀐 곳 없음")
        return False
    bk = out / "media" / "review" / "backup"
    bk.mkdir(parents=True, exist_ok=True)
    if cur:
        shutil.copy2(cur_p, bk / f"{datetime.now():%Y%m%d_%H%M%S}_{SCRIPT}")
    cur_p.write_text(new, encoding="utf-8")
    norm = lambda s: re.sub(r"\s+", " ", s).strip()  # 빈 줄·공백 차이는 바뀐 것으로 보지 않는다
    a, b = split_episodes_text(cur), split_episodes_text(new)
    changed = sorted(e for e in new_eps | old_eps if norm(a.get(e, "")) != norm(b.get(e, "")))
    d["scenario"].update({"pulled_at": _now(), "changed_episodes": changed})
    save(out, d)
    log = out / "회의록.md"
    if log.exists():
        with log.open("a", encoding="utf-8") as f:
            f.write(f"\n**제작사(사용자) 코멘트**: Google 문서 시나리오 검수 반영 ({_now()}) — 바뀐 화: "
                    f"{', '.join(f'{e}화' for e in changed) or '없음'}. 원본 백업 media/review/backup/\n")
    print(f"반영: {cur_p} (바뀐 화: {', '.join(f'{e}화' for e in changed) or '머리 외'}) — 확정·스토리보드 승인은 다시 받아야 합니다")
    return True


def scenario_confirm(out: Path) -> None:
    if not (out / SCRIPT).exists():
        raise SystemExit(f"{SCRIPT}가 없습니다.")
    d = load(out)
    d["scenario"].update({"confirmed_at": _now(), "sha": script_sha(out)})
    save(out, d)
    print(f"시나리오 확정 ({d['scenario']['sha']}) — 다음: 화별 3×3 스토리보드 (storyboard plan)")


# ---------------------------------------------------------------- 스토리보드
def split_episodes_text(text: str) -> dict[int, str]:
    parts, cur, buf = {}, None, []
    for line in text.split("\n"):
        m = re.match(r"^#\s+(\d+)화", line)
        if m:
            if cur is not None:
                parts[cur] = "\n".join(buf)
            cur, buf = int(m.group(1)), [line]
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        parts[cur] = "\n".join(buf)
    return parts


def split_episodes(out: Path) -> dict[int, str]:
    p = out / SCRIPT
    return split_episodes_text(p.read_text(encoding="utf-8")) if p.exists() else {}


def _scenes(ep_text: str) -> list[dict]:
    scenes = []
    for block in re.split(r"(?m)^(?=##\s+\d+-\d+)", ep_text):
        m = re.match(r"##\s+(\d+-\d+)\s+(.*)", block)
        if not m:
            continue
        head = m.group(2).strip()
        t = re.search(r"([\d.]+)\s*~\s*([\d.]+)\s*초", head)
        dur = float(t.group(2)) - float(t.group(1)) if t else 10.0
        rows = block.split("\n")[1:]
        body = [ln.strip()[2:].strip() for ln in rows if ln.strip().startswith(("- ", "* "))]  # 컷(행동) 줄
        if not body:  # 컷 줄이 없는 형식이면 메타 줄([톤…]·└·표·인용)을 뺀 지문
            body = [ln.strip() for ln in rows if ln.strip() and not ln.lstrip().startswith((">", "|", "#", "[", "└", "　└"))]
        scenes.append({"scene": m.group(1), "heading": head.split("·")[0].strip(), "dur": max(dur, 1.0), "lines": body})
    return scenes


CLIP_RE = re.compile(r"^###\s+(\d+-\d+-[AB]\d+)\s*·\s*([AB])\s*·\s*([\d.]+)초\s*(?:·\s*(.*))?$")


def clip_panels(out: Path, episode: int) -> list[dict]:
    """v0.5.21 클립 단위 시나리오(### 1-3-B1 · B · 10초 …) → 클립마다 한 컷. '…와 같은 컷'은 건너뜀(재사용)."""
    text = split_episodes(out).get(episode) or ""
    scene_head = {}
    cur, heads = None, []
    for line in text.split("\n"):
        m = re.match(r"^##\s+(\d+-\d+)\s+(.*)$", line)
        if m:
            scene_head[m.group(1)] = re.sub(r"\s*·\s*[\d.]+~[\d.]+초.*$", "", m.group(2)).strip()
        m = CLIP_RE.match(line.strip())
        if m:
            cur = {"id": m.group(1), "kind": m.group(2), "dur": float(m.group(3)), "tag": (m.group(4) or "").strip(), "lines": []}
            heads.append(cur)
        elif cur is not None and line.strip() and not line.startswith(("## ", "# ", "---", "> ", "[톤")):
            cur["lines"].append(line.strip())
    panels = []
    for c in heads:
        body = " ".join(c["lines"])
        if re.search(r"[와과] 같은 컷", body):
            continue
        m = re.match(r"^〔([^〕]*)〕\s*", c["lines"][0]) if c["lines"] else None
        shot = m.group(1) if m else ""
        scene = c["id"].rsplit("-", 1)[0]
        beat = re.sub(r"\s+", " ", re.sub(r"^〔[^〕]*〕\s*", "", body))
        panels.append({"panel": len(panels) + 1, "scene": scene, "clip": c["id"], "kind": c["kind"], "dur": c["dur"],
                       "caption": f"{c['id']} {c['kind']} {c['dur']:g}초 {scene_head.get(scene, '')}"[:44],
                       "beat": beat[:220], "shot": shot, "characters": [], "location": "", "image_prompt": ""})
    return panels


def plan_beats(out: Path, episode: int, per_clip: bool = False) -> dict:
    """9컷 초안: 씬마다 최소 1컷, 남는 컷은 씬 길이 비율로. 감독이 beat·화면 설명을 다듬는다."""
    text = split_episodes(out).get(episode)
    if not text:
        raise SystemExit(f"{SCRIPT}에서 '# {episode}화'를 찾지 못했습니다.")
    scenes = _scenes(text)
    if not scenes:
        raise SystemExit(f"{episode}화에 '## {episode}-k' 씬 머리가 없습니다.")
    if per_clip:
        panels = clip_panels(out, episode)
        if not panels:
            raise SystemExit(f"{episode}화에 '### N-k-A1 · A · N초' 클립 머리가 없습니다.")
        data = {"episode": episode, "script_sha": script_sha(out), "_by": "draft", "per_clip": True,
                "note": "클립마다 한 컷. 감독이 shot·characters·location·image_prompt(영어)를 채운다.", "panels": panels}
        p = out / "media" / "storyboard" / f"{ep_key(episode)}_beats.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"클립 단위 {len(panels)}컷 초안(3×3 보드 {-(-len(panels) // PANELS)}장): {p}")
        return data
    n = [1] * len(scenes) if len(scenes) <= PANELS else [0] * len(scenes)
    if len(scenes) > PANELS:  # 씬이 9개보다 많으면 긴 씬 9개
        for i in sorted(range(len(scenes)), key=lambda i: -scenes[i]["dur"])[:PANELS]:
            n[i] = 1
    total = sum(s["dur"] for s in scenes)
    while sum(n) < PANELS:
        i = max(range(len(scenes)), key=lambda i: scenes[i]["dur"] / total - n[i] / PANELS)
        n[i] += 1
    panels = []
    for s, k in zip(scenes, n):
        for j in range(k):
            ln = s["lines"][min(len(s["lines"]) - 1, round(j * len(s["lines"]) / k))] if s["lines"] else ""
            m = re.match(r"^〔([^〕]*)〕\s*", ln)  # 〔클로즈업·하이 앵글〕 같은 화면 지시
            shot, beat = (m.group(1), ln[m.end():]) if m else ("", ln)
            beat = re.sub(r"\s*\([\d.]+초\)\s*$", "", re.sub(r"\s+", " ", beat))
            panels.append({"panel": len(panels) + 1, "scene": s["scene"], "caption": f"{s['scene']} {s['heading']}",
                           "beat": beat[:160], "shot": shot, "characters": [], "location": "", "image_prompt": ""})
    data = {"episode": episode, "script_sha": script_sha(out), "_by": "draft",
            "note": "감독이 beat(이 컷에서 일어나는 일)·shot(화면 크기·앵글)·characters·location·image_prompt(영어)를 채운다. "
                    "9컷이 이 화의 시작·전개·정점·끝을 순서대로 보여 줘야 한다.",
            "panels": panels}
    p = out / "media" / "storyboard" / f"{ep_key(episode)}_beats.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and json.loads(p.read_text(encoding="utf-8")).get("_by") not in (None, "draft"):
        print(f"이미 다듬은 9컷이 있어 덮어쓰지 않습니다: {p}")
        return json.loads(p.read_text(encoding="utf-8"))
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"9컷 초안: {p}")
    return data


def _refs(out: Path) -> dict[str, str]:
    """이름 → Higgsfield 참조 id (엘리먼트·기준 이미지)."""
    refs = {}
    for p in (out / "media" / "hf_elements.json", out / "media" / "images" / "hf_ids.json"):
        if p.exists():
            refs.update(json.loads(p.read_text(encoding="utf-8")))
    return refs


def build_requests(out: Path, episode: int) -> dict:
    p = out / "media" / "storyboard" / f"{ep_key(episode)}_beats.json"
    if not p.exists():
        raise SystemExit(f"{p}가 없습니다 — storyboard plan 먼저.")
    beats = json.loads(p.read_text(encoding="utf-8"))
    missing = [b["panel"] for b in beats["panels"] if not (b.get("image_prompt") or "").strip()]
    if missing:
        raise SystemExit(f"image_prompt가 빈 컷: {missing} — 감독이 9컷을 다듬은 뒤 다시 실행하세요.")
    sl_p = out / "06_샷리스트.json"
    sl = json.loads(sl_p.read_text(encoding="utf-8")) if sl_p.exists() else {}
    style = (sl.get("style_prompt") or "").strip()
    aspect = (sl.get("look_bible") or {}).get("aspect_ratio") or "16:9"
    refs = _refs(out)
    reqs, names = [], []
    for b in beats["panels"]:
        medias = []
        for nm in [*b.get("characters", []), b.get("location", "")]:
            rid = refs.get(nm) or refs.get(f"sheet_{nm}") or refs.get(f"loc_{nm}")
            if nm and rid and len(medias) < 4:
                medias.append({"role": "image_references", "value": rid})
        prompt = (f"Storyboard frame {b['panel']} of {len(beats['panels'])}, cinematic film still. {b['image_prompt'].strip()} "
                  f"{('Shot: ' + b['shot'] + '. ') if b.get('shot') else ''}{style}").strip()
        params = {"model": "nano_banana_3", "aspect_ratio": aspect, "resolution": "1k", "use_unlim": False, "prompt": prompt}
        if medias:
            params["medias"] = medias
        reqs.append({"index": b["panel"] - 1, "params": params})
        names.append(f"{ep_key(episode)}_p{b['panel']}")
    data = {"episode": episode, "names": names, "requests": reqs,
            "targets": [f"media/storyboard/{n}.png" for n in names]}
    q = out / "media" / "storyboard" / f"{ep_key(episode)}_requests.json"
    q.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"요청 {len(reqs)}건: {q} (nano_banana_3, 건당 약 0.75 크레딧 — 견적 후 generate_image_batch)")
    return data


def tile(out: Path, episode: int) -> Path:
    from PIL import Image, ImageDraw, ImageFont
    sd = out / "media" / "storyboard"
    beats = json.loads((sd / f"{ep_key(episode)}_beats.json").read_text(encoding="utf-8"))["panels"]
    missing = [b["panel"] for b in beats if not (sd / f"{ep_key(episode)}_p{b['panel']}.png").exists()]
    if missing:
        raise SystemExit(f"없는 컷 이미지: {missing} (media/storyboard/{ep_key(episode)}_pN.png)")
    font = _font(ImageFont, 22)
    small = _font(ImageFont, 18)
    W = 3 * CELL_W + 4 * GAP
    H = 3 * (CELL_H + CAPTION_H) + 4 * GAP + 56
    sheet = Image.new("RGB", (W, H), (18, 18, 20))
    dr = ImageDraw.Draw(sheet)
    allb = beats
    nb = -(-len(allb) // PANELS)
    dst = sd / f"{ep_key(episode)}_storyboard.png"
    for k in range(nb):
        _tile_board(out, episode, allb[k * PANELS:(k + 1) * PANELS], k + 1, nb, sd, dst if k == 0 else sd / f"{ep_key(episode)}_storyboard_b{k + 1}.png")
    return dst


def _tile_board(out, episode, beats, k, nb, sd, dst):
    from PIL import Image, ImageDraw, ImageFont
    font = _font(ImageFont, 22)
    small = _font(ImageFont, 18)
    W = 3 * CELL_W + 4 * GAP
    H = 3 * (CELL_H + CAPTION_H) + 4 * GAP + 56
    sheet = Image.new("RGB", (W, H), (18, 18, 20))
    dr = ImageDraw.Draw(sheet)
    dr.text((GAP, 14), f"{_title(out)} — {episode}화 스토리보드 (보드 {k}/{nb} · {len(beats)}컷)", fill=(235, 235, 235), font=font)
    for i, b in enumerate(beats):
        r, c = divmod(i, 3)
        x = GAP + c * (CELL_W + GAP)
        y = 56 + GAP + r * (CELL_H + CAPTION_H + GAP)
        im = Image.open(sd / f"{ep_key(episode)}_p{b['panel']}.png").convert("RGB")
        im = _cover(im, CELL_W, CELL_H)
        sheet.paste(im, (x, y))
        dr.rectangle([x, y, x + 34, y + 30], fill=(0, 0, 0))
        dr.text((x + 9, y + 3), str(b["panel"]), fill=(255, 214, 90), font=font)
        dr.text((x, y + CELL_H + 6), b.get("caption", "")[:40], fill=(255, 214, 90), font=small)
        for k, ln in enumerate(_wrap(dr, b.get("beat", ""), small, CELL_W, 2)):
            dr.text((x, y + CELL_H + 30 + k * 24), ln, fill=(220, 220, 220), font=small)
    sheet.save(dst)
    print(f"3×3 스토리보드: {dst}")


def _cover(im, w: int, h: int):
    s = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)))
    left, top = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((left, top, left + w, top + h))


def _wrap(dr, text: str, font, width: int, lines: int) -> list[str]:
    text = re.sub(r"\s+", " ", re.sub(r"〔[^〕]*〕", "", text or "")).strip()
    out = []
    while text and len(out) < lines:
        n = len(text)
        while n > 1 and dr.textlength(text[:n], font=font) > width:
            n -= 1
        if len(out) == lines - 1 and n < len(text):
            out.append(_fit(dr, text, font, width))
            break
        out.append(text[:n])
        text = text[n:].lstrip()
    return out


def _fit(dr, text: str, font, width: int) -> str:
    text = re.sub(r"\s+", " ", text or "")
    while text and dr.textlength(text, font=font) > width:
        text = text[:-2] + "…" if len(text) > 2 else ""
    return text


def _font(ImageFont, size: int):
    for p in ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "C:/Windows/Fonts/malgun.ttf", "/System/Library/Fonts/AppleSDGothicNeo.ttc"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def approve(out: Path, episode: int) -> None:
    if not scenario_confirmed(out):
        raise SystemExit("시나리오가 확정되지 않았습니다 (또는 확정 뒤 바뀜) — scenario confirm 먼저.")
    img = out / "media" / "storyboard" / f"{ep_key(episode)}_storyboard.png"
    if not img.exists():
        raise SystemExit(f"{img}가 없습니다 — storyboard tile 먼저.")
    d = load(out)
    d["storyboard"][ep_key(episode)] = {"approved_at": _now(), "script_sha": script_sha(out), "image": str(img.relative_to(out))}
    save(out, d)
    print(f"{episode}화 스토리보드 확인 완료 — 제작(pipeline.py)으로 진행할 수 있습니다")


def status(out: Path) -> list[str]:
    d = load(out)
    sc = d["scenario"]
    print(f"시나리오: {'확정 ✓' if scenario_confirmed(out, d) else '미확정'}"
          f"{' · 문서 ' + sc['url'] if sc.get('url') else ''}")
    for ep in episodes(out):
        print(f"  {ep}화 스토리보드: {'확인 ✓' if storyboard_approved(out, ep, d) else '대기'}")
    probs = gate_problems(out)
    print("제작 진행: " + ("가능" if not probs else "멈춤 — " + "; ".join(probs)))
    return probs


def main() -> None:
    ap = argparse.ArgumentParser(description="시나리오 Google Docs 검수·3×3 스토리보드 게이트")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scenario")
    s.add_argument("action", choices=["export", "link", "pull", "confirm"])
    s.add_argument("out_dir")
    s.add_argument("arg", nargs="?")
    s.add_argument("--url")
    b = sub.add_parser("storyboard")
    b.add_argument("action", choices=["plan", "requests", "tile", "approve"])
    b.add_argument("out_dir")
    b.add_argument("--episode", type=int, required=True)
    b.add_argument("--per-clip", action="store_true", help="plan: 클립 단위 시나리오면 클립마다 한 컷(9컷씩 보드 여러 장)")
    st = sub.add_parser("status")
    st.add_argument("out_dir")
    a = ap.parse_args()
    out = Path(a.out_dir)
    if a.cmd == "status":
        raise SystemExit(1 if status(out) else 0)
    if a.cmd == "scenario":
        if a.action in ("link", "pull") and not a.arg:
            raise SystemExit(f"scenario {a.action}에는 {'문서 id' if a.action == 'link' else '내려받은 파일'}가 필요합니다.")
        {"export": lambda: scenario_export(out), "link": lambda: scenario_link(out, a.arg, a.url),
         "pull": lambda: scenario_pull(out, Path(a.arg)), "confirm": lambda: scenario_confirm(out)}[a.action]()
    else:
        (plan_beats(out, a.episode, a.per_clip) if a.action == "plan" else {"requests": build_requests, "tile": tile, "approve": approve}[a.action](out, a.episode))


if __name__ == "__main__":
    main()
