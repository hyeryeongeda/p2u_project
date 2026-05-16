// Shared color palette and helpers for the composite overlay.
//
// Color choice is fixed (not class-hashed) so TP/FP/FN and line/text layers
// have a consistent, teachable visual language.

export const OVERLAY_COLORS = {
  tp:    '#22c55e',    // green — matched prediction
  fp:    '#eab308',    // amber — extra prediction (no GT)
  fn:    '#ef4444',    // red — missed GT
  gt:    '#60a5fa',    // blue — ground truth (all)
  line:  '#ef4444',    // red — M5 piping
  text:  '#22c55e',    // green — M6 OCR bbox
} as const

export type OverlayLayerKey = keyof typeof OVERLAY_COLORS

/**
 * Serialize an inline <svg> element to PNG and trigger a download.
 *
 * The background is the original <img> raster; the SVG is drawn over it
 * on a transparent off-screen canvas.
 *
 * @param svgEl the <svg> to inline
 * @param imgEl the <img> that the SVG overlays
 * @param options.targetWidth  target export width in pixels (default: image natural width)
 * @param options.filename    download filename
 */
export async function renderSvgToPng(
  svgEl: SVGSVGElement,
  imgEl: HTMLImageElement,
  options: { targetWidth?: number; filename?: string } = {},
): Promise<void> {
  const natW = imgEl.naturalWidth || imgEl.width
  const natH = imgEl.naturalHeight || imgEl.height
  if (!natW || !natH) throw new Error('Image has no natural dimensions yet')

  const targetW = options.targetWidth ?? natW
  const scale = targetW / natW
  const targetH = Math.round(natH * scale)

  // Clone SVG so we can force dimensions without mutating the DOM
  const cloned = svgEl.cloneNode(true) as SVGSVGElement
  cloned.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
  cloned.setAttribute('width', String(targetW))
  cloned.setAttribute('height', String(targetH))
  cloned.setAttribute('preserveAspectRatio', 'none')

  const serialized = new XMLSerializer().serializeToString(cloned)
  const svgBlob = new Blob([serialized], { type: 'image/svg+xml;charset=utf-8' })
  const svgUrl = URL.createObjectURL(svgBlob)

  try {
    const svgImage = new Image()
    await new Promise<void>((resolve, reject) => {
      svgImage.onload = () => resolve()
      svgImage.onerror = reject
      svgImage.src = svgUrl
    })

    const canvas = document.createElement('canvas')
    canvas.width = targetW
    canvas.height = targetH
    const ctx = canvas.getContext('2d')!
    // Fill white background so transparent areas in the SVG don't look black
    ctx.fillStyle = 'white'
    ctx.fillRect(0, 0, targetW, targetH)
    ctx.drawImage(imgEl, 0, 0, targetW, targetH)
    ctx.drawImage(svgImage, 0, 0, targetW, targetH)

    await new Promise<void>((resolve, reject) => {
      canvas.toBlob((blob) => {
        if (!blob) return reject(new Error('toBlob returned null'))
        const a = document.createElement('a')
        const url = URL.createObjectURL(blob)
        a.href = url
        a.download = options.filename ?? 'pid-annotated.png'
        a.click()
        URL.revokeObjectURL(url)
        resolve()
      }, 'image/png')
    })
  } finally {
    URL.revokeObjectURL(svgUrl)
  }
}
