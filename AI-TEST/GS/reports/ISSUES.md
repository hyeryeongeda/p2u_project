# CAD Path - Known Issues & Fixes

## Issue #1: Passthrough 샘플링 해상도 부족 (PI-501 미탐지)

**상태:** 미해결  
**영향:** 토폴로지 정확도 80% (수정 후 96%까지 가능)  
**발견:** 2026-04-13

### 증상

긴 배관(170 CAD units)이 작은 심볼 bbox(14 CAD units, 8.2%)를 관통할 때
`_line_passes_through_bbox`의 고정 5개 샘플(t=0.2, 0.35, 0.5, 0.65, 0.8)이
bbox를 건너뛰어 관통을 감지하지 못함.

```
Pipe: (370, 210) → (200, 210)   길이=170
PI-501 bbox: x=[293, 307]       폭=14 (8.2%)

t=0.20: x=336  (bbox 오른쪽 밖)
t=0.35: x=310.5 (bbox 오른쪽 밖, 1.5 차이로 miss)
t=0.50: x=285  (bbox 왼쪽 밖)
→ 5개 샘플 전부 miss
```

### 근본 원인

고정 5포인트 샘플링은 bbox 비율이 ~20% 이상일 때만 안정적으로 동작.
P&ID 도면에서 계기(원형, r=7)처럼 작은 심볼은 긴 배관 대비 8~15% 수준이라 miss 발생.

### 해결 방안

**A. 적응형 샘플링 (권장)**
배관 길이 / 최소 bbox 크기 기반으로 샘플 수를 동적 결정:
```python
def _line_passes_through_bbox(start, end, bbox, margin=2.0):
    # ...AABB 사전 체크 후...
    pipe_len = math.hypot(end["x"]-start["x"], end["y"]-start["y"])
    bbox_min = min(bbox["width"], bbox["height"])
    # 최소 bbox 크기의 절반 간격으로 샘플링
    n_samples = max(5, int(pipe_len / max(bbox_min * 0.5, 1.0)))
    for i in range(1, n_samples):
        t = i / n_samples
        mx = start["x"] + t * (end["x"] - start["x"])
        my = start["y"] + t * (end["y"] - start["y"])
        if bx1 <= mx <= bx2 and by1 <= my <= by2:
            return True
```

**B. 선분-AABB 교차 알고리즘 (정확)**
Cohen-Sutherland 또는 Liang-Barsky 알고리즘으로 정확한 선분-사각형 교차 판정:
```python
def _line_intersects_aabb(x1, y1, x2, y2, bx1, by1, bx2, by2):
    # Liang-Barsky parametric clipping
    dx = x2 - x1
    dy = y2 - y1
    p = [-dx, dx, -dy, dy]
    q = [x1-bx1, bx2-x1, y1-by1, by2-y1]
    t0, t1 = 0.0, 1.0
    for pi, qi in zip(p, q):
        if pi == 0:
            if qi < 0: return False
        else:
            t = qi / pi
            if pi < 0: t0 = max(t0, t)
            else:       t1 = min(t1, t)
        if t0 > t1: return False
    return True
```

**B안이 정확도/성능 모두 우수** — O(1) 연산, 누락 0건.

### 관련 파일

- `mockup/modules/m7_cad_topology.py` : `_line_passes_through_bbox()`
- `mockup/modules/m7_cad_topology.py` : `_find_passthrough_symbols()`
