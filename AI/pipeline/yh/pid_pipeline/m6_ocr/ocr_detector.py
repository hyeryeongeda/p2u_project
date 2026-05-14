# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""EasyOCR adapter for the M6 OCR stage.

Wraps the ``easyocr`` package so the rest of pid-pipeline can consume a
list of ``TextRecognized`` objects (pid-pipeline's native OCR model).

Lazy-import design (same pattern as ``YoloDetector``):
  - ``easyocr`` is imported inside ``_ensure_reader`` only. Constructing
    an ``EasyOcrDetector`` never touches torch or downloads any models.
  - First ``detect()`` call triggers the ~300MB model download (one-time,
    cached by EasyOCR under the user profile).

Returned bounding boxes are axis-aligned — EasyOCR reports a quadrilateral
of 4 points; we take the min/max over x and y to convert to the pid-pipeline
``BoundingBox`` rectangle.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from pid_pipeline.m6_ocr.tag_postprocess import postprocess_tag
from pid_pipeline.m6_ocr.text_recognized import TextRecognized


def preprocess_for_ocr(image_bgr: np.ndarray, upscale: float = 2.0) -> np.ndarray:
    """P&ID-tuned preprocessing for EasyOCR.

    Slide 4 explicitly flagged low OCR accuracy. P&ID tag fonts are ~10-15
    px tall on a 1x image — EasyOCR performs best when character height is
    ≥25 px. This combines:

    1. Upscale (default 2x, cubic) — recovers small tag text.
    2. Grayscale — drops colored overlays that confuse the detector.
    3. CLAHE — adaptive local contrast, strengthens thin black strokes
       without amplifying background noise (unlike global histogram eq).

    Returns a 3-channel BGR image (EasyOCR expects 3 channels even when
    we feed it grayscale content).
    """
    if image_bgr is None or image_bgr.size == 0:
        return image_bgr
    h, w = image_bgr.shape[:2]
    if upscale and upscale != 1.0:
        image_bgr = cv2.resize(
            image_bgr, (int(w * upscale), int(h * upscale)),
            interpolation=cv2.INTER_CUBIC,
        )
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    return cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)


@dataclass
class OcrRecognition:
    """One OCR detection: bounding box + text + engine confidence.

    Splits the pydantic ``TextRecognized`` (no confidence field by design)
    from the engine confidence we want to surface through the API. Keeps
    the native model unchanged so existing pipeline consumers don't break.
    """
    text: TextRecognized
    confidence: float


class EasyOcrDetector:
    """Lazy-loading wrapper around ``easyocr.Reader``.

    Parameters
    ----------
    languages : tuple[str, ...]
        EasyOCR language codes. P&ID diagrams usually need only ``("en",)``.
        Korean-mixed docs would use ``("en", "ko")``.
    gpu : bool
        If True, use CUDA when available. Falls back silently to CPU if
        CUDA isn't compiled in.
    """

    def __init__(self, languages: tuple[str, ...] = ("en",), gpu: bool = True) -> None:
        self.languages = list(languages)
        self.gpu = gpu
        self._reader: Any = None

    def _ensure_reader(self):
        if self._reader is None:
            import easyocr  # lazy; heavy deps only loaded when really used
            self._reader = easyocr.Reader(self.languages, gpu=self.gpu)
        return self._reader

    def is_loaded(self) -> bool:
        return self._reader is not None

    def detect(
        self,
        image_bgr: np.ndarray,
        min_confidence: float = 0.3,
        paragraph: bool = False,
        preprocess: bool = True,
        upscale: float = 2.0,
        postprocess: bool = True,
    ) -> list[OcrRecognition]:
        """Run OCR on a BGR cv2 image.

        :param image_bgr: HxWx3 ``uint8`` BGR array (cv2 default).
        :param min_confidence: Drop detections whose confidence < this.
        :param paragraph: If True, EasyOCR merges adjacent lines.
        :param preprocess: If True, apply ``preprocess_for_ocr`` (upscale +
            CLAHE) before running EasyOCR. Default True — fixes the slide-4
            "인식률 낮음" issue on P&ID drawings with small tag text.
        :param upscale: Upscale factor passed to ``preprocess_for_ocr``.
        :param postprocess: If True, pipe each recognised string through
            :func:`tag_postprocess.postprocess_tag` (O↔0, l↔1, case
            normalisation, pattern-based confidence boost). Default True.
        :return: list[OcrRecognition]. Bounding boxes are rescaled back to
            the **original** image coordinate space so downstream consumers
            don't need to know preprocessing happened.
        """
        if image_bgr is None or image_bgr.size == 0:
            return []

        reader = self._ensure_reader()
        if preprocess:
            input_img = preprocess_for_ocr(image_bgr, upscale=upscale)
            # bboxes from EasyOCR come in the upscaled coordinate space; divide
            # by the same factor so downstream sees pixel coords on the
            # original image.
            scale_inv = 1.0 / upscale if upscale else 1.0
        else:
            input_img = image_bgr
            scale_inv = 1.0

        # EasyOCR returns list of (quad_points, text, confidence) when detail=1
        results = reader.readtext(input_img, detail=1, paragraph=paragraph)

        out: list[OcrRecognition] = []
        for entry in results:
            # paragraph=True drops the confidence column; normalize both shapes
            if paragraph:
                quad, text = entry[0], entry[1]
                conf = 1.0
            else:
                quad, text, conf = entry[0], entry[1], float(entry[2])
            if not text:
                continue
            final_text = str(text)
            final_conf = conf
            if postprocess:
                cleaned = postprocess_tag(final_text)
                final_text = cleaned.cleaned
                # Nudge confidence based on pattern match.
                # Clamp to [0, 1] so downstream thresholding stays sane.
                final_conf = max(0.0, min(1.0, conf + cleaned.confidence_delta))
            if final_conf < min_confidence:
                continue
            xs = [p[0] * scale_inv for p in quad]
            ys = [p[1] * scale_inv for p in quad]
            tr = TextRecognized(
                topX=float(min(xs)),
                topY=float(min(ys)),
                bottomX=float(max(xs)),
                bottomY=float(max(ys)),
                text=final_text,
            )
            out.append(OcrRecognition(text=tr, confidence=final_conf))
        return out
