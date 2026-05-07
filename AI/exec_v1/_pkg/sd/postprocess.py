"""YOLO 검출 결과 후처리 — 노이즈 박스 / 중복 박스 정제.

현재 적용 단계:
  1. 크기 필터 — min_w / min_h / max_aspect_ratio 어긋난 박스 제거
  2. 완전 포함 제거 — 큰 박스에 거의 포함된 작은 박스 삭제

(부분 겹침 병합은 추후 단계)
"""
from __future__ import annotations


def _wh(b):
    return b[2] - b[0], b[3] - b[1]


def _area(b):
    w, h = _wh(b)
    return max(0, w) * max(0, h)


def _intersection_area(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    return max(0, ix2 - ix1) * max(0, iy2 - iy1)


def filter_by_size(boxes, min_w: float = 12, min_h: float = 12,
                   max_aspect_ratio: float = 6.0) -> tuple[list, list[int]]:
    """크기/종횡비 어긋난 박스 제거. 살아남은 박스 + 제거된 원본 인덱스 반환."""
    kept_boxes, dropped_idx = [], []
    for i, b in enumerate(boxes):
        w, h = _wh(b)
        if w < min_w or h < min_h:
            dropped_idx.append(i)
            continue
        if min(w, h) <= 0:
            dropped_idx.append(i)
            continue
        ar = max(w / h, h / w)
        if ar > max_aspect_ratio:
            dropped_idx.append(i)
            continue
        kept_boxes.append(b)
    return kept_boxes, dropped_idx


def remove_contained(boxes, contain_ratio: float = 0.9) -> tuple[list, list[int]]:
    """큰 박스가 작은 박스를 contain_ratio 이상 덮으면 작은 거 삭제.

    contain_ratio = (작은∩큰) / 작은_면적
    """
    # 면적 큰 박스부터 처리하면 큰 박스가 keep 에 먼저 들어가고,
    # 그 안에 들어오는 작은 박스들이 차례로 제거됨
    order = sorted(range(len(boxes)), key=lambda i: -_area(boxes[i]))

    keep_idx_in_orig: list[int] = []  # 원본 인덱스 기준
    dropped_idx: list[int] = []

    for i in order:
        b = boxes[i]
        b_area = _area(b)
        if b_area <= 0:
            dropped_idx.append(i)
            continue
        is_contained = False
        for kj in keep_idx_in_orig:
            big = boxes[kj]
            inter = _intersection_area(b, big)
            if inter / b_area >= contain_ratio:
                is_contained = True
                break
        if is_contained:
            dropped_idx.append(i)
        else:
            keep_idx_in_orig.append(i)

    # 원본 입력 순서를 유지해 반환
    keep_idx_in_orig.sort()
    kept_boxes = [boxes[i] for i in keep_idx_in_orig]
    return kept_boxes, dropped_idx


def _iou(a, b) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter == 0:
        return 0.0
    return inter / (_area(a) + _area(b) - inter)


def merge_overlap(boxes, iou_thresh: float = 0.45,
                  area_ratio_max: float = 2.0) -> tuple[list, int]:
    """부분 겹침 박스를 union 으로 병합.

    조건: IoU >= thresh AND max(area1,area2)/min(area1,area2) <= area_ratio_max.
    면적 차이가 큰 (서로 다른 종류일 가능성) 박스 쌍은 병합 안 함.
    """
    if not boxes:
        return [], 0
    items = list(enumerate(boxes))
    used = [False] * len(items)
    kept = []
    n_merged = 0

    for i in range(len(items)):
        if used[i]:
            continue
        cluster = [items[i][1]]
        used[i] = True
        # cluster 에 들어간 박스와 겹치는 다른 박스를 빨아들임 (transitive)
        idx = 0
        while idx < len(cluster):
            cur = cluster[idx]
            for j in range(len(items)):
                if used[j]:
                    continue
                cand = items[j][1]
                if _iou(cur, cand) < iou_thresh:
                    continue
                a1, a2 = _area(cur), _area(cand)
                if max(a1, a2) / max(min(a1, a2), 1e-6) > area_ratio_max:
                    continue
                cluster.append(cand)
                used[j] = True
                n_merged += 1
            idx += 1
        if len(cluster) == 1:
            kept.append(cluster[0])
        else:
            x1 = min(b[0] for b in cluster)
            y1 = min(b[1] for b in cluster)
            x2 = max(b[2] for b in cluster)
            y2 = max(b[3] for b in cluster)
            kept.append([x1, y1, x2, y2])

    return kept, n_merged


def postprocess(boxes,
                min_w: float = 12, min_h: float = 12,
                max_aspect_ratio: float = 6.0,
                contain_ratio: float = 0.9,
                merge_iou: float = 0.45,
                merge_area_ratio_max: float = 2.0) -> dict:
    """크기 필터 → 포함 제거 → 부분 겹침 병합. 통계 dict 반환."""
    n_orig = len(boxes)
    after_size, dropped_size = filter_by_size(boxes, min_w, min_h, max_aspect_ratio)
    after_contain, dropped_contain = remove_contained(after_size, contain_ratio)
    after_merge, n_merged = merge_overlap(after_contain, merge_iou, merge_area_ratio_max)
    return {
        "boxes": after_merge,
        "n_orig": n_orig,
        "n_after_size": len(after_size),
        "n_after_contain": len(after_contain),
        "n_after_merge": len(after_merge),
        "n_dropped_size": len(dropped_size),
        "n_dropped_contain": len(dropped_contain),
        "n_merged_pairs": n_merged,
        "params": {
            "min_w": min_w, "min_h": min_h,
            "max_aspect_ratio": max_aspect_ratio,
            "contain_ratio": contain_ratio,
            "merge_iou": merge_iou,
            "merge_area_ratio_max": merge_area_ratio_max,
        },
    }
