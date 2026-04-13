"""
현실적인 P&ID 샘플 DXF 생성기
- 탱크 → 펌프 → 밸브 → 열교환기 → 계기 포함
- ISA 5.1 스타일 심볼 블록
- 배관 연결 + 태그번호
"""
import math
import ezdxf
from ezdxf.addons.drawing import matplotlib as mpl_draw

doc = ezdxf.new("R2010")
msp = doc.modelspace()

# ── 레이어 설정 ──
doc.layers.add("EQUIPMENT", color=7)    # 장비 (흰색)
doc.layers.add("VALVE", color=1)        # 밸브 (빨강)
doc.layers.add("PIPE", color=7)         # 배관 (흰색)
doc.layers.add("INSTRUMENT", color=3)   # 계기 (녹색)
doc.layers.add("TEXT", color=2)         # 텍스트 (노랑)
doc.layers.add("ANNOTATION", color=5)   # 주석 (파랑)
doc.layers.add("BORDER", color=8)       # 도면틀 (회색)

# ═══════════════════════════════════════════════════════
# 블록 정의: P&ID 심볼
# ═══════════════════════════════════════════════════════

# ── 탱크 (Tank) ──
tank_blk = doc.blocks.new("TANK_VERTICAL")
# 세로 직사각형 + 상부 반원
tank_blk.add_line((-15, 0), (-15, 40))
tank_blk.add_line((15, 0), (15, 40))
tank_blk.add_line((-15, 0), (15, 0))
tank_blk.add_arc((0, 40), radius=15, start_angle=0, end_angle=180)
# 포트: 하단 출구, 상단 입구
tank_blk.add_line((0, 0), (0, -5))      # 하단 출구
tank_blk.add_line((-15, 30), (-20, 30)) # 좌측 입구
tank_blk.add_attdef("TAG", insert=(0, -10), dxfattribs={"height": 3.0})

# ── 원심 펌프 (Centrifugal Pump) ──
pump_blk = doc.blocks.new("CENTRIFUGAL_PUMP")
# 원 + 삼각형 토출구
pump_blk.add_circle((0, 0), radius=10)
pump_blk.add_line((-10, 0), (-18, 0))    # 흡입구 (좌)
pump_blk.add_line((0, 10), (0, 18))      # 토출구 (상)
# 삼각형 (토출 방향 표시)
pump_blk.add_line((-5, 10), (5, 10))
pump_blk.add_line((-5, 10), (0, 16))
pump_blk.add_line((5, 10), (0, 16))
pump_blk.add_attdef("TAG", insert=(0, -14), dxfattribs={"height": 3.0})

# ── 게이트 밸브 (Gate Valve) ──
gv_blk = doc.blocks.new("GATE_VALVE")
# 나비넥타이 형상
gv_blk.add_line((-6, -6), (0, 0))
gv_blk.add_line((0, 0), (-6, 6))
gv_blk.add_line((-6, -6), (-6, 6))
gv_blk.add_line((6, -6), (0, 0))
gv_blk.add_line((0, 0), (6, 6))
gv_blk.add_line((6, -6), (6, 6))
# 스템 (수직선)
gv_blk.add_line((0, 0), (0, 10))
gv_blk.add_line((-4, 10), (4, 10))
# 포트 (좌우)
gv_blk.add_line((-6, 0), (-12, 0))
gv_blk.add_line((6, 0), (12, 0))
gv_blk.add_attdef("TAG", insert=(0, -10), dxfattribs={"height": 2.5})

# ── 체크 밸브 (Check Valve) ──
cv_blk = doc.blocks.new("CHECK_VALVE")
cv_blk.add_line((-6, -6), (6, 0))
cv_blk.add_line((-6, 6), (6, 0))
cv_blk.add_line((-6, -6), (-6, 6))
cv_blk.add_line((6, -6), (6, 6))
# 포트
cv_blk.add_line((-6, 0), (-12, 0))
cv_blk.add_line((6, 0), (12, 0))
cv_blk.add_attdef("TAG", insert=(0, -10), dxfattribs={"height": 2.5})

# ── 컨트롤 밸브 (Control Valve) ──
ctrl_blk = doc.blocks.new("CONTROL_VALVE")
# 나비넥타이 + 원형 액추에이터
ctrl_blk.add_line((-6, -6), (0, 0))
ctrl_blk.add_line((0, 0), (-6, 6))
ctrl_blk.add_line((-6, -6), (-6, 6))
ctrl_blk.add_line((6, -6), (0, 0))
ctrl_blk.add_line((0, 0), (6, 6))
ctrl_blk.add_line((6, -6), (6, 6))
ctrl_blk.add_line((0, 0), (0, 12))
ctrl_blk.add_circle((0, 17), radius=5)
# 포트
ctrl_blk.add_line((-6, 0), (-12, 0))
ctrl_blk.add_line((6, 0), (12, 0))
ctrl_blk.add_attdef("TAG", insert=(0, -10), dxfattribs={"height": 2.5})

# ── 열교환기 (Shell & Tube Heat Exchanger) ──
hx_blk = doc.blocks.new("HEAT_EXCHANGER")
# 원 (쉘)
hx_blk.add_circle((0, 0), radius=15)
# 내부 S자 곡선 (튜브 표시)
hx_blk.add_arc((0, 5), radius=10, start_angle=180, end_angle=0)
hx_blk.add_arc((0, -5), radius=10, start_angle=0, end_angle=180)
# 포트
hx_blk.add_line((-15, 0), (-22, 0))  # 좌 입구
hx_blk.add_line((15, 0), (22, 0))    # 우 출구
hx_blk.add_line((0, 15), (0, 22))    # 상 (냉각수 입)
hx_blk.add_line((0, -15), (0, -22))  # 하 (냉각수 출)
hx_blk.add_attdef("TAG", insert=(0, -20), dxfattribs={"height": 3.0})

# ── 계기 (Instrument - 원형) ──
inst_blk = doc.blocks.new("INSTRUMENT_CIRCLE")
inst_blk.add_circle((0, 0), radius=7)
# 수평 분할선 (상: 측정 변수, 하: 루프 번호)
inst_blk.add_line((-7, 0), (7, 0))
# 신호선 연결점
inst_blk.add_line((0, -7), (0, -12))
inst_blk.add_attdef("TAG", insert=(0, 2), dxfattribs={"height": 2.5})

# ── 스트레이너 (Strainer / Y형) ──
str_blk = doc.blocks.new("STRAINER_Y")
str_blk.add_line((-8, 0), (8, 0))
str_blk.add_line((0, 0), (0, -10))
str_blk.add_line((-5, -10), (5, -10))
str_blk.add_line((-8, 0), (-14, 0))
str_blk.add_line((8, 0), (14, 0))
str_blk.add_attdef("TAG", insert=(0, 4), dxfattribs={"height": 2.5})


# ═══════════════════════════════════════════════════════
# P&ID 배치 (프로세스 흐름: 좌→우)
# ═══════════════════════════════════════════════════════

# --- 도면틀 ---
msp.add_line((0, 0), (400, 0), dxfattribs={"layer": "BORDER"})
msp.add_line((400, 0), (400, 250), dxfattribs={"layer": "BORDER"})
msp.add_line((400, 250), (0, 250), dxfattribs={"layer": "BORDER"})
msp.add_line((0, 250), (0, 0), dxfattribs={"layer": "BORDER"})

# 제목란
msp.add_line((280, 0), (280, 40), dxfattribs={"layer": "BORDER"})
msp.add_line((280, 40), (400, 40), dxfattribs={"layer": "BORDER"})
msp.add_text("P&ID - SAMPLE PROCESS UNIT", dxfattribs={
    "layer": "ANNOTATION", "height": 5, "insert": (285, 25)})
msp.add_text("DWG NO: PID-001-A", dxfattribs={
    "layer": "ANNOTATION", "height": 3, "insert": (285, 15)})
msp.add_text("REV: 0", dxfattribs={
    "layer": "ANNOTATION", "height": 3, "insert": (285, 8)})

# === 1행: 원료 탱크 → 이송 펌프 → 밸브 → 열교환기 ===

# 원료 탱크 T-101
msp.add_blockref("TANK_VERTICAL", insert=(60, 80),
    dxfattribs={"layer": "EQUIPMENT"}).add_auto_attribs({"TAG": "T-101"})
msp.add_text("FEED TANK", dxfattribs={
    "layer": "TEXT", "height": 3, "insert": (45, 135)})

# T-101 → P-101 배관 (하단 출구 → 펌프)
msp.add_line((60, 75), (60, 60), dxfattribs={"layer": "PIPE"})        # 탱크 하단 세로
msp.add_line((60, 60), (130, 60), dxfattribs={"layer": "PIPE"})       # 가로

# 스트레이너 ST-101 (펌프 앞)
msp.add_blockref("STRAINER_Y", insert=(100, 60),
    dxfattribs={"layer": "EQUIPMENT"}).add_auto_attribs({"TAG": "ST-101"})

# 이송 펌프 P-101A
msp.add_blockref("CENTRIFUGAL_PUMP", insert=(148, 60),
    dxfattribs={"layer": "EQUIPMENT"}).add_auto_attribs({"TAG": "P-101A"})

# P-101 → 체크밸브 → 게이트밸브 배관
msp.add_line((148, 78), (148, 100), dxfattribs={"layer": "PIPE"})     # 펌프 토출 세로
msp.add_line((148, 100), (200, 100), dxfattribs={"layer": "PIPE"})    # 가로

# 체크밸브 V-101
msp.add_blockref("CHECK_VALVE", insert=(170, 100),
    dxfattribs={"layer": "VALVE", "rotation": 0}).add_auto_attribs({"TAG": "V-101"})

# 게이트밸브 V-102
msp.add_blockref("GATE_VALVE", insert=(200, 100),
    dxfattribs={"layer": "VALVE"}).add_auto_attribs({"TAG": "V-102"})

# V-102 → 열교환기 배관
msp.add_line((212, 100), (280, 100), dxfattribs={"layer": "PIPE"})

# 유량계 FT-301 (배관 중간)
msp.add_blockref("INSTRUMENT_CIRCLE", insert=(250, 100),
    dxfattribs={"layer": "INSTRUMENT"}).add_auto_attribs({"TAG": "FT-301"})
# 신호선 (점선으로 표현)
msp.add_line((250, 88), (250, 70), dxfattribs={"layer": "INSTRUMENT"})

# 유량 지시 FI-301 (컨트롤룸)
msp.add_blockref("INSTRUMENT_CIRCLE", insert=(250, 60),
    dxfattribs={"layer": "INSTRUMENT"}).add_auto_attribs({"TAG": "FI-301"})

# 열교환기 E-101
msp.add_blockref("HEAT_EXCHANGER", insert=(310, 100),
    dxfattribs={"layer": "EQUIPMENT"}).add_auto_attribs({"TAG": "E-101"})
msp.add_text("FEED PREHEATER", dxfattribs={
    "layer": "TEXT", "height": 3, "insert": (295, 75)})

# 냉각수 입출 배관
msp.add_line((310, 122), (310, 145), dxfattribs={"layer": "PIPE"})
msp.add_text("CW SUPPLY", dxfattribs={
    "layer": "TEXT", "height": 2.5, "insert": (315, 140)})
msp.add_line((310, 78), (310, 55), dxfattribs={"layer": "PIPE"})
msp.add_text("CW RETURN", dxfattribs={
    "layer": "TEXT", "height": 2.5, "insert": (315, 55)})

# === 2행: 열교환기 출구 → 컨트롤밸브 → 제품 탱크 ===

# E-101 출구 → 컨트롤밸브 배관
msp.add_line((332, 100), (400, 100), dxfattribs={"layer": "PIPE"})
# 꺾어서 위로
msp.add_line((370, 100), (370, 180), dxfattribs={"layer": "PIPE"})

# 온도계 TT-401 (열교환기 출구)
msp.add_blockref("INSTRUMENT_CIRCLE", insert=(350, 100),
    dxfattribs={"layer": "INSTRUMENT"}).add_auto_attribs({"TAG": "TT-401"})
msp.add_line((350, 88), (350, 70), dxfattribs={"layer": "INSTRUMENT"})
msp.add_blockref("INSTRUMENT_CIRCLE", insert=(350, 60),
    dxfattribs={"layer": "INSTRUMENT"}).add_auto_attribs({"TAG": "TI-401"})

# 컨트롤밸브 FCV-301
msp.add_blockref("CONTROL_VALVE", insert=(370, 180),
    dxfattribs={"layer": "VALVE", "rotation": 90}).add_auto_attribs({"TAG": "FCV-301"})

# FCV-301 → 제품 탱크 배관
msp.add_line((370, 192), (370, 210), dxfattribs={"layer": "PIPE"})
msp.add_line((370, 210), (200, 210), dxfattribs={"layer": "PIPE"})
msp.add_line((200, 210), (200, 200), dxfattribs={"layer": "PIPE"})

# 압력계 PI-501
msp.add_blockref("INSTRUMENT_CIRCLE", insert=(300, 210),
    dxfattribs={"layer": "INSTRUMENT"}).add_auto_attribs({"TAG": "PI-501"})

# 레벨계 LT-601
msp.add_blockref("INSTRUMENT_CIRCLE", insert=(230, 210),
    dxfattribs={"layer": "INSTRUMENT"}).add_auto_attribs({"TAG": "LT-601"})

# 제품 탱크 T-102
msp.add_blockref("TANK_VERTICAL", insert=(200, 155),
    dxfattribs={"layer": "EQUIPMENT"}).add_auto_attribs({"TAG": "T-102"})
msp.add_text("PRODUCT TANK", dxfattribs={
    "layer": "TEXT", "height": 3, "insert": (183, 215)})

# T-102 출구 밸브
msp.add_line((200, 150), (200, 140), dxfattribs={"layer": "PIPE"})
msp.add_blockref("GATE_VALVE", insert=(200, 130),
    dxfattribs={"layer": "VALVE", "rotation": 90}).add_auto_attribs({"TAG": "V-103"})
msp.add_line((200, 118), (200, 110), dxfattribs={"layer": "PIPE"})
msp.add_text("TO PROCESS", dxfattribs={
    "layer": "TEXT", "height": 2.5, "insert": (205, 110)})

# === 배관 라인 번호 ===
msp.add_text("2\"-P-001-CS-150#", dxfattribs={
    "layer": "ANNOTATION", "height": 2.5, "insert": (80, 65)})
msp.add_text("3\"-P-002-CS-150#", dxfattribs={
    "layer": "ANNOTATION", "height": 2.5, "insert": (220, 105)})
msp.add_text("3\"-P-003-CS-150#", dxfattribs={
    "layer": "ANNOTATION", "height": 2.5, "insert": (270, 215)})


# ═══════════════════════════════════════════════════════
# 저장 + 이미지 렌더링
# ═══════════════════════════════════════════════════════

out_dxf = "sample_pid_process.dxf"
doc.saveas(out_dxf)
print(f"DXF saved: {out_dxf}")

# PNG 렌더링
out_png = "sample_pid_process.png"
msp_layout = doc.modelspace()
mpl_draw.qsave(msp_layout, out_png, dpi=200)
print(f"PNG saved: {out_png}")
