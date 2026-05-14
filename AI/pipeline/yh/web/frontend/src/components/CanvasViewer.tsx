import { forwardRef, useImperativeHandle, useRef, useState } from 'react'
import type {
  EvaluateResult,
  LayerState,
  LinesResult,
  OcrResult,
  PredictionResult,
} from '../lib/types'
import { OVERLAY_COLORS } from '../lib/overlay'
import { hashColor } from '../lib/api'

export interface CanvasViewerHandle {
  svg: () => SVGSVGElement | null
  img: () => HTMLImageElement | null
}

interface Props {
  imageUrl: string | null
  result: PredictionResult | null
  evalResult: EvaluateResult | null
  linesResult: LinesResult | null
  ocrResult: OcrResult | null
  loading: boolean
  layers: LayerState
}

/**
 * CanvasViewer renders the source image with layered SVG overlays in Z-order:
 *   (1) gt  (2) lines  (3) text  (4) symbols  (5) fn (drawn last so it wins)
 *
 * Parent components acquire the <svg> and <img> refs via `useImperativeHandle`
 * to drive the PNG download.
 */
export const CanvasViewer = forwardRef<CanvasViewerHandle, Props>(
  function CanvasViewer(props, ref) {
    const {
      imageUrl, result, evalResult, linesResult, ocrResult,
      loading, layers,
    } = props
    const [natural, setNatural] = useState<{ w: number; h: number }>({ w: 0, h: 0 })
    const imgRef = useRef<HTMLImageElement | null>(null)
    const svgRef = useRef<SVGSVGElement | null>(null)

    useImperativeHandle(ref, () => ({
      svg: () => svgRef.current,
      img: () => imgRef.current,
    }), [])

    function handleLoad() {
      const img = imgRef.current
      if (!img) return
      setNatural({ w: img.naturalWidth, h: img.naturalHeight })
    }

    if (!imageUrl) {
      return (
        <div className="text-slate-500 text-center">
          ← 좌측에서 샘플을 선택하거나 이미지를 업로드하세요
        </div>
      )
    }

    const fontSize = natural.w > 0 ? Math.max(10, Math.min(natural.w / 80, 28)) : 12
    const strokeWidth = natural.w > 0 ? Math.max(1.5, natural.w / 800) : 2

    const tpSet = new Set<number>((evalResult?.tp ?? []).map(m => m.pred_id))
    const fpSet = new Set<number>(evalResult?.fp ?? [])
    const fnSet = new Set<number>(evalResult?.fn ?? [])
    const useEvalColors = evalResult && layers.tpfp

    return (
      <div className="relative bg-white rounded-lg shadow-2xl overflow-hidden max-w-full max-h-[85vh]">
        <img
          ref={imgRef}
          src={imageUrl}
          alt="source"
          onLoad={handleLoad}
          className="block max-w-full max-h-[85vh]"
          crossOrigin="anonymous"
        />
        {natural.w > 0 && (
          <svg
            ref={svgRef}
            className="absolute top-0 left-0 w-full h-full"
            viewBox={`0 0 ${natural.w} ${natural.h}`}
            preserveAspectRatio="none"
            style={{ pointerEvents: 'none' }}
          >
            {/* (1) Ground truth (all), dashed blue */}
            <g
              data-layer="gt"
              style={{ display: layers.gt && evalResult ? 'block' : 'none' }}
            >
              {evalResult?.gt.map(g => (
                <rect
                  key={`gt-${g.id}`}
                  x={g.topX} y={g.topY}
                  width={g.bottomX - g.topX}
                  height={g.bottomY - g.topY}
                  fill="none"
                  stroke={OVERLAY_COLORS.gt}
                  strokeWidth={strokeWidth * 0.85}
                  strokeDasharray={`${strokeWidth * 2.5} ${strokeWidth * 2}`}
                />
              ))}
            </g>

            {/* (2) M5 lines */}
            <g
              data-layer="lines"
              style={{ display: layers.lines && linesResult ? 'block' : 'none' }}
            >
              {linesResult?.lines.map((l, i) => (
                <line
                  key={`ln-${i}`}
                  x1={l.startX * natural.w} y1={l.startY * natural.h}
                  x2={l.endX * natural.w} y2={l.endY * natural.h}
                  stroke={OVERLAY_COLORS.line}
                  strokeWidth={strokeWidth * 0.9}
                />
              ))}
            </g>

            {/* (3) M6 OCR text */}
            <g
              data-layer="text"
              style={{ display: layers.text && ocrResult ? 'block' : 'none' }}
            >
              {ocrResult?.texts.map((t, i) => (
                <g key={`tx-${i}`}>
                  <rect
                    x={t.topX} y={t.topY}
                    width={t.bottomX - t.topX}
                    height={t.bottomY - t.topY}
                    fill="none"
                    stroke={OVERLAY_COLORS.text}
                    strokeWidth={strokeWidth * 0.7}
                  />
                  {layers.labels && (
                    <text
                      x={t.topX + 2}
                      y={t.topY - 2}
                      fill={OVERLAY_COLORS.text}
                      fontFamily="monospace"
                      fontSize={fontSize * 0.7}
                      fontWeight="600"
                    >
                      {t.text}
                    </text>
                  )}
                </g>
              ))}
            </g>

            {/* (4) Symbol predictions */}
            <g
              data-layer="symbols"
              style={{ display: layers.predictions && result ? 'block' : 'none' }}
            >
              {result?.detections.map(d => {
                let color: string
                if (useEvalColors) {
                  if (tpSet.has(d.id)) color = OVERLAY_COLORS.tp
                  else if (fpSet.has(d.id)) color = OVERLAY_COLORS.fp
                  else color = hashColor(d.label)
                } else {
                  color = hashColor(d.label)
                }
                const w = d.bottomX - d.topX
                const h = d.bottomY - d.topY
                return (
                  <g key={`sym-${d.id}`}>
                    <rect
                      x={d.topX} y={d.topY}
                      width={w} height={h}
                      fill="none"
                      stroke={color}
                      strokeWidth={strokeWidth}
                    />
                    {layers.labels && (
                      <>
                        <rect
                          x={d.topX}
                          y={Math.max(0, d.topY - fontSize - 4)}
                          width={Math.min(
                            natural.w - d.topX,
                            d.label.length * fontSize * 0.58 + 40,
                          )}
                          height={fontSize + 4}
                          fill={color}
                        />
                        <text
                          x={d.topX + 3}
                          y={Math.max(fontSize, d.topY - 4)}
                          fill="black"
                          fontFamily="monospace"
                          fontSize={fontSize}
                          fontWeight="600"
                        >
                          {d.label}
                          {d.score != null ? ` ${d.score.toFixed(2)}` : ''}
                        </text>
                      </>
                    )}
                  </g>
                )
              })}
            </g>

            {/* (5) FN — missed GT drawn last so they pop */}
            <g
              data-layer="fn"
              style={{ display: layers.fn && evalResult ? 'block' : 'none' }}
            >
              {evalResult?.gt
                .filter(g => fnSet.has(g.id))
                .map(g => (
                  <rect
                    key={`fn-${g.id}`}
                    x={g.topX} y={g.topY}
                    width={g.bottomX - g.topX}
                    height={g.bottomY - g.topY}
                    fill="none"
                    stroke={OVERLAY_COLORS.fn}
                    strokeWidth={strokeWidth * 1.1}
                    strokeDasharray={`${strokeWidth * 3} ${strokeWidth * 2}`}
                  />
                ))}
            </g>
          </svg>
        )}

        {loading && (
          <div className="absolute inset-0 bg-black/70 flex items-center justify-center">
            <div className="text-white text-lg flex flex-col items-center gap-2">
              <div className="w-10 h-10 border-4 border-blue-400 border-t-transparent rounded-full animate-spin" />
              <div>추론 중…</div>
            </div>
          </div>
        )}
      </div>
    )
  },
)
