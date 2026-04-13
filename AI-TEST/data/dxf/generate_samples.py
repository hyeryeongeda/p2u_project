"""
P&ID 샘플 DXF 일괄 생성기
- Sample 1: 화학 반응 공정 (반응기 + 증류탑 + 응축기)
- Sample 2: 유틸리티 계통 (보일러 + 펌프 + 밸브 그룹)
- Sample 3: 냉각수 순환 계통 (쿨링타워 + 열교환기 2기)
"""
import math
import ezdxf
from pathlib import Path

OUT_DIR = Path(__file__).parent


def _add_common_layers(doc):
    doc.layers.add("EQUIPMENT", color=7)
    doc.layers.add("VALVE", color=1)
    doc.layers.add("PIPE", color=7)
    doc.layers.add("INSTRUMENT", color=3)
    doc.layers.add("TEXT", color=2)
    doc.layers.add("ANNOTATION", color=5)
    doc.layers.add("BORDER", color=8)


def _add_border(msp, w, h, title, dwg_no):
    msp.add_line((0, 0), (w, 0), dxfattribs={"layer": "BORDER"})
    msp.add_line((w, 0), (w, h), dxfattribs={"layer": "BORDER"})
    msp.add_line((w, h), (0, h), dxfattribs={"layer": "BORDER"})
    msp.add_line((0, h), (0, 0), dxfattribs={"layer": "BORDER"})
    msp.add_line((w - 120, 0), (w - 120, 35), dxfattribs={"layer": "BORDER"})
    msp.add_line((w - 120, 35), (w, 35), dxfattribs={"layer": "BORDER"})
    msp.add_text(title, dxfattribs={"layer": "ANNOTATION", "height": 4, "insert": (w - 115, 20)})
    msp.add_text(dwg_no, dxfattribs={"layer": "ANNOTATION", "height": 3, "insert": (w - 115, 10)})


# ═══════════════════════════════════════════════════
# 공용 블록 정의
# ═══════════════════════════════════════════════════

def _define_blocks(doc):
    # 탱크 (수직)
    b = doc.blocks.new("TANK_VERTICAL")
    b.add_line((-15, 0), (-15, 40)); b.add_line((15, 0), (15, 40))
    b.add_line((-15, 0), (15, 0))
    b.add_arc((0, 40), radius=15, start_angle=0, end_angle=180)
    b.add_line((0, 0), (0, -5)); b.add_line((-15, 30), (-20, 30))
    b.add_attdef("TAG", insert=(0, -10), dxfattribs={"height": 3.0})

    # 반응기 (수직 원통 + 교반기)
    b = doc.blocks.new("REACTOR")
    b.add_line((-15, 0), (-15, 50)); b.add_line((15, 0), (15, 50))
    b.add_line((-15, 0), (15, 0))
    b.add_arc((0, 50), radius=15, start_angle=0, end_angle=180)
    b.add_line((0, 50), (0, 70))  # 교반 축
    b.add_circle((0, 72), radius=3)  # 모터
    b.add_line((-8, 30), (8, 30))  # 교반 날개
    b.add_line((0, 0), (0, -5))
    b.add_line((-15, 25), (-20, 25))
    b.add_line((15, 25), (20, 25))
    b.add_attdef("TAG", insert=(0, -12), dxfattribs={"height": 3.0})

    # 증류탑 (긴 수직 컬럼 + 트레이)
    b = doc.blocks.new("DISTILLATION_COLUMN")
    b.add_line((-12, 0), (-12, 80)); b.add_line((12, 0), (12, 80))
    b.add_line((-12, 0), (12, 0))
    b.add_arc((0, 80), radius=12, start_angle=0, end_angle=180)
    for ty in (15, 30, 45, 60):  # 트레이
        b.add_line((-10, ty), (10, ty))
    b.add_line((0, 0), (0, -5))  # 하단 출구
    b.add_line((-12, 70), (-18, 70))  # 상단 출구
    b.add_line((-12, 40), (-18, 40))  # 중단 입구
    b.add_line((12, 10), (18, 10))   # 하단 리보일러
    b.add_attdef("TAG", insert=(0, -12), dxfattribs={"height": 3.0})

    # 원심 펌프
    b = doc.blocks.new("CENTRIFUGAL_PUMP")
    b.add_circle((0, 0), radius=10)
    b.add_line((-10, 0), (-18, 0)); b.add_line((0, 10), (0, 18))
    b.add_line((-5, 10), (5, 10)); b.add_line((-5, 10), (0, 16)); b.add_line((5, 10), (0, 16))
    b.add_attdef("TAG", insert=(0, -14), dxfattribs={"height": 3.0})

    # 게이트 밸브
    b = doc.blocks.new("GATE_VALVE")
    b.add_line((-6, -6), (0, 0)); b.add_line((0, 0), (-6, 6)); b.add_line((-6, -6), (-6, 6))
    b.add_line((6, -6), (0, 0)); b.add_line((0, 0), (6, 6)); b.add_line((6, -6), (6, 6))
    b.add_line((0, 0), (0, 10)); b.add_line((-4, 10), (4, 10))
    b.add_line((-6, 0), (-12, 0)); b.add_line((6, 0), (12, 0))
    b.add_attdef("TAG", insert=(0, -10), dxfattribs={"height": 2.5})

    # 체크 밸브
    b = doc.blocks.new("CHECK_VALVE")
    b.add_line((-6, -6), (6, 0)); b.add_line((-6, 6), (6, 0))
    b.add_line((-6, -6), (-6, 6)); b.add_line((6, -6), (6, 6))
    b.add_line((-6, 0), (-12, 0)); b.add_line((6, 0), (12, 0))
    b.add_attdef("TAG", insert=(0, -10), dxfattribs={"height": 2.5})

    # 컨트롤 밸브
    b = doc.blocks.new("CONTROL_VALVE")
    b.add_line((-6, -6), (0, 0)); b.add_line((0, 0), (-6, 6)); b.add_line((-6, -6), (-6, 6))
    b.add_line((6, -6), (0, 0)); b.add_line((0, 0), (6, 6)); b.add_line((6, -6), (6, 6))
    b.add_line((0, 0), (0, 12)); b.add_circle((0, 17), radius=5)
    b.add_line((-6, 0), (-12, 0)); b.add_line((6, 0), (12, 0))
    b.add_attdef("TAG", insert=(0, -10), dxfattribs={"height": 2.5})

    # 열교환기
    b = doc.blocks.new("HEAT_EXCHANGER")
    b.add_circle((0, 0), radius=15)
    b.add_arc((0, 5), radius=10, start_angle=180, end_angle=0)
    b.add_arc((0, -5), radius=10, start_angle=0, end_angle=180)
    b.add_line((-15, 0), (-22, 0)); b.add_line((15, 0), (22, 0))
    b.add_line((0, 15), (0, 22)); b.add_line((0, -15), (0, -22))
    b.add_attdef("TAG", insert=(0, -20), dxfattribs={"height": 3.0})

    # 계기
    b = doc.blocks.new("INSTRUMENT_CIRCLE")
    b.add_circle((0, 0), radius=7); b.add_line((-7, 0), (7, 0))
    b.add_line((0, -7), (0, -12))
    b.add_attdef("TAG", insert=(0, 2), dxfattribs={"height": 2.5})

    # 보일러 (직사각형 + 불꽃)
    b = doc.blocks.new("BOILER")
    b.add_line((-20, 0), (20, 0)); b.add_line((20, 0), (20, 35))
    b.add_line((20, 35), (-20, 35)); b.add_line((-20, 35), (-20, 0))
    b.add_line((-10, 5), (-5, 12)); b.add_line((-5, 12), (0, 5))  # 불꽃
    b.add_line((0, 5), (5, 12)); b.add_line((5, 12), (10, 5))
    b.add_line((-20, 20), (-25, 20)); b.add_line((20, 20), (25, 20))
    b.add_line((0, 35), (0, 40))
    b.add_attdef("TAG", insert=(0, -8), dxfattribs={"height": 3.0})

    # 쿨링타워
    b = doc.blocks.new("COOLING_TOWER")
    b.add_line((-20, 0), (-15, 40)); b.add_line((20, 0), (15, 40))
    b.add_line((-15, 40), (15, 40))
    b.add_line((-20, 0), (20, 0))
    b.add_line((-10, 42), (-5, 48)); b.add_line((-5, 48), (0, 42))  # 증기
    b.add_line((0, 42), (5, 48)); b.add_line((5, 48), (10, 42))
    b.add_line((0, 0), (0, -5)); b.add_line((-20, 10), (-25, 10))
    b.add_attdef("TAG", insert=(0, -10), dxfattribs={"height": 3.0})


def _ins(msp, block, pos, layer, tag, rotation=0):
    msp.add_blockref(block, insert=pos,
        dxfattribs={"layer": layer, "rotation": rotation}).add_auto_attribs({"TAG": tag})


def _pipe(msp, x1, y1, x2, y2):
    msp.add_line((x1, y1), (x2, y2), dxfattribs={"layer": "PIPE"})


def _text(msp, txt, x, y, h=3.0):
    msp.add_text(txt, dxfattribs={"layer": "TEXT", "height": h, "insert": (x, y)})


# ═══════════════════════════════════════════════════
# Sample 1: 화학 반응 공정
# ═══════════════════════════════════════════════════

def create_sample_chemical():
    doc = ezdxf.new("R2010")
    _add_common_layers(doc)
    _define_blocks(doc)
    msp = doc.modelspace()
    _add_border(msp, 500, 300, "CHEMICAL REACTION UNIT", "PID-100-A")

    # 원료 탱크 → 펌프 → 반응기 → 증류탑 → 제품 탱크
    _ins(msp, "TANK_VERTICAL", (60, 80), "EQUIPMENT", "T-101")
    _text(msp, "RAW MATERIAL", 40, 135)

    _pipe(msp, 60, 75, 60, 50)
    _ins(msp, "GATE_VALVE", (60, 40), "VALVE", "V-101", rotation=90)
    _pipe(msp, 60, 28, 60, 20)
    _pipe(msp, 60, 20, 120, 20)

    _ins(msp, "CENTRIFUGAL_PUMP", (120, 20), "EQUIPMENT", "P-101A")
    _pipe(msp, 120, 38, 120, 60)
    _ins(msp, "CHECK_VALVE", (120, 60), "VALVE", "V-102", rotation=90)
    _pipe(msp, 120, 72, 120, 100)

    _ins(msp, "INSTRUMENT_CIRCLE", (150, 100), "INSTRUMENT", "FT-101")
    _pipe(msp, 120, 100, 200, 100)

    _ins(msp, "CONTROL_VALVE", (180, 100), "VALVE", "FCV-101")

    # 반응기
    _ins(msp, "REACTOR", (250, 100), "EQUIPMENT", "R-201")
    _text(msp, "CSTR REACTOR", 230, 185)
    _pipe(msp, 200, 100, 230, 100)  # 입구 좌
    _pipe(msp, 270, 100, 300, 100)  # 출구 우
    _ins(msp, "INSTRUMENT_CIRCLE", (250, 80), "INSTRUMENT", "TT-201")
    _ins(msp, "INSTRUMENT_CIRCLE", (280, 80), "INSTRUMENT", "PT-201")

    # 증류탑
    _ins(msp, "DISTILLATION_COLUMN", (360, 80), "EQUIPMENT", "C-301")
    _text(msp, "DISTILLATION", 345, 175)
    _pipe(msp, 300, 100, 342, 120)  # 반응기→증류탑 중단
    _pipe(msp, 342, 150, 300, 150)  # 상단 출구 → 응축기
    _pipe(msp, 378, 90, 420, 90)    # 하단 → 리보일러

    # 응축기 (열교환기로 대체)
    _ins(msp, "HEAT_EXCHANGER", (300, 200), "EQUIPMENT", "E-301")
    _text(msp, "CONDENSER", 285, 175)
    _pipe(msp, 300, 150, 300, 178)

    # 제품 탱크
    _ins(msp, "TANK_VERTICAL", (420, 200), "EQUIPMENT", "T-301")
    _text(msp, "PRODUCT", 410, 255)
    _pipe(msp, 322, 200, 420, 200)
    _pipe(msp, 300, 222, 300, 260)
    _text(msp, "CW", 305, 255)

    # 계기 추가
    _ins(msp, "INSTRUMENT_CIRCLE", (370, 200), "INSTRUMENT", "LT-301")
    _ins(msp, "INSTRUMENT_CIRCLE", (420, 250), "INSTRUMENT", "LI-301")

    # 배관 라인 번호
    _text(msp, '2"-P-101-CS', 70, 25, 2.5)
    _text(msp, '4"-P-201-SS', 290, 105, 2.5)
    _text(msp, '3"-P-301-CS', 330, 155, 2.5)

    doc.saveas(str(OUT_DIR / "sample_chemical.dxf"))
    print("sample_chemical.dxf created")


# ═══════════════════════════════════════════════════
# Sample 2: 유틸리티 계통 (보일러 + 스팀)
# ═══════════════════════════════════════════════════

def create_sample_utility():
    doc = ezdxf.new("R2010")
    _add_common_layers(doc)
    _define_blocks(doc)
    msp = doc.modelspace()
    _add_border(msp, 450, 280, "UTILITY - STEAM SYSTEM", "PID-200-A")

    # 급수 탱크 → 펌프 → 보일러 → 스팀 헤더 → 사용처
    _ins(msp, "TANK_VERTICAL", (60, 60), "EQUIPMENT", "T-201")
    _text(msp, "BFW TANK", 42, 115)

    _pipe(msp, 60, 55, 60, 30)
    _ins(msp, "CENTRIFUGAL_PUMP", (60, 20), "EQUIPMENT", "P-201A")
    _pipe(msp, 60, 38, 60, 50)  # 토출 방향 보정용 (위로)

    _pipe(msp, 78, 20, 130, 20)
    _ins(msp, "CHECK_VALVE", (100, 20), "VALVE", "V-201")

    _pipe(msp, 130, 20, 130, 80)
    _ins(msp, "INSTRUMENT_CIRCLE", (130, 50), "INSTRUMENT", "FT-201")
    _ins(msp, "CONTROL_VALVE", (130, 80), "VALVE", "FCV-201", rotation=90)

    # 보일러
    _ins(msp, "BOILER", (200, 100), "EQUIPMENT", "B-201")
    _text(msp, "PACKAGE BOILER", 178, 148)
    _pipe(msp, 130, 92, 175, 120)
    _pipe(msp, 200, 140, 200, 170)  # 스팀 출구

    _ins(msp, "INSTRUMENT_CIRCLE", (230, 120), "INSTRUMENT", "PT-201")
    _ins(msp, "INSTRUMENT_CIRCLE", (230, 100), "INSTRUMENT", "TT-201")

    # 스팀 헤더 (가로 메인 라인)
    _pipe(msp, 200, 170, 400, 170)
    _text(msp, 'STEAM HEADER 8"-S-001', 250, 175, 2.5)

    # 분기 1: 사용처 A
    _pipe(msp, 280, 170, 280, 220)
    _ins(msp, "GATE_VALVE", (280, 195), "VALVE", "V-202", rotation=90)
    _ins(msp, "INSTRUMENT_CIRCLE", (280, 230), "INSTRUMENT", "PI-202")
    _text(msp, "TO PROCESS A", 265, 245, 2.5)

    # 분기 2: 사용처 B
    _pipe(msp, 350, 170, 350, 220)
    _ins(msp, "CONTROL_VALVE", (350, 195), "VALVE", "TCV-203", rotation=90)
    _ins(msp, "INSTRUMENT_CIRCLE", (380, 195), "INSTRUMENT", "TT-203")
    _text(msp, "TO PROCESS B", 335, 245, 2.5)

    # 응축수 리턴
    _pipe(msp, 400, 170, 400, 100)
    _ins(msp, "TANK_VERTICAL", (400, 55), "EQUIPMENT", "T-202")
    _text(msp, "CONDENSATE", 385, 110)
    _pipe(msp, 400, 50, 400, 30)
    _ins(msp, "CENTRIFUGAL_PUMP", (400, 20), "EQUIPMENT", "P-202A")
    _ins(msp, "INSTRUMENT_CIRCLE", (400, 70), "INSTRUMENT", "LT-202")

    doc.saveas(str(OUT_DIR / "sample_utility.dxf"))
    print("sample_utility.dxf created")


# ═══════════════════════════════════════════════════
# Sample 3: 냉각수 순환 계통
# ═══════════════════════════════════════════════════

def create_sample_cooling():
    doc = ezdxf.new("R2010")
    _add_common_layers(doc)
    _define_blocks(doc)
    msp = doc.modelspace()
    _add_border(msp, 480, 300, "COOLING WATER SYSTEM", "PID-300-A")

    # 쿨링타워 → 펌프 → 열교환기 A, B (병렬) → 리턴
    _ins(msp, "COOLING_TOWER", (80, 100), "EQUIPMENT", "CT-301")
    _text(msp, "COOLING TOWER", 55, 160)

    _pipe(msp, 80, 95, 80, 60)
    _ins(msp, "CENTRIFUGAL_PUMP", (80, 50), "EQUIPMENT", "P-301A")
    _pipe(msp, 80, 68, 80, 80)

    _pipe(msp, 98, 50, 150, 50)
    _ins(msp, "CHECK_VALVE", (120, 50), "VALVE", "V-301")
    _ins(msp, "INSTRUMENT_CIRCLE", (150, 30), "INSTRUMENT", "FT-301")
    _ins(msp, "INSTRUMENT_CIRCLE", (150, 70), "INSTRUMENT", "PT-301")

    # 메인 CW 공급 헤더
    _pipe(msp, 150, 50, 380, 50)
    _text(msp, '10"-CW-001 SUPPLY', 200, 55, 2.5)

    # 분기 A: 열교환기 E-301
    _pipe(msp, 230, 50, 230, 100)
    _ins(msp, "GATE_VALVE", (230, 75), "VALVE", "V-302", rotation=90)
    _ins(msp, "HEAT_EXCHANGER", (230, 130), "EQUIPMENT", "E-301")
    _text(msp, "PROCESS HX-A", 210, 105)
    _pipe(msp, 230, 152, 230, 200)
    _ins(msp, "INSTRUMENT_CIRCLE", (260, 130), "INSTRUMENT", "TT-301")

    # 분기 B: 열교환기 E-302
    _pipe(msp, 340, 50, 340, 100)
    _ins(msp, "GATE_VALVE", (340, 75), "VALVE", "V-303", rotation=90)
    _ins(msp, "HEAT_EXCHANGER", (340, 130), "EQUIPMENT", "E-302")
    _text(msp, "PROCESS HX-B", 320, 105)
    _pipe(msp, 340, 152, 340, 200)
    _ins(msp, "INSTRUMENT_CIRCLE", (370, 130), "INSTRUMENT", "TT-302")

    # CW 리턴 헤더
    _pipe(msp, 230, 200, 340, 200)
    _pipe(msp, 150, 200, 230, 200)
    _pipe(msp, 150, 200, 150, 170)
    _text(msp, '10"-CW-002 RETURN', 200, 205, 2.5)

    # 리턴 → 쿨링타워
    _pipe(msp, 150, 170, 80, 170)
    _pipe(msp, 80, 170, 55, 110)  # 쿨링타워 입구
    _ins(msp, "GATE_VALVE", (110, 170), "VALVE", "V-304")
    _ins(msp, "INSTRUMENT_CIRCLE", (80, 200), "INSTRUMENT", "TI-303")

    # 보충수
    _pipe(msp, 80, 230, 80, 250)
    _ins(msp, "CONTROL_VALVE", (80, 240), "VALVE", "LCV-301", rotation=90)
    _ins(msp, "INSTRUMENT_CIRCLE", (110, 240), "INSTRUMENT", "LT-301")
    _text(msp, "MAKEUP WATER", 60, 260, 2.5)

    doc.saveas(str(OUT_DIR / "sample_cooling.dxf"))
    print("sample_cooling.dxf created")


if __name__ == "__main__":
    create_sample_chemical()
    create_sample_utility()
    create_sample_cooling()
    print("\nDone! 3 sample DXFs created.")
