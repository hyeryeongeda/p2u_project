"""M6 클래스 매핑 — class_hint / manual code → 상위 카테고리 (7클래스).

이 매핑은 P0 학습 데이터 생성 + M5 통합 (prefix-class 매칭 룰) 양쪽에서 공유.
"""

# 상위 카테고리 → class_id
CATEGORY_TO_ID: dict[str, int] = {
    "VALVE":      0,
    "INSTRUMENT": 1,
    "FITTING":    2,
    "EQUIPMENT":  3,
    "ALARM":      4,
    "TANK":       5,
    "OTHER":      6,
}

ID_TO_CATEGORY: dict[int, str] = {v: k for k, v in CATEGORY_TO_ID.items()}

# class_hint (dxf2_labels.json) / manual code (importantsymbol) → 카테고리
HINT_TO_CATEGORY: dict[str, str] = {
    # VALVE
    "AV":          "VALVE",
    "CV":          "VALVE",
    "MV":          "VALVE",
    "MV(NO)":      "VALVE",
    "MV(NC)":      "VALVE",
    "ACV":         "VALVE",
    "3AV":         "VALVE",
    "4WAYVALVE":   "VALVE",
    "AV(F.O)":     "VALVE",
    "AV(NO)":      "VALVE",
    "FCV":         "VALVE",
    "GATE":        "VALVE",
    "TOV":         "VALVE",
    "BV":          "VALVE",

    # INSTRUMENT
    "FT":                    "INSTRUMENT",
    "TE":                    "INSTRUMENT",
    "PT":                    "INSTRUMENT",
    "ESH_si_lfi(S)":         "INSTRUMENT",
    "ESH_si_dcs(S)":         "INSTRUMENT",
    "ESH_LEVEL SENSOR-1":    "INSTRUMENT",
    "ESH_concent meter":     "INSTRUMENT",
    "ESH_lk_p(S)":           "INSTRUMENT",
    "CM":                    "INSTRUMENT",  # manual code (concentrator)
    "FI":                    "INSTRUMENT",
    "PI":                    "INSTRUMENT",
    "TI":                    "INSTRUMENT",

    # FITTING
    "ESH_reducer":           "FITTING",
    "ESH_QUICK CONNECTOR":   "FITTING",
    "ESH_DI GUN":            "FITTING",
    "GF":                    "FITTING",     # Gas Filter

    # EQUIPMENT
    "ESH_HEAT EXCHANGER":    "EQUIPMENT",
    "HE":                    "EQUIPMENT",   # manual code
    "PUMP(BELLOWS)":         "EQUIPMENT",
    "DAMPER(AIR)":           "EQUIPMENT",
    "ESH_belp":              "EQUIPMENT",
    "BP":                    "EQUIPMENT",   # manual code (bellows pump)
    "ESH_Bubble Capture_BC": "EQUIPMENT",
    "BC":                    "EQUIPMENT",   # manual code

    # ALARM
    "AA": "ALARM",
    "LA": "ALARM",
    "FA": "ALARM",

    # TANK
    "T":           "TANK",
    "CHEMICAL_TANK": "TANK",

    # OTHER (도면 헤더 / 라벨링 노이즈 / 미식별)
    "Template_A1": "OTHER",
    "WM_A1":       "OTHER",
    "B":           "OTHER",
    "C1":          "OTHER",
    "01":          "OTHER",
    "02":          "OTHER",
    "03":          "OTHER",
    "027":         "OTHER",
}


def hint_to_class_id(hint: str, fallback: str | None = "OTHER") -> int | None:
    """class_hint → class_id. 매핑 없으면 fallback 카테고리 (default=OTHER).
    fallback=None 이면 미매핑은 학습 제외."""
    cat = HINT_TO_CATEGORY.get(hint, fallback)
    if cat is None:
        return None
    return CATEGORY_TO_ID.get(cat)


# M5 통합용: TAG prefix → 기대 class
# (텍스트 매칭 시 prefix 와 매칭된 심볼 class 가 일치하는지 검증할 때 사용)
TAG_PREFIX_TO_CATEGORY: dict[str, str] = {
    "AV": "VALVE", "CV": "VALVE", "MV": "VALVE", "FV": "VALVE",
    "ACV": "VALVE", "PCV": "VALVE", "TCV": "VALVE", "LCV": "VALVE",
    "FT": "INSTRUMENT", "FI": "INSTRUMENT", "FE": "INSTRUMENT",
    "PT": "INSTRUMENT", "PI": "INSTRUMENT",
    "TT": "INSTRUMENT", "TI": "INSTRUMENT", "TE": "INSTRUMENT",
    "LT": "INSTRUMENT", "LI": "INSTRUMENT",
    "AT": "INSTRUMENT", "AI": "INSTRUMENT",
    "HT": "EQUIPMENT",  # heater
    "NP": "EQUIPMENT",  # pump (도면 특화 추정)
    "TIE": "OTHER",     # 연결 점
}
