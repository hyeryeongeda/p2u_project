"""
CAD ↔ 픽셀 좌표 변환 유틸리티
- CAD: Y축 위쪽, 원점 좌하단, 실수 좌표
- 픽셀: Y축 아래쪽, 원점 좌상단, 정수 좌표
"""
import copy


class CadCoordinateMapper:
    """CAD 월드 좌표 ↔ 뷰포트 픽셀 좌표 변환기"""

    def __init__(self, extents, viewport_size=(1920, 1080), margin=0.02):
        """
        Args:
            extents: {"min_x", "min_y", "max_x", "max_y"} — CAD 도면 범위
            viewport_size: (width, height) 타겟 픽셀 크기
            margin: 가장자리 여백 비율 (0.02 = 2%)
        """
        cad_w = extents["max_x"] - extents["min_x"]
        cad_h = extents["max_y"] - extents["min_y"]
        if cad_w <= 0:
            cad_w = 1.0
        if cad_h <= 0:
            cad_h = 1.0

        vp_w, vp_h = viewport_size
        usable_w = vp_w * (1 - 2 * margin)
        usable_h = vp_h * (1 - 2 * margin)

        self.scale = min(usable_w / cad_w, usable_h / cad_h)
        self.offset_x = extents["min_x"]
        self.offset_y = extents["min_y"]
        self.max_y = extents["max_y"]
        self.vp_w = vp_w
        self.vp_h = vp_h
        self.margin_px_x = vp_w * margin
        self.margin_px_y = vp_h * margin

    def cad_to_pixel(self, x, y):
        """CAD 좌표 → 픽셀 좌표 (Y축 반전)"""
        px = (x - self.offset_x) * self.scale + self.margin_px_x
        py = (self.max_y - y) * self.scale + self.margin_px_y
        return round(px), round(py)

    def pixel_to_cad(self, px, py):
        """픽셀 좌표 → CAD 좌표"""
        x = (px - self.margin_px_x) / self.scale + self.offset_x
        y = self.max_y - (py - self.margin_px_y) / self.scale
        return x, y

    def get_scale_factor(self):
        """CAD 단위당 픽셀 수"""
        return self.scale

    def transform_bbox(self, bbox):
        """bbox dict를 CAD → 픽셀 좌표로 변환"""
        x1, y1 = self.cad_to_pixel(bbox["x"], bbox["y"] + bbox["height"])
        x2, y2 = self.cad_to_pixel(bbox["x"] + bbox["width"], bbox["y"])
        # CAD Y축 반전으로 y1, y2 순서 뒤집힘
        px = min(x1, x2)
        py = min(y1, y2)
        pw = abs(x2 - x1)
        ph = abs(y2 - y1)
        return {"x": px, "y": py, "width": max(pw, 1), "height": max(ph, 1)}

    def transform_point(self, pt):
        """점 dict {x, y}를 CAD → 픽셀로 변환"""
        px, py = self.cad_to_pixel(pt["x"], pt["y"])
        return {"x": px, "y": py}

    def transform_results(self, symbols, pipes, texts):
        """전체 결과 세트를 픽셀 좌표로 변환 (원본 불변, 복사본 반환)"""
        new_symbols = []
        for sym in symbols:
            s = copy.deepcopy(sym)
            s["bbox"] = self.transform_bbox(sym["bbox"])
            s["center"] = self.transform_point(sym["center"])
            new_symbols.append(s)

        new_pipes = []
        for pipe in pipes:
            p = copy.deepcopy(pipe)
            p["start"] = self.transform_point(pipe["start"])
            p["end"] = self.transform_point(pipe["end"])
            new_pipes.append(p)

        new_texts = []
        for txt in texts:
            t = copy.deepcopy(txt)
            t["bbox"] = self.transform_bbox(txt["bbox"])
            t["center"] = self.transform_point(txt["center"])
            new_texts.append(t)

        return new_symbols, new_pipes, new_texts
