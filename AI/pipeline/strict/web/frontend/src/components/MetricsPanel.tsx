import type { EvaluateResult } from '../lib/types'
import { OVERLAY_COLORS } from '../lib/overlay'

interface Props {
  result: EvaluateResult
}

export function MetricsPanel({ result }: Props) {
  const m = result.metrics
  return (
    <div className="flex flex-col gap-2 mb-3 pb-3 border-b border-slate-700">
      <div className="grid grid-cols-3 gap-1.5">
        <MetricTile label="Precision" value={m.precision} accent="#60a5fa" />
        <MetricTile label="Recall" value={m.recall} accent="#a78bfa" />
        <MetricTile label="F1" value={m.f1} accent="#f472b6" />
      </div>
      <div className="flex items-center justify-between text-[11px] text-slate-300 bg-slate-800 border border-slate-700 rounded px-2 py-1">
        <Legend dot={OVERLAY_COLORS.tp} label={`TP ${result.tp.length}`} />
        <Legend dot={OVERLAY_COLORS.fp} label={`FP ${result.fp.length}`} />
        <Legend dot={OVERLAY_COLORS.fn} label={`FN ${result.fn.length}`} />
      </div>
      <div className="text-[10px] text-slate-500 font-mono">
        IoU threshold: {m.iou_threshold.toFixed(2)}
      </div>
    </div>
  )
}

function MetricTile({
  label, value, accent,
}: { label: string; value: number; accent: string }) {
  return (
    <div
      className="rounded border border-slate-700 p-1.5 text-center"
      style={{ backgroundColor: accent + '15' }}
    >
      <div className="text-[10px] uppercase tracking-wider text-slate-400">{label}</div>
      <div className="text-base font-bold tabular-nums" style={{ color: accent }}>
        {(value * 100).toFixed(1)}
        <span className="text-xs opacity-70">%</span>
      </div>
    </div>
  )
}

function Legend({ dot, label }: { dot: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1">
      <span
        className="w-2.5 h-2.5 rounded-sm"
        style={{ backgroundColor: dot }}
      />
      <span className="font-mono tabular-nums">{label}</span>
    </span>
  )
}
