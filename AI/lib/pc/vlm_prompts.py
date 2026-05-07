"""§G-1.5 — VLM prompt 변형 모음 (v1 baseline / v2_text / v2_image).

각 변형:
- SYSTEM: 모델 역할 + 규칙
- USER_TMPL: 입력 후보 + 질문 (format string)
- FEW_SHOT_TEXT: 텍스트만 — image_token 안 씀
- FEW_SHOT_IMAGES: (image_path, label) — multi-image prompt 필요

거리 임계: A ≤80px, C ≤30px (Stage 1 hyperparam)
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


# ──────────────────────────────────────────────────────────────
# v1 — baseline (현재 11_qwen_eval.py 의 기존 prompt 재현)
# ──────────────────────────────────────────────────────────────

V1_SYSTEM = """당신은 P&ID(Piping & Instrumentation Diagram) 도면 분석 전문가입니다.
주어진 크롭 이미지에는:
- 빨간 원 + 화살표: 배관의 한쪽 끝점 (이게 어디에 연결되어야 하는지 알아내야 함)
- 마젠타 굵은 선: 분석 대상 배관
- 청록색 선: 인접한 다른 배관들 (T-junction 후보)
- 파란 사각형: 검출된 심볼 (S0, S1, ... id 라벨)

빨간 끝점이 어디에 연결되어야 하는지 4지선다로 답하세요.
규칙:
1. 응답은 JSON 만, 다른 텍스트 금지
2. type 은 반드시 A/B/C/D 중 하나
3. type=A 면 detail 은 후보 심볼 id (예 "S5"), 후보 리스트에 없으면 "missing"
4. type=C 면 detail 은 인접 polyline id (예 "P122")
5. type=B 면 detail 은 도면 밖 reference 텍스트 (예 "P-203", 모르면 "")
6. type=D 면 detail 은 ""
"""

V1_USER_TMPL = """후보 심볼 (파란 사각형): {sym_list}
후보 인접 배관 (청록색 선): {pipe_list}

빨간 원으로 표시된 배관 끝점이 어디에 연결되어야 합니까?

선택지:
A) symbol_near - 후보 심볼과 직접 연결
B) off_page_reference - 도면 밖으로 나가는 reference
C) t_junction - 다른 배관과 T 분기
D) noise - 진짜로 끊김 / 잡음

JSON 응답:
{{"type": "A|B|C|D", "detail": "...", "confidence": "high|medium|low"}}"""


# ──────────────────────────────────────────────────────────────
# v2 — Stage 1 개선 (CoT + 거리 임계 + few-shot + calibration)
# 공통 부분
# ──────────────────────────────────────────────────────────────

V2_SYSTEM = """당신은 P&ID 도면 분석 전문가입니다. 빨간 원 + 화살표 = 분석 대상 배관 끝점.

크롭 이미지 안의 시각 요소:
- 마젠타 굵은 선: 분석 대상 배관 (red endpoint 가 이것의 끝)
- 청록색 선: 인접한 다른 배관들 (각각 P{id} 라벨로 식별)
- 파란 사각형: 검출된 심볼 (각각 S{id} 라벨)
- 텍스트: 라벨, 라인 번호, off-page reference 표시 등

분류 규칙 (반드시 거리 우선 판단):
1. **A (symbol_near)**: 빨간 끝점에서 가장 가까운 candidate symbol 의 bbox edge 까지 ≤ 80px 이고, 그것보다 가까운 polyline 이 없을 때
2. **C (t_junction)**: 빨간 끝점에서 가장 가까운 candidate polyline 의 interior 까지 ≤ 30px 이고, polyline 이 끝점 위치를 통과 (t∈(0.1, 0.9)) 일 때
3. **B (off_page_reference)**: 끝점이 crop 의 가장자리에 닿거나, "CONT TO", "FROM", 화살표 텍스트 reference 보일 때
4. **D (noise)**: 위 3가지 조건 어디에도 부합 안 함 — 끝점이 텍스트 위 / 잘못 추출된 fragment

⚠️ **중요**:
- C 가 default 가 아닙니다. polyline 이 멀리 있으면 C 선택하지 마세요.
- 거리 추정이 60-100px 이면 confidence=medium, 100px+ 이면 low. 모든 응답을 high 로 두지 마세요.
- 후보 list 안의 id 만 detail 에 사용하세요 (closed-set).

응답 형식 — JSON 만 (다른 텍스트 금지):
```json
{
  "step1_nearest_sym_dist_px": <정수 추정값>,
  "step2_nearest_pipe_dist_px": <정수 추정값>,
  "step3_reasoning": "<짧은 한 줄>",
  "type": "A|B|C|D",
  "detail": "<S{id} | P{id} | tag string | empty>",
  "confidence": "high|medium|low"
}
```
"""


V2_USER_TMPL = """후보 심볼 (파란 사각형): {sym_list}
후보 인접 배관 (청록색 선): {pipe_list}

빨간 원 끝점의 연결 분석:
- Step 1: 가장 가까운 candidate symbol 까지 거리 (px) 추정
- Step 2: 가장 가까운 candidate polyline interior 까지 거리 (px) 추정
- Step 3: 거리 + 임계 (A:80px, C:30px) 비교 후 reasoning 한 줄
- Step 4: type / detail / confidence 결정

JSON 응답:"""


# ──────────────────────────────────────────────────────────────
# v2_text — text-only few-shot (4 examples, 가상 시나리오 설명)
# ──────────────────────────────────────────────────────────────

V2_TEXT_FEWSHOT = """예시 4개 (각 type 마다 1개):

**예시 A** (symbol_near):
- 후보 sym: [S5, S12]  pipe: [P3]
- 거리 추정: nearest_sym=45px, nearest_pipe=180px
- reasoning: "sym S5 가 45px (≤80) 이고 pipe 180px → A"
- 응답: {"step1_nearest_sym_dist_px": 45, "step2_nearest_pipe_dist_px": 180, "step3_reasoning": "sym 가까움", "type": "A", "detail": "S5", "confidence": "high"}

**예시 B** (off_page_reference):
- 후보 sym: []  pipe: [P10]
- 거리 추정: nearest_sym=N/A, nearest_pipe=200px
- reasoning: "끝점 좌상단 가장자리에 'CONT TO 02-P-203' 텍스트 보임 → B"
- 응답: {"step1_nearest_sym_dist_px": 999, "step2_nearest_pipe_dist_px": 200, "step3_reasoning": "boundary text reference", "type": "B", "detail": "P-203", "confidence": "medium"}

**예시 C** (t_junction):
- 후보 sym: [S46]  pipe: [P22, P56]
- 거리 추정: nearest_sym=120px, nearest_pipe=5px
- reasoning: "P56 가 5px (≤30) interior 통과 → C"
- 응답: {"step1_nearest_sym_dist_px": 120, "step2_nearest_pipe_dist_px": 5, "step3_reasoning": "polyline interior touch", "type": "C", "detail": "P56", "confidence": "high"}

**예시 D** (noise):
- 후보 sym: []  pipe: [P15]
- 거리 추정: nearest_sym=N/A, nearest_pipe=250px
- reasoning: "모든 후보 멀고 가장자리도 아님 → D"
- 응답: {"step1_nearest_sym_dist_px": 999, "step2_nearest_pipe_dist_px": 250, "step3_reasoning": "all far, isolated", "type": "D", "detail": "", "confidence": "low"}

이제 본 문제:
"""


# ──────────────────────────────────────────────────────────────
# v2_image — image few-shot (실제 crop 4개 — 거리 검증된 케이스)
# ──────────────────────────────────────────────────────────────

V2_IMAGE_FEWSHOT_INTRO = "예시 4개 (실제 P&ID crop 으로 학습):"

# (image_path relative to ROOT, type, label_text, response_dict)
V2_IMAGE_FEWSHOT = [
    {
        "image": "data/dangling_crops/dxf2/partial/crop_009_pipe49_b_group_partial.png",
        "type": "A",
        "label": "예시 A (symbol_near): 빨간 끝점에서 sym S59 가 약 50px, pipe 들 모두 100px+. → A: S59",
        "response": {
            "step1_nearest_sym_dist_px": 52,
            "step2_nearest_pipe_dist_px": 130,
            "step3_reasoning": "sym S59 가 ≤80px, pipe 더 멀음",
            "type": "A", "detail": "S59", "confidence": "high"
        },
    },
    {
        "image": "data/dangling_crops/dxf1/orphan/crop_002_pipe1_a_group_orphan.png",
        "type": "B",
        "label": "예시 B (off_page_reference): 끝점이 crop 우하단 가장자리, 후보 심볼 없음. → B",
        "response": {
            "step1_nearest_sym_dist_px": 999,
            "step2_nearest_pipe_dist_px": 200,
            "step3_reasoning": "boundary 근처, 후보 없음",
            "type": "B", "detail": "", "confidence": "medium"
        },
    },
    {
        "image": "data/dangling_crops/dxf2/partial/crop_007_pipe42_a_group_partial.png",
        "type": "C",
        "label": "예시 C (t_junction): 빨간 끝점이 청록색 polyline P56 의 interior 에 정확히 닿음 (d=0). → C: P56",
        "response": {
            "step1_nearest_sym_dist_px": 240,
            "step2_nearest_pipe_dist_px": 0,
            "step3_reasoning": "P56 interior d=0, T-junction 명백",
            "type": "C", "detail": "P56", "confidence": "high"
        },
    },
    {
        "image": "data/dangling_crops/dxf3/partial/crop_000_pipe10_a_group_partial.png",
        "type": "D",
        "label": "예시 D (noise): 후보 심볼 없음, polyline 들 모두 200px+, 가장자리도 아님. → D",
        "response": {
            "step1_nearest_sym_dist_px": 999,
            "step2_nearest_pipe_dist_px": 260,
            "step3_reasoning": "모든 후보 ≥200px, 격리된 fragment",
            "type": "D", "detail": "", "confidence": "low"
        },
    },
]


# ──────────────────────────────────────────────────────────────
# 공용 헬퍼
# ──────────────────────────────────────────────────────────────

def build_user_prompt(sym_ids, pipe_ids, version: str) -> str:
    sl = ", ".join(f"S{s}" for s in sym_ids) if sym_ids else "(없음)"
    pl = ", ".join(f"P{p}" for p in pipe_ids) if pipe_ids else "(없음)"
    if version == "v1":
        return V1_USER_TMPL.format(sym_list=sl, pipe_list=pl)
    return V2_USER_TMPL.format(sym_list=sl, pipe_list=pl)


def get_system_prompt(version: str) -> str:
    if version == "v1":
        return V1_SYSTEM
    return V2_SYSTEM


def build_messages(image, sym_ids, pipe_ids, version: str) -> list:
    """Qwen messages 빌드. v2_text / v2_image 별로 few-shot 포함 여부 다름."""
    system = get_system_prompt(version)
    user_prompt = build_user_prompt(sym_ids, pipe_ids, version)

    if version == "v1":
        return [
            {"role": "system", "content": [{"type": "text", "text": system}]},
            {"role": "user", "content": [
                {"type": "image", "image": image},
                {"type": "text", "text": user_prompt},
            ]},
        ]

    if version == "v2_text":
        return [
            {"role": "system", "content": [{"type": "text", "text": system}]},
            {"role": "user", "content": [
                {"type": "text", "text": V2_TEXT_FEWSHOT},
                {"type": "image", "image": image},
                {"type": "text", "text": user_prompt},
            ]},
        ]

    if version == "v2_image":
        # multi-image prompt: 4 example images + label + then target
        import json as _json
        content = [{"type": "text", "text": V2_IMAGE_FEWSHOT_INTRO}]
        for ex in V2_IMAGE_FEWSHOT:
            ex_path = ROOT / ex["image"]
            content.append({"type": "image", "image": str(ex_path)})
            content.append({"type": "text",
                            "text": ex["label"] + "\n응답: " + _json.dumps(ex["response"], ensure_ascii=False)})
        # target
        content.append({"type": "text", "text": "\n이제 본 문제:"})
        content.append({"type": "image", "image": image})
        content.append({"type": "text", "text": user_prompt})
        return [
            {"role": "system", "content": [{"type": "text", "text": system}]},
            {"role": "user", "content": content},
        ]

    raise ValueError(f"unknown version: {version}")
