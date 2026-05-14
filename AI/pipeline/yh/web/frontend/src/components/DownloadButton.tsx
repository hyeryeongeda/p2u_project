import { useState } from 'react'
import { renderSvgToPng } from '../lib/overlay'

interface Props {
  svgRef: React.RefObject<SVGSVGElement | null>
  imgRef: React.RefObject<HTMLImageElement | null>
  baseName: string
}

export function DownloadButton({ svgRef, imgRef, baseName }: Props) {
  const [exporting, setExporting] = useState(false)
  const [mode, setMode] = useState<'view' | 'full'>('full')

  async function handleClick() {
    const svg = svgRef.current
    const img = imgRef.current
    if (!svg || !img) return
    setExporting(true)
    try {
      const natW = img.naturalWidth || img.width
      const targetWidth = mode === 'view' ? img.clientWidth : natW
      await renderSvgToPng(svg, img, {
        targetWidth,
        filename: `${baseName}_annotated.png`,
      })
    } catch (err) {
      console.error(err)
      alert('PNG 내보내기 실패 — 콘솔 확인')
    } finally {
      setExporting(false)
    }
  }

  return (
    <div className="flex items-center gap-2">
      <select
        value={mode}
        onChange={e => setMode(e.target.value as 'view' | 'full')}
        className="bg-slate-800 border border-slate-600 text-slate-100 text-xs px-1.5 py-1 rounded"
      >
        <option value="full">Full (natural)</option>
        <option value="view">View scale</option>
      </select>
      <button
        onClick={handleClick}
        disabled={exporting}
        className="flex items-center gap-1 bg-blue-600 hover:bg-blue-500 disabled:bg-slate-700 disabled:text-slate-400 text-white text-xs px-3 py-1.5 rounded transition-colors"
      >
        {exporting ? '⏳' : '📥'} PNG 다운로드
      </button>
    </div>
  )
}
