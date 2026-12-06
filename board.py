"""제작 보드 동기화: 결과 폴더 ↔ 웹 제작 보드(공유 데이터베이스).

  python board.py export output/내작품 [--project-id 내작품] [--title "가제"]
      → output/내작품/board_sync/ 에 보드에 올릴 문서(JSON)와 batches.json(50건 단위 묶음)을 만든다.
        Claude에게 "제작 보드에 동기화해줘"라고 하면 이 묶음을 보드 데이터베이스에 올린다.
  python board.py apply output/내작품 <수정본.json>
      → 보드에서 내려받은 수정본(또는 Claude가 보드에서 읽어 온 수정본)을 결과 폴더의 파일에 반영한다.
        원본은 output/내작품/board_backup/<시각>/ 에 백업.

보드 데이터 구조
- projects/<pid>            프로젝트 개요와 단계 상태
- messages/<pid>~m~<stage>~<seq>   단계별 회의 발언 (발언 하나당 문서 하나)
- sections/<pid>~d~<file>~<n>      결과물 문서를 제목 단위로 나눈 섹션 (부분 수정 단위)
- edits/<자동 id>                  수정 이력 (보드에서 기록)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

# 단계: (key, 이름, 제작 구분)
STAGES = [
    ("concept", "1차 기획 회의", "기획·프리프로덕션"),
    ("story", "스토리·캐릭터 개발", "기획·프리프로덕션"),
    ("prepro", "프리프로덕션 부서 검토", "기획·프리프로덕션"),
    ("script", "시나리오 집필·리딩", "기획·프리프로덕션"),
    ("final", "최종 기획 확정", "기획·프리프로덕션"),
    ("visual", "비주얼·사운드 개발", "기획·프리프로덕션"),
    ("rights_check", "권리·정책 사전 점검", "기획·프리프로덕션"),
    ("images", "기준 이미지·콘티", "프로덕션"),
    ("qc", "큐레이션 (검수·재생성 루프)", "프로덕션"),
    ("budget", "PD 크레딧 검토", "프로덕션"),
    ("voice", "대사 음성·애니매틱", "프로덕션"),
    ("video", "영상 생성", "프로덕션"),
    ("sound", "사운드 트랙", "프로덕션"),
    ("assemble", "러프컷 편집", "포스트프로덕션"),
    ("master", "마스터링", "포스트프로덕션"),
    ("final_review", "최종 컷 검수", "QC"),
    ("tech_qc", "기술 QC", "QC"),
    ("compliance", "컴플라이언스", "QC"),
    ("deliver", "배급 패키지", "배급"),
    ("report", "크레딧 리포트", "배급"),
]
GOALS = {
    "concept": "콘셉트, 장르, 타깃, 포맷, 로그라인 확정", "story": "인물, 구조, 시놉시스 구체화",
    "prepro": "부서별 제작 검토와 리스크", "script": "시나리오 초고 → 피드백 → 수정고",
    "final": "통합 최종 기획안", "visual": "샷 리스트·엘리먼트·사운드 플랜",
    "rights_check": "대본·엘리먼트 단계의 권리·정책 위험 신호", "images": "엘리먼트 기준 이미지와 콘티",
    "qc": "이미지·영상 묶음별 기술 검사·검수·재생성 현황과 엘리먼트별 일관성 점수", "budget": "생성 단계 직전 PD의 지출 판단과 절감안",
    "voice": "대사 음성, 콘티+음성 애니매틱", "video": "일반 컷·핵심 컷 영상, 프레임 일관성",
    "sound": "음악 큐·배경음·효과음, 스파팅(효과음 프레임 싱크)", "assemble": "편집안(쓸 구간·전환·J/L컷), 컬러 매칭, 러프컷, 편집표, 자막", "master": "사운드 믹스·자막·음량 정규화",
    "final_review": "완성본 흐름·리듬·컷 연결", "tech_qc": "규격·음량·자막 기술 검사",
    "compliance": "권리·정책·AI 생성 고지", "deliver": "플랫폼별 납품본·썸네일·메타데이터",
    "report": "크레딧 효율",
}
# 파일 → (key, 단계, 수정 가능 여부)  수정 불가 = 다른 파일에서 자동 생성되는 문서
DOCS = {
    "01_기획안_v1.md": ("01", "concept", True), "02_트리트먼트.md": ("02", "story", True),
    "03_제작검토노트.md": ("03", "prepro", True), "04_시나리오.md": ("04", "script", True),
    "05_최종기획안.md": ("05", "final", True), "06_비주얼사운드_바이블.md": ("06-bible", "visual", True),
    "06_엘리먼트북.md": ("06-elements", "visual", False), "06_사운드플랜.md": ("06-sound", "visual", False),
    "07_콘티검수.md": ("07", "qc", False), "08_엘리먼트일관성.md": ("08", "qc", False),
    "09_PD_크레딧검토.md": ("09", "budget", False), "10_크레딧리포트.md": ("10", "report", False),
    "11_기술QC.md": ("11", "tech_qc", False), "12_컴플라이언스.md": ("12", "compliance", False),
    "13_최종컷검수.md": ("13", "final_review", False), "14_배급패키지.md": ("14", "deliver", False),
    "15_큐레이션현황.md": ("15", "qc", False),
    "16_시퀀스검수.md": ("16", "qc", False),
    "17_애니매틱리뷰.md": ("17", "voice", False), "18_편집안.md": ("18", "assemble", False),
    "19_사운드스파팅.md": ("19", "sound", False), "20_컬러매칭.md": ("20", "assemble", False),
    "21_테이크선택.md": ("21", "video", False), "22_음성오디션.md": ("22", "voice", False),
    "23_컬러스크립트.md": ("23", "assemble", False), "24_모델노트후보.md": ("24", "report", False),
}
PIPE_TO_STAGE = {"meeting": "visual", "rights_check": "rights_check", "images": "images", "qc": "qc",
                 "voice": "voice", "animatic": "voice", "animatic_review": "voice", "video_general": "video", "video_qc": "video",
                 "video_key": "video", "key_takes": "video", "sound": "sound", "assemble": "assemble", "master": "master",
                 "edit_plan": "assemble", "grade": "assemble", "spotting": "sound",
                 "final_review": "final_review", "tech_qc": "tech_qc", "compliance": "compliance",
                 "deliver": "deliver", "report": "report"}
MAX_SECTION = 30000  # 섹션 하나의 최대 글자 수 (문서 256KiB 제한 여유)


def slug(x: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_\-.~:@+]", "-", x).strip("-.")
    return (s or "project")[:60]


# ---------------------------------------------------------------- 회의 기록 읽기
ROLE_BY_NAME = {"PD": "pd", "작가": "writer", "감독": "director", "조연출": "ad", "카메라 감독": "dop",
                "조명감독": "gaffer", "음향 감독": "sound", "캐스팅 디렉터": "casting", "로케이션 디렉터": "location",
                "미술감독": "art", "편집감독": "editor", "음악감독": "composer", "생성 기술감독": "techsup"}
TITLE_TO_STAGE = {"1차 기획 회의": "concept", "스토리·캐릭터 개발 회의": "story", "프리프로덕션 부서 검토 회의": "prepro",
                  "시나리오 집필 및 리딩": "script", "최종 기획 확정": "final", "비주얼·사운드 개발 회의": "visual"}


def safe_id(doc_id: str) -> str:
    """보드 문서 ID는 영문·숫자·_-.~:@+만 받는다. 한글·공백이 든 단계 이름(예: 사용자 정의 회의 단계)은
    같은 이름이면 늘 같은 짧은 키(s<해시 8자리>)로 바꾼다. 문서 안의 stage 필드는 원래 이름 그대로 둔다."""
    parts = doc_id.split("~")
    return "~".join(p if re.fullmatch(r"[A-Za-z0-9_\-.:@+]+", p) else "s" + hashlib.sha1(p.encode()).hexdigest()[:8] for p in parts)


def read_transcript(out: Path) -> list[dict]:
    """회의록.jsonl이 있으면 그것을, 없으면 회의록.md를 해석한다."""
    jl = out / "회의록.jsonl"
    if jl.exists():
        recs = [json.loads(x) for x in jl.read_text(encoding="utf-8").splitlines() if x.strip()]
        return [r for r in recs if r.get("stage")]
    md = out / "회의록.md"
    if not md.exists():
        return []
    recs, stage, cur = [], "", None
    for line in md.read_text(encoding="utf-8").splitlines():
        m_stage = re.match(r"^## (.+)$", line)
        m_turn = re.match(r"^\*\*(.+?)\*\*: ?(.*)$", line)
        m_doc = re.match(r"^### \[(.+?) 작성\]", line)
        m_mod = re.match(r"^_\((.+)\)_$", line)
        if m_stage and m_stage.group(1) in TITLE_TO_STAGE:
            stage = TITLE_TO_STAGE[m_stage.group(1)]
            cur = {"stage": stage, "kind": "stage", "role": "", "speaker": "", "text": m_stage.group(1)}
            recs.append(cur)
        elif m_turn and stage:
            name = m_turn.group(1)
            kind = "client" if "제작사" in name else "turn"
            cur = {"stage": stage, "kind": kind, "role": ROLE_BY_NAME.get(name, ""), "speaker": name, "text": m_turn.group(2)}
            recs.append(cur)
        elif m_doc and stage:
            name = m_doc.group(1)
            cur = {"stage": stage, "kind": "document", "role": ROLE_BY_NAME.get(name, ""), "speaker": name, "text": ""}
            recs.append(cur)
        elif m_mod and stage:
            cur = {"stage": stage, "kind": "moderator", "role": "pd", "speaker": "PD", "text": m_mod.group(1)}
            recs.append(cur)
        elif cur is not None and cur["kind"] in ("turn", "document", "client"):
            cur["text"] = (cur["text"] + "\n" + line) if cur["text"] else line
        elif cur is not None and cur["kind"] == "stage" and line.startswith("목표:"):
            cur["text"] += " — " + line[3:].strip()
    for i, r in enumerate(recs, 1):
        r["seq"] = i
        r["text"] = r["text"].strip()
    return recs


# ---------------------------------------------------------------- 문서 섹션 나누기
def split_sections(text: str) -> list[dict]:
    """제목(#, ##, ###)과 시나리오 씬 머리(S#)를 경계로 나누고, 너무 짧은 조각은 합치고 긴 조각은 문단으로 나눈다."""
    lines = text.splitlines()
    blocks, cur = [], []
    for ln in lines:
        if (re.match(r"^#{1,3} ", ln) or re.match(r"^\**S#\s*\d+", ln)) and cur and any(x.strip() for x in cur):
            blocks.append("\n".join(cur).strip("\n"))
            cur = []
        cur.append(ln)
    if cur:
        blocks.append("\n".join(cur).strip("\n"))
    merged = []
    for b in blocks:
        if merged and len(merged[-1]) < 400 and len(merged[-1]) + len(b) < 4000:
            merged[-1] += "\n\n" + b
        else:
            merged.append(b)
    out = []
    for b in merged:
        while len(b) > MAX_SECTION:
            cut = b.rfind("\n\n", 0, MAX_SECTION)
            cut = cut if cut > MAX_SECTION // 2 else MAX_SECTION
            out.append(b[:cut])
            b = b[cut:].lstrip("\n")
        out.append(b)
    res = []
    for b in out:
        head = next((ln.lstrip("#* ").strip() for ln in b.splitlines() if ln.strip()), "")[:80]
        res.append({"heading": head, "body": b})
    return res


# ---------------------------------------------------------------- export
BOARD_URL = json.loads((Path(__file__).parent / "board_config.json").read_text(encoding="utf-8"))["url"] \
    if (Path(__file__).parent / "board_config.json").exists() else ""


def _sent_path(out: Path) -> Path:
    return out / "media" / "board_sent.json"


def export(out: Path, pid: str | None, title: str | None, changed_only: bool = True,
           skip: set[str] | None = None) -> Path:
    """보드에 올릴 문서를 만든다. changed_only면 지난번 올린 뒤 바뀐 문서만 (media/board_sent.json 기준).
    skip: 보드에서 사람이 고친 문서 ID — 덮어쓰지 않는다. 올린 뒤 `board.py sent`로 기록을 확정한다."""
    import hashlib
    import projects
    pinfo = projects.info(out)
    pid = slug(pid or pinfo.get("board_id") or out.name)
    title = title or pinfo.get("title")
    sent = json.loads(_sent_path(out).read_text(encoding="utf-8")) if changed_only and _sent_path(out).exists() else {}
    skip = skip or set()
    hashes: dict[str, str] = {}
    dst = out / "board_sync"
    edited = dst / "edited.json"  # 보드에서 고친 문서 목록은 다시 내보내도 남긴다
    keep = edited.read_text(encoding="utf-8") if edited.exists() else None
    if dst.exists():
        shutil.rmtree(dst)
    docs_dir = dst / "docs"
    docs_dir.mkdir(parents=True)
    if keep is not None:
        edited.write_text(keep, encoding="utf-8")
    writes = []

    def put(collection: str, doc_id: str, data: dict) -> None:
        doc_id = safe_id(doc_id)
        h = hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        key = f"{collection}/{doc_id}"
        if doc_id in skip or key in skip:  # 보드에서 사람이 고친 문서: 덮어쓰지 않고 '보냄'으로도 기록하지 않음
            return
        hashes[key] = h
        if collection != "projects" and sent.get(key) == h:
            return
        f = docs_dir / f"{collection}__{doc_id}.json"
        f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        writes.append({"op": "set", "collection": collection, "doc_id": doc_id, "file_path": str(f), "_size": f.stat().st_size})

    now = datetime.now().isoformat(timespec="seconds")
    recs = read_transcript(out)
    counts: dict[str, int] = {}
    for r in recs:
        if r["kind"] == "stage":
            continue
        counts[r["stage"]] = counts.get(r["stage"], 0) + 1
        text = r["text"]
        if r["kind"] == "document" and len(text) > 2000:  # 긴 문서 발언은 결과물 탭에서 섹션으로 수정
            text = text[:1500] + "\n\n…(전문은 결과물 탭에서 확인·수정)"
        put("messages", f"{pid}~m~{r['stage']}~{r['seq']:04d}", {
            "project": pid, "stage": r["stage"], "seq": r["seq"], "kind": r["kind"], "role": r.get("role", ""),
            "speaker": r.get("speaker", ""), "text": text[:MAX_SECTION], "truncated": r["kind"] == "document" and len(r["text"]) > 2000})

    doc_stats: dict[str, list[str]] = {}
    for fname, (key, stage, editable) in DOCS.items():
        p = out / fname
        if not p.exists():
            continue
        secs = split_sections(p.read_text(encoding="utf-8"))
        doc_stats.setdefault(stage, []).append(fname)
        for i, sct in enumerate(secs):
            put("sections", f"{pid}~d~{key}~{i:03d}", {
                "project": pid, "stage": stage, "file": fname, "fileKey": key, "idx": i, "count": len(secs),
                "heading": sct["heading"], "body": sct["body"], "editable": editable})

    dp = out / "00_결정사항.md"  # PD 핵심 결정: 회의 단계별로 나눠 각 단계 결과물 탭에
    if dp.exists():
        for i, part in enumerate(dp.read_text(encoding="utf-8").split("\n## ")[1:]):
            head, _, body = part.partition("\n")
            stage = TITLE_TO_STAGE.get(head.strip())
            if not stage:
                continue
            doc_stats.setdefault(stage, []).append("00_결정사항.md")
            put("sections", f"{pid}~d~00~{stage}", {
                "project": pid, "stage": stage, "file": "00_결정사항.md", "fileKey": "00", "idx": -1, "count": 1,
                "heading": f"PD 결정 사항 — {head.strip()}", "body": body.strip()[:MAX_SECTION], "editable": False})

    state = {}
    sp = out / "pipeline_state.json"
    if sp.exists():
        st = json.loads(sp.read_text(encoding="utf-8"))
        for k, at in st.get("done", {}).items():
            if k in PIPE_TO_STAGE:
                state[PIPE_TO_STAGE[k]] = at
            if k == "video_key":  # 큐레이션 루프는 이미지·영상 단계 안에서 돈다 — 영상까지 끝나면 큐레이션 탭도 완료
                state["qc"] = at
        notes = [n["text"] for n in st.get("notes", [])][-20:]
    else:
        notes = []
    ledger = {}
    lp = out / "media" / "ledger.json"
    if lp.exists():
        ledger = json.loads(lp.read_text(encoding="utf-8"))
    stages = []
    for key, label, group in STAGES:
        has = counts.get(key, 0) > 0 or key in doc_stats
        status = "done" if key in state or has else "todo"
        stages.append({"key": key, "label": label, "group": group, "goal": GOALS.get(key, ""), "status": status,
                       "messages": counts.get(key, 0), "docs": doc_stats.get(key, [])})
    brief = ""
    if (out / "회의록.md").exists():
        brief = (out / "회의록.md").read_text(encoding="utf-8").split("## 프로젝트 개요\n", 1)[-1].split("\n## ", 1)[0].strip()[:3000]
    put("projects", pid, {"title": title or out.name, "brief": brief, "stages": stages, "notes": notes,
                          "spent_usd": round(ledger.get("spent_usd", 0.0), 2), "syncedAt": now})

    # 50건·약 900KB 단위 묶음
    batches, cur, size = [], [], 0
    for w in writes:
        if cur and (len(cur) >= 50 or size + w["_size"] > 900_000):
            batches.append(cur)
            cur, size = [], 0
        cur.append({k: v for k, v in w.items() if k != "_size"})
        size += w["_size"]
    if cur:
        batches.append(cur)
    (dst / "batches.json").write_text(json.dumps({"project": pid, "board_url": BOARD_URL, "batches": batches},
                                                 ensure_ascii=False, indent=1), encoding="utf-8")
    (dst / "pending_hashes.json").write_text(json.dumps(hashes), encoding="utf-8")
    print(f"보드 동기화 준비: 프로젝트 '{title}' ({pid}) · 이번에 올릴 문서 {len(writes)}건"
          f"{' (바뀐 것만)' if changed_only else ''} · 묶음 {len(batches)}개 → {dst / 'batches.json'}")
    return dst


# ---------------------------------------------------------------- apply
def apply(out: Path, bundle: Path, pid: str | None = None) -> None:
    """수정본 묶음 {project, messages:[{stage, seq, text}], sections:[{file, idx, body}]}을 파일에 반영한다.
    Claude가 보드에서 읽어 온 폴더(out_dir 형식: messages/*.json, sections/*.json)도 받는다."""
    if bundle.is_dir():
        data = {"messages": [json.loads(f.read_text(encoding="utf-8")) for f in (bundle / "messages").glob("*.json")]
                if (bundle / "messages").exists() else [],
                "sections": [json.loads(f.read_text(encoding="utf-8")) for f in (bundle / "sections").glob("*.json")]
                if (bundle / "sections").exists() else []}
        for k in ("messages", "sections"):  # ArtifactData out_dir 파일은 {data: {...}} 형태일 수 있음
            data[k] = [x.get("data", x) for x in data[k]]
    else:
        data = json.loads(bundle.read_text(encoding="utf-8"))
    pid = slug(pid or data.get("project") or out.name)
    for k in ("messages", "sections"):  # 다른 프로젝트의 문서는 제외
        data[k] = [x for x in data.get(k, []) if x.get("project", pid) == pid]
    backup = out / "board_backup" / datetime.now().strftime("%Y%m%d_%H%M%S")
    backup.mkdir(parents=True)
    changed = []

    # 문서: 파일별로 섹션을 순서대로 이어 붙여 다시 쓴다 (수정 가능한 문서만)
    by_file: dict[str, dict[int, str]] = {}
    for s in data.get("sections", []):
        if s.get("editable", True) and DOCS.get(s["file"], (None, None, False))[2]:
            by_file.setdefault(s["file"], {})[int(s["idx"])] = s["body"]
    for fname, parts in by_file.items():
        p = out / fname
        if not p.exists():
            continue
        cur = split_sections(p.read_text(encoding="utf-8"))
        bodies = [c["body"] for c in cur]
        for i, body in parts.items():
            if i < len(bodies):
                bodies[i] = body
        new = "\n\n".join(bodies).rstrip() + "\n"
        if new.strip() != p.read_text(encoding="utf-8").strip():
            shutil.copy2(p, backup / fname)
            p.write_text(new, encoding="utf-8")
            changed.append(fname)

    # 회의 발언: 회의록.jsonl과 회의록.md를 다시 쓴다
    msgs = {(m["stage"], int(m["seq"])): m for m in data.get("messages", []) if not m.get("truncated")}
    jl = out / "회의록.jsonl"
    if msgs:
        recs = read_transcript(out)
        n = 0
        for r in recs:
            m = msgs.get((r["stage"], int(r["seq"])))
            if m and m["text"] != r["text"]:
                r["text"] = m["text"]
                n += 1
        if n:
            for f in ("회의록.jsonl", "회의록.md"):
                if (out / f).exists():
                    shutil.copy2(out / f, backup / f)
            jl.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
            md_old = (out / "회의록.md").read_text(encoding="utf-8") if (out / "회의록.md").exists() else ""
            head = md_old.split("\n## ", 1)[0] if md_old else "# 제작 회의록\n"
            lines = [head.rstrip(), ""]
            titles = {v: k for k, v in TITLE_TO_STAGE.items()}
            for r in recs:
                if r["kind"] == "stage":
                    lines += ["", f"## {titles.get(r['stage'], r['stage'])}", f"목표: {r['text'].split(' — ', 1)[-1]}"]
                elif r["kind"] == "moderator":
                    lines += ["", f"_({r['text']})_"]
                elif r["kind"] == "document":
                    lines += ["", f"### [{r['speaker']} 작성]", "", r["text"]]
                elif r["kind"] == "client":
                    lines += ["", f"**제작사(사용자) 코멘트**: {r['text']}"]
                else:
                    lines += ["", f"**{r['speaker']}**: {r['text']}"]
            (out / "회의록.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
            changed.append(f"회의록 (발언 {n}건)")
    print(f"반영: {', '.join(changed) or '바뀐 내용 없음'} · 백업: {backup}")
    if not changed:
        shutil.rmtree(backup)


def main() -> None:
    ap = argparse.ArgumentParser(description="제작 보드 동기화")
    ap.add_argument("command", choices=["export", "apply", "sent"])
    ap.add_argument("--all", action="store_true", help="바뀌지 않은 문서도 모두 다시 올림")
    ap.add_argument("--skip", help="보드에서 사람이 고친 문서 ID 목록(JSON 배열 파일) — 덮어쓰지 않음")
    ap.add_argument("out_dir")
    ap.add_argument("bundle", nargs="?")
    ap.add_argument("--project-id")
    ap.add_argument("--title")
    a = ap.parse_args()
    out = Path(a.out_dir)
    if a.command == "export":
        skip = set(json.loads(Path(a.skip).read_text(encoding="utf-8"))) if a.skip else set()
        export(out, a.project_id, a.title, changed_only=not a.all, skip=skip)
    elif a.command == "sent":  # 보드에 실제로 쓴 뒤 호출: 이번에 올린 내용을 '보냄'으로 기록
        ph = out / "board_sync" / "pending_hashes.json"
        if not ph.exists():
            raise SystemExit("먼저 export를 실행하세요.")
        prev = json.loads(_sent_path(out).read_text(encoding="utf-8")) if _sent_path(out).exists() else {}
        prev.update(json.loads(ph.read_text(encoding="utf-8")))
        _sent_path(out).parent.mkdir(parents=True, exist_ok=True)
        _sent_path(out).write_text(json.dumps(prev), encoding="utf-8")
        print(f"보드 동기화 기록: {len(prev)}건")
    else:
        if not a.bundle:
            raise SystemExit("수정본 파일(또는 폴더)을 지정하세요.")
        apply(out, Path(a.bundle), a.project_id)


if __name__ == "__main__":
    main()
