import { useEffect, useMemo, useRef, useState } from 'react'
import type { Sample, SsafyStructure } from '../lib/types'
import {
  fetchIconMapping,
  fetchSsafyStructure,
  fetchSsafyStructureXml,
  listSamples,
  ssafyIconUrl,
  type SsafySource,
} from '../lib/api'

/**
 * Stand-alone React page that fetches the structure JSON from the SSAFY
 * endpoint and renders UI_ICONs at `Location` with optional connection
 * overlays. This is the "SSAFY 최종 납품 형태" view: the pipeline output
 * as a navigable drawing instead of raw YOLO bboxes.
 */
export function SsafyRenderView() {
  const [samples, setSamples] = useState<Sample[]>([])
  const [selected, setSelected] = useState<Sample | null>(null)
  const [structure, setStructure] = useState<SsafyStructure | null>(null)
  const [iconMapping, setIconMapping] = useState<Record<string, string>>({})
  const [iconsInstalled, setIconsInstalled] = useState<boolean>(true)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  // Render controls
  const [showBg, setShowBg] = useState(true)
  const [showLines, setShowLines] = useState(true)
  const [showLabels, setShowLabels] = useState(true)
  const [iconSize, setIconSize] = useState(48)

  // Pipeline source: auto picks DXF when a DXF is registered for the
  // sample, falling back to the image pipeline otherwise.
  const [source, setSource] = useState<SsafySource>('auto')
  // Image-path multi-scale SAHI (ignored when effective source is DXF).
  const [multiscale, setMultiscale] = useState(false)

  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const bgImg = useRef<HTMLImageElement | null>(null)
  const iconImages = useRef<Map<string, HTMLImageElement>>(new Map())

  // ---------------- init: load samples + icon mapping ----------------
  useEffect(() => {
    listSamples()
      .then(d => setSamples(d.samples))
      .catch(e => setErr(`샘플 로드 실패: ${e.message}`))
    fetchIconMapping()
      .then(d => {
        setIconMapping(d.mapping)
        setIconsInstalled(d.ui_icon_dir_exists)
      })
      .catch(e => setErr(prev => prev ?? `아이콘 매핑 로드 실패: ${e.message}`))
  }, [])

  // ---------------- re-fetch when source/multiscale toggle while a sample is already chosen
  // (we keep handleSelect as the single fetch path so bg loading + preload
  // stay in sync; toggling a pipeline option just re-invokes it with the
  // same sample.)
  useEffect(() => {
    if (selected) {
      void handleSelect(selected)
    }
    // handleSelect depends on `source`/`multiscale` via closure; React
    // would want us to include it, but it would loop because handleSelect
    // isn't memoized. Safe here — selected is the only real trigger.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source, multiscale])

  // ---------------- pick a sample -> fetch structure + bg ----------------
  async function handleSelect(s: Sample) {
    setSelected(s)
    setStructure(null)
    setErr(null)
    setLoading(true)
    bgImg.current = null

    // Load bg image in parallel with structure request.
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.src = s.url
    bgImg.current = img

    try {
      const st = await fetchSsafyStructure(s.id, {
        conf: 0.1, downscale: 0.5, minOcrConf: 0.3,
        source, multiscale,
      })
      setStructure(st)
      await preloadIcons(st)
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      setErr(`구조 추출 실패: ${msg}`)
    } finally {
      setLoading(false)
    }
  }

  async function preloadIcons(st: SsafyStructure) {
    const needed = new Set(st.objects.map(o => o.Model))
    await Promise.all(
      Array.from(needed).map(async model => {
        if (iconImages.current.has(model)) return
        const file = iconMapping[model]
        if (!file) return
        const img = new Image()
        img.src = ssafyIconUrl(file)
        iconImages.current.set(model, img)
        await new Promise<void>(res => {
          img.onload = () => res()
          img.onerror = () => res()
        })
      }),
    )
  }

  // ---------------- canvas render ----------------
  // renderCanvas reads all toggle state + refs, so it naturally re-runs
  // when any of the deps in the array change. renderCanvas isn't declared
  // with useCallback (intentional — it's a draw loop, not passed as a prop).
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { renderCanvas() }, [structure, showBg, showLines, showLabels, iconSize])

  function renderCanvas() {
    const canvas = canvasRef.current
    if (!canvas || !structure) return
    const iw = structure.image.width
    const ih = structure.image.height
    canvas.width = iw
    canvas.height = ih
    const ctx = canvas.getContext('2d')!
    ctx.clearRect(0, 0, iw, ih)

    if (showBg && bgImg.current?.complete) {
      ctx.globalAlpha = 0.35
      ctx.drawImage(bgImg.current, 0, 0, iw, ih)
      ctx.globalAlpha = 1.0
    } else {
      ctx.fillStyle = '#f8fafc'
      ctx.fillRect(0, 0, iw, ih)
    }

    // Edges: each object -> each Connected_object (nearest match in the list).
    if (showLines) {
      ctx.strokeStyle = '#2563eb'
      ctx.lineWidth = Math.max(1, iw / 1200)
      for (const src of structure.objects) {
        for (const cname of src.Connected_object) {
          let best: typeof src | null = null
          let bestD = Infinity
          for (const cand of structure.objects) {
            if (cand === src || cand.Model !== cname) continue
            const d = (cand.Location.x - src.Location.x) ** 2
                    + (cand.Location.y - src.Location.y) ** 2
            if (d < bestD) { bestD = d; best = cand }
          }
          if (best) {
            ctx.beginPath()
            ctx.moveTo(src.Location.x, src.Location.y)
            ctx.lineTo(best.Location.x, best.Location.y)
            ctx.stroke()
          }
        }
      }
    }

    // Icons at Location points.
    for (const o of structure.objects) {
      const half = iconSize / 2
      const icon = iconImages.current.get(o.Model)
      if (icon && icon.complete && icon.naturalWidth > 0) {
        ctx.drawImage(icon, o.Location.x - half, o.Location.y - half, iconSize, iconSize)
      } else {
        ctx.fillStyle = '#94a3b8'
        ctx.fillRect(o.Location.x - half, o.Location.y - half, iconSize, iconSize)
        ctx.strokeStyle = '#475569'
        ctx.strokeRect(o.Location.x - half, o.Location.y - half, iconSize, iconSize)
      }
      if (showLabels) {
        ctx.font = `bold ${Math.max(10, iconSize * 0.28)}px "Segoe UI", monospace`
        const txt = o.text_associated ? `${o.Model} ${o.text_associated}` : o.Model
        ctx.strokeStyle = 'white'
        ctx.lineWidth = 3
        ctx.fillStyle = 'black'
        ctx.strokeText(txt, o.Location.x - half, o.Location.y - half - 4)
        ctx.fillText(txt, o.Location.x - half, o.Location.y - half - 4)
      }
    }
  }

  // ---------------- downloads ----------------
  function downloadJson() {
    if (!structure) return
    const blob = new Blob([JSON.stringify(structure, null, 2)], { type: 'application/json' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `${structure.sample_id}_structure.json`
    a.click()
  }

  async function downloadXml() {
    if (!selected) return
    const xml = await fetchSsafyStructureXml(selected.id, { source, multiscale })
    const blob = new Blob([xml], { type: 'application/xml' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `${selected.id}_structure.xml`
    a.click()
  }

  // ---------------- summary strings ----------------
  const counts = useMemo(() => {
    if (!structure) return null
    const byModel = new Map<string, number>()
    for (const o of structure.objects) {
      byModel.set(o.Model, (byModel.get(o.Model) ?? 0) + 1)
    }
    return Array.from(byModel.entries()).sort((a, b) => b[1] - a[1])
  }, [structure])

  return (
    <div className="flex-1 grid grid-cols-[280px_1fr_340px] overflow-hidden">
      {/* Left panel — samples + controls */}
      <aside className="bg-slate-900 border-r border-slate-700 p-4 overflow-y-auto">
        <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
          1. 샘플 선택
        </h2>
        <div className="flex flex-col gap-1 mb-4">
          {samples.map(s => (
            <button
              key={s.id}
              onClick={() => handleSelect(s)}
              className={
                'text-left px-2 py-1 rounded text-xs border ' +
                (selected?.id === s.id
                  ? 'bg-blue-600 border-blue-600'
                  : 'bg-slate-800 border-slate-700 hover:bg-slate-700')
              }
              title={s.note}
            >
              {s.name}
            </button>
          ))}
        </div>

        <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
          2. 파이프라인 소스
        </h2>
        {/*
          Source picker. "auto" is the recommended default — when the
          sample has a registered DXF (ssafy_dwg_1/2/3), DXF-direct extracts
          100% of text/symbols; otherwise we fall back to YOLO+OCR+Hough.
          "dxf" / "image" force the path for benchmarking or when the DXF
          is stale.
        */}
        <div
          role="radiogroup"
          aria-label="Pipeline source"
          className="grid grid-cols-3 gap-1 mb-2 p-0.5 bg-slate-800 rounded border border-slate-700 text-[11px]"
        >
          {(['auto', 'dxf', 'image'] as const).map(v => (
            <button
              key={v}
              role="radio"
              aria-checked={source === v}
              onClick={() => setSource(v)}
              className={
                'px-1 py-1 rounded transition ' +
                (source === v
                  ? 'bg-blue-600 text-white font-medium'
                  : 'text-slate-300 hover:bg-slate-700')
              }
              title={
                v === 'auto'
                  ? 'DXF 있으면 DXF, 없으면 이미지'
                  : v === 'dxf'
                  ? 'DXF 강제 (없으면 404)'
                  : 'YOLO+OCR+Hough 강제'
              }
            >
              {v === 'auto' ? '자동' : v === 'dxf' ? 'DXF' : '이미지'}
            </button>
          ))}
        </div>
        <label
          className={
            'flex items-center gap-2 text-sm py-1 ' +
            (source === 'dxf' ? 'opacity-40 cursor-not-allowed' : '')
          }
          title={
            source === 'dxf'
              ? 'DXF 모드에선 멀티스케일이 적용되지 않습니다'
              : '2-pass SAHI (640+256 타일) — 작은 심볼 recall 향상, ~2배 느림'
          }
        >
          <input
            type="checkbox"
            disabled={source === 'dxf'}
            checked={multiscale}
            onChange={e => setMultiscale(e.target.checked)}
          />
          멀티스케일 SAHI (작은 심볼 보완)
        </label>

        <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 mt-4 border-b border-slate-700 pb-2">
          3. 옵션
        </h2>
        <label className="flex items-center gap-2 text-sm py-1">
          <input type="checkbox" checked={showBg} onChange={e => setShowBg(e.target.checked)} />
          원본 P&amp;ID 배경
        </label>
        <label className="flex items-center gap-2 text-sm py-1">
          <input type="checkbox" checked={showLines} onChange={e => setShowLines(e.target.checked)} />
          연결선
        </label>
        <label className="flex items-center gap-2 text-sm py-1">
          <input type="checkbox" checked={showLabels} onChange={e => setShowLabels(e.target.checked)} />
          라벨 텍스트
        </label>
        <label className="flex items-center gap-2 text-sm py-1">
          <span>아이콘 크기</span>
          <input
            type="range" min={24} max={96} value={iconSize}
            onChange={e => setIconSize(parseInt(e.target.value))}
            className="flex-1"
          />
          <span className="tabular-nums text-xs w-8 text-right">{iconSize}</span>
        </label>

        <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 mt-4 border-b border-slate-700 pb-2">
          4. 내보내기
        </h2>
        <div className="flex gap-2">
          <button
            disabled={!structure}
            onClick={downloadJson}
            className="flex-1 px-3 py-1.5 text-xs rounded bg-slate-800 border border-slate-700 hover:bg-slate-700 disabled:opacity-40"
          >JSON</button>
          <button
            disabled={!structure}
            onClick={downloadXml}
            className="flex-1 px-3 py-1.5 text-xs rounded bg-slate-800 border border-slate-700 hover:bg-slate-700 disabled:opacity-40"
          >XML</button>
        </div>

        {!iconsInstalled && (
          <div className="mt-3 text-[11px] text-amber-400 bg-amber-900/30 border border-amber-800 p-2 rounded">
            UI_ICON 폴더가 없습니다. 아이콘은 플레이스홀더로 표시됩니다. (서버의{' '}
            <code className="bg-black/30 px-1 rounded">SSAFY_UI_ICON_DIR</code> env 확인)
          </div>
        )}
        {err && (
          <div className="mt-3 text-xs bg-red-900/30 border border-red-700 text-red-200 p-2 rounded">
            {err}
          </div>
        )}
      </aside>

      {/* Canvas */}
      <main className="bg-slate-950 p-6 flex items-center justify-center overflow-auto relative">
        {!selected ? (
          <div className="text-slate-500 text-center">
            ← 좌측에서 샘플을 선택하세요
          </div>
        ) : (
          <canvas
            ref={canvasRef}
            className="bg-white rounded-lg shadow-2xl max-w-full max-h-[85vh]"
            style={{ objectFit: 'contain' }}
          />
        )}
        {loading && (
          <div className="absolute inset-0 bg-black/70 flex items-center justify-center">
            <div className="text-white flex flex-col items-center gap-2">
              <div className="w-10 h-10 border-4 border-blue-400 border-t-transparent rounded-full animate-spin" />
              <div className="text-sm">M4+M5+M6+M7 진행 중… (20–60초)</div>
            </div>
          </div>
        )}
      </main>

      {/* Right panel — results */}
      <aside className="bg-slate-900 border-l border-slate-700 p-4 overflow-y-auto">
        <h2 className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 border-b border-slate-700 pb-2">
          결과
        </h2>
        {!structure ? (
          <div className="text-slate-500 text-center text-sm">샘플 선택 시 결과가 표시됩니다.</div>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2 mb-3">
              <Stat label="Objects" value={structure.counts.assets.toString()} />
              <Stat label="Lines" value={structure.counts.lines.toString()} />
              <Stat label="Texts" value={structure.counts.texts.toString()} />
              <Stat label="Total" value={`${structure.elapsed_ms} ms`} />
            </div>
            <div className="text-[11px] font-mono text-slate-400 mb-3">
              M4 {structure.timings.m4_ms}ms · M5 {structure.timings.m5_ms}ms · M6 {structure.timings.m6_ms}ms · M7 {structure.timings.m7_ms}ms
            </div>
            <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">
              Class counts
            </div>
            <div className="flex flex-col gap-0.5">
              {counts!.map(([name, n]) => (
                <div key={name} className="flex items-center gap-2 text-xs">
                  {iconMapping[name] && (
                    <img
                      src={ssafyIconUrl(iconMapping[name])}
                      alt=""
                      className="w-4 h-4 bg-white rounded-sm"
                    />
                  )}
                  <span className="flex-1 font-mono truncate">{name}</span>
                  <span className="tabular-nums w-6 text-right">{n}</span>
                </div>
              ))}
            </div>
            <details className="mt-3 text-xs">
              <summary className="cursor-pointer text-slate-400">raw JSON (first 3)</summary>
              <pre className="mt-2 bg-slate-950 text-slate-300 p-2 rounded text-[10px] leading-relaxed overflow-x-auto max-h-64">
                {JSON.stringify(structure.objects.slice(0, 3), null, 2)}
              </pre>
            </details>
          </>
        )}
      </aside>
    </div>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-slate-800 border border-slate-700 rounded p-2 text-center">
      <div className="text-[10px] uppercase tracking-wider text-slate-400">{label}</div>
      <div className="text-lg font-bold text-blue-400 mt-0.5">{value}</div>
    </div>
  )
}
