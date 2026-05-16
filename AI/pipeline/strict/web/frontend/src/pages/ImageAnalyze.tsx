import { useEffect, useMemo, useRef, useState } from 'react'
import type { ImageAnalyzeResult } from '../lib/types'
import { analyzeImage, hashColor, ssafyIconUrl } from '../lib/api'

/**
 * Track B page — upload an image / PDF, run /api/image/analyze, render
 * the detected symbols as UI_ICON overlays on top of the source bitmap.
 *
 * The page intentionally stays standalone (no routing dependency): it
 * renders inside the App.tsx view-mode switcher just like the SSAFY
 * Render view. That keeps the page count low and avoids pulling in
 * react-router.
 */
export function ImageAnalyzePage() {
  const [file, setFile] = useState<File | null>(null)
  const [imageUrl, setImageUrl] = useState<string | null>(null)
  const [result, setResult] = useState<ImageAnalyzeResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [iconSize, setIconSize] = useState(48)
  const [conf, setConf] = useState(0.25)
  const [showIcons, setShowIcons] = useState(true)
  const [showBoxes, setShowBoxes] = useState(true)
  const [hoverNode, setHoverNode] = useState<string | null>(null)

  const inputRef = useRef<HTMLInputElement | null>(null)

  // Free the object URL when a new file replaces it / on unmount.
  useEffect(() => {
    return () => {
      if (imageUrl) URL.revokeObjectURL(imageUrl)
    }
  }, [imageUrl])

  function handleFileChange(f: File | null) {
    if (!f) return
    if (imageUrl) URL.revokeObjectURL(imageUrl)
    setFile(f)
    setResult(null)
    setError(null)
    setImageUrl(URL.createObjectURL(f))
  }

  async function runAnalyze() {
    if (!file) return
    setLoading(true)
    setError(null)
    try {
      const r = await analyzeImage(file, { conf })
      setResult(r)
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      setError(`이미지 분석 실패: ${msg}`)
    } finally {
      setLoading(false)
    }
  }

  // ---- per-class counts for the right panel ----
  const classCounts = useMemo<{ name: string; count: number }[]>(() => {
    if (!result) return []
    const map: Record<string, number> = {}
    for (const n of result.nodes) {
      map[n.model] = (map[n.model] || 0) + 1
    }
    return Object.entries(map)
      .map(([name, count]) => ({ name, count }))
      .sort((a, b) => b.count - a.count)
  }, [result])

  return (
    <div className="flex-1 grid grid-cols-[300px_1fr_340px] overflow-hidden">
      {/* ---------------- left panel ---------------- */}
      <aside className="bg-slate-900 border-r border-slate-700 p-4 overflow-y-auto flex flex-col gap-4">
        <section>
          <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
            1. 이미지 / PDF 업로드
          </h2>
          <div
            onClick={() => inputRef.current?.click()}
            className="border-2 border-dashed rounded-lg p-4 text-center cursor-pointer
                       border-slate-700 hover:border-blue-600 hover:bg-slate-800/50 select-none"
          >
            <div className="text-2xl mb-1">🖼️</div>
            <div className="text-sm font-medium">
              {file ? file.name : 'PNG / JPG / PDF'}
            </div>
            <div className="text-xs text-slate-500 mt-1">클릭하여 선택</div>
            <input
              ref={inputRef}
              type="file"
              accept="image/png,image/jpeg,image/jpg,application/pdf,.pdf,.png,.jpg,.jpeg"
              hidden
              onChange={e => {
                const f = e.target.files?.[0] ?? null
                handleFileChange(f)
                e.target.value = ''
              }}
            />
          </div>
          <button
            onClick={runAnalyze}
            disabled={!file || loading}
            className="mt-3 w-full bg-blue-600 hover:bg-blue-500 disabled:bg-slate-700
                       disabled:text-slate-500 text-white text-sm py-2 rounded transition-colors"
          >
            {loading ? '분석 중...' : '분석 실행'}
          </button>
        </section>

        <section>
          <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
            2. 표시 옵션
          </h2>
          <div className="flex flex-col gap-2 text-sm">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={showIcons}
                onChange={e => setShowIcons(e.target.checked)}
              />
              <span>UI 아이콘</span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={showBoxes}
                onChange={e => setShowBoxes(e.target.checked)}
              />
              <span>박스 / 라벨</span>
            </label>
            <label className="flex items-center gap-2">
              <span className="flex-1">아이콘 크기</span>
              <input
                type="range" min="16" max="96" step="4"
                value={iconSize}
                onChange={e => setIconSize(parseInt(e.target.value, 10))}
                className="flex-1"
              />
              <span className="w-8 text-right text-xs font-mono">{iconSize}</span>
            </label>
            <label className="flex items-center gap-2">
              <span className="flex-1">Confidence</span>
              <input
                type="range" min="0.05" max="0.9" step="0.05"
                value={conf}
                onChange={e => setConf(parseFloat(e.target.value))}
                className="flex-1"
              />
              <span className="w-10 text-right text-xs font-mono">{conf.toFixed(2)}</span>
            </label>
          </div>
        </section>

        {error && (
          <div className="bg-red-900/30 border border-red-700 text-red-200 text-xs p-2 rounded">
            {error}
          </div>
        )}
      </aside>

      {/* ---------------- canvas ---------------- */}
      <main className="bg-slate-950 p-6 flex items-center justify-center overflow-auto">
        {imageUrl && result ? (
          <ImageCanvas
            imageUrl={imageUrl}
            result={result}
            iconSize={iconSize}
            showIcons={showIcons}
            showBoxes={showBoxes}
            hoverNodeId={hoverNode}
            onHoverNode={setHoverNode}
          />
        ) : imageUrl ? (
          <div className="text-slate-400 text-sm flex flex-col items-center gap-3">
            <img
              src={imageUrl}
              alt="preview"
              className="max-w-full max-h-[60vh] border border-slate-700 rounded"
            />
            <div>
              {loading
                ? '추론 중...'
                : '“분석 실행” 버튼을 눌러 검출을 시작하세요.'}
            </div>
          </div>
        ) : (
          <div className="text-slate-500 text-sm">이미지를 업로드하세요.</div>
        )}
      </main>

      {/* ---------------- right panel ---------------- */}
      <aside className="bg-slate-900 border-l border-slate-700 p-4 overflow-y-auto">
        <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
          결과
        </h2>
        {result ? (
          <div className="text-sm flex flex-col gap-3">
            <div className="bg-slate-800/50 rounded p-2 text-xs">
              <div>
                <span className="text-slate-400">총 검출:</span>{' '}
                <span className="font-mono">{result.nodes.length}</span>
              </div>
              <div>
                <span className="text-slate-400">NMS 전:</span>{' '}
                <span className="font-mono">{result.meta.n_raw}</span>
                {' → '}
                <span className="font-mono">{result.meta.n_after_nms}</span>
              </div>
              <div>
                <span className="text-slate-400">추론 시간:</span>{' '}
                <span className="font-mono">{result.meta.inference_ms} ms</span>
              </div>
              <div>
                <span className="text-slate-400">캔버스:</span>{' '}
                <span className="font-mono">
                  {result.canvas.width} × {result.canvas.height}
                </span>
              </div>
              <div>
                <span className="text-slate-400">Weights:</span>{' '}
                <span className="font-mono break-all">{result.meta.weights}</span>
              </div>
            </div>

            <div>
              <h3 className="text-[10px] uppercase tracking-widest text-slate-400 mb-1">
                클래스별 카운트
              </h3>
              <table className="w-full text-xs font-mono">
                <thead>
                  <tr className="text-slate-400 border-b border-slate-700">
                    <th className="text-left py-1">클래스</th>
                    <th className="text-right py-1 w-12">개수</th>
                  </tr>
                </thead>
                <tbody>
                  {classCounts.map(c => (
                    <tr key={c.name} className="border-b border-slate-800/40">
                      <td className="py-1 text-slate-200 truncate max-w-[200px]">
                        {c.name}
                      </td>
                      <td className="py-1 text-right">{c.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <div className="text-slate-500 text-xs">
            아직 결과가 없습니다.
          </div>
        )}
      </aside>
    </div>
  )
}

// ===========================================================================
// SVG canvas with image background, UI_ICON overlays, hover tooltips
// ===========================================================================

interface CanvasProps {
  imageUrl: string
  result: ImageAnalyzeResult
  iconSize: number
  showIcons: boolean
  showBoxes: boolean
  hoverNodeId: string | null
  onHoverNode: (id: string | null) => void
}

function ImageCanvas({
  imageUrl,
  result,
  iconSize,
  showIcons,
  showBoxes,
  hoverNodeId,
  onHoverNode,
}: CanvasProps) {
  const { canvas, nodes } = result
  const { width, height } = canvas

  return (
    <div className="bg-white rounded shadow-lg overflow-auto max-w-full max-h-[85vh]">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        width={Math.min(1200, width)}
        height={(Math.min(1200, width) * height) / width}
        className="block"
      >
        {/* background bitmap */}
        <image
          href={imageUrl}
          x={0}
          y={0}
          width={width}
          height={height}
          preserveAspectRatio="none"
        />

        {nodes.map(n => {
          const [cx, cy] = n.location
          const [x1, y1, x2, y2] = n.bbox
          const w = x2 - x1
          const h = y2 - y1
          const color = hashColor(n.model)
          const isHover = hoverNodeId === n.id
          const iconUrl = n.ui_icon ? ssafyIconUrl(n.ui_icon) : null

          return (
            <g
              key={n.id}
              onMouseEnter={() => onHoverNode(n.id)}
              onMouseLeave={() => onHoverNode(null)}
              style={{ cursor: 'pointer' }}
            >
              {showBoxes && (
                <rect
                  x={x1}
                  y={y1}
                  width={w}
                  height={h}
                  fill="none"
                  stroke={iconUrl ? color : '#ef4444'}
                  strokeWidth={isHover ? 4 : 2}
                  opacity={iconUrl ? 0.6 : 0.9}
                />
              )}
              {showIcons && iconUrl && (
                <image
                  href={iconUrl}
                  x={cx - iconSize / 2}
                  y={cy - iconSize / 2}
                  width={iconSize}
                  height={iconSize}
                  preserveAspectRatio="xMidYMid meet"
                  pointerEvents="none"
                />
              )}
              {showBoxes && !iconUrl && (
                <text
                  x={cx}
                  y={y1 - 4}
                  textAnchor="middle"
                  fontSize={Math.max(10, iconSize * 0.25)}
                  fill="#ef4444"
                  pointerEvents="none"
                >
                  {n.model}
                </text>
              )}
              {isHover && (
                <g pointerEvents="none">
                  <rect
                    x={cx + 6}
                    y={cy - 32}
                    width={Math.max(140, n.model.length * 8 + 30)}
                    height={28}
                    fill="rgba(15, 23, 42, 0.92)"
                    stroke="#475569"
                    strokeWidth={1}
                    rx={4}
                  />
                  <text
                    x={cx + 12}
                    y={cy - 14}
                    fontSize={14}
                    fill="#e2e8f0"
                    fontFamily="ui-monospace, monospace"
                  >
                    {n.model} · {n.conf.toFixed(2)}
                  </text>
                </g>
              )}
            </g>
          )
        })}
      </svg>
    </div>
  )
}
