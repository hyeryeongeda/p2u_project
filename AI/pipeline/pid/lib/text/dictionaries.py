"""P&ID 텍스트 분류용 사전들. 룰베이스 분류기에서 참조한다."""

# ─── HEADER (도면 메타데이터) ────────────────────────
HEADER_TOKENS = {
    "P&ID", "PID", "DRAWING", "DWG", "DRAWING NO", "DWG NO",
    "REV", "REVISION", "REV.",
    "SHEET", "SH", "SH.", "OF",
    "TITLE", "PROJECT", "CLIENT",
    "DATE", "BY", "CHK", "CHECKED", "APPR", "APPROVED",
    "SCALE", "N.T.S", "NTS",
    "NO.", "NO",
}

# ─── UNIT / 규격 ────────────────────────────────────
UNIT_TOKENS = {
    "PSIG", "PSI", "PSIA", "BAR", "BARG", "KPA", "MPA", "ATM",
    "MM", "M", "CM", "IN", "FT",
    "C", "F", "K", "°C", "°F",
    "TYP", "MAX", "MIN", "AVG",
    "ASME", "ANSI", "API", "ISO", "DIN",
    "CS", "SS", "316L", "304L",
}

# ─── 흐름/방향 ─────────────────────────────────────
FLOW_DIR_TOKENS = {
    "TO", "FROM", "UP", "DN", "DOWN", "IN", "OUT",
    "INLET", "OUTLET", "DRAIN", "VENT", "BYPASS",
}

# ─── 잘 알려진 P&ID 태그 prefix (ISA-5.1 + 도메인 관찰) ───
TAG_PREFIXES = {
    # Valves / actuators
    "AV", "CV", "MV", "FV", "PV", "TV", "LV", "ACV", "PCV", "PSV", "TCV",
    "HV", "XV", "XS", "SOV", "SV", "BV", "GV", "NV", "RV",
    # Flow
    "FT", "FI", "FIC", "FY", "FQ", "FE", "FAH", "FAL",
    # Pressure
    "PT", "PI", "PIC", "PY", "PAH", "PAL", "PDT", "PDI",
    # Temperature
    "TT", "TI", "TIC", "TY", "TE", "TAH", "TAL",
    # Level
    "LT", "LI", "LIC", "LY", "LSL", "LSH", "LAH", "LAL",
    # Analysis
    "AT", "AI", "AIC", "AY",
    # Position / sequence / actuator
    "ZT", "ZS", "ZSC", "ZSO", "HS", "YL",
    # 도면에서 관찰된 것
    "TIE",  # tie-in
    "ESH",  # ESH 시리즈
    "DI", "CM", "GF",  # 도면 특화
}
