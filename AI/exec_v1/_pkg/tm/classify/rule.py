"""텍스트 1개를 카테고리로 분류한다 (룰베이스).

카테고리:
  TAG          심볼에 매칭되는 메인 태그 (AV195, FT12, TIE03)
  SPEC         보조 스펙/상태 (LP), (F.C), (N.O)
  LINE_SIZE    배관 사이즈 (3/4", 1/2", DN50)
  PIPE_ID      배관 라인 ID (DR11, P-1001-A, L-100-CS)
  FLOW_DIR     흐름/방향 (TO, FROM, UP, DN, OUT)
  HEADER       도면 메타 (REV, SHEET, P&ID, TITLE)
  UNIT         단위/규격 (PSIG, BAR, TYP, ASME)
  PURE_NUMBER  숫자만 (100, 0.5)
  NOTE         긴 문장/주석
  UNKNOWN      위 어디에도 안 걸린 것 (보수적으로 매칭 후보)

매칭 후보로 쓸 카테고리: TAG, SPEC, UNKNOWN
제외 카테고리: 그 외
"""
from __future__ import annotations

import re

from .dictionaries import (
    FLOW_DIR_TOKENS,
    HEADER_TOKENS,
    TAG_PREFIXES,
    UNIT_TOKENS,
)


# 매칭 후보로 쓸 카테고리
MATCHABLE = {"TAG", "SPEC", "UNKNOWN"}


# ─── 정규식 ───────────────────────────────────────
_RE_PURE_NUMBER = re.compile(r"^[\d\.,]+$")
_RE_LINE_SIZE = re.compile(
    r"""^(
          \d+(?:[/\.]\d+)?    # 3/4 또는 1.5 또는 12
          \s*[\"']?           # 옵션 inch 마크
        |DN\s*\d+              # DN50 / DN 100
        |\d+\s*MM
        |\d+\s*M
        |\d+\s*IN
        )$""",
    re.IGNORECASE | re.VERBOSE,
)
_RE_PIPE_ID = re.compile(
    r"""^(
          DR\d+                # DR11
        |[A-Z]{1,3}-\d+(?:-[A-Z0-9]+)*   # P-1001-A, L-100-CS
        )$""",
    re.IGNORECASE | re.VERBOSE,
)
_RE_SPEC_PAREN = re.compile(r"^\(.{1,8}\)$")          # (LP) (F.C) (N.O) — 짧은 것만
_RE_TAG = re.compile(r"^([A-Z]{1,4})(\d{1,5})([A-Z]{0,3})$")


def classify(text: str) -> str:
    """텍스트 1개의 카테고리를 반환."""
    if not text:
        return "UNKNOWN"

    s = text.strip()
    s_upper = s.upper()

    # 1) 단순 숫자 (라인 사이즈/배관 ID 보다 더 단순 케이스 먼저)
    if _RE_PURE_NUMBER.match(s):
        return "PURE_NUMBER"

    # 2) 라인 사이즈
    if _RE_LINE_SIZE.match(s):
        return "LINE_SIZE"

    # 3) 배관 ID
    if _RE_PIPE_ID.match(s_upper):
        return "PIPE_ID"

    # 4) 괄호 보조 스펙
    if _RE_SPEC_PAREN.match(s):
        return "SPEC"

    # 5) HEADER 사전
    if s_upper in HEADER_TOKENS:
        return "HEADER"

    # 6) UNIT 사전
    if s_upper in UNIT_TOKENS:
        return "UNIT"

    # 7) FLOW DIR 사전
    if s_upper in FLOW_DIR_TOKENS:
        return "FLOW_DIR"

    # 8) NOTE — 길이 많거나 공백 다수
    if len(s) > 30 or s.count(" ") >= 3:
        return "NOTE"

    # 9) TAG 패턴 (prefix 알려진 거면 더 신뢰, 모르더라도 패턴만 맞으면 TAG 후보)
    m = _RE_TAG.match(s_upper)
    if m:
        prefix = m.group(1)
        if prefix in TAG_PREFIXES:
            return "TAG"
        # prefix 가 사전에 없어도 패턴 일치 — 일단 TAG 로 (도면별 prefix 다양함)
        return "TAG"

    return "UNKNOWN"


def classify_all(texts: list[dict]) -> list[dict]:
    """텍스트 리스트의 각 항목에 'category' 필드 추가 (in-place 아닌 복사)."""
    out = []
    for t in texts:
        c = classify(t["text"])
        out.append({**t, "category": c})
    return out


def category_counts(texts: list[dict]) -> dict:
    from collections import Counter
    return dict(Counter(t["category"] for t in texts))
