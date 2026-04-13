"""테스트용 P&ID DXF 생성 + CAD 경로 E2E 테스트"""
import ezdxf

# === 1. 테스트 DXF 생성 ===
doc = ezdxf.new("R2010")
msp = doc.modelspace()

# 레이어 설정
doc.layers.add("VALVE", color=1)
doc.layers.add("PUMP", color=3)
doc.layers.add("PIPE", color=7)
doc.layers.add("TEXT", color=2)
doc.layers.add("INSTRUMENT", color=5)

# 블록 정의: GATE_VALVE (사각형 + X자)
gate_valve = doc.blocks.new(name="GATE_VALVE_01")
gate_valve.add_line((-5, -5), (5, -5))
gate_valve.add_line((5, -5), (5, 5))
gate_valve.add_line((5, 5), (-5, 5))
gate_valve.add_line((-5, 5), (-5, -5))
gate_valve.add_line((-5, -5), (5, 5))  # X자
gate_valve.add_line((5, -5), (-5, 5))
gate_valve.add_attdef("TAG", insert=(0, -8), dxfattribs={"height": 2.0})

# 블록 정의: PUMP_CENTRIFUGAL (원)
pump_block = doc.blocks.new(name="CENTRIFUGAL_PUMP_01")
pump_block.add_circle((0, 0), radius=8)
pump_block.add_line((-8, 0), (-15, 0))  # 입구
pump_block.add_line((0, 8), (0, 15))    # 출구
pump_block.add_attdef("TAG", insert=(0, -12), dxfattribs={"height": 2.0})

# 블록 정의: FT (계기 - 원)
ft_block = doc.blocks.new(name="FT_INSTRUMENT")
ft_block.add_circle((0, 0), radius=4)
ft_block.add_attdef("TAG", insert=(0, -6), dxfattribs={"height": 1.5})

# 심볼 배치
msp.add_blockref("GATE_VALVE_01", insert=(50, 50),
                  dxfattribs={"layer": "VALVE"}).add_auto_attribs({"TAG": "V-101"})
msp.add_blockref("GATE_VALVE_01", insert=(150, 50),
                  dxfattribs={"layer": "VALVE"}).add_auto_attribs({"TAG": "V-102"})
msp.add_blockref("CENTRIFUGAL_PUMP_01", insert=(100, 100),
                  dxfattribs={"layer": "PUMP"}).add_auto_attribs({"TAG": "P-101A"})
msp.add_blockref("FT_INSTRUMENT", insert=(100, 50),
                  dxfattribs={"layer": "INSTRUMENT"}).add_auto_attribs({"TAG": "FT-301"})

# 배관 (LINE)
msp.add_line((55, 50), (96, 50), dxfattribs={"layer": "PIPE"})   # V-101 → FT-301
msp.add_line((104, 50), (145, 50), dxfattribs={"layer": "PIPE"}) # FT-301 → V-102
msp.add_line((100, 54), (100, 92), dxfattribs={"layer": "PIPE"}) # FT-301 → P-101A

# 폴리라인 (L자 배관)
msp.add_lwpolyline([(150, 55), (150, 80), (115, 80)],
                     dxfattribs={"layer": "PIPE"})

# 독립 텍스트
msp.add_text("PROCESS LINE 1", dxfattribs={
    "layer": "TEXT", "height": 3.0, "insert": (60, 30)
})

# 저장
dxf_path = "input/test_pid.dxf"
import os; os.makedirs("input", exist_ok=True)
doc.saveas(dxf_path)
print(f"테스트 DXF 생성 완료: {dxf_path}")

# === 2. CAD 경로 실행 ===
print("\n" + "="*60)
print("CAD 경로 E2E 테스트 시작")
print("="*60)

import subprocess, sys
result = subprocess.run(
    [sys.executable, "run.py", dxf_path],
    capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__))
)
print(result.stdout)
if result.stderr:
    print("STDERR:", result.stderr[-500:])
print(f"\nReturn code: {result.returncode}")
