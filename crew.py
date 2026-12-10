"""제작진 멀티 에이전트 회의 엔진.

구조
- 모든 에이전트는 같은 회의록(transcript)을 공유한다. 각 발언은 Claude 호출 1회.
- 시스템 프롬프트(공통 규칙 + 전체 역할표)는 모든 역할이 공유 → 프롬프트 캐시가 잘 맞는다.
  역할 지정은 매 호출 마지막의 지시문에서 한다.
- 자유 토론 구간에서는 PD(진행자)가 구조화 출력(JSON)으로 '다음 발언자'를 지명한다.
- 단계(phase)마다 산출물(기획안, 트리트먼트, 제작 검토 노트, 시나리오 …)을 파일로 저장한다.
"""

from __future__ import annotations

import json
from datetime import datetime
import random
from dataclasses import dataclass, field
from pathlib import Path

import anthropic

import llm

from elements import element_book, element_schema
from roles import ROLES, profile_text, roster_text

MODEL = "claude-opus-5-5"
BETAS = ["server-side-fallback-2026-07-01"]  # 거절(refusal) 시 서버에서 대체 모델로 재시도

SYSTEM_PROMPT = f"""당신은 한 영상 프로젝트의 제작 회의에 참여하는 전문 제작진 중 한 명을 연기합니다.
매 요청 마지막의 [이번 발언] 지시에서 당신이 맡을 역할과 할 일이 주어집니다.

제작진 구성:
{roster_text()}

회의 원칙:
- 반드시 지정된 역할의 전문성과 관점으로만 말합니다. 다른 사람의 발언을 대신 쓰지 않습니다.
- 앞선 발언을 실제로 듣고 반응합니다. 동의만 하지 말고, 자기 부서 관점의 우려·대안·구체적 아이디어를 냅니다.
- 상대를 역할명으로 부르며("감독님 말씀처럼…", "작가님께 질문…") 실제 회의처럼 대화합니다.
- 토론 발언은 핵심 위주로 짧게(대략 3~8문장). 산출물 작성을 요청받았을 때만 길고 완성도 있게 씁니다.
- 이미 결정된 사항은 되풀이하지 말고 다음 논점으로 나아갑니다.
- 실존 배우·실존 작품의 장면을 그대로 가져오지 않습니다. 레퍼런스는 '느낌'을 설명하는 데만 씁니다.
- 출력은 한국어. 발언 앞에 이름표를 붙이지 않습니다(시스템이 붙입니다).
"""


DECISION_INSTRUCTION = (
    "[핵심 결정] 당신은 최종 결정권자로서 '{title}'(목표: {goal})의 논의를 마무리합니다. "
    "회의록을 읽고 이번 단계에서 확정할 사항을 정하세요. 형식: "
    "1) 확정 사항 — 번호 목록, 각 항목 한 줄 결정 + 짧은 이유 (복수 안이 있었다면 무엇을 택하고 무엇을 버렸는지) "
    "2) 수정 지시 — 앞선 발언 중 틀렸거나 어색하거나 작품 방향과 어긋난 내용과 그 바로잡음 "
    "3) 미결·다음 단계로 넘길 것. 새 아이디어를 길게 늘어놓지 말고 결정만 간결하게."
)


def turn_prompt(role: str, instruction: str, lead: bool = True) -> str:
    """한 역할의 발언 지시문 (Claude·MiniMax 공통). lead=False(6단계 씬 루프의 비주도 역할)면 창작 제안을 빼고 주도 규칙 안에서 자기 필드만."""
    if not lead:
        return (f"[이번 발언]\n당신은 지금 '{ROLES[role]['name']}'입니다 (이 씬의 비주도). 아래는 당신의 역할 프로필입니다.\n\n"
                f"{profile_text(role, include_moves=False)}\n\n"
                "발언 원칙: 이 씬은 주도 역할의 편향을 따른다. 새 연출안을 덧붙이지 말고 subordinate_rule 안에서 자기 필드만 채우며, "
                "부딪히는 점은 note에만 적는다.\n\n"
                f"할 일: {instruction}")
    return (
        f"[이번 발언]\n당신은 지금 '{ROLES[role]['name']}'입니다. 아래는 당신의 역할 프로필입니다.\n\n"
        f"{profile_text(role)}\n\n"
        "발언 원칙: 프로필의 '항상 스스로 묻는 질문'으로 앞선 논의를 점검하고, "
        "가능하면 '당신만 낼 수 있는 창작 제안' 중 하나를 구체적인 아이디어로 내놓으세요. "
        "무난한 동의보다 작품을 더 낫게 만드는 과감한 제안이 환영받습니다.\n\n"
        f"할 일: {instruction}"
    )


@dataclass
class Phase:
    key: str
    title: str
    goal: str
    # (역할, 지시) 고정 순서 발언
    opening: list[tuple[str, str]] = field(default_factory=list)
    free_turns: int = 4  # PD가 지명하는 자유 토론 최대 횟수
    # 산출물: (작성 역할, 파일명, 지시)
    deliverable: tuple[str, str, str] | None = None


PHASES: list[Phase] = [
    Phase(
        key="concept",
        title="1차 기획 회의",
        goal="작품의 콘셉트, 장르, 타깃, 플랫폼·포맷, 로그라인을 확정한다.",
        opening=[
            ("pd", "프로젝트 개요를 바탕으로 기획 의도, 타깃, 포맷·분량, 예산 규모 가정을 제시하고 회의를 연다. "
                   "완성도 기준이 될 레퍼런스 3개(장르·톤·리듬의 느낌만 — 장면을 베끼지 않는다)와 각각에서 가져올 한 가지, "
                   "리텐션 가설(첫 3초 훅, 15초 지점, 중간 이탈 위험 지점, 마지막 여운)을 함께 제시한다. "
                   "지점마다 붙잡을 스토리 장치를 00_스토리분석.md의 ST 코드로 하나씩 단다(SA-02)."),
            ("writer", "이 개요로 가능한 이야기 방향 2~3가지를 로그라인 형태로 제안한다. 로그라인마다 주인공·욕망·장애물·대가가 보이게(SA-01)."),
            ("director", "작가의 제안 중 연출적으로 가장 매력적인 방향과 톤앤매너를 제시한다."),
        ],
        free_turns=4,
        deliverable=(
            "pd", "01_기획안_v1.md",
            "지금까지의 논의를 정리해 '기획안 v1'을 마크다운으로 작성한다. 포함: 제목(가제), 장르, 포맷·분량, "
            "타깃, 기획 의도, 로그라인, 핵심 콘셉트, 톤앤매너, 주요 인물 개요, 예산 규모 가정, "
            "품질 기준(레퍼런스 3개와 각각에서 가져올 한 가지), '## 리텐션 가설' 표(| 시점(초) | 지점 | 관객이 남는 이유·이탈 위험 |: 첫 3초, 15초, 중간, 마지막), "
            "오프닝 2안(첫 3초를 무엇으로 열지 두 가지와 PD 추천), 미결 사항. 리텐션 가설 표의 이유 칸에 쓸 스토리 장치 ST 코드를 함께.",
        ),
    ),
    Phase(
        key="story",
        title="스토리·캐릭터 개발 회의",
        goal="인물, 구조, 시놉시스를 구체화한다.",
        opening=[
            ("writer", "기획안 v1을 바탕으로 주요 인물(욕망·결핍·변화)과 3막(또는 회차) 구조 초안을 제시한다. "
                       "00_스토리분석.md로 스스로 분석한다: 인물 궤적(ST115)이 처음·끝 장면으로 보이는가, 관객이 언제 무엇을 아는가(ST110·ST117), "
                       "심을 복선과 회수(ST111), 반복할 모티프(ST118)."),
            ("director", "구조에서 시각적으로 가장 강한 장면과 약한 지점을 짚고 보완을 제안한다. "
                         "감정 곡선이 위기·절정으로 좁아지는지(ST113·ST119), 대사로 설명하는 곳을 그림으로 바꿀 수 있는지(ST112)를 ST 코드로 말한다."),
            ("casting", "주요 인물별 배우 유형과 캐스팅 현실성, 인물 설정에서 조정이 필요한 점을 말한다."),
        ],
        free_turns=4,
        deliverable=(
            "writer", "02_트리트먼트.md",
            "논의를 반영해 트리트먼트를 작성한다. 포함: 로그라인, 인물 소개(인물별 단락), "
            "시놉시스(시작-전개-위기-절정-결말), 씬 리스트(번호, 장소, 시간대, 한 줄 내용). "
            "맨 끝에 '## 스토리 장치' 표(| ST 코드 | 장치 | 심는 씬 | 회수·효과 씬 | 메모 |, 씬은 씬 리스트 번호 — 00_스토리분석.md)와 "
            "'## 정보 공개 순서'(정보마다 관객이 아는 씬·인물이 아는 씬).",
        ),
    ),
    Phase(
        key="prepro",
        title="프리프로덕션 부서 검토 회의",
        goal="각 부서가 트리트먼트를 제작 관점에서 검토하고 요구사항·리스크·아이디어를 낸다.",
        opening=[
            ("ad", "씬 리스트를 브레이크다운해 예상 촬영 회차, 난이도 높은 씬, 일정 리스크를 짚는다."),
            ("location", "씬별 장소 유형, 세트/로케 판단, 장소 통합 방안, 섭외 리스크를 제시한다."),
            ("art", "공간·소품·의상의 비주얼 콘셉트와 컬러 팔레트, 세트 제작 필요 여부를 제시한다."),
            ("dop", "촬영 콘셉트(화면비, 렌즈, 무빙)와 핵심 씬의 샷 아이디어, 장비 요구를 말한다."),
            ("gaffer", "주요 씬의 조명 콘셉트와 야간·실내 등 조명 난이도, 필요한 조건을 말한다."),
            ("sound", "동시녹음 리스크가 있는 장소, 사운드 디자인 방향을 제안한다."),
            ("composer", "음악 콘셉트를 제안한다: 장르 관례 대비 방향, 테마 선율 아이디어와 주 악기, 음악을 쓸 곳과 비울 곳."),
            ("techsup", "00_모델점검.md(최신 모델·기능·단가)로 컷 목적별 생성 방식과 모델 배정안을 낸다: 핵심 컷은 드래프트→최종, "
                        "화면 속 화자의 대사 컷은 소리 포함 생성(립싱크), 동작은 저가 모델, 인서트는 최저가 무음, 정지 컷은 공간 설정·의도한 정점만. "
                        "바꿀 배정과 이유·5초 단가 차이를 말한다 (문서가 없으면 지금 배정과 확인이 필요한 점만)."),
        ],
        free_turns=5,
        deliverable=(
            "ad", "03_제작검토노트.md",
            "부서 검토를 종합한 '제작 검토 노트'를 작성한다. 포함: 부서별 요구사항 표, 주요 리스크와 대응안, "
            "작가에게 요청하는 대본 수정 사항 목록, 예상 촬영 회차와 일정 초안.",
        ),
    ),
    Phase(
        key="script",
        title="시나리오 집필 및 리딩",
        goal="트리트먼트와 제작 검토를 반영해 시나리오를 쓰고 감독·부서 피드백으로 다듬는다.",
        opening=[
            ("writer",
             "트리트먼트와 제작 검토 노트의 수정 요청을 반영해 시나리오 초고를 쓴다. 표준 시나리오 형식"
             "(S#번호. 장소 - 시간 / 지문 / 인물: 대사)을 따르고 씬 리스트 전체를 다룬다. 이번 발언은 길게 써도 된다."),
            ("director", "초고를 읽고 연출 관점의 노트(살릴 것, 바꿀 것, 대사 톤, 장면 순서)를 구체적 씬 번호와 함께 준다. "
                         "트리트먼트의 스토리 장치표대로 복선이 심기고 회수되는지, 설명 대사(ST112)·여운 비트(ST121)·템포 급변(ST119)을 씬 번호와 ST 코드로 짚는다."),
            ("ad", "초고 기준으로 일정·제작 가능성에 걸리는 씬을 씬 번호와 함께 짚는다."),
        ],
        free_turns=3,
        deliverable=(
            "writer", "04_시나리오.md",
            "모든 피드백을 반영한 시나리오 수정고(완성본)를 작성한다. 맨 위에 제목, 등장인물표를 두고 "
            "표준 시나리오 형식으로 전 씬을 쓴다. 맨 끝에 '수정 내역' 목록과, 최종 씬 번호로 고친 '## 스토리 장치' 표"
            "(| ST 코드 | 장치 | 심는 씬 | 회수·효과 씬 | 메모 |)를 붙인다 — 6단계 샷 리스트가 이 표의 씬에 ST 코드를 단다.",
        ),
    ),
    Phase(
        key="final",
        title="최종 기획 확정",
        goal="모든 결과를 통합한 최종 기획안을 확정한다.",
        opening=[
            ("director", "최종 시나리오 기준 연출 콘셉트를 한 문단으로 확정해 말한다."),
            ("casting", "최종 시나리오 기준 캐스팅 계획(주연·조연·단역 규모)을 확정해 말한다."),
        ],
        free_turns=0,
        deliverable=(
            "pd", "05_최종기획안.md",
            "투자·편성 제안용 '최종 기획안'을 작성한다. 포함: 제목, 장르/포맷, 로그라인, 기획 의도, 시놉시스, "
            "인물, 연출 콘셉트, 비주얼 콘셉트(촬영·조명·미술), 사운드 콘셉트, 캐스팅 계획, 로케이션 계획, "
            "제작 일정·회차, 예산 규모 가정, 차별점과 타깃 반응 포인트.",
        ),
    ),
]


VISUAL_PHASE = Phase(
    key="visual",
    title="비주얼·사운드 개발 회의",
    goal="최종 시나리오를 영상·이미지·음성 생성이 가능한 샷 단위로 쪼개고, 컷마다 생성 모델 등급(핵심/일반)을 정한다.",
    opening=[
        ("director", "비주얼 스타일 바이블(화면 톤, 색감, 질감, 레퍼런스 느낌)을 확정하고, 감정적으로 가장 중요한 '핵심 컷'이 될 장면들을 지목한다. "
                     "핵심 컷마다 연기 디렉션(시작 상태 → 행동 동사 → 끝 상태, 미세 표정)을 제시한다. "
                     "04_시나리오.md의 '## 스토리 장치' 표에서 심는 씬·회수 씬마다 그 장치를 보여 줄 컷을 지목한다(SA-09 — 샷 리스트 techniques에 같은 ST 코드)."),
        ("casting", "인물 엘리먼트를 정의한다. 고정 요소(나이·체형, 얼굴, 헤어, 피부, 고유 특징 1~2개)와 씬 구간별 의상 변형을 정하고, 인물끼리 실루엣·헤어·의상 색이 확실히 구분되게 한다."),
        ("art", "작품 팔레트(색 3~5개)와 컬러 스크립트, 인물별 의상 변형의 구체 묘사(색·재질·상태), 소품 엘리먼트(형태·크기, 색, 재질, 디테일)와 이야기에 따른 상태 변화, 화면에 나오면 안 되는 금지 요소를 정의한다. "
                "구도(CP)·질감 효과(FX)·장르 룩(GS) 코드와 필름 스톡(FS)·마스터 LUT(LUT) 후보를 00_시네마틱사전.md에서 골라 이유와 함께 낸다."),
        ("location", "장소 엘리먼트를 정의한다. 고정 요소(공간 구조, 재질, 랜드마크, 색감, 시대감)와 씬별 시간대·날씨·조명 변형을 정하고, 공간 수를 줄이는 변주 방안을 낸다."),
        ("dop", "씬별 샷 구성(샷 크기, 렌즈, 앵글, 무빙 하나와 속도, 심도·초점, 길이)과 컷마다 시작·끝 프레임 구도를 영어 촬영 용어로 제안한다. "
                "한 컷 5~10초, 무빙은 한 컷에 하나, 시선 방향 연결을 지킨다. 00_시네마틱사전.md에서 룩 바이블 후보(기준 카메라 CAM, 렌즈군 LNS, 필름 스톡 FS, 화면비)를 "
                "코드로 내고, 샷마다 CW 코드와 S1 정적 구도 / S2 1축 무빙(끝 0.5초 정지)을 나눠 적는다."),
        ("gaffer", "씬별 조명 문구를 정한다 (셋업 이름 → 키 라이트 광원·방향 → 빛의 질 → 색온도 → 대비비 → 보조광·림·실용 광원 → 분위기). "
                   "같은 씬의 모든 컷에 그대로 쓸 수 있는 한 줄로, 씬마다 컬러 매칭 기준 컷도 지목한다. 셋업은 LT 코드로(예: LT045 렘브란트, LT070 색온도 대비), "
                   "광량비(4:2:1, 8:1)와 색온도(K)를 숫자로 쓰고, 마스터 LUT 후보(LUT 코드)를 미술감독과 맞춘다."),
        ("sound", "인물별 목소리 설정(나이, 음색, 속도, 감정 톤), 대사별 말투 지시, 씬별 앰비언스·효과음과 시그니처 사운드를 정리한다."),
        ("composer", "작품 테마 선율과 인물 모티프, 장르 관례를 바탕으로 한 편성·템포(BPM)·화성, 큐 시트(큐마다 시작·끝 컷, 들어오고 빠지는 방식, 히트 포인트, "
                     "음악을 비울 침묵 구간)를 제안하고, 큐마다 영어 연주곡 프롬프트 초안을 낸다."),
        ("editor", "편집 관점에서 씬별 목표 평균 컷 길이와 리듬, 컷마다 필요한 핸들(앞뒤 여유), 대사 장면의 J/L컷·리액션 컷, "
                   "전환(cut/dissolve/dip)을 쓸 곳, 늘어지거나 빠듯한 컷을 짚는다. EDT-01~04(마스터·커버리지·인서트 뼈대, 축·시선, 컷 온 액션·J/L컷 12~24프레임, "
                   "단일 LUT·흑레벨 정합)를 기준으로 ED·ST 코드로 연결 의도를 적는다."),
        ("techsup", "00_모델노트.md를 바탕으로 컷 유형별 모델 배정을 제안하고, 깨지기 쉬운 컷(손·접촉·군중·글자·빠른 동작)과 대안(구도 단순화, 정지 화면, 인서트), "
                    "모델별 프롬프트 문법 주의점을 짚는다. 00_시네마틱사전.md의 Kling 5블록(KB1 피사체·KB3 공간·KB5 조명은 S1 이미지에서 잠그고, "
                    "S2 영상 프롬프트에는 KB2 단일 동작과 KB4 1축 무빙만)으로 프롬프트 분리 원칙을 확인한다."),
        ("pd", "생성 크레딧 배분을 정한다. 크레딧을 집중할 컷(첫 3초, 감정의 정점, 마지막 컷)과 가장 싸게 처리할 컷(설정·전환 컷, 정지 화면으로 충분한 컷)을 지목하고, 목표 완성 1초당 비용과 핵심 컷 비율 상한을 제시한다."),
        ("ad", "핵심 컷과 일반 컷 비율(보통 2:8), 예상 컷 수, 생성 순서(캐릭터 시트 → 콘티 → 검수 → 일반 컷 시험 → 전체 → 핵심 컷), 편집 여유 길이를 제안한다."),
    ],
    free_turns=3,
    deliverable=(
        "director", "06_비주얼사운드_바이블.md",
        "논의를 정리한 '비주얼·사운드 바이블'을 작성한다. 포함: 스타일 바이블(영어 style_prompt 한 줄 포함), 금지 요소, "
        "엘리먼트 정의(인물: 고정 요소·씬별 의상·목소리 / 장소: 고정 요소·시간대·날씨 변형 / 소품: 고정 요소·상태 변화), 컬러 스크립트, 씬별 조명 문구, "
        "사운드·음악 방향, 핵심 컷 목록과 선정 이유, 핵심 컷 연기 디렉션, 편집 리듬(씬별 목표 평균 컷 길이·전환 원칙), 컷 연결 원칙.",
    ),
)
PHASES.append(VISUAL_PHASE)

SHOTLIST_SCHEMA = {
    "type": "object",
    "properties": {
        "style_prompt": {"type": "string", "description": "모든 이미지·영상 프롬프트에 공통으로 붙일 영어 스타일 문구 (톤·질감·필름룩·팔레트)"},
        "negative_prompt": {"type": "string", "description": "모든 생성에서 피할 요소 (영어). 예: text, watermark, logo, extra fingers, distorted face"},
        "palette": {"type": "array", "description": "작품 팔레트 3~5색 (미술감독) — 컬러 스크립트·컬러 매칭 점검 기준",
                    "items": {"type": "object", "properties": {
                        "name": {"type": "string", "description": "색 이름 (영어, 프롬프트에 쓰는 말)"},
                        "hex": {"type": "string", "description": "#RRGGBB"},
                        "use": {"type": "string", "description": "쓰임 (한국어: 인물 고유 색, 위협, 회상 등)"}},
                        "required": ["name", "hex", "use"], "additionalProperties": False}},
        "color_script": {"type": "array", "description": "씬마다 지배 색과 감정 (미술감독·조명감독) — 모든 씬",
                         "items": {"type": "object", "properties": {
                             "scene": {"type": "integer"}, "dominant": {"type": "string", "description": "지배 색 이름 (영어)"},
                             "hex": {"type": "string", "description": "#RRGGBB (화면 전체 평균에 가까운 색: 어두운 씬은 어둡게)"},
                             "mood": {"type": "string", "description": "감정 (한국어)"}},
                             "required": ["scene", "dominant", "hex", "mood"], "additionalProperties": False}},
        "look_bible": {"type": "object", "description": (
            "룩 바이블 (v0.4.5, Cinematique S0 — 작품 전체에서 잠그고 컷마다 재해석하지 않는다). 00_시네마틱사전.md의 코드와 영어 이름. "
            "카메라·렌즈·필름 스톡은 콘티(S1) 프롬프트에 자동으로 붙고, LUT는 마스터링(S3) 룩 기준"),
            "properties": {
                "camera": {"type": "string", "description": "기준 카메라 영어 이름 (예: ARRI ALEXA 35). 정하지 않으면 빈 문자열"},
                "lens": {"type": "string", "description": "주력 렌즈군 (예: Cooke anamorphic primes 32/50/85mm lens). 'NNmm lens'로 렌즈임을 밝힌다"},
                "film_stock": {"type": "string", "description": "필름 룩 (예: shot on 35mm Kodak Vision3 500T film) 또는 빈 문자열"},
                "lut": {"type": "string", "description": "마스터 LUT 코드와 이름 (예: LUT-03 Moody Shadow Cold). 씬끼리 섞지 않는다"},
                "aspect": {"type": "string", "description": "화면비 (예: 2.39:1, 16:9, 9:16). 애너모픽이면 2.39:1과 oval bokeh를 일관되게"},
                "codes": {"type": "array", "items": {"type": "string"}, "description": "고른 코드 (CAM-D…, LNS-…, FS-…, LUT-…, GS…)"}},
            "required": ["camera", "lens", "film_stock", "lut", "aspect", "codes"], "additionalProperties": False},
        "characters": element_schema("character"),
        "locations": element_schema("location"),
        "props": element_schema("prop"),
        "shots": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "shot_id": {"type": "string", "description": "예: S03-02"},
                    "scene": {"type": "integer"},
                    "summary": {"type": "string", "description": "한국어 한 줄 설명"},
                    "tier": {"type": "string", "enum": ["key", "general"]},
                    "duration_sec": {"type": "integer"},
                    "characters": {"type": "array", "items": {"type": "string"}},
                    "location": {"type": "string", "description": "locations의 name 중 하나 (변형은 씬 번호로 자동 선택)"},
                    "props": {"type": "array", "items": {"type": "string"}, "description": "등장하는 props의 name (상태는 씬 번호로 자동 선택)"},
                    "emotion": {"type": "string", "description": "이 컷의 감정 목표 한 단어 (한국어)"},
                    "camera": {"type": "string", "description": "샷 크기·렌즈·앵글·무빙 하나 (영어 촬영 용어)"},
                    "lighting": {"type": "string", "description": "광원 위치·색·그림자 질감 (영어, 같은 씬은 같은 문구)"},
                    "continuity": {"type": "string", "description": "앞 컷과 맞춰야 할 의상·소품·위치·시선 방향 메모 (한국어)"},
                    "blocking": {"type": "string", "description": (
                        "화면 방향 (영어): 인물마다 화면 왼쪽/오른쪽 위치, 얼굴·시선이 향하는 쪽, 이동 방향, 카메라가 축(180도 선)의 어느 쪽인지. "
                        "예: 'MINA screen-left facing right, looks at OLDMAN off-screen right; walks left-to-right; camera on south side of the axis'. "
                        "같은 씬은 같은 축을 지키고, 축을 넘는 컷은 'crosses the axis on purpose: <이유>'라고 적는다. 인물이 없으면 피사체 이동 방향")},
                    "performance": {"type": "string", "description": (
                        "연기 디렉션 (영어): 시작 상태 → 행동 동사 → 끝 상태, 미세 표정(시선·호흡·입술·손). 결과 형용사(sad) 대신 보이는 행동. "
                        "예: 'starts staring at the phone, slowly turns it face down, ends looking out the window; micro-expression: jaw tightens, "
                        "one slow exhale'. 인물이 없으면 피사체의 변화")},
                    "start_frame": {"type": "string", "description": "첫 프레임 (영어): 샷 크기·구도·인물 자세. 콘티 이미지가 이 프레임을 그린다"},
                    "end_frame": {"type": "string", "description": "끝 프레임 (영어): 무빙과 동작이 끝난 구도·자세. 다음 컷과 이어지는 지점"},
                    "shot_role": {"type": "string", "enum": ["establishing", "main", "reaction", "insert", "cutaway"], "description": (
                        "컷의 편집 역할: establishing(설정 컷), main(이야기를 끄는 주 컷), reaction(듣는 사람·반응), insert(손·소품 디테일), "
                        "cutaway(공간·상징 컷). 대사 씬에는 reaction이나 insert를 최소 하나 — 편집에서 길이를 조절하고 말이 넘어가는 순간을 덮는다")},
                    "onscreen_text": {"type": "string", "description": (
                        "화면 속 글자(간판·문자 메시지·편지·자막 타이틀)가 필요하면 한국어 원문, 없으면 빈 문자열. "
                        "생성 이미지·영상에는 글자를 그리지 않고 후반에 합성한다(프롬프트에는 'blank sign' 등 빈 자리만)")},
                    "techniques": {"type": "array", "items": {"type": "string"}, "description": (
                        "이 컷에 쓰는 Cinematique 기법 코드 2~5개 (00_시네마틱사전.md): 샷 크기·앵글 CW, 조명 LT, 구도 CP, 편집 연결 ED, "
                        "정보 공개 ST(04_시나리오.md 스토리 장치표의 심는·회수 씬이면 그 ST 코드 필수), 질감 FX. 예: ['CW010', 'LT045', 'CP083', 'ED098']")},
                    "chain_from_previous": {"type": "boolean", "description": "같은 씬의 앞 컷 마지막 프레임에서 이어 생성할지 (동작이 끊기지 않고 이어지는 컷만 true)"},
                    "image_prompt": {"type": "string", "description": "콘티 이미지용 영어 프롬프트"},
                    "video_prompt": {"type": "string", "description": "영상 생성용 영어 프롬프트 (동작과 카메라 무빙 포함)"},
                    "dialogue": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"character": {"type": "string"}, "line": {"type": "string"},
                                           "delivery": {"type": "string", "description": "말투·감정 지시 (예: 낮게, 망설이며)"}},
                            "required": ["character", "line", "delivery"],
                            "additionalProperties": False,
                        },
                    },
                    "sfx": {"type": "string"},
                    "music_cue": {"type": "string"},
                },
                "required": ["shot_id", "scene", "summary", "tier", "duration_sec", "characters", "location", "props",
                             "emotion", "camera", "lighting", "continuity", "blocking", "performance", "start_frame", "end_frame",
                             "chain_from_previous", "shot_role", "onscreen_text", "techniques",
                             "image_prompt", "video_prompt", "dialogue", "sfx", "music_cue"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["style_prompt", "negative_prompt", "palette", "color_script", "look_bible", "characters", "locations", "props", "shots"],
    "additionalProperties": False,
}

MODERATOR_SCHEMA = {
    "type": "object",
    "properties": {
        "wrap_up": {
            "type": "boolean",
            "description": "이번 단계의 목표가 충분히 논의됐으면 true",
        },
        "next_speaker": {"type": "string", "enum": list(ROLES.keys())},
        "directive": {
            "type": "string",
            "description": "다음 발언자에게 던질 구체적 질문이나 요청 (한두 문장)",
        },
    },
    "required": ["wrap_up", "next_speaker", "directive"],
    "additionalProperties": False,
}


class CrewMeeting:
    def __init__(
        self,
        brief: str,
        out_dir: Path,
        discussion_effort: str = "medium",
        writing_effort: str = "high",
        dry_run: bool = False,
        interactive: bool = False,
    ):
        self.brief = brief
        self.out_dir = out_dir
        self.discussion_effort = discussion_effort
        self.writing_effort = writing_effort
        self.dry_run = dry_run
        self.interactive = interactive
        self.transcript: list[str] = []
        self.client = None if dry_run else anthropic.Anthropic()
        out_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = out_dir / "회의록.md"
        if self.log_path.exists():
            # 기존 결과 폴더에 이어서 진행 (예: 5단계까지 끝난 뒤 --phases visual)
            prev = self.log_path.read_text(encoding="utf-8")
            self.transcript.append("### (이전 회의 기록)\n" + prev)
            print(f"기존 회의록을 이어서 진행합니다: {self.log_path}")
        else:
            self.log_path.write_text(f"# 제작 회의록\n\n## 프로젝트 개요\n{brief}\n", encoding="utf-8")

    # ---------- 공통 ----------
    def _log(self, text: str, kind: str = "note", role: str | None = None, body: str | None = None) -> None:
        """회의록.md(사람이 읽는 기록)와 회의록.jsonl(제작 보드·수정용 구조화 기록)에 함께 남긴다."""
        self.transcript.append(text)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write("\n" + text + "\n")
        self._seq = getattr(self, "_seq", 0) + 1
        rec = {"seq": self._seq, "stage": getattr(self, "stage", ""), "kind": kind, "role": role or "",
               "speaker": ROLES[role]["name"] if role in ROLES else ("제작사" if kind == "client" else ""),
               "text": body if body is not None else text, "at": datetime.now().isoformat(timespec="seconds"),
               "llm": getattr(self, "_last_llm", "claude") if kind in ("turn", "document", "decision") else ""}
        with (self.out_dir / "회의록.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _context_block(self) -> str:
        import cine
        import genres
        import story
        g = genres.guide_text(self.out_dir)  # 장르 가이드 (작품 폴더의 00_장르가이드.md, 있을 때만)
        c = cine.guide_text(self.out_dir)  # v0.4.5 시네마틱 사전 요약 (00_시네마틱사전.md가 있을 때만 — 6단계부터)
        st = story.guide_text(self.out_dir)  # v0.4.7 스토리 분석 요약 (00_스토리분석.md가 있을 때만 — 1단계부터)
        import modelcheck
        mc = modelcheck.guide_text(self.out_dir)  # v0.5.6 모델 점검 요약 (00_모델점검.md가 있을 때만 — 3단계부터)
        return "## 프로젝트 개요\n" + self.brief + ("\n\n" + g if g else "") + ("\n\n" + st if st else "") + ("\n\n" + c if c else "") + ("\n\n" + mc if mc else "") + "\n\n## 지금까지의 회의록\n" + (
            "\n\n".join(self.transcript) if self.transcript else "(아직 없음)"
        )

    def _messages(self, instruction: str) -> list[dict]:
        return [{
            "role": "user",
            "content": [
                # 회의록까지를 캐시 지점으로: 다음 호출은 이 앞부분을 캐시에서 읽는다.
                {"type": "text", "text": self._context_block(), "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": instruction},
            ],
        }]

    # ---------- 모델 호출 ----------
    def _speak(self, role: str, instruction: str, effort: str, max_tokens: int, kind: str = "discussion") -> str:
        name = ROLES[role]["name"]
        prompt = turn_prompt(role, instruction)
        backend = llm.route(kind, getattr(self, "stage", ""), role, self.out_dir)
        if backend == "minimax":
            print(f"\n\033[1m▶ {name}\033[0m \033[2m(MiniMax)\033[0m")
            try:
                text = llm.chat(SYSTEM_PROMPT, self._context_block() + "\n\n" + prompt, out=self.out_dir,
                                meta={"kind": kind, "phase": getattr(self, "stage", ""), "role": role},
                                max_tokens=16000 if kind == "deliverable" else 3000, dry_run=self.dry_run)
                print(text)
                bad = llm.looks_bad(text)
                if not bad:
                    self._last_llm = "minimax"
                    return text
                print(f"  ⚠ MiniMax 출력 품질 문제({bad}) → 이 발언은 Claude로 다시")
            except llm.MinimaxUnavailable as e:
                print(f"  ⚠ MiniMax 사용 불가 → Claude로: {e}")
        self._last_llm = "claude"
        print(f"\n\033[1m▶ {name}\033[0m")
        if self.dry_run:
            text = f"({name}의 모의 발언) {instruction[:60]}…"
            print(text)
            return text

        with self.client.beta.messages.stream(
            model=MODEL,
            max_tokens=max_tokens,
            betas=BETAS,
            fallbacks="default",
            system=SYSTEM_PROMPT,
            output_config={"effort": effort},
            messages=self._messages(prompt),
        ) as stream:
            for chunk in stream.text_stream:
                print(chunk, end="", flush=True)
            msg = stream.get_final_message()
        print()
        if msg.stop_reason == "refusal":
            return "(이 발언은 생성되지 않았습니다.)"
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        if msg.stop_reason == "max_tokens":
            text += "\n\n(※ 길이 제한으로 중간에 끊김)"
        return text

    def _moderate(self, phase: Phase, turns_left: int) -> dict:
        """PD가 다음 발언자를 지명한다 (구조화 출력)."""
        if self.dry_run:
            return {"wrap_up": turns_left <= 1, "next_speaker": random.choice(list(ROLES)),
                    "directive": "모의 지명: 자기 부서 관점에서 의견을 주세요."}
        instruction = (
            f"[진행자 판단]\n당신은 회의 진행자인 PD입니다. 현재 단계: {phase.title} — 목표: {phase.goal}\n"
            f"남은 자유 발언 기회: {turns_left}회.\n"
            "회의록을 보고, 아직 해결되지 않은 쟁점이나 의견을 듣지 못한 부서를 고려해 다음 발언자와 "
            "그에게 던질 질문을 정하세요. 목표가 충분히 달성됐다면 wrap_up을 true로 하세요."
        )
        if llm.route("moderator", phase.key, "pd", self.out_dir) == "minimax":
            try:
                d = llm.chat_json(SYSTEM_PROMPT, self._context_block() + "\n\n" + instruction
                                  + f"\n역할 키: {', '.join(ROLES)}", MODERATOR_SCHEMA, out=self.out_dir,
                                  meta={"kind": "moderator", "phase": phase.key, "role": "pd"}, max_tokens=1500, fast=True)
                if d.get("next_speaker") in ROLES:
                    return d
            except llm.MinimaxUnavailable as e:
                print(f"  ⚠ MiniMax 진행 불가 → Claude로: {e}")
        resp = self.client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            betas=BETAS,
            fallbacks="default",
            system=SYSTEM_PROMPT,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": MODERATOR_SCHEMA}},
            messages=self._messages(instruction),
        )
        if resp.stop_reason == "refusal":
            return {"wrap_up": True, "next_speaker": "pd", "directive": ""}
        text = next(b.text for b in resp.content if b.type == "text")
        return json.loads(text)

    # ---------- 진행 ----------
    def _turn(self, role: str, instruction: str, long: bool = False, kind: str = "discussion") -> str:
        text = self._speak(
            role, instruction,
            effort=self.writing_effort if long else self.discussion_effort,
            max_tokens=64000 if long else 8000, kind=kind,
        )
        self._log(f"**{ROLES[role]['name']}**: {text}" if not long else f"### [{ROLES[role]['name']} 작성]\n\n{text}",
                  kind="document" if long else "turn", role=role, body=text)
        return text

    def _decide(self, phase: Phase) -> str:
        """단계 끝의 핵심 결정: 토론(주로 MiniMax)을 읽고 무엇을 확정할지 정한다 (기본 Claude)."""
        instr = DECISION_INSTRUCTION.format(title=phase.title, goal=phase.goal)
        text = self._speak("pd", instr, effort=self.writing_effort, max_tokens=8000, kind="decision")
        self._log(f"### [PD 결정 사항 — {phase.title}]\n\n{text}", kind="decision", role="pd", body=text)
        p = self.out_dir / "00_결정사항.md"
        prev = p.read_text(encoding="utf-8") if p.exists() else "# 결정 사항\n"
        p.write_text(prev + f"\n## {phase.title}\n\n{text}\n", encoding="utf-8")
        return text

    def _human_feedback(self, phase: Phase) -> None:
        if not self.interactive:
            return
        print(f"\n\033[33m[{phase.title} 종료] 제작사/클라이언트로서 코멘트할 내용이 있으면 입력하세요 (엔터=건너뛰기):\033[0m")
        note = input("> ").strip()
        if note:
            self._log(f"**제작사(사용자) 코멘트**: {note}", kind="client", body=note)

    def run_phase(self, phase: Phase) -> None:
        header = f"## {phase.title}\n목표: {phase.goal}"
        print(f"\n\033[36m{'=' * 60}\n{header}\n{'=' * 60}\033[0m")
        self.stage = phase.key
        self._log(header, kind="stage", body=f"{phase.title} — {phase.goal}")

        if phase.key == "prepro":  # v0.5.6 모델 점검 체크리스트 (세션 Claude가 MCP 목록·견적 도구로 조회 → import → review)
            import modelcheck
            try:
                modelcheck.brief(self.out_dir)
                if modelcheck.load_catalog(self.out_dir):
                    modelcheck.review(self.out_dir)
            except Exception as e:
                print(f"모델 점검 건너뜀: {e}")
        if phase.key == "concept":  # v0.4.7 스토리 분석 가이드 (작품 폴더로 복사, 1단계부터 회의 맥락에)
            import story
            try:
                story.export(self.out_dir)
            except Exception as e:
                print(f"스토리 분석 건너뜀: {e}")
        if phase.key == "visual":  # v0.4.0 생성 기술감독이 읽을 모델 노트, v0.4.5 시네마틱 사전 (작품 폴더로 복사)
            import cine
            import modelnotes
            for name, fn in (("모델 노트", modelnotes.export), ("시네마틱 사전", cine.export)):
                try:
                    fn(self.out_dir)
                except Exception as e:
                    print(f"{name} 건너뜀: {e}")
            import scene_loop
            if scene_loop.enabled():  # PR 1: 6단계는 씬 하위 루프 (3계층 호출 게이트·필드 쓰기 권한)
                return self.run_visual_scene_loop(phase)
        for role, instr in phase.opening:
            self._turn(role, instr, long=(phase.key == "script" and role == "writer"), kind="opening")

        for i in range(phase.free_turns):
            decision = self._moderate(phase, phase.free_turns - i)
            if decision["wrap_up"] and i > 0:
                break
            self._log(f"_(PD 진행: {ROLES[decision['next_speaker']]['name']}님 — {decision['directive']})_",
                      kind="moderator", role="pd", body=f"{ROLES[decision['next_speaker']]['name']}님 — {decision['directive']}")
            self._turn(decision["next_speaker"], decision["directive"])

        self._decide(phase)

        if phase.deliverable:
            role, filename, instr = phase.deliverable
            instr += " 반드시 이번 단계의 'PD 결정 사항'(00_결정사항.md)을 그대로 반영하고, 결정과 다른 내용은 쓰지 않는다."
            doc = self._turn(role, instr, long=True, kind="deliverable")
            (self.out_dir / filename).write_text(doc, encoding="utf-8")
            print(f"\n\033[32m💾 저장: {self.out_dir / filename}\033[0m")

        if phase.key == "concept":  # v0.3.1 장르 가이드 (기획안의 장르로 자동 지정, 바꾸려면 python genres.py set)
            import genres
            gs = genres.ensure(self.out_dir)
            self._log(f"_(장르 가이드: {', '.join(gs)} → 00_장르가이드.md — 이후 부서별 관례의 출발점)_")

        if phase.key == "visual":
            self.build_shotlist()
            import sound
            print("\n\033[1m▶ 음향 감독 (사운드 플랜 작성)\033[0m")
            sp = sound.plan(self.out_dir, dry_run=self.dry_run)
            self._log(f"_(음향 감독: 사운드 플랜 — 음악 큐 {len(sp['music_cues'])}개, 배경음 {len(sp['ambience'])}개, "
                      f"효과음 {len(sp['sfx'])}개 → 06_사운드플랜.md)_")

        self._human_feedback(phase)

    # ---------- 6단계 씬 하위 루프 (scene_loop.py) ----------
    def _ops_call(self, role: str, prompt: str) -> tuple[list[dict], str]:
        """역할 하나의 패치(ops). 회의록 전체 대신 결정 사항·장르 가이드와 이 씬의 상태만 넘긴다."""
        import scene_loop
        if self.dry_run:
            st = scene_loop.load(self.out_dir)
            ops = scene_loop.mock_ops(st, role)
            return ops, json.dumps({"ops": ops, "note": "모의"}, ensure_ascii=False)
        dec = (self.out_dir / "00_결정사항.md").read_text(encoding="utf-8")[-6000:] if (self.out_dir / "00_결정사항.md").exists() else ""
        import genres
        g = genres.guide_text(self.out_dir)
        ctx = "## 프로젝트 개요\n" + self.brief[:3000] + ("\n\n## PD 결정 사항 (최근)\n" + dec if dec else "") + ("\n\n" + g if g else "")
        st_now = scene_loop.load(self.out_dir)
        text = ctx + "\n\n" + turn_prompt(role, prompt, lead=scene_loop.is_lead(st_now, role))
        self._last_in_chars = len(SYSTEM_PROMPT) + len(text)
        if llm.route("shotlist", "visual", role, self.out_dir) == "minimax":  # 예전 샷 리스트와 같은 배분 (decision 모드 = Claude)
            try:
                d = llm.chat_json(SYSTEM_PROMPT, text, scene_loop.OPS_SCHEMA, out=self.out_dir,
                                  meta={"kind": "scene_ops", "phase": "visual", "role": role}, max_tokens=8000)
                self._last_llm = "minimax"
                return d.get("ops", []), json.dumps(d, ensure_ascii=False)
            except llm.MinimaxUnavailable as e:
                print(f"  ⚠ MiniMax 사용 불가 → Claude로: {e}")
        resp = self.client.beta.messages.create(
            model=MODEL, max_tokens=16000, betas=BETAS, fallbacks="default", system=SYSTEM_PROMPT,
            output_config={"effort": self.discussion_effort, "format": {"type": "json_schema", "schema": scene_loop.OPS_SCHEMA}},
            messages=[{"role": "user", "content": text}])
        self._last_llm = "claude"
        if resp.stop_reason != "end_turn":
            print(f"  ⚠ {ROLES[role]['name']} 패치가 완료되지 않음 ({resp.stop_reason}) — 빈 패치로 진행")
            return [], ""
        raw = next(b.text for b in resp.content if b.type == "text")
        return json.loads(raw).get("ops", []), raw

    def run_visual_scene_loop(self, phase: Phase) -> None:
        """6단계: 씬마다 코어 4명 + 게이트가 깨운 조건부 역할, 끝에 잠금 직전 역할 → 샷 리스트 잠금 → PD 결정(그대로) → 바이블."""
        import scene_loop
        st = scene_loop.init(self.out_dir)
        print(f"\n\033[1m▶ 씬 루프 시작: 씬 {len(st['scenes'])}개\033[0m")
        while not scene_loop.next_step(st).get("done"):
            step = scene_loop.next_step(st)
            role = step["role"]
            prompt = scene_loop.prompt_for(self.out_dir, st, role)
            print(f"  · {'씬 ' + str(step['scene']) if step['scene'] else '잠금 직전'} {ROLES[role]['name']} ({step['kind']})")
            import time
            t0 = time.monotonic()
            self._last_in_chars = None
            ops, raw = self._ops_call(role, prompt)
            dt = None if self.dry_run else time.monotonic() - t0
            n, rej = scene_loop.apply_ops(st, role, ops)
            scene_loop.record_call(st, role, prompt, raw, n, len(rej), in_total=self._last_in_chars, latency=dt)
            for r in rej:
                print(f"    ✗ 권한 밖 변경 거부: {r['op']['field']} — {r['reason']}")
            scene_loop.advance(st, role)
            scene_loop.save(self.out_dir, st)
        data = scene_loop.lock(self.out_dir, st)
        (self.out_dir / "06_엘리먼트북.md").write_text(element_book(data), encoding="utf-8")
        import metrics
        metrics.snapshot(self.out_dir, "6단계 잠금")
        self._log(f"_(씬 루프: {scene_loop.status(st).splitlines()[0]} → 06_샷리스트.json)_")
        self._decide(phase)
        role, filename, instr = phase.deliverable
        instr += " 06_샷리스트.json(씬 루프 결과)과 'PD 결정 사항'을 그대로 반영한다."
        doc = self._turn(role, instr, long=True, kind="deliverable")
        (self.out_dir / filename).write_text(doc, encoding="utf-8")
        import sound
        sp = sound.plan(self.out_dir, dry_run=self.dry_run)
        self._log(f"_(음향 감독: 사운드 플랜 — 음악 큐 {len(sp['music_cues'])}개, 배경음 {len(sp['ambience'])}개, 효과음 {len(sp['sfx'])}개)_")
        self._human_feedback(phase)

    def build_shotlist(self) -> dict:
        """조연출이 비주얼 바이블과 시나리오를 바탕으로 생성용 샷 리스트(JSON)를 만든다."""
        path = self.out_dir / "06_샷리스트.json"
        print("\n\033[1m▶ 조연출 (샷 리스트 작성)\033[0m")
        if self.dry_run:
            data = {
                "style_prompt": "cinematic, 35mm film look, muted teal and amber palette",
                "palette": [{"name": "faded red", "hex": "#A23B32", "use": "부스·그리움"}, {"name": "sodium amber", "hex": "#D98E3A", "use": "가로등"}],
                "color_script": [{"scene": 1, "dominant": "sodium amber", "hex": "#4A3A2A", "mood": "그리움"}],
                "look_bible": {"camera": "ARRI ALEXA 35", "lens": "Cooke S4 spherical primes 32/50/85mm lens",
                               "film_stock": "shot on 35mm Kodak Vision3 500T film", "lut": "LUT-01 Hollywood Warm Master",
                               "aspect": "16:9", "codes": ["CAM-D004", "LNS-003", "FS-001", "LUT-01", "GS143"]},
                "negative_prompt": "text, watermark, logo, extra fingers, distorted face",
                "characters": [{
                    "name": "노인", "summary": "부스를 지키는 마지막 사람", "voice": "70대 남성, 낮고 느린 목소리",
                    "attributes": {"age_body": "man in his early 70s, short, slightly hunched", "face": "long oval face, deep-set eyes",
                                   "hair": "short silver-grey hair", "skin": "tanned weathered skin",
                                   "distinctive": "thin gold-rimmed glasses"},
                    "outfits": [{"id": "cardigan", "scenes": [1], "description": "faded navy cardigan, white shirt, grey slacks"}]}],
                "locations": [{
                    "name": "공중전화 부스", "summary": "사라져 가는 연결의 장소",
                    "attributes": {"structure": "single phone booth on a narrow street corner", "materials": "rusted red steel, scratched plexiglass",
                                   "landmarks": "faded payphone sign", "palette": "faded red, concrete grey", "era": "contemporary Seoul"},
                    "variants": [{"id": "dusk", "scenes": [1], "time_of_day": "dusk", "weather": "clear",
                                  "lighting": "warm sodium streetlight from right"}],
                    "floor_plan": "booth on the north-east corner, street runs east-west along the south side; camera A: south sidewalk facing north (main), "
                                  "camera B: inside the booth facing south (reverse)",
                    "reverse_angle": False}],
                "props": [{
                    "name": "동전 지갑", "summary": "아내의 유품",
                    "attributes": {"shape_size": "palm-sized coin purse", "color": "dark chestnut brown with brass clasp",
                                   "material": "cracked leather", "details": "initials embossed in the corner"},
                    "states": [{"id": "worn", "scenes": [1], "condition": "worn but intact"}]}],
                "shots": [
                    {"shot_id": f"S01-{i:02d}", "scene": 1, "summary": "모의 샷", "tier": "key" if i == 1 else "general",
                     "duration_sec": 8, "characters": ["노인"], "location": "공중전화 부스", "props": ["동전 지갑"],
                     "emotion": "그리움", "camera": "medium shot, 35mm, eye level, slow push-in",
                     "lighting": "warm sodium streetlight from right, soft shadows", "continuity": "",
                     "blocking": "old man screen-right facing left toward the booth; camera on the street side of the axis",
                     "performance": "starts glancing at the booth, takes one hesitant step, ends with a hand resting on the door; "
                                    "micro-expression: lips press together, one slow exhale",
                     "start_frame": "medium shot, old man screen-right in profile, booth screen-left",
                     "end_frame": "medium shot, old man's hand on the booth door, face in three-quarter view",
                     "chain_from_previous": i == 2,
                     "shot_role": ["establishing", "main", "reaction"][i - 1], "onscreen_text": "",
                     "techniques": [["CW002", "LT065", "CP077"], ["CW005", "LT065", "ED103"], ["CW007", "LT045", "ED098"]][i - 1],
                     "image_prompt": "old phone booth at dusk",
                     "video_prompt": "slow push-in on an old phone booth at dusk",
                     "dialogue": [{"character": "노인", "line": "아직 여기 있구먼.", "delivery": "낮게, 혼잣말처럼"}] if i == 1 else [],
                     "sfx": "traffic ambience", "music_cue": "none"}
                    for i in range(1, 4)
                ],
            }
        else:
            instruction = (
                "[이번 발언]\n당신은 지금 '조연출'입니다.\n할 일: 최종 시나리오와 비주얼·사운드 바이블을 바탕으로 "
                "AI 이미지·영상·음성 생성에 바로 쓸 샷 리스트를 만든다. 시나리오의 모든 씬을 빠짐없이 샷으로 나눈다. "
                "한 샷은 5~10초. 바이블에서 정한 핵심 컷은 tier를 key로, 나머지는 general로 한다. "
                "image_prompt와 video_prompt는 영어로 쓰고, 인물 외형은 characters의 visual_prompt와 일치시킨다. "
                "dialogue의 대사는 시나리오의 한국어 대사를 그대로 쓴다.\n"
                "최종 영상 품질 규칙: (1) 한 컷에는 한 가지 행동과 한 가지 카메라 무빙만. "
                "(2) video_prompt는 '주체 + 행동 + 카메라 무빙' 순으로 짧고 명확하게, 보이는 것만 쓴다. "
                "(3) 같은 씬의 lighting 문구는 모든 컷에서 동일하게. "
                "(4) 인물·장소·소품은 엘리먼트로 한 번만 정의하고 컷에서는 이름으로만 참조한다. "
                "엘리먼트는 작품 내내 변하지 않는 고정 요소(attributes)와 씬 구간별 변형(캐릭터 outfits, 장소 variants, 소품 states)으로 나눈다. "
                "고정 요소는 구체적이고 측정 가능하게(색 이름, 길이, 위치) 쓰고, 변형의 scenes에는 시나리오의 모든 해당 씬 번호를 빠짐없이 넣는다. "
                "인물끼리는 실루엣·헤어·의상 색이 확실히 구분되게 한다. "
                "(5) continuity에 앞 컷과 맞춰야 할 점을 적는다. "
                "(6) 컷 길이는 편집 여유를 위해 대사·동작보다 1~2초 길게. "
                "(7) 각 씬의 첫 컷은 공간을 보여 주는 설정 컷으로. "
                "(8) 앞 컷의 동작이 그대로 이어지는 컷(같은 위치에서 계속 걷기 등)만 chain_from_previous를 true로, 앵글이 바뀌는 컷은 false. "
                "(9) performance는 감독의 연기 디렉션을 영어로: 시작 상태 → 행동 동사 → 끝 상태, 미세 표정. 결과 형용사(sad) 대신 보이는 행동. "
                "(10) start_frame·end_frame은 카메라 감독의 시작·끝 구도(샷 크기, 인물 위치·자세). 콘티 image_prompt는 start_frame 순간을 그린다. "
                "(11) lighting은 조명감독의 순서로: 셋업 이름 → 키 라이트 광원·방향 → 빛의 질 → 색온도 → 대비비 → 보조광·림·실용 광원 → 분위기. "
                "(12) 장르 가이드가 있으면 style_prompt에 장르의 색·그레이드 어휘를, negative_prompt에 장르 네거티브를 더한다(회의 결정과 충돌하면 결정이 우선). "
                "'cinematic', '4K' 같은 막연한 말 대신 보이는 것(광원, 렌즈, 무빙)을 쓴다. "
                "(13) shot_role로 커버리지를 설계한다: 대사 씬마다 reaction 또는 insert 컷을 하나 이상 두고(보통 general, 정지 화면으로 충분하면 그렇게), "
                "편집감독이 길이를 조절하고 대사 사이를 덮을 수 있게 한다. "
                "(15) palette는 미술감독의 작품 팔레트(색 이름+hex+쓰임), color_script는 씬마다 지배 색(hex는 화면 평균에 가까운 밝기로)과 감정. "
                "(16) 장소의 floor_plan에 방위 기준 배치와 이름 붙인 카메라 위치를 쓰고 blocking의 축과 맞춘다. 마주 보는 대화가 있는 장소는 reverse_angle을 true로, "
                "리버스 컷의 camera에는 'reverse'를 쓴다. "
                "(14) 화면 속 글자는 onscreen_text에만 쓰고 image_prompt·video_prompt에는 글자를 넣지 않는다(빈 간판·빈 화면으로). "
                "(17) Cinematique 3단 분리: image_prompt(S1 키프레임)에는 샷 크기·앵글·렌즈·광원·색온도·질감만 쓰고 dolly·pan·tracking·zoom·rack focus·slow motion 같은 "
                "시간·동작 어휘를 넣지 않는다. video_prompt(S2 모션)에는 외형·배경·조명을 다시 쓰지 않고 피사체의 단일 동작 하나와 카메라 한 축의 무빙과 속도만, "
                "끝에 'holds still for the final 0.5 seconds'처럼 끝점 정지를 쓴다. 정지 컷은 'locked-off, no camera movement'. "
                "(18) 렌즈는 '50mm lens', 필름은 'shot on 35mm film'으로 구분해 쓴다(숫자 단독 'NNmm' 금지). "
                "(19) look_bible에 카메라·렌즈군·필름 스톡·LUT·화면비를 한 번 잠그고(회의 결정), 컷마다 바꾸지 않는다. "
                "(20) techniques에 컷마다 기법 코드 2~5개를 적는다(00_시네마틱사전.md). 씬은 마스터(설정)→커버리지→인서트 뼈대로(EDT-01), "
                "대화 커버리지는 180도 축과 아이라인을 지키고(ED095·ED096), 편집 연결 의도(ED098 J컷, ED103 컷 온 액션, ED104 스매시 컷 등)를 코드로 남긴다. "
                "(21) 04_시나리오.md '## 스토리 장치' 표의 심는 씬·회수 씬마다 그 장치를 보여 주는 컷 하나 이상의 techniques에 같은 ST 코드를 넣는다(SA-09)."
            )
            with self.client.beta.messages.stream(
                model=MODEL,
                max_tokens=64000,
                betas=BETAS,
                fallbacks="default",
                system=SYSTEM_PROMPT,
                output_config={"effort": self.writing_effort,
                               "format": {"type": "json_schema", "schema": SHOTLIST_SCHEMA}},
                messages=self._messages(instruction),
            ) as stream:
                msg = stream.get_final_message()
            if msg.stop_reason != "end_turn":
                raise RuntimeError(f"샷 리스트 생성이 완료되지 않았습니다 (stop_reason={msg.stop_reason}).")
            data = json.loads(next(b.text for b in msg.content if b.type == "text"))
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.out_dir / "06_엘리먼트북.md").write_text(element_book(data), encoding="utf-8")
        print(f"\033[32m💾 저장: {self.out_dir / '06_엘리먼트북.md'}\033[0m")
        key = sum(1 for s in data["shots"] if s["tier"] == "key")
        print(f"샷 {len(data['shots'])}개 (핵심 {key}, 일반 {len(data['shots']) - key})")
        print(f"\033[32m💾 저장: {path}\033[0m")
        self._log(f"_(조연출: 샷 리스트 {len(data['shots'])}개 작성 → 06_샷리스트.json)_")
        return data

    def run(self, only: list[str] | None = None) -> None:
        if not (self.out_dir / "media" / "pd" / "llm_plan.json").exists():
            data = llm.plan(self.out_dir)  # PD가 LLM 배분을 먼저 정한다 (모드는 credit_policy.json의 llm.pd_mode)
            print("\n" + llm.plan_text(data))
            self._log("_(PD: " + llm.plan_text(data).splitlines()[0] + ")_", kind="note", role="pd")
        for phase in PHASES:
            if only and phase.key not in only:
                continue
            self.run_phase(phase)
        print(f"\n완료. 결과물 폴더: {self.out_dir}")
