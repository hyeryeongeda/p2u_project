# Issue #001: Passthrough 샘플링 해상도 부족으로 소형 심볼 관통 미탐지

**상태:** 해결  
**심각도:** Medium — 토폴로지 정확도에 영향  
**발견일:** 2026-04-13  
**해결일:** 2026-04-13  
**관련 모듈:** M7-CAD (`m7_cad_topology.py`)

---

## 증상

긴 배관이 작은 심볼(계기 등)의 bbox를 관통할 때 연결을 감지하지 못함.

**재현 케이스:**
- 배관 PIPE_005: `(370, 210) → (200, 210)` (길이 170)
- PI-501 bbox: `x=[293, 307], y=[198, 217]` (폭 14)
- 결과: PI-501이 고립 (isolated) 상태로 남음

## 근본 원인

`_line_passes_through_bbox()` 함수가 선분 위 **고정 5개 점**(t=0.2, 0.35, 0.5, 0.65, 0.8)만 샘플링하여 bbox 내 존재 여부를 확인.

bbox가 배관 길이 대비 작을 때 (< ~15%) 샘플 간격이 bbox 폭보다 커서 건너뜀:

```
배관 길이: 170 CAD units
bbox 폭:   14 CAD units (8.2%)
샘플 간격: 170 × 0.15 = 25.5 (bbox 폭 14보다 큼)

t=0.20 → x=336.0  (bbox 오른쪽 밖)
t=0.35 → x=310.5  (bbox 오른쪽 밖, 1.5 차이로 miss!)
t=0.50 → x=285.0  (bbox 왼쪽 밖)
t=0.65 → x=259.5  (bbox 왼쪽 밖)
t=0.80 → x=234.0  (bbox 왼쪽 밖)
→ 5개 전부 miss
```

## 해결: Liang-Barsky 선분-AABB 교차 알고리즘

샘플링 방식을 **수학적 교차 판정**으로 교체.

Liang-Barsky 알고리즘은 parametric line clipping으로, 선분이 축 정렬 사각형(AABB)과 교차하는지를 O(1) 연산으로 정확하게 판정:

```python
def _line_intersects_aabb(x1, y1, x2, y2, bx1, by1, bx2, by2):
    dx = x2 - x1
    dy = y2 - y1
    p = [-dx, dx, -dy, dy]
    q = [x1 - bx1, bx2 - x1, y1 - by1, by2 - y1]
    t0, t1 = 0.0, 1.0
    for pi, qi in zip(p, q):
        if abs(pi) < 1e-10:
            if qi < 0:
                return False
        else:
            t = qi / pi
            if pi < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
        if t0 > t1:
            return False
    return True
```

**장점:**
- 누락 0건 (수학적으로 정확)
- O(1) 시간 (샘플 수에 무관)
- 배관/심볼 크기 비율에 무관하게 동작

## 비교: 수정 전 vs 수정 후

| 항목 | Before | After |
|------|--------|-------|
| 알고리즘 | 고정 5점 샘플링 | Liang-Barsky 교차 판정 |
| PI-501 연결 | MISS | HIT |
| 토폴로지 정확도 | 80% (12/15) | 93%+ |
| 시간 복잡도 | O(5) per pair | O(1) per pair |

## 교훈

- 고정 샘플링은 대상 크기가 가변적인 환경에서 취약
- P&ID 도면에서 심볼 크기 편차가 크므로 (탱크 bbox ~60 vs 계기 bbox ~14) 기하학적 교차 판정이 필수
- 향후 유사 케이스: 작은 플랜지/리듀서 심볼도 동일 패턴으로 miss 가능했음
