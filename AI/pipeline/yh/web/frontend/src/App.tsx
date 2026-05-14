import { useEffect, useRef, useState } from 'react'
import { SamplePicker } from './components/SamplePicker'
import { Uploader } from './components/Uploader'
import { CanvasViewer, type CanvasViewerHandle } from './components/CanvasViewer'
import { ResultsPanel } from './components/ResultsPanel'
import { LayerPanel } from './components/LayerPanel'
import { DownloadButton } from './components/DownloadButton'
import { SsafyRenderView } from './pages/SsafyRenderView'
import { ImageAnalyzePage } from './pages/ImageAnalyze'
import type {
  EvaluateResult,
  LayerState,
  LinesResult,
  OcrResult,
  PredictionResult,
  Sample,
} from './lib/types'
import { DEFAULT_LAYERS } from './lib/types'
import {
  detectLines, detectOcr, evaluateSample,
  listSamples, predictSample, predictUpload,
} from './lib/api'

function isVal(id: string | null): boolean {
  return !!id && id.startsWith('val_')
}

type ViewMode = 'detection' | 'ssafy' | 'image'

function App() {
  const [view, setView] = useState<ViewMode>('detection')
  const [samples, setSamples] = useState<Sample[]>([])
  const [selectedImage, setSelectedImage] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [result, setResult] = useState<PredictionResult | null>(null)
  const [evalResult, setEvalResult] = useState<EvaluateResult | null>(null)
  const [linesResult, setLinesResult] = useState<LinesResult | null>(null)
  const [ocrResult, setOcrResult] = useState<OcrResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [linesLoading, setLinesLoading] = useState(false)
  const [textLoading, setTextLoading] = useState(false)
  const [conf, setConf] = useState(0.25)
  const [iouThr, setIouThr] = useState(0.5)
  const [layers, setLayers] = useState<LayerState>(DEFAULT_LAYERS)
  const [error, setError] = useState<string | null>(null)

  const canvasRef = useRef<CanvasViewerHandle>(null)

  // Per-sample cache for lazy layers so re-selecting doesn't re-fetch
  const layerCache = useRef<Record<string, { lines?: LinesResult; ocr?: OcrResult }>>({})

  useEffect(() => {
    listSamples()
      .then(d => setSamples(d.samples))
      .catch(e => setError(`샘플 목록 로드 실패: ${e.message}`))
  }, [])

  function resetLayersForNew(isValSample: boolean) {
    // Re-seed layer toggles: eval autos on for val, off for others
    setLayers({
      ...DEFAULT_LAYERS,
      tpfp: isValSample,
      fn: isValSample,
    })
  }

  async function handleSampleClick(s: Sample) {
    setSelectedImage(s.url)
    setSelectedId(s.id)
    setLoading(true)
    setResult(null)
    setEvalResult(null)
    setLinesResult(null)
    setOcrResult(null)
    setError(null)
    resetLayersForNew(isVal(s.id))
    try {
      if (isVal(s.id)) {
        const r = await evaluateSample(s.id, conf, iouThr)
        setResult(r)
        setEvalResult(r)
      } else {
        const r = await predictSample(s.id, conf)
        setResult(r)
      }
      // Restore cached lazy layers if we have them
      const cached = layerCache.current[s.id]
      if (cached?.lines) setLinesResult(cached.lines)
      if (cached?.ocr) setOcrResult(cached.ocr)
    } catch (e: any) {
      setError(`추론 실패: ${e.message}`)
    } finally {
      setLoading(false)
    }
  }

  async function handleUpload(file: File) {
    const url = URL.createObjectURL(file)
    setSelectedImage(url)
    setSelectedId(null)
    setLoading(true)
    setResult(null)
    setEvalResult(null)
    setLinesResult(null)
    setOcrResult(null)
    setError(null)
    resetLayersForNew(false)
    try {
      const r = await predictUpload(file, conf)
      setResult(r)
    } catch (e: any) {
      setError(`추론 실패: ${e.message}`)
    } finally {
      setLoading(false)
    }
  }

  async function handleToggle(key: keyof LayerState, value: boolean) {
    // Lazy-fetch M5 / M6 on first enable
    if (value && key === 'lines' && !linesResult && selectedId) {
      setLinesLoading(true)
      try {
        const r = await detectLines(selectedId, 0.5 /* downscale */, true)
        setLinesResult(r)
        layerCache.current[selectedId] = {
          ...(layerCache.current[selectedId] || {}), lines: r,
        }
      } catch (e: any) {
        setError(`M5 실패: ${e.message}`)
        setLinesLoading(false)
        return
      } finally {
        setLinesLoading(false)
      }
    }
    if (value && key === 'text' && !ocrResult && selectedId) {
      setTextLoading(true)
      try {
        const r = await detectOcr(selectedId, 0.3)
        setOcrResult(r)
        layerCache.current[selectedId] = {
          ...(layerCache.current[selectedId] || {}), ocr: r,
        }
      } catch (e: any) {
        setError(`M6 실패: ${e.message}`)
        setTextLoading(false)
        return
      } finally {
        setTextLoading(false)
      }
    }
    setLayers(prev => ({ ...prev, [key]: value }))
  }

  const baseName = selectedId ?? 'upload'
  const isValSel = isVal(selectedId)

  return (
    <div className="min-h-screen flex flex-col">
      <header className="bg-gradient-to-r from-blue-900 to-blue-600 px-6 py-3 border-b border-slate-700 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold">🏭 P&amp;ID AI Pipeline — Live Demo</h1>
          <p className="text-xs opacity-80">
            YOLO + M5 Hough + M6 EasyOCR + M7 topology — end-to-end
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex bg-slate-900/60 border border-slate-600 rounded overflow-hidden text-xs">
            <button
              onClick={() => setView('detection')}
              className={
                'px-3 py-1 ' +
                (view === 'detection'
                  ? 'bg-blue-500 text-white'
                  : 'text-slate-200 hover:bg-slate-800')
              }
            >Detection</button>
            <button
              onClick={() => setView('ssafy')}
              className={
                'px-3 py-1 ' +
                (view === 'ssafy'
                  ? 'bg-blue-500 text-white'
                  : 'text-slate-200 hover:bg-slate-800')
              }
            >SSAFY Render</button>
            <button
              onClick={() => setView('image')}
              className={
                'px-3 py-1 ' +
                (view === 'image'
                  ? 'bg-blue-500 text-white'
                  : 'text-slate-200 hover:bg-slate-800')
              }
            >Image Analyze</button>
          </div>
          {view === 'detection' && (
            <>
              <div className="text-[11px] opacity-70 font-mono">
                mAP50 99.5% · mAP50-95 98.3%
              </div>
              <DownloadButton
                svgRef={{ current: canvasRef.current?.svg() ?? null }}
                imgRef={{ current: canvasRef.current?.img() ?? null }}
                baseName={baseName}
              />
            </>
          )}
        </div>
      </header>

      {view === 'image' ? (
        <ImageAnalyzePage />
      ) : view === 'ssafy' ? (
        <SsafyRenderView />
      ) : (
      <div className="flex-1 grid grid-cols-[300px_1fr_340px] overflow-hidden">
        {/* Left panel */}
        <aside className="bg-slate-900 border-r border-slate-700 p-4 overflow-y-auto">
          <section className="mb-4">
            <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
              1. 입력 업로드
            </h2>
            <Uploader onUpload={handleUpload} />
          </section>

          <section className="mb-4">
            <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
              2. 또는 샘플 선택
            </h2>
            <SamplePicker
              samples={samples}
              selectedId={selectedId}
              onSelect={handleSampleClick}
            />
          </section>

          <section className="mb-4">
            <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
              3. 레이어
            </h2>
            <LayerPanel
              layers={layers}
              onToggle={handleToggle}
              isVal={isValSel}
              linesLoading={linesLoading}
              textLoading={textLoading}
              linesElapsedMs={linesResult?.elapsed_ms}
              textElapsedMs={ocrResult?.elapsed_ms}
            />
          </section>

          <section className="mb-4">
            <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
              설정
            </h2>
            <div className="flex flex-col gap-3">
              <label className="flex items-center gap-2 text-sm">
                <span className="flex-1">Confidence</span>
                <input
                  type="range"
                  min="0.05" max="0.9" step="0.05"
                  value={conf}
                  onChange={e => setConf(parseFloat(e.target.value))}
                  className="flex-1"
                />
                <span className="w-10 text-right tabular-nums font-mono text-xs">
                  {conf.toFixed(2)}
                </span>
              </label>
              <label className="flex items-center gap-2 text-sm">
                <span className="flex-1">IoU (eval)</span>
                <input
                  type="range"
                  min="0.3" max="0.9" step="0.05"
                  value={iouThr}
                  onChange={e => setIouThr(parseFloat(e.target.value))}
                  className="flex-1"
                  disabled={!isValSel}
                />
                <span className="w-10 text-right tabular-nums font-mono text-xs">
                  {iouThr.toFixed(2)}
                </span>
              </label>
            </div>
          </section>

          {error && (
            <div className="bg-red-900/30 border border-red-700 text-red-200 text-xs p-2 rounded">
              {error}
            </div>
          )}
        </aside>

        {/* Canvas */}
        <main className="bg-slate-950 p-6 flex items-center justify-center overflow-auto">
          <CanvasViewer
            ref={canvasRef}
            imageUrl={selectedImage}
            result={result}
            evalResult={evalResult}
            linesResult={linesResult}
            ocrResult={ocrResult}
            loading={loading}
            layers={layers}
          />
        </main>

        {/* Right panel */}
        <aside className="bg-slate-900 border-l border-slate-700 p-4 overflow-y-auto">
          <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
            결과
          </h2>
          <ResultsPanel
            result={result}
            evalResult={evalResult}
            loading={loading}
          />
        </aside>
      </div>
      )}

      <footer className="bg-slate-900 border-t border-slate-700 px-4 py-1 text-[11px] text-slate-500 flex justify-between">
        <span>pid-pipeline · FastAPI + React + Vite + Tailwind</span>
        <span>
          {view === 'image'
            ? 'M4 v2 weights · SAHI tile+merge · UI_ICON overlay'
            : view === 'ssafy'
            ? 'M4+M5+M6+M7 → JSON/XML → UI_ICON render'
            : 'M4 YOLO · M5 Hough · M6 EasyOCR · GT IoU matching'}
        </span>
      </footer>
    </div>
  )
}

export default App
