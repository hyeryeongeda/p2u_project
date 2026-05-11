"""M6 클래스 매핑 — class_hint / manual code → 상위 카테고리 (7클래스).

이 매핑은 P0 학습 데이터 생성 + M5 통합 (prefix-class 매칭 룰) 양쪽에서 공유.
"""

# 상위 카테고리 → class_id
# 주의: id 0~6 은 cls_v1 7-class 모델 출력 그대로 (재학습 전엔 유지).
# PUMP(7) 은 hybrid (text-prefix) 가 반환할 수 있는 가상 카테고리 — cls_v1 모델은 PUMP 를
# 출력하지 않음 (재학습 시 5-class 로 재조직 예정).
CATEGORY_TO_ID: dict[str, int] = {
    "VALVE":      0,
    "INSTRUMENT": 1,
    "FITTING":    2,
    "EQUIPMENT":  3,
    "ALARM":      4,
    "TANK":       5,
    "OTHER":      6,
    "PUMP":       7,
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
    "DAMPER(AIR)":           "EQUIPMENT",
    "ESH_Bubble Capture_BC": "EQUIPMENT",
    "BC":                    "EQUIPMENT",   # manual code

    # PUMP (FE 가 별도 이미지 보유 — EQUIPMENT 에서 분리)
    "PUMP(BELLOWS)":         "PUMP",
    "ESH_belp":              "PUMP",
    "BP":                    "PUMP",        # manual code (bellows pump)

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


# Standalone 텍스트-심볼 prefix → 카테고리.
# 이 prefix 의 텍스트는 별도 graph 노드 (bbox = text bbox) 로 변환.
# 검출 박스에 매칭 안 시킴 — 텍스트 자체가 심볼/포인트 표기.
STANDALONE_TEXT_PREFIXES: dict[str, str] = {
    "EXH":  "EXHAUST",       # exhaust 출구
    "DI":   "DRAIN_INLET",   # drain inlet
    "AIRP": "AIR_PIPE",      # air pipe
    "C":    "CHEMICAL",      # *C01, C01 chemical/cleaning point (%%C 는 ∅ pipe size 라 별개)
}


# M5 통합용: TAG prefix → 기대 class
# 텍스트가 "FCV04" 같은 패턴이면 prefix "FCV" 추출 후 이 사전으로 카테고리 결정.
# 모호한 prefix (A, C, EXH, LD, SL, CF) 는 의도적 미매핑 — cls_v1 폴백.
TAG_PREFIX_TO_CATEGORY: dict[str, str] = {
    # VALVE
    "AV": "VALVE", "CV": "VALVE", "MV": "VALVE", "FV": "VALVE", "BV": "VALVE",
    "ACV": "VALVE", "PCV": "VALVE", "TCV": "VALVE", "LCV": "VALVE", "FCV": "VALVE",
    "TOV": "VALVE",

    # INSTRUMENT
    "FT": "INSTRUMENT", "FI": "INSTRUMENT", "FE": "INSTRUMENT", "FS": "INSTRUMENT",
    "FIT": "INSTRUMENT",
    "PT": "INSTRUMENT", "PI": "INSTRUMENT",
    "TT": "INSTRUMENT", "TI": "INSTRUMENT", "TE": "INSTRUMENT",
    "LT": "INSTRUMENT", "LI": "INSTRUMENT", "LS": "INSTRUMENT",
    "AT": "INSTRUMENT", "AI": "INSTRUMENT",
    "DP": "INSTRUMENT",  # differential pressure
    "CM": "INSTRUMENT",  # concentration meter
    "LKS": "INSTRUMENT", # leak sensor

    # EQUIPMENT
    "HT": "EQUIPMENT",   # heater
    "BC": "EQUIPMENT",   # bubble capture

    # PUMP
    "BP": "PUMP",        # bellows pump
    "NP": "PUMP",        # pump
    "P": "PUMP",         # pump (1자 prefix — P03 등)

    # OTHER
    "TIE": "OTHER",      # 연결 점
}


# ============================================================
# FINE — gold 검수 데이터의 fine-grained 분류 (확장판)
# ============================================================
# 사람 검수 gold (semes/data/semes_data/dxf_label_gold/) 의 모든 의미있는 클래스를
# 정규화. palette 12 + 실 도면 변종 흡수 = 31 클래스 + OTHER 폴백.
# 비슷한 시각 variant (PT_similar_2/3, Level_Sensor_2) 는 같은 클래스로 합침.
# 추론 후 후처리로 5-key (VALVE/PUMP/TANK/EQUIPMENT/INSTRUMENT) FE 카테고리 매핑.

FINE_CLASSES: list[str] = [
    # VALVE 13종
    "Normal_Open_Air_Valve",
    "Normal_Close_Air_Valve",
    "Normal_Open_Manual_Valve",        # gold "Value" 오타 수정
    "Normal_Close_Manual_Valve",
    "3way_Valve",                      # gold "3way_value"
    "4way_Valve",                      # gold "4way_value"
    "Normal_Close_Flow_Valve",
    "Flow_Constant_Valve",
    "Close_Flow_Constant_Valve",
    "Toggle_Valve",
    "Close_Toggle_Valve",
    "Check_Valve",
    "Ball_Valve",

    # PUMP
    "Bellows_Pump",

    # TANK
    "Tank",

    # EQUIPMENT 7종
    "Heater",
    "Chemical_Filter",
    "Bubble_Cutter",
    "Air_Damper",                      # gold "Damper(Air)"
    "Tank_Heater",
    "Vacuum_Generator",                # gold "Vaccum generator" 오타 수정
    "DIW_Gun",                         # gold "DIW Gun" / "DIW Gun 2" 합침

    # INSTRUMENT 4종
    "Concentrator",
    "Pressure_Transmitter",            # gold PT 변종 4종 합침
    "Level_Sensor",                    # gold Level Sensor 변종 3종 합침
    "Leak_Detector",

    # FITTING
    "Orifice",

    # MISC
    "Supply_System",                   # CCSS

    # NOISE — 도형 4종 (Triangle/Trapezoid/Rectangle/Circle) 합침.
    # v1 에서 도형이 의미있는 클래스에 over-predict 노이즈 만들어 v2 에서 통합.
    "Shape_Noise",
]

FINE_TO_ID: dict[str, int] = {c: i for i, c in enumerate(FINE_CLASSES)}
ID_TO_FINE: dict[int, str] = {i: c for c, i in FINE_TO_ID.items()}

# Gold annotation 의 class 필드 → FINE 정규화 (읽을 때만 변환).
# 매핑 없으면 None → OTHER 폴백.
GOLD_TO_FINE: dict[str, str] = {
    # palette 10
    "Normal Open Air Valve":     "Normal_Open_Air_Valve",
    "Normal Close Air Valve":    "Normal_Close_Air_Valve",
    "3way_value":                "3way_Valve",
    "4way_value":                "4way_Valve",
    "Bellows pump":              "Bellows_Pump",
    "Tank":                      "Tank",
    "Heater":                    "Heater",
    "Chemical Filter":           "Chemical_Filter",
    "Bubble Cutter":             "Bubble_Cutter",
    "Concentrator":              "Concentrator",
    # Manual Valve 2종 (오타 보정)
    "Normal Open Manual Value":  "Normal_Open_Manual_Valve",
    "Normal Close Manual Value": "Normal_Close_Manual_Valve",
    # Flow Valve / Toggle / Check / Ball
    "Normal Close Flow Value":   "Normal_Close_Flow_Valve",
    "Flow Constant Valve":       "Flow_Constant_Valve",
    "Close Flow Constant Valve": "Close_Flow_Constant_Valve",
    "Toggle Valve":              "Toggle_Valve",
    "Close Toggle Valve":        "Close_Toggle_Valve",
    "Check Valve":               "Check_Valve",
    "Ball Valve":                "Ball_Valve",
    # Equipment 추가
    "Damper(Air)":               "Air_Damper",
    "Tank Heater":               "Tank_Heater",
    "Vaccum generator":          "Vacuum_Generator",
    "DIW Gun":                   "DIW_Gun",
    "DIW Gun 2":                 "DIW_Gun",                 # variant 합침
    # Instrument 변종 (시각적 유사 → 같은 클래스로 합침)
    "Pressure Transmitter (No Alarm)": "Pressure_Transmitter",
    "PT similar":                "Pressure_Transmitter",
    "PT [similar] 2":            "Pressure_Transmitter",
    "PT [similar] 3":            "Pressure_Transmitter",
    "Level Sensor":              "Level_Sensor",
    "Level Sensor 2":            "Level_Sensor",
    "Level Sensor [similar]":    "Level_Sensor",
    "Leak Detector":             "Leak_Detector",
    # Fitting / Misc
    "Orifice":                   "Orifice",
    "Supply System":             "Supply_System",
    # 도형 4종 → Shape_Noise (v2 통합)
    "Triangle":                  "Shape_Noise",
    "triangle":                  "Shape_Noise",
    "Trapezoid":                 "Shape_Noise",
    "Ractangle":                 "Shape_Noise",
    "Rectangle":                 "Shape_Noise",
    "Circle":                    "Shape_Noise",
}

# FINE → FE 5-key 후처리 매핑.
# FE AiGraphSceneMapper.cs:55 가 보는 category 필드용.
FINE_TO_FE_CATEGORY: dict[str, str] = {
    # VALVE
    "Normal_Open_Air_Valve":     "VALVE",
    "Normal_Close_Air_Valve":    "VALVE",
    "Normal_Open_Manual_Valve":  "VALVE",
    "Normal_Close_Manual_Valve": "VALVE",
    "3way_Valve":                "VALVE",
    "4way_Valve":                "VALVE",
    "Normal_Close_Flow_Valve":   "VALVE",
    "Flow_Constant_Valve":       "VALVE",
    "Close_Flow_Constant_Valve": "VALVE",
    "Toggle_Valve":              "VALVE",
    "Close_Toggle_Valve":        "VALVE",
    "Check_Valve":               "VALVE",
    "Ball_Valve":                "VALVE",
    # PUMP
    "Bellows_Pump":              "PUMP",
    # TANK
    "Tank":                      "TANK",
    # EQUIPMENT
    "Heater":                    "EQUIPMENT",
    "Chemical_Filter":           "EQUIPMENT",
    "Bubble_Cutter":             "EQUIPMENT",
    "Air_Damper":                "EQUIPMENT",
    "Tank_Heater":               "EQUIPMENT",    # 또는 TANK? — FE generic 동일
    "Vacuum_Generator":          "EQUIPMENT",
    "DIW_Gun":                   "EQUIPMENT",
    # INSTRUMENT
    "Concentrator":              "INSTRUMENT",
    "Pressure_Transmitter":      "INSTRUMENT",
    "Level_Sensor":              "INSTRUMENT",
    "Leak_Detector":             "INSTRUMENT",
    # FITTING (FE keyword 없음 — generic 도형)
    "Orifice":                   "FITTING",
    # MISC / NOISE — FE 매핑 없음 → OTHER
    "Supply_System":             "OTHER",
    "Shape_Noise":               "OTHER",
    # Generic VALVE fallback (v3 가 valve True 인데 text prefix 매칭 못 했을 때)
    "Valve":                     "VALVE",
}

# TAG prefix → FINE 후보 (학습 0회로 후보 좁히기).
# 확정 후보 (1개) 면 분류기 호출 없이 직접 결정 가능.
# 2 후보면 분류기로 둘 중 결정 (NO vs NC 같은 시각 변종).
TAG_PREFIX_TO_FINE_CANDIDATES: dict[str, list[str]] = {
    "AV":  ["Normal_Open_Air_Valve", "Normal_Close_Air_Valve"],
    "ACV": ["Normal_Open_Air_Valve", "Normal_Close_Air_Valve"],
    "MV":  ["Normal_Open_Manual_Valve", "Normal_Close_Manual_Valve"],
    "FCV": ["Flow_Constant_Valve", "Close_Flow_Constant_Valve"],
    "FV":  ["Normal_Close_Flow_Valve"],
    "TOV": ["Toggle_Valve", "Close_Toggle_Valve"],
    "CV":  ["Check_Valve"],
    "BV":  ["Ball_Valve"],
    "3AV": ["3way_Valve"],
    "4AV": ["4way_Valve"],
    "BP":  ["Bellows_Pump"],
    "NP":  ["Bellows_Pump"],
    "P":   ["Bellows_Pump"],
    "BC":  ["Bubble_Cutter"],
    "GF":  ["Chemical_Filter"],
    "CM":  ["Concentrator"],
    "HT":  ["Heater"],
    "T":   ["Tank"],
    "PT":  ["Pressure_Transmitter"],
    "PI":  ["Pressure_Transmitter"],
    "LT":  ["Level_Sensor"],
    "LI":  ["Level_Sensor"],
    "LS":  ["Level_Sensor"],
    "LKS": ["Leak_Detector"],
    "FT":  ["Pressure_Transmitter"],   # FT 도 transmitter 형태 — 별도 클래스 없음
    "FI":  ["Pressure_Transmitter"],
    "TE":  ["Pressure_Transmitter"],
    "TT":  ["Pressure_Transmitter"],
    "TI":  ["Pressure_Transmitter"],
    # palette 외 (Triangle/Trapezoid 등 도형) 은 매핑 없음
}
