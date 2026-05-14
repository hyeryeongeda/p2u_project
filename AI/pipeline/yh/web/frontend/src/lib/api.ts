import type {
  EvaluateResult,
  IconMappingResponse,
  ImageAnalyzeResult,
  LinesResult,
  OcrResult,
  PredictionResult,
  Sample,
  SsafyStructure,
} from './types'

// Paths are relative — Vite dev server proxies /api to :8000
const API = ''

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init)
  if (!r.ok) {
    const body = await r.text().catch(() => '')
    throw new Error(`${url}: ${r.status} ${body}`)
  }
  return r.json()
}

// ------- classes / samples / predict (existing) -------

export async function listSamples(): Promise<{ samples: Sample[] }> {
  return fetchJson(`${API}/api/samples`)
}

export async function getClasses(): Promise<{ names: string[] }> {
  return fetchJson(`${API}/api/classes`)
}

export async function predictUpload(
  file: File, conf: number,
): Promise<PredictionResult> {
  const fd = new FormData()
  fd.append('file', file)
  return fetchJson(`${API}/api/predict?conf=${conf}`, {
    method: 'POST', body: fd,
  })
}

export async function predictSample(
  id: string, conf: number,
): Promise<PredictionResult> {
  return fetchJson(`${API}/api/predict/sample/${id}?conf=${conf}`, {
    method: 'POST',
  })
}

// ------- evaluation (GT + matching, val only) -------

export async function evaluateSample(
  id: string, conf: number, iou: number,
): Promise<EvaluateResult> {
  return fetchJson(
    `${API}/api/evaluate/sample/${id}?conf=${conf}&iou=${iou}`,
    { method: 'POST' },
  )
}

// ------- M5 lines -------

export async function detectLines(
  id: string, downscale: number = 1.0, thinning: boolean = true,
): Promise<LinesResult> {
  return fetchJson(
    `${API}/api/lines/sample/${id}?downscale=${downscale}&thinning=${thinning}`,
    { method: 'POST' },
  )
}

// ------- M6 OCR -------

export async function detectOcr(
  id: string, minConf: number = 0.3,
): Promise<OcrResult> {
  return fetchJson(
    `${API}/api/ocr/sample/${id}?min_conf=${minConf}`,
    { method: 'POST' },
  )
}

// ------- SSAFY structure + icon mapping -------

export type SsafySource = 'auto' | 'image' | 'dxf'

export interface SsafyStructureOpts {
  conf?: number
  downscale?: number
  minOcrConf?: number
  source?: SsafySource   // auto = use DXF if registered, else image
  multiscale?: boolean   // image-path only: 2-pass SAHI at (640/128)+(256/128)
}

function ssafyQs(opts: SsafyStructureOpts, extra?: Record<string, string>): string {
  const o = {
    conf: opts.conf ?? 0.1,
    downscale: opts.downscale ?? 0.5,
    min_ocr_conf: opts.minOcrConf ?? 0.3,
    source: opts.source ?? 'auto',
    multiscale: opts.multiscale ? 'true' : 'false',
    ...extra,
  }
  return new URLSearchParams(o as Record<string, string>).toString()
}

export async function fetchSsafyStructure(
  id: string,
  opts: SsafyStructureOpts = {},
): Promise<SsafyStructure> {
  return fetchJson(
    `${API}/api/ssafy/structure/sample/${id}?${ssafyQs(opts)}`,
    { method: 'POST' },
  )
}

export async function fetchSsafyStructureXml(
  id: string,
  opts: SsafyStructureOpts = {},
): Promise<string> {
  const r = await fetch(
    `${API}/api/ssafy/structure/sample/${id}?${ssafyQs(opts, { format: 'xml' })}`,
    { method: 'POST' },
  )
  if (!r.ok) throw new Error(`structure xml: ${r.status}`)
  return r.text()
}

export async function fetchIconMapping(): Promise<IconMappingResponse> {
  return fetchJson(`${API}/api/ssafy/icon_mapping`)
}

export function ssafyIconUrl(filename: string): string {
  return `${API}/api/ssafy/icons/${encodeURIComponent(filename)}`
}

// ------- Track B image analyze -------

export async function analyzeImage(
  file: File,
  opts: { conf?: number; tile?: number; overlap?: number } = {},
): Promise<ImageAnalyzeResult> {
  const fd = new FormData()
  fd.append('file', file)
  const qs = new URLSearchParams({
    conf: String(opts.conf ?? 0.25),
    tile: String(opts.tile ?? 640),
    overlap: String(opts.overlap ?? 128),
  }).toString()
  return fetchJson(`${API}/api/image/analyze?${qs}`, {
    method: 'POST',
    body: fd,
  })
}

export function imageAnalyzeXmlUrl(): string {
  return `${API}/api/image/analyze`
}

// ------- Utility: stable hash → HSL color -------

export function hashColor(label: string): string {
  let h = 0
  for (let i = 0; i < label.length; i++) {
    h = (h * 31 + label.charCodeAt(i)) & 0xffffffff
  }
  return `hsl(${((h % 360) + 360) % 360}, 70%, 55%)`
}
