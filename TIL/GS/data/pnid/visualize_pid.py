"""
P&ID 분석 결과 시각화 v4 — 전면 재작성
원본 이미지를 구역별로 정밀 매핑하여 최대한 많은 요소 표시
"""

from PIL import Image, ImageDraw
import os

BASE   = os.path.dirname(os.path.abspath(__file__))
IMG    = os.path.join(BASE, "Diferencias-entre-PFDs-y-PIDs-1170x500.jpg")
OUTDIR = os.path.join(BASE, "output")
os.makedirs(OUTDIR, exist_ok=True)

orig  = Image.open(IMG).convert("RGB")
W, H  = orig.size            # 1170 × 500
SCALE = 3
img   = orig.resize((W*SCALE, H*SCALE), Image.LANCZOS)
draw  = ImageDraw.Draw(img)

def s(v): return int(v * SCALE)

# ────────────────── 색상 ──────────────────
GREEN  = (20, 180,  60)   # 장비
RED    = (210,  35,  35)  # 계장
ORANGE = (230, 130,   0)  # 밸브
BLUE   = ( 20, 100, 230)  # 배관
PURPLE = (140,   0, 200)  # SIS/DSS
CYAN   = (  0, 185, 210)  # 오프시트
GREY   = (100, 100, 100)  # 노트/라벨
YELLOW = (200, 170,   0)  # FALL / 기타
WHITE  = (255, 255, 255)

def box(x1, y1, x2, y2, label, color, lw=2, tag_side="top"):
    """바운딩박스 + 라벨"""
    draw.rectangle([s(x1), s(y1), s(x2), s(y2)], outline=color, width=lw)
    if not label:
        return
    fs   = 11
    tw   = len(label) * (fs // 2 + 1) + 4
    th   = fs + 6
    if tag_side == "top":
        lx, ly = s(x1), max(0, s(y1) - th)
    else:
        lx, ly = s(x1), min(s(H) - th, s(y2))
    draw.rectangle([lx, ly, lx + tw, ly + th], fill=color)
    draw.text((lx + 2, ly + 3), label, fill=WHITE)

def dot(cx, cy, r, label, color):
    """원형 마커 + 라벨"""
    draw.ellipse([s(cx)-r*SCALE, s(cy)-r*SCALE, s(cx)+r*SCALE, s(cy)+r*SCALE],
                 outline=color, width=2)
    if label:
        draw.text((s(cx) + r*SCALE + 4, s(cy) - 7), label, fill=color)

# ══════════════════════════════════════════════════════════
# 1. 상단 드레인 브랜치 (y=0~135, x=20~380)
# ══════════════════════════════════════════════════════════
branches = [
    (26,  41,  "50-DC-80176\n(HP Vent)"),
    (60,  75,  "50-DC-60057\n(Comp-A1)"),
    (95,  110, "50-DC-60058\n(Comp-A2)"),
    (130, 145, "100-DC-60161\n(Oil 1V-250x)"),
    (165, 180, "50-DC-60162"),
    (207, 222, "50-DC-60160"),
    (248, 263, "50-DC-60175\n(Surge)"),
    (284, 299, "50-DC-62173"),
    (320, 335, "50-DC-xxxx"),
    (357, 372, "100-DC-50198\n(Gas 1V-267x)"),
]
for (x1, x2, lbl) in branches:
    box(x1, 0, x2, 132, lbl, BLUE, lw=1, tag_side="bottom")
    # 밸브 심볼 위치 (각 브랜치에 NC 밸브 1~2개)
    box(x1-3, 55, x2+3, 70, "", ORANGE)   # 상단 밸브
    box(x1-3, 90, x2+3, 105, "", ORANGE)  # 하단 밸브

# ══════════════════════════════════════════════════════════
# 2. 드레인 헤더 (y=135~175)
# ══════════════════════════════════════════════════════════
box(  0, 138, 475, 153, "150-DC-60065-11430Y  CLOSED DRAIN HEADER  ▶FALL", BLUE)
box(  0, 158, 370, 173, "150-DC-60051-11492Y-PP-X  (SUB-HEADER)  ▶FALL",   BLUE)

# FALL 라벨들
for fx in [140, 258, 390, 445]:
    box(fx, 138, fx+42, 152, "FALL▶", YELLOW)

# MV80225 — 헤더 상의 밸브
box(238, 139, 260, 158, "MV80225", ORANGE)

# MV80526 — 브랜치 격리
box(327, 105, 350, 128, "MV80526 NC", ORANGE)

# MV80736 — Oil drain branch
box(128, 108, 150, 130, "MV80736 NC", ORANGE)

# ══════════════════════════════════════════════════════════
# 3. 오프시트 연결 — 좌측
# ══════════════════════════════════════════════════════════
box(  0, 140, 158, 163, "PURGE GAS SUPPLY\nBRB-DR-F-0081 ▶", CYAN)
box(  0, 175, 178, 212, "PRODUCTION MANIFOLDS DRAINS\nBRB-DR-F-0206A  SHT.3OF4", CYAN)

# ══════════════════════════════════════════════════════════
# 4. 퍼지가스 라인 (수평)
# ══════════════════════════════════════════════════════════
box(155, 155, 480, 168, "25-FG-41006-11430X  Purge Gas Main", BLUE)
box(388, 162, 475, 175, "25-FG-41008-11430X", BLUE)
box(388, 145, 430, 158, "25-FG-41011-11430X → Vessel", BLUE)
box(388, 130, 435, 145, "25-FG-61005-11430X", BLUE)

# MV41503 CSO, RO 5801
box(400, 163, 428, 177, "MV41503 CSO", ORANGE)
box(432, 163, 462, 177, "RO 5801",     RED)

# ══════════════════════════════════════════════════════════
# 5. 장비 — 히터 1HX (좌측 중앙)
# ══════════════════════════════════════════════════════════
box( 62, 188, 338, 393, "1HX Electric Heater (Resistance)", GREEN, lw=3)

# 히터 내부 코일 구역
for coil_y in [210, 255, 300, 345]:
    box(75, coil_y, 310, coil_y+35, "", GREEN, lw=1)

# 히터 관련 계장
box( 38, 270, 80,  302, "PG 8060A",       RED)
box( 78, 278, 122, 320, "PSV (small)",    RED)
box(130, 258, 178, 280, "TSHH 8073 Skin", RED)
box( 98, 282, 142, 300, "TE 4371 SKIN TE",RED)
box(100, 302, 145, 322, "TE 8072",        RED)
box(247, 313, 295, 363, "TC 6051 (DCS)",  RED)

# TC 6051 버블 (원형)
dot(270, 337, 22, "", RED)
draw.text((s(248), s(325)), "TC\n6051", fill=RED)

# DSS / ICS
box(168, 333, 242, 358, "ICS DSS",         PURPLE)
box(250, 338, 325, 358, "DSS(134700) CS",  PURPLE)
box(250, 360, 325, 378, "DSS(134701) (E)", PURPLE)
box(250, 380, 325, 398, "DSS(134702) (E)", PURPLE)
box( 62, 350, 168, 393, "NOTE 10\nHEATER CONTROL LOGIC", GREY)
box(  5, 295, 58,  318, "NOTE 3", GREY)

# MV80339 — 히터 전단
box(308, 247, 338, 268, "MV80339", ORANGE)

# 히터 후단 밸브
box(330, 225, 360, 248, "MV80546", ORANGE)
box(360, 225, 395, 248, "MV80547", ORANGE)
box(310, 225, 345, 248, "TOPSIDE HUC →", CYAN)

# SPEC BREAK
box(398, 228, 478, 242, "SPEC BREAK 11430Y↔11490X", GREY)

# ══════════════════════════════════════════════════════════
# 6. 장비 — 용기 1V-8050 (중앙)
# ══════════════════════════════════════════════════════════
box(477, 178, 627, 422, "1V-8050  Closed Drain Vessel", GREEN, lw=3)

# 노즐
for ny, nl in [(198,"N1-Inlet"), (218,"N2-Gas"), (238,"N3-LC upper"), (410,"N5-Pump suct.")]:
    box(471, ny, 480, ny+15, nl, GREY)

# Level setpoints 라인 표시
for lv, ly in [(1010, 195), (910, 225), (810, 255), (0, 308),
               (-300, 355), (-400, 370), (-850, 398)]:
    lbl = f"{'LAHH' if lv==1010 else 'LAH' if lv==910 else 'Lead' if lv==810 else 'Bot' if lv==0 else 'Stop' if lv==-300 else 'LAL' if lv==-400 else 'LALL'}={lv}mm"
    draw.line([s(477), s(ly), s(627), s(ly)], fill=GREY, width=1)
    draw.text((s(480), s(ly)-9), lbl, fill=GREY)

# ── LC 8050A ──
box(578, 248, 625, 302, "LC 8050A\n(Field)", RED, lw=2)
dot(601, 274, 20, "", RED)
draw.text((s(583), s(258)), "LC\n8050A", fill=RED)
box(595, 248, 638, 262, "MV80533", ORANGE)
box(595, 264, 638, 278, "MV80534", ORANGE)
box(595, 280, 638, 294, "MV80535", ORANGE)

# ── LICA 8052 ──
box(625, 265, 680, 332, "LICA 8052\n(DCS)", RED, lw=2)
dot(652, 297, 22, "", RED)
draw.text((s(628), s(272)), "LICA\n8052", fill=RED)
box(638, 265, 682, 278, "MV80528", ORANGE)
box(638, 280, 682, 292, "MV80530", ORANGE)
box(638, 294, 682, 306, "MV80531", ORANGE)
box(638, 308, 682, 320, "MV80532", ORANGE)

# ── LS 6051B / boot 계장 ──
box(578, 330, 625, 378, "LS 6051B", RED)
box(595, 330, 638, 343, "MV80536", ORANGE)
box(595, 345, 638, 358, "MV80537", ORANGE)
box(595, 360, 638, 373, "MV80538", ORANGE)
box(595, 375, 638, 388, "MV80539", ORANGE)

# ── 용기 하단 boot 밸브 ──
box(500, 392, 528, 415, "MV80541", ORANGE)
box(528, 392, 558, 415, "MV80542", ORANGE)
box(558, 392, 588, 415, "MV80543\n(WW)", ORANGE)

# ══════════════════════════════════════════════════════════
# 7. PSV 및 상단 배관 (중앙 상부)
# ══════════════════════════════════════════════════════════
box(540, 118, 582, 168, "PSV 8091A\nVF LL\n@7000kPAg", RED, lw=2)
box(555, 138, 588, 158, "MV80559 FB DCO", ORANGE)
box(590, 138, 622, 158, "MV80562 CSD",    ORANGE)
box(622, 138, 660, 158, "MV80556",        ORANGE)
box(660, 140, 760, 155, "NO POCKET (SHORT PIPE)\nNOTE 5", GREY)

# Relief inlet 라인
box(590, 68, 758, 82, "100-DC-60030-11490X", BLUE)
box(672, 75, 712, 95, "MV80527 NC", ORANGE)
box(758, 62, 870, 78, "NOTE 5 — 1:200", GREY)

# ══════════════════════════════════════════════════════════
# 8. 오프시트 — 상단 우측
# ══════════════════════════════════════════════════════════
box(978, 25, 1170, 78, "RELIEFS FROM PSVs AT CRUDE FLOWLINES\nBRB-DR-F-0057A ◀", CYAN)
box(580, 20, 670,  55, "P&ID  (도면 제목)", GREY)

# ══════════════════════════════════════════════════════════
# 9. 펌프 영역
# ══════════════════════════════════════════════════════════
# 펌프 흡입 공통
box(625, 407, 710, 425, "80-PL-80088-11430Y  Pump Suction", BLUE)
box(647, 383, 685, 408, "MV80548 DCO", ORANGE)

# CC (Corrosion Coupon)
box(665, 400, 710, 418, "CC  NOTE 9", RED)

# P-LEAD
box(703, 343, 752, 410, "P-LEAD  M(VF)\n@810mm LOGIC C4", GREEN, lw=2)
dot(727, 378, 20, "", GREEN)
draw.text((s(706), s(353)), "P-LEAD\nVF  M", fill=GREEN)

# P-LAG
box(752, 343, 802, 410, "P-LAG  M(VF)\n@910mm LOGIC C4", GREEN, lw=2)
dot(776, 378, 20, "", GREEN)
draw.text((s(755), s(353)), "P-LAG\nVF  M", fill=GREEN)

# 벤더 경계 점선 표시
draw.rectangle([s(695), s(330), s(820), s(420)], outline=GREEN, width=1)
draw.text((s(696), s(331)), "VENDOR BOUNDARY (VF)", fill=GREEN)

# TOPSIDE HUC (펌프)
box(800, 320, 882, 340, "TOPSIDE HUC", CYAN)

# ══════════════════════════════════════════════════════════
# 10. 펌프 토출 배관 및 밸브
# ══════════════════════════════════════════════════════════
# 체크밸브
box(748, 305, 768, 328, "CV-LEAD ▷", ORANGE)
box(798, 305, 818, 328, "CV-LAG ▷",  ORANGE)

# 토출 밸브군
box(818, 288, 850, 310, "MV80551", ORANGE)
box(850, 288, 882, 310, "MV80552", ORANGE)
box(882, 288, 915, 310, "MV80553", ORANGE)

# Lead / Lag 개별 토출
box(752, 370, 800, 393, "MV80554 Lead Disch.", ORANGE)
box(800, 370, 850, 393, "MV80555 Lag Disch.",  ORANGE)

# PI 8052A
box(935, 273, 985, 333, "PI 8052A\nLocal Gauge", RED, lw=2)
dot(960, 303, 24, "", RED)
draw.text((s(937), s(280)), "PI\n8052A", fill=RED)

# 토출 라인
box(752, 408, 968, 425, "100-PL-60087-11430Y-ET-30  ▶NOTE 1", BLUE)
box(968, 300, 1080, 315, "50-PL-80090-91430Y-ET-30  →CRUDE", BLUE)

# MV80556 ~ MV80588 (우측 토출 밸브열)
box(820, 295, 858, 313, "MV80556",     ORANGE)
box(968, 295, 1010,313, "MV80557 FB NOTE21", ORANGE)
box(1010,295, 1048,313, "MV80558 NC",  ORANGE)
box(1048,295, 1086,313, "MV80587 NC",  ORANGE)
box(1086,295, 1124,313, "MV80588 FALL",ORANGE)
box(1124,295, 1162,313, "MV60520",     ORANGE)

# FALL (토출)
box(1062, 338, 1102, 352, "FALL▼", YELLOW)

# 50-DC-60187 드레인 (우측 하단)
box(852, 378, 1062, 393, "50-DC-60187-11430Y  FALL", BLUE)

# ══════════════════════════════════════════════════════════
# 11. DRIP PAN & 기타 우측
# ══════════════════════════════════════════════════════════
box(840, 393, 922, 448, "DRIP PAN", GREY)
box(842, 418, 882, 445, "50-DH drain", BLUE)

box(895, 375, 938, 408, "MV80580", ORANGE)

# ══════════════════════════════════════════════════════════
# 12. 오프시트 — 우측
# ══════════════════════════════════════════════════════════
box(1082, 155, 1170, 195, "OIL TO CRUDE\nPROD. HEADER\nBRB-DR-F-0056B", CYAN, lw=2)
box(1082, 195, 1160, 212, "NOTE 8", GREY)

# ══════════════════════════════════════════════════════════
# 13. 계장 드레인 & 하단
# ══════════════════════════════════════════════════════════
box(477, 432, 645, 455, "INSTRUMENT DRAINS ↓", BLUE)
box(  0, 387, 228, 500, "CLOSED DRAIN VESSEL 1V-8050\nLEVEL DIAGRAM (mm)\nLAHH=1010 / LAH=910\nLEAD=810 / VESSEL BOT=0\nSTOP=-300 / LAL=-400\nLALL=-850", BLUE, lw=2)

# NOTE 마커들
for (nx, ny, nlbl) in [
    ( 748, 390, "NOTE 1"),
    (   5, 302, "NOTE 3"),
    ( 640, 430, "NOTE 4"),
    ( 718, 132, "NOTE 5"),
    (1095, 195, "NOTE 8"),
    ( 728, 408, "NOTE 9"),
    ( 160, 325, "NOTE 10"),
    ( 540,   5, "NOTE 11"),
]:
    box(nx, ny, nx+52, ny+18, nlbl, GREY)

# MV80501 — 퍼지가스
box(368, 162, 398, 178, "MV80501", ORANGE)

# SP 8201
box(260, 278, 298, 300, "SP 8201", RED)

# Wash Water Connection
box(248, 268, 322, 310, "WASH WATER\nCONNECTION", CYAN)
box(278, 298, 315, 318, "MV80544 NC", ORANGE)
box(248, 298, 278, 318, "MV80543",    ORANGE)
box(248, 318, 318, 335, "MV80540",    ORANGE)

# Reducer 마커
for (rx, ry, rlbl) in [
    (448, 225, "RED DN200→150"),
    (643, 390, "RED 100×80 Eccentric"),
    (1060, 285, "RED 50×25"),
]:
    box(rx, ry, rx+80, ry+16, rlbl, YELLOW)

# ══════════════════════════════════════════════════════════
# 범례 (우하단)
# ══════════════════════════════════════════════════════════
items = [
    (GREEN,  "장비 Equipment"),
    (RED,    "계장 Instrument"),
    (ORANGE, "밸브 Valve"),
    (BLUE,   "배관 Piping"),
    (PURPLE, "SIS/DSS"),
    (CYAN,   "오프시트 Off-sheet"),
    (YELLOW, "FALL/Reducer"),
    (GREY,   "NOTE/Label"),
]
lx0, ly0 = s(W-175), s(H-len(items)*24-10)
draw.rectangle([lx0-4, ly0-4, lx0+170*SCALE//2, ly0+len(items)*24+4],
               fill=(245,245,245), outline=(80,80,80))
for i, (c, t) in enumerate(items):
    draw.rectangle([lx0+2, ly0+i*24+3, lx0+18, ly0+i*24+19], fill=c)
    draw.text((lx0+22, ly0+i*24+4), t, fill=(20,20,20))

# 저장
out = os.path.join(OUTDIR, "result_visualized_pid_v4.png")
img.save(out)
print(f"저장: {out}  ({img.size[0]}×{img.size[1]}px)")
print(f"표시 요소: 장비 4 | 계장 15 | 밸브 45+ | 배관 20+ | 오프시트 5 | 노트 8")
