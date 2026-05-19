"""Overlay 이미지 생성: 원본 도면 위에 분석 결과(nodes/edges) 를 오버레이한 JPG.

지속성:
    - **DB**(`drawings.overlay_image` BYTEA): source of truth. 컨테이너 교체/디스크
       손실에도 살아남는다.
    - **파일 캐시**(`settings.RESULT_DIR / "{drawing_id}_overlay.jpg"`): 정적 서빙용.
       없으면 DB 에서 materialize 후 반환 (self-healing).
    - dual-write — 생성 시 DB + 파일 둘 다 기록. `force=True` 로 무효화 가능.

지원 입력 포맷:
    - raster: PDF / PNG / JPG / JPEG / TIFF      → fitz/Pillow 만 필요 (web container)
    - vector: DXF                                 → ezdxf + matplotlib backend 로 직접 raster
    - vector: DWG                                 → LibreDWG (dwg2dxf) 로 DXF 변환 후 위와 동일

워커 컨테이너만 ezdxf/matplotlib/LibreDWG 가 있으므로, DXF/DWG 오버레이는 워커에서
분석 완료 직후 `build_and_persist_overlay_sync()` 로 생성된다 (tasks/inference.py).
이후 web 컨테이너는 DB/파일캐시 에서 read-only 로 서빙. 구도면 backfill 은 재분석으로.

엔진별 nodes 좌표 컨벤션:
    - v21: x,y = 박스 중심                   → bbox = (x-w/2, y-h/2, x+w/2, y+h/2)
    - pid: x,y = 박스 좌상단                 → bbox = (x, y, x+w, y+h)
    그 외 엔진은 좌상단으로 가정.
"""
from __future__ import annotations

import asyncio
import logging
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models.drawing import Drawing, DrawingStatus
from models.user import User
from services.drawing_service import ensure_can_view, get_drawing_or_404
from utils.exceptions import APIException, NotFound, ResultNotReady

logger = logging.getLogger(__name__)


# backend.json 표준 type → 색상 (RGB)
_PALETTE: dict[str, tuple[int, int, int]] = {
    "valve":      (31, 119, 180),
    "instrument": (127, 127, 127),
    "equipment":  (188, 189, 34),
    "rotating":   (140, 86, 75),
    "fitting":    (197, 176, 213),
    "annotation": (152, 223, 138),
    "tank":       (188, 189, 34),
    "pump":       (140, 86, 75),
    "other":      (127, 127, 127),
    "symbol":     (31, 119, 180),
}
_DEFAULT_COLOR = (200, 0, 200)

# Raster 원본 (PDF/이미지) — fitz/Pillow 만 필요 → web/worker 어디서나 가능
_RASTER_FORMATS = {"PDF", "PNG", "JPG", "JPEG", "TIF", "TIFF"}
# Vector 원본 — ezdxf+matplotlib (DXF) 또는 추가로 LibreDWG (DWG) 필요. 워커에서만 가능.
_VECTOR_FORMATS = {"DXF", "DWG"}

# 엔진별 nodes 좌표 컨벤션 — True 면 (x,y) 가 박스 중심.
_CENTER_CONVENTION_ENGINES = {"v21"}

# DXF 렌더 시 제외할 블록 (학습 안 한 title block / watermark). pp/src/dxf_to_pdf.py 와 동기.
_DXF_EXCLUDE_BLOCKS = {"Template_A1", "WM_A1"}


class OverlayUnavailable(APIException):
    """오버레이 생성을 지원하지 않는 입력 포맷."""
    status_code = 415
    error_code = "OVERLAY_UNAVAILABLE"
    default_message = "Overlay rendering is not supported for this input format"


def overlay_file_path(drawing_id: uuid.UUID | str) -> Path:
    """drawing_id 기준 오버레이 JPG 의 절대경로."""
    return settings.RESULT_DIR / f"{drawing_id}_overlay.jpg"


def _bbox_for(node: dict, center_convention: bool) -> tuple[float, float, float, float] | None:
    try:
        x = float(node["x"])
        y = float(node["y"])
        w = float(node["width"])
        h = float(node["height"])
    except (KeyError, TypeError, ValueError):
        return None
    if w <= 0 or h <= 0:
        return None
    if center_convention:
        return (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
    return (x, y, x + w, y + h)


def _make_dxf_to_pixel(dxf_bbox: list | tuple, scene_w: int, scene_h: int):
    """DXF 모델 좌표 → raster 픽셀 좌표 affine 변환 (Y 축 flip 포함).

    엔진(strict 등) 이 coord_space="dxf_model" 을 표시하면 호출. 변환 후 정렬된
    (x0,y0,x1,y1) 픽셀 좌표를 반환하는 함수를 만들어 _draw_annotations 가 사용.
    """
    bx0, by0, bx1, by1 = (float(v) for v in dxf_bbox[:4])
    bw = bx1 - bx0
    bh = by1 - by0
    if bw <= 0 or bh <= 0:
        return None
    sx = scene_w / bw
    sy = scene_h / bh

    def _tf(x: float, y: float) -> tuple[float, float]:
        px = (x - bx0) * sx
        py = (by1 - y) * sy        # DXF y up → raster y down
        return (px, py)

    return _tf


def _get_engine_overlay_hints(engine_name: str | None, result: dict,
                              source_path: Path, input_format: str) -> dict:
    """엔진 인스턴스의 overlay_hints 를 안전하게 호출. 실패 시 빈 dict."""
    if not engine_name:
        return {}
    try:
        from ml.engines import REGISTRY
        eng = REGISTRY.get(engine_name)
    except Exception:
        logger.exception("[overlay] engine REGISTRY import failed")
        return {}
    if eng is None or not hasattr(eng, "overlay_hints"):
        return {}
    try:
        hints = eng.overlay_hints(result, source_path, input_format)
    except Exception:
        logger.exception("[overlay] engine.overlay_hints failed for %s", engine_name)
        return {}
    return hints or {}


def _render_pdf_to_image(source_path: Path, target_size: tuple[int, int]):
    from PIL import Image
    import fitz  # PyMuPDF
    with fitz.open(source_path) as doc:
        if doc.page_count == 0:
            raise NotFound("PDF has no pages")
        page = doc[0]
        zoom_x = target_size[0] / page.rect.width
        zoom_y = target_size[1] / page.rect.height
        mat = fitz.Matrix(zoom_x, zoom_y)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _render_dxf_to_image(dxf_path: Path, target_size: tuple[int, int],
                         dpi: int = 220, margin_ratio: float = 0.2,
                         dxf_bbox: list | None = None):
    """ezdxf + matplotlib backend 로 DXF 를 직접 raster 로 렌더 (PDF 우회).

    dxf_bbox ([xmin, ymin, xmax, ymax]) 가 주어지면 AI pipeline 의 render_full_to_png
    와 동일한 뷰포트로 렌더 → 검출 좌표계와 1:1 정합.
    없으면 INSERT 엔티티 bbox + margin 으로 추정 (fallback, 정합 보장 안 됨).

    ImportError → OverlayUnavailable (ezdxf/matplotlib 미설치 — web container 등).
    """
    try:
        import ezdxf
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from ezdxf import bbox
        from ezdxf.addons.drawing import Frontend, RenderContext
        from ezdxf.addons.drawing.config import (
            BackgroundPolicy, ColorPolicy, Configuration,
        )
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    except ImportError as e:
        raise OverlayUnavailable(
            f"DXF/DWG overlay requires ezdxf+matplotlib (worker-only deps): {e}"
        ) from e

    import io
    from PIL import Image

    target_w, target_h = target_size

    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()

    # dxf_bbox 검증: 타입·길이·비축퇴 여부 확인. 문제 있으면 INSERT fallback 으로.
    _viewport: tuple[float, float, float, float] | None = None
    if dxf_bbox is not None:
        try:
            if len(dxf_bbox) < 4:
                raise ValueError(f"길이 {len(dxf_bbox)} < 4")
            bx0, by0, bx1, by1 = (float(v) for v in dxf_bbox[:4])
            if bx1 <= bx0 or by1 <= by0:
                raise ValueError(f"축퇴 뷰포트 ({bx0},{by0})→({bx1},{by1})")
            _viewport = (bx0, by0, bx1, by1)
        except Exception as exc:
            logger.warning("[overlay] dxf_bbox 무효 (%s) — INSERT bbox fallback 사용", exc)

    if _viewport is not None:
        # AI pipeline 이 저장한 정확한 뷰포트 사용 → 검출 좌표계와 정합
        fx0, fy0, fx1, fy1 = _viewport
    else:
        # fallback: INSERT 엔티티 bbox + margin
        inserts = [
            e for e in msp
            if e.dxftype() == "INSERT"
            and e.dxf.name not in _DXF_EXCLUDE_BLOCKS
            and not e.dxf.name.startswith("*")
        ]
        if not inserts:
            raise NotFound("DXF has no renderable INSERT entities")

        ext = bbox.extents(inserts, fast=True)
        ix0, iy0 = ext.extmin.x, ext.extmin.y
        ix1, iy1 = ext.extmax.x, ext.extmax.y

        mx = (ix1 - ix0) * margin_ratio + 5
        my = (iy1 - iy0) * margin_ratio + 5
        fx0, fy0, fx1, fy1 = ix0 - mx, iy0 - my, ix1 + mx, iy1 + my

        # aspect 정합 — 분석 결과 scene 비율과 맞춤
        aspect_canvas = target_w / target_h
        aspect_world = (fx1 - fx0) / (fy1 - fy0)
        if aspect_world > aspect_canvas:
            new_h = (fx1 - fx0) / aspect_canvas
            cy = (fy0 + fy1) / 2
            fy0, fy1 = cy - new_h / 2, cy + new_h / 2
        else:
            new_w = (fy1 - fy0) * aspect_canvas
            cx = (fx0 + fx1) / 2
            fx0, fx1 = cx - new_w / 2, cx + new_w / 2

    fig = plt.figure(figsize=(target_w / dpi, target_h / dpi), dpi=dpi)
    try:
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_axis_off()
        cfg = Configuration(
            background_policy=BackgroundPolicy.WHITE,
            color_policy=ColorPolicy.MONOCHROME_LIGHT_BG,
            lineweight_scaling=1.0,
            min_lineweight=0.25,
        )
        Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(
            msp, finalize=True,
        )
        ax.set_xlim(fx0, fx1)
        ax.set_ylim(fy0, fy1)

        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=dpi)
        buf.seek(0)
        img = Image.open(buf).convert("RGB")
    finally:
        plt.close(fig)
    return img


def _render_dwg_to_image(dwg_path: Path, target_size: tuple[int, int],
                         dxf_bbox: list | None = None):
    """DWG → (LibreDWG dwg2dxf) → DXF → ezdxf raster. 임시 DXF 는 자동 정리."""
    try:
        from ml.converters import dwg_to_dxf
    except ImportError as e:
        raise OverlayUnavailable(
            f"DWG overlay requires LibreDWG (worker-only): {e}"
        ) from e

    with tempfile.TemporaryDirectory() as tmp:
        try:
            dxf_path = dwg_to_dxf.convert(dwg_path, Path(tmp))
        except Exception as e:
            raise OverlayUnavailable(f"DWG→DXF failed: {e}") from e
        return _render_dxf_to_image(dxf_path, target_size, dxf_bbox=dxf_bbox)


def _render_source(source_path: Path, input_format: str,
                   target_size: tuple[int, int],
                   dxf_bbox: list | None = None):
    """원본 파일을 PIL Image (RGB) 로 로드 후 target_size 로 리사이즈.

    포맷별 렌더 경로:
        PDF                  → fitz (PyMuPDF) 첫 페이지 raster
        PNG/JPG/JPEG/TIF/TIFF → Pillow 로 직접 로드
        DXF                  → ezdxf + matplotlib backend 직접 raster
        DWG                  → LibreDWG 로 DXF 변환 후 DXF 경로

    dxf_bbox: AI pipeline 이 사용한 뷰포트 [xmin,ymin,xmax,ymax]. DXF/DWG 에만 유효.
    그 외 포맷 → OverlayUnavailable (415).
    """
    from PIL import Image

    fmt = input_format.upper()

    if fmt == "PDF":
        img = _render_pdf_to_image(source_path, target_size)
    elif fmt in {"PNG", "JPG", "JPEG", "TIF", "TIFF"}:
        img = Image.open(source_path).convert("RGB")
    elif fmt == "DXF":
        img = _render_dxf_to_image(source_path, target_size, dxf_bbox=dxf_bbox)
    elif fmt == "DWG":
        img = _render_dwg_to_image(source_path, target_size, dxf_bbox=dxf_bbox)
    else:
        raise OverlayUnavailable(
            f"Overlay rendering not supported for {fmt!r}; "
            f"supported: {sorted(_RASTER_FORMATS | _VECTOR_FORMATS)}"
        )

    if img.size != target_size:
        img = img.resize(target_size, Image.LANCZOS)
    return img


def _draw_annotations(img, result: dict, *, engine: str | None,
                      line_width: int, font_size: int, draw_labels: bool,
                      center_convention: bool | None = None,
                      coord_transform=None):
    """노드/엣지 박스를 raster 위에 그림.

    coord_transform: (dx, dy) -> (px, py) 함수. 노드 좌표가 raster pixel 이 아닌
    엔진(strict 의 DXF 모델 좌표 등) 에서 호출. None 이면 좌표를 그대로 사용.
    center_convention: (x,y) 가 박스 중심이면 True. None 이면 _CENTER_CONVENTION_ENGINES
    로 판정 (옛 호환 경로).
    """
    from PIL import ImageDraw, ImageFont

    draw = ImageDraw.Draw(img, "RGBA")
    try:
        font = ImageFont.truetype("arial.ttf", font_size)
    except OSError:
        font = ImageFont.load_default()

    if center_convention is None:
        center_convention = (engine or "").lower() in _CENTER_CONVENTION_ENGINES
    edge_color = (0, 102, 204, 200)
    edge_width = max(1, line_width - 1)

    # edges 먼저 (박스가 위로 올라가도록)
    for e in result.get("edges", []) or []:
        for seg in e.get("pipe_segments", []) or []:
            try:
                x1 = float(seg["x1"]); y1 = float(seg["y1"])
                x2 = float(seg["x2"]); y2 = float(seg["y2"])
            except (KeyError, TypeError, ValueError):
                continue
            if coord_transform is not None:
                x1, y1 = coord_transform(x1, y1)
                x2, y2 = coord_transform(x2, y2)
            draw.line([(x1, y1), (x2, y2)], fill=edge_color, width=edge_width)

    for n in result.get("nodes", []) or []:
        bbox = _bbox_for(n, center_convention)
        if bbox is None:
            continue
        x1, y1, x2, y2 = bbox
        if coord_transform is not None:
            x1, y1 = coord_transform(x1, y1)
            x2, y2 = coord_transform(x2, y2)
            # Y 축 flip 후 정렬 — PIL 은 (x0<x1, y0<y1) 요구.
            if x1 > x2:
                x1, x2 = x2, x1
            if y1 > y2:
                y1, y2 = y2, y1
        cls = (n.get("type") or n.get("category") or "annotation").lower()
        if cls not in _PALETTE and n.get("category"):
            cls = str(n.get("category")).lower()
        color = _PALETTE.get(cls, _DEFAULT_COLOR)
        draw.rectangle([x1, y1, x2, y2], outline=color, width=line_width)

        if not draw_labels:
            continue
        label = n.get("tag") or n.get("label") or n.get("id") or ""
        if not label:
            continue
        tw = draw.textlength(label, font=font)
        th = font_size + 2
        ly1 = max(0, y1 - th - 2)
        draw.rectangle([x1, ly1, x1 + tw + 6, ly1 + th + 2],
                       fill=color + (220,))
        draw.text((x1 + 3, ly1), label, fill=(255, 255, 255), font=font)

    return img


def _build_overlay_bytes(source_path: Path, input_format: str,
                         engine: str | None, result: dict,
                         *, line_width: int, font_size: int,
                         draw_labels: bool) -> bytes:
    """오버레이 JPG 를 메모리 상에서 생성해 bytes 로 반환."""
    import io

    scene = (result or {}).get("scene") or {}
    try:
        width = int(scene["width"])
        height = int(scene["height"])
    except (KeyError, TypeError, ValueError):
        raise NotFound("Result has no scene size — cannot render overlay")
    if width <= 0 or height <= 0:
        raise NotFound("Result scene size is invalid")

    meta = (result or {}).get("_meta") or {}

    # 엔진 hook 으로 overlay 힌트 수집 (좌표공간/dxf_bbox/center_convention …).
    # 엔진별 좌표계 차이를 엔진이 직접 책임. 빈 dict 면 raster pixel 기본 동작.
    hints = _get_engine_overlay_hints(engine, result, source_path, input_format)
    # PID+DXF: AI pipeline 이 저장한 뷰포트 → 검출 좌표계와 1:1 정합.
    # 우선순위: hints.dxf_bbox > _meta.dxf_bbox.
    dxf_bbox: list | None = hints.get("dxf_bbox") or meta.get("dxf_bbox")
    coord_space: str = hints.get("coord_space") or "pixel"
    center_convention = hints.get("center_convention")
    if center_convention is None:
        center_convention = (engine or "").lower() in _CENTER_CONVENTION_ENGINES
    # V21+DXF/DWG/이미지: 검출에 실제 사용된 PDF 경로 → 재렌더하면 좌표계 일치.
    # 원본이 이미 PDF 이면 source_path 와 동일하므로 조건 생략.
    source_pdf_path: str | None = meta.get("source_pdf")
    fmt_up = input_format.upper()

    if (source_pdf_path
            and fmt_up not in {"PDF"}
            and Path(source_pdf_path).exists()):
        img = _render_pdf_to_image(Path(source_pdf_path), (width, height))
    else:
        img = _render_source(source_path, input_format, target_size=(width, height),
                             dxf_bbox=dxf_bbox)

    # 노드 좌표가 DXF 모델 공간이면 affine 변환 함수 생성 (Y flip 포함).
    # raster pixel 공간이면 transform 불필요.
    coord_transform = None
    if coord_space == "dxf_model" and dxf_bbox is not None:
        coord_transform = _make_dxf_to_pixel(dxf_bbox, width, height)
        if coord_transform is None:
            logger.warning(
                "[overlay] engine=%s coord_space=dxf_model 인데 dxf_bbox 가 축퇴 — "
                "원본 좌표 그대로 사용", engine,
            )

    img = _draw_annotations(
        img, result,
        engine=engine,
        line_width=line_width,
        font_size=font_size,
        draw_labels=draw_labels,
        center_convention=center_convention,
        coord_transform=coord_transform,
    )
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=85, optimize=True)
    return buf.getvalue()


def _write_cache(out_path: Path, data: bytes) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)


async def _load_overlay_bytes(db: AsyncSession, drawing_id: uuid.UUID) -> bytes | None:
    """DB 에서 overlay_image BYTEA 만 골라 가져온다 (deferred 컬럼 우회).

    drawing row 전체를 다시 가져오지 않고 컬럼만 SELECT — 메모리/네트워크 절약.
    """
    return await db.scalar(
        select(Drawing.overlay_image).where(Drawing.id == drawing_id)
    )


async def _request_worker_overlay(
    drawing_id: uuid.UUID,
    *,
    line_width: int,
    font_size: int,
    draw_labels: bool,
    force: bool,
    timeout: float = 60.0,
) -> None:
    """DXF/DWG 등 web 컨테이너 deps 부재 포맷을 worker 에 위임해 생성.

    Celery 가 DB+파일 dual-write 까지 완료한 뒤 리턴. 호출자는 cache/DB 재조회로
    bytes 를 얻는다. broker/worker 부재 또는 timeout 시 OverlayUnavailable.
    """
    from celery.exceptions import TimeoutError as CeleryTimeoutError
    from kombu.exceptions import OperationalError

    from celery_app import celery_app

    def _call() -> None:
        async_result = celery_app.send_task(
            "tasks.overlay.build",
            args=[str(drawing_id)],
            kwargs={
                "line_width": line_width,
                "font_size": font_size,
                "draw_labels": draw_labels,
                "force": force,
            },
        )
        try:
            async_result.get(timeout=timeout, disable_sync_subtasks=False)
        finally:
            async_result.forget()

    try:
        await asyncio.to_thread(_call)
    except OperationalError as e:
        raise OverlayUnavailable(
            f"worker dispatch failed (broker unreachable): {e}"
        ) from e
    except CeleryTimeoutError as e:
        raise OverlayUnavailable(
            f"worker overlay build timed out after {timeout}s"
        ) from e


def build_overlay_for_drawing_sync(
    drawing: Drawing,
    db,
    *,
    line_width: int = 3,
    font_size: int = 14,
    draw_labels: bool = True,
    force: bool = False,
) -> bytes:
    """worker 측 on-demand 오버레이 생성 (raise). DB+파일 dual-write.

    `build_and_persist_overlay_sync` 와 달리 예외를 삼키지 않음 — Celery dispatcher
    가 실패를 감지할 수 있어야 하므로. force=True 면 기존 캐시/DB BYTEA 무효화 후 재생성.
    """
    if drawing.result is None:
        raise NotFound("Drawing has no result to render overlay from")
    source_path = Path(drawing.source_file)
    if not source_path.exists():
        raise NotFound("Source file no longer exists on disk")

    out_path = overlay_file_path(drawing.id)
    if force:
        out_path.unlink(missing_ok=True)
        drawing.overlay_image = None
        db.commit()

    data = _build_overlay_bytes(
        source_path,
        drawing.input_format,
        drawing.engine,
        drawing.result,
        line_width=line_width,
        font_size=font_size,
        draw_labels=draw_labels,
    )
    drawing.overlay_image = data
    db.commit()
    _write_cache(out_path, data)
    return data


async def generate_overlay(
    db: AsyncSession,
    drawing_id: uuid.UUID,
    user: User,
    *,
    line_width: int = 3,
    font_size: int = 14,
    labels: bool = True,
    force: bool = False,
) -> tuple[Drawing, Path]:
    """원본 + 분석결과 → 오버레이 JPG.

    조회 순서 (force=False):
        1) 파일 캐시 hit                          → 그대로 반환
        2) DB 에 overlay_image bytes 존재         → 파일로 materialize 후 반환
        3) 둘 다 없음                             → 새로 생성 + DB/파일 dual-write

    force=True 면 캐시/DB 무시하고 재생성 후 dual-write.

    포맷별 생성 경로:
        raster (PDF/PNG/JPG/JPEG/TIF/TIFF) → web 컨테이너에서 직접 (fitz/Pillow).
        vector (DXF/DWG)                    → ezdxf/LibreDWG 가 worker 전용이므로
                                              Celery `tasks.overlay.build` 로 위임,
                                              완료 후 worker 가 채운 캐시 재조회.

    Raises:
        ResultNotReady     : 분석 미완료
        OverlayUnavailable : worker 위임 실패 / 미지원 포맷
        NotFound           : 원본/결과 누락
    """
    drawing = await get_drawing_or_404(db, drawing_id)
    await ensure_can_view(db, drawing, user)

    if drawing.status != DrawingStatus.COMPLETED:
        raise ResultNotReady(drawing.status.value)

    out_path = overlay_file_path(drawing.id)

    if not force:
        # 1) 파일 캐시 hit
        if out_path.exists():
            return drawing, out_path
        # 2) DB 에 bytes 가 있으면 파일로 복원
        cached_bytes = await _load_overlay_bytes(db, drawing.id)
        if cached_bytes:
            await asyncio.to_thread(_write_cache, out_path, cached_bytes)
            return drawing, out_path

    # 3) 새로 생성
    source_path = Path(drawing.source_file)
    if not source_path.exists():
        raise NotFound("Source file no longer exists on disk")
    if drawing.result is None:
        raise NotFound("Drawing has no result to render overlay from")

    fmt = (drawing.input_format or "").upper()
    if fmt in _VECTOR_FORMATS:
        # web 컨테이너에 ezdxf/LibreDWG 가 없음 — worker 에 위임
        await _request_worker_overlay(
            drawing.id,
            line_width=line_width,
            font_size=font_size,
            draw_labels=labels,
            force=force,
        )
        # worker 가 DB+파일 dual-write 완료. 파일 → DB 순으로 재조회.
        if out_path.exists():
            return drawing, out_path
        cached_bytes = await _load_overlay_bytes(db, drawing.id)
        if cached_bytes:
            await asyncio.to_thread(_write_cache, out_path, cached_bytes)
            return drawing, out_path
        # 워커가 성공이라 했는데 산출물이 없음 — 정합성 깨짐.
        raise OverlayUnavailable(
            "worker reported success but no overlay bytes were persisted"
        )

    # raster — web 컨테이너에서 직접 생성
    data = await asyncio.to_thread(
        _build_overlay_bytes,
        source_path,
        drawing.input_format,
        drawing.engine,
        drawing.result,
        line_width=line_width,
        font_size=font_size,
        draw_labels=labels,
    )

    # DB + 파일 dual-write
    drawing.overlay_image = data
    await db.commit()
    await asyncio.to_thread(_write_cache, out_path, data)

    return drawing, out_path


# ---------- 워커용 sync 진입점 ----------
def build_and_persist_overlay_sync(drawing: Drawing, db) -> bytes | None:
    """워커(Celery) 가 분석 완료 직후 호출. DXF/DWG 포함 모든 포맷을 처리.

    실패해도 분석 자체는 성공 처리하기 위해 예외를 삼키고 None 반환 (호출자가 로깅).
    성공 시 `drawing.overlay_image` 갱신 + 파일캐시 작성 + bytes 반환.

    NOTE: 호출자는 `drawing.result` 가 채워지고 `drawing.status==COMPLETED` 라고
    가정. db 는 sync Session (SessionLocal()), 호출자가 commit/close 책임.
    """
    if drawing.result is None:
        logger.info("overlay skip: drawing %s has no result", drawing.id)
        return None

    source_path = Path(drawing.source_file)
    if not source_path.exists():
        logger.warning("overlay skip: source file gone %s", source_path)
        return None

    try:
        data = _build_overlay_bytes(
            source_path,
            drawing.input_format,
            drawing.engine,
            drawing.result,
            line_width=3,
            font_size=14,
            draw_labels=True,
        )
    except OverlayUnavailable as e:
        logger.info("overlay unsupported for %s: %s", drawing.id, e)
        return None
    except Exception:
        logger.exception("overlay generation failed for %s", drawing.id)
        return None

    drawing.overlay_image = data
    db.commit()
    try:
        _write_cache(overlay_file_path(drawing.id), data)
    except OSError:
        logger.exception("overlay cache write failed for %s", drawing.id)
    return data
