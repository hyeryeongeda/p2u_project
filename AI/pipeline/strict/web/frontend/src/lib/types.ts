export interface Detection {
  id: number
  label: string
  score: number | null   // GT labels carry score=null
  topX: number
  topY: number
  bottomX: number
  bottomY: number
}

export interface PredictionResult {
  width: number
  height: number
  detections: Detection[]
  count: number
  class_counts: Record<string, number>
  mean_confidence: number
  inference_ms: number
  source?: string
}

export interface Sample {
  id: string
  name: string
  source: 'dummy' | 'val'
  url: string
  note: string
}

// ------- GT / Evaluate -------

export interface MatchPair {
  pred_id: number
  gt_id: number
  iou: number
}

export interface EvaluateMetrics {
  precision: number
  recall: number
  f1: number
  iou_threshold: number
}

export interface EvaluateResult extends PredictionResult {
  gt: Detection[]
  tp: MatchPair[]
  fp: number[]   // pred indices with no GT
  fn: number[]   // gt indices missed
  metrics: EvaluateMetrics
}

// ------- M5 Lines -------

export interface LineSegment {
  startX: number
  startY: number
  endX: number
  endY: number
}

export interface LinesResult {
  sample_id: string
  width: number
  height: number
  lines: LineSegment[]
  count: number
  elapsed_ms: number
  downscale: number
  thinning: boolean
  symbols_masked: number
}

// ------- M6 OCR -------

export interface RecognizedText {
  text: string
  topX: number
  topY: number
  bottomX: number
  bottomY: number
  confidence: number
}

export interface OcrResult {
  sample_id: string
  width: number
  height: number
  texts: RecognizedText[]
  count: number
  elapsed_ms: number
  min_confidence: number
}

// ------- SSAFY structure (PPTX slide-4 schema) -------

export interface SsafyLocation {
  x: number
  y: number
}

export interface SsafyBoundingBox {
  topX: number
  topY: number
  bottomX: number
  bottomY: number
}

export interface SsafyConnectionDetail {
  Model: string
  flow_direction: string
}

export interface SsafyObject {
  Model: string
  Location: SsafyLocation
  bounding_box: SsafyBoundingBox
  text_associated: string
  Connected_object: string[]
  connections_detail: SsafyConnectionDetail[]
}

export interface SsafyTimings {
  m4_ms: number
  m5_ms: number
  m6_ms: number
  m7_ms: number
}

export interface SsafyStructure {
  sample_id: string
  model_variant: string
  image: { width: number; height: number }
  counts: {
    symbols: number
    lines: number
    texts: number
    assets: number
  }
  objects: SsafyObject[]
  timings: SsafyTimings
  elapsed_ms: number
}

export interface IconMappingResponse {
  mapping: Record<string, string>
  ui_icon_dir_exists: boolean
}

// ------- Track B image analyze -------

export interface ImageAnalyzeNode {
  id: string
  model: string
  tag: string
  location: [number, number]
  bbox: [number, number, number, number]
  conf: number
  ui_icon: string | null
}

export interface ImageAnalyzeMeta {
  weights: string
  inference_ms: number
  n_raw: number
  n_after_nms: number
}

export interface ImageAnalyzeResult {
  drawing_id: string
  canvas: { width: number; height: number }
  nodes: ImageAnalyzeNode[]
  edges: unknown[]
  meta: ImageAnalyzeMeta
}

// ------- UI layer state -------

export interface LayerState {
  predictions: boolean
  labels: boolean
  gt: boolean
  tpfp: boolean
  fn: boolean
  lines: boolean
  text: boolean
}

export const DEFAULT_LAYERS: LayerState = {
  predictions: true,
  labels: true,
  gt: false,
  tpfp: true,
  fn: true,
  lines: false,
  text: false,
}
