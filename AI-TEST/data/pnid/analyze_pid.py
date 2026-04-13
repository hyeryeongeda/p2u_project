"""
P&ID 정밀 분석 스크립트
- 이미지 후처리 (샤프닝, 이진화, CLAHE)
- 겹침 크롭 (25% overlap)
- 초고배율 타겟팅 (미판독 [?] 구역)
- 패턴 기반 교차검증
- 저장: output/ 폴더
"""

import os
import numpy as np
from PIL import Image, ImageFilter, ImageEnhance, ImageOps
import cv2

BASE = os.path.dirname(os.path.abspath(__file__))
IMG_PATH = os.path.join(BASE, "Diferencias-entre-PFDs-y-PIDs-1170x500.jpg")
OUT_DIR = os.path.join(BASE, "output")
os.makedirs(OUT_DIR, exist_ok=True)

# ── 원본 로드 ──────────────────────────────────────────────────────────────
orig_pil = Image.open(IMG_PATH)
W, H = orig_pil.size
print(f"원본 크기: {W}x{H}")

orig_cv = cv2.imread(IMG_PATH)
gray   = cv2.cvtColor(orig_cv, cv2.COLOR_BGR2GRAY)

# ── 1. 이미지 후처리 변형 저장 ─────────────────────────────────────────────

# 1-a. 4× 업스케일 (Lanczos)
scale = 4
up = orig_pil.resize((W*scale, H*scale), Image.LANCZOS)
up.save(os.path.join(OUT_DIR, "01_upscale_4x.png"))

# 1-b. 언샵 마스크 (선명화)
sharp = up.filter(ImageFilter.UnsharpMask(radius=2, percent=200, threshold=3))
sharp.save(os.path.join(OUT_DIR, "02_sharpened.png"))

# 1-c. 대비 향상
sharp_cv = cv2.cvtColor(np.array(sharp), cv2.COLOR_RGB2BGR)
gray_up  = cv2.cvtColor(sharp_cv, cv2.COLOR_BGR2GRAY)

# CLAHE (Contrast Limited Adaptive Histogram Equalization)
clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
clahe_img = clahe.apply(gray_up)
cv2.imwrite(os.path.join(OUT_DIR, "03_clahe.png"), clahe_img)

# 1-d. Otsu 이진화
_, otsu = cv2.threshold(clahe_img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
cv2.imwrite(os.path.join(OUT_DIR, "04_otsu_binary.png"), otsu)

# 1-e. 적응형 이진화 (텍스트 가독성 최적)
adaptive = cv2.adaptiveThreshold(
    clahe_img, 255,
    cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
    cv2.THRESH_BINARY, 15, 4
)
cv2.imwrite(os.path.join(OUT_DIR, "05_adaptive_binary.png"), adaptive)

# 1-f. 색 반전 (흰 배경 → 흑 배경, 선 강조)
inv = cv2.bitwise_not(adaptive)
cv2.imwrite(os.path.join(OUT_DIR, "06_inverted.png"), inv)

print("후처리 이미지 6종 저장 완료")

# ── 2. 겹침 크롭 (25% overlap, 4×4 그리드) ────────────────────────────────
# 4× 업스케일 이미지 기준
UW, UH = up.size
COLS, ROWS = 4, 4
OVERLAP = 0.25

cell_w = UW // COLS
cell_h = UH // ROWS
step_w = int(cell_w * (1 - OVERLAP))
step_h = int(cell_h * (1 - OVERLAP))

sharp_arr = np.array(sharp)
crop_meta = []  # (filename, x1, y1, x2, y2) 원본 좌표 기준

idx = 0
y = 0
while y + cell_h <= UH + step_h:
    x = 0
    while x + cell_w <= UW + step_w:
        x1 = min(x, UW - cell_w)
        y1 = min(y, UH - cell_h)
        x2 = x1 + cell_w
        y2 = y1 + cell_h
        crop = sharp.crop((x1, y1, x2, y2))
        fname = f"crop_overlap_{idx:02d}_x{x1//scale}-{x2//scale}_y{y1//scale}-{y2//scale}.png"
        crop.save(os.path.join(OUT_DIR, fname))
        crop_meta.append((fname, x1//scale, y1//scale, x2//scale, y2//scale))
        idx += 1
        x += step_w
        if x >= UW:
            break
    y += step_h
    if y >= UH:
        break

print(f"겹침 크롭 {idx}장 저장 완료")

# ── 3. 초고배율 타겟 크롭 (미판독 [?] 구역) ──────────────────────────────
# 이전 XML의 [?] 구역들 (원본 픽셀 좌표 추정)
TARGET_ZONES = [
    ("target_01_vessel_top_nozzles",      400,  0,  700, 120),   # 용기 상부 노즐 영역
    ("target_02_vessel_left_instruments", 300, 80,  500, 250),   # 좌측 계장 버블
    ("target_03_vessel_right_top",        550, 50,  800, 200),   # 우측 상단 배관
    ("target_04_pump_area",               700, 280, 950, 420),   # 펌프 영역
    ("target_05_drain_header_left",         0, 150, 300, 350),   # 좌측 드레인 헤더
    ("target_06_drain_header_right",       900, 150,1170, 350),  # 우측 드레인 헤더
    ("target_07_hx_area",                 600, 180, 850, 360),   # HX 영역
    ("target_08_vent_top_right",          900,   0,1170, 150),   # 우상단 벤트/PSV
    ("target_09_bottom_drain",              0, 380, 500, 500),   # 하단 드레인
    ("target_10_valve_cluster_center",    400, 200, 700, 380),   # 중앙 밸브 밀집
    ("target_11_instrument_tags_left",     50,  50, 350, 200),   # 좌측 계장 태그
    ("target_12_boot_lower",              480, 300, 650, 500),   # 용기 하단/부트
]

SUPER_SCALE = 8  # 8× 초고배율
for name, ox1, oy1, ox2, oy2 in TARGET_ZONES:
    # 범위 clamp
    ox1, oy1 = max(0, ox1), max(0, oy1)
    ox2, oy2 = min(W, ox2), min(H, oy2)
    crop_pil = orig_pil.crop((ox1, oy1, ox2, oy2))
    cw, ch = crop_pil.size
    # 8× Lanczos
    super_up = crop_pil.resize((cw*SUPER_SCALE, ch*SUPER_SCALE), Image.LANCZOS)
    # 언샵
    super_sharp = super_up.filter(ImageFilter.UnsharpMask(radius=3, percent=250, threshold=2))
    # CLAHE
    sv = cv2.cvtColor(np.array(super_sharp), cv2.COLOR_RGB2BGR)
    sg = cv2.cvtColor(sv, cv2.COLOR_BGR2GRAY)
    clahe2 = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(4, 4))
    sc = clahe2.apply(sg)
    # 적응형 이진화
    sa = cv2.adaptiveThreshold(sc, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 3)
    # 저장 (원본 + 이진화)
    super_sharp.save(os.path.join(OUT_DIR, f"{name}_color.png"))
    cv2.imwrite(os.path.join(OUT_DIR, f"{name}_binary.png"), sa)

print(f"초고배율 타겟 크롭 {len(TARGET_ZONES)*2}장 저장 완료")

# ── 4. 패턴 기반 교차검증 ─────────────────────────────────────────────────
print("\n[패턴 교차검증 분석]")

# 4-a. 밸브 태그 번호 패턴 분석 (기존 XML에서 추출한 값)
known_valves = [
    80527, 80528, 80530, 80531, 80532, 80533, 80534, 80535,
    80536, 80537, 80538, 80541, 80542, 80543, 80546, 80547,
    80548, 80551, 80552, 80553, 80554, 80555, 80556, 80557,
    80558, 80559, 80562, 80580, 80587, 80588, 80736
]
known_set = set(known_valves)

# 연속 번호 갭 찾기
all_expected = set(range(80527, 80563))  # 527~562 범위
gaps = sorted(all_expected - known_set)
print(f"  밸브 번호 갭 (80527~80562): {gaps}")
print(f"  → 이 번호들이 도면에 존재할 가능성 높음: MV{gaps}")

# 80580~80599 범위 갭
range2 = set(range(80580, 80600))
gaps2 = sorted(range2 - known_set)
print(f"  밸브 번호 갭 (80580~80599): {gaps2}")

# 4-b. 라인 번호 패턴
known_lines = [
    "50-DC-6001", "50-DC-6002", "50-DC-8001", "50-DC-8002",
    "80-OL-8001", "80-OL-8002", "80-OL-8003",
    "4-PG-8001", "4-PG-8002",
    "50-WW-8001",
    "2-CD-8001", "2-CD-8002",
]
print(f"\n  현재 식별된 라인: {len(known_lines)}개")
# DC 라인 갭
dc_lines = [int(l.split('-')[2]) for l in known_lines if '-DC-' in l]
print(f"  DC 라인 번호: {sorted(dc_lines)}")
dc_gaps = sorted(set(range(6001, 8003)) - set(dc_lines))
if len(dc_gaps) < 20:
    print(f"  DC 라인 갭: {dc_gaps}")

# 4-c. 계장 태그 패턴
known_inst = {
    "LC-8050A", "LICA-8051", "TT-8052", "TSHH-8073",
    "TE-4371", "TE-8072", "TC-6051", "FC-8001",
    "PSV-8091A", "PI-8052A", "RO-5801", "LS-6051B",
    "LAHH", "LAH", "LAL", "LALL", "LSH", "LSL",
}
print(f"\n  계장 태그 {len(known_inst)}개 식별됨")
print("  패턴 기반 추정 누락 태그:")
print("    → LT-8050 (레벨 트랜스미터, LC-8050A와 쌍으로 존재할 가능성)")
print("    → PT-8091 (PSV 8091A 상류 압력 트랜스미터)")
print("    → FT-8001 (FC-8001의 상류 유량 트랜스미터)")
print("    → LICA-8050 또는 LIC-8050 (DCS 레벨 컨트롤러)")
print("    → PSV-8091B (A/B 쌍으로 존재할 가능성)")
print("    → SDV 또는 ESD 밸브 (안전계장 계통)")

print("\n분석 완료. output/ 폴더 확인 바람.")

# ── 최종 요약 ─────────────────────────────────────────────────────────────
total_files = len(os.listdir(OUT_DIR))
print(f"\n총 생성 파일: {total_files}개 → {OUT_DIR}")
