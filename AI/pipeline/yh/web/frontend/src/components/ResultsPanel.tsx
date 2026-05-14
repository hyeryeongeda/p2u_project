import type { EvaluateResult, PredictionResult } from '../lib/types'
import { hashColor } from '../lib/api'
import { MetricsPanel } from './MetricsPanel'

interface Props {
  result: PredictionResult | null
  evalResult: EvaluateResult | null
  loading: boolean
}

export function ResultsPanel({ result, evalResult, loading }: Props) {
  if (loading) {
    return <div className="text-slate-500 text-center text-sm">추론 진행 중…</div>
  }
  if (!result) {
    return (
      <div className="text-slate-500 text-center text-sm">
        이미지를 선택하면 결과가 여기에 표시됩니다
      </div>
    )
  }

  const sorted = Object.entries(result.class_counts).sort((a, b) => b[1] - a[1])
  const totalClasses = sorted.length

  return (
    <div className="flex flex-col gap-3">
      {evalResult && <MetricsPanel result={evalResult} />}

      <div className="grid grid-cols-2 gap-2">
        <Stat label="Detections" value={result.count.toString()} />
        <Stat label="Classes" value={totalClasses.toString()} />
        <Stat label="Mean Conf" value={result.mean_confidence.toFixed(3)} />
        <Stat label="Inference" value={`${result.inference_ms} ms`} />
      </div>

      <div>
        <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">
          Image
        </div>
        <div className="text-xs text-slate-300 font-mono">
          {result.width} × {result.height}
        </div>
      </div>

      <div>
        <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">
          Class Counts ({totalClasses} / 32)
        </div>
        <div className="flex flex-col gap-0.5 max-h-[40vh] overflow-y-auto pr-1">
          {sorted.map(([cls, n]) => {
            const pct = n / result.count
            const color = hashColor(cls)
            return (
              <div key={cls} className="flex items-center gap-2 text-xs">
                <span
                  className="w-3 h-3 rounded-sm flex-shrink-0"
                  style={{ backgroundColor: color }}
                />
                <span className="flex-1 truncate font-mono">{cls}</span>
                <span className="w-8 text-right tabular-nums">{n}</span>
                <div className="w-16 h-2 bg-slate-800 rounded-full overflow-hidden">
                  <div
                    className="h-full rounded-full"
                    style={{ width: `${pct * 100}%`, backgroundColor: color }}
                  />
                </div>
              </div>
            )
          })}
        </div>
      </div>

      <details className="text-xs">
        <summary className="cursor-pointer text-slate-400 hover:text-slate-200">
          raw JSON (first 5 detections)
        </summary>
        <pre className="mt-2 bg-slate-950 text-slate-300 p-2 rounded overflow-x-auto text-[10px] leading-relaxed">
          {JSON.stringify(result.detections.slice(0, 5), null, 2)}
        </pre>
      </details>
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
