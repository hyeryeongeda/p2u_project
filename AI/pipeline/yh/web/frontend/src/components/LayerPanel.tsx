import type { LayerState } from '../lib/types'
import { OVERLAY_COLORS } from '../lib/overlay'

interface Props {
  layers: LayerState
  onToggle: (key: keyof LayerState, value: boolean) => void
  /** True when the current sample has GT data available (val_*). */
  isVal: boolean
  /** Loading indicators for lazy layers. */
  linesLoading: boolean
  textLoading: boolean
  /** Elapsed-ms for lazy layers after they load. */
  linesElapsedMs?: number
  textElapsedMs?: number
}

function Row({
  keyName, label, value, onChange, disabled, swatch, hint,
}: {
  keyName: keyof LayerState
  label: string
  value: boolean
  onChange: (k: keyof LayerState, v: boolean) => void
  disabled?: boolean
  swatch?: string
  hint?: string
}) {
  return (
    <label
      className={
        'flex items-center gap-2 text-sm py-1 ' +
        (disabled ? 'opacity-40 cursor-not-allowed' : 'cursor-pointer')
      }
      title={hint}
    >
      <input
        type="checkbox"
        checked={value}
        disabled={disabled}
        onChange={e => onChange(keyName, e.target.checked)}
      />
      {swatch && (
        <span
          className="w-3 h-3 rounded-sm flex-shrink-0 border border-slate-600"
          style={{ backgroundColor: swatch }}
        />
      )}
      <span className="flex-1">{label}</span>
    </label>
  )
}

export function LayerPanel({
  layers, onToggle, isVal,
  linesLoading, textLoading,
  linesElapsedMs, textElapsedMs,
}: Props) {
  const evalDisabled = !isVal

  return (
    <div className="flex flex-col gap-3">
      {/* Symbols */}
      <div>
        <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">
          Symbols
        </div>
        <Row keyName="predictions" label="Predictions" value={layers.predictions} onChange={onToggle} />
        <Row keyName="labels" label="Labels & scores" value={layers.labels} onChange={onToggle} />
      </div>

      {/* Evaluation */}
      <div>
        <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">
          Evaluation{evalDisabled && <span className="ml-1 text-slate-600">(val only)</span>}
        </div>
        <Row keyName="gt" label="Ground truth (all)" value={layers.gt} onChange={onToggle}
             disabled={evalDisabled} swatch={OVERLAY_COLORS.gt}
             hint={evalDisabled ? 'Only available for val_* samples' : undefined} />
        <Row keyName="tpfp" label="TP / FP coloring" value={layers.tpfp} onChange={onToggle}
             disabled={evalDisabled}
             hint="Green = matched GT, Yellow = no GT match" />
        <Row keyName="fn" label="FN (missed GT)" value={layers.fn} onChange={onToggle}
             disabled={evalDisabled} swatch={OVERLAY_COLORS.fn} />
      </div>

      {/* Extracted geometry */}
      <div>
        <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">
          Extracted
        </div>
        <div className="flex items-center">
          <Row
            keyName="lines" label="Lines (M5 Hough)" value={layers.lines}
            onChange={onToggle} swatch={OVERLAY_COLORS.line}
            disabled={linesLoading}
          />
          {linesLoading && <Spinner />}
          {!linesLoading && linesElapsedMs !== undefined && (
            <span className="text-[10px] text-slate-500 ml-1">{Math.round(linesElapsedMs)}ms</span>
          )}
        </div>
        <div className="flex items-center">
          <Row
            keyName="text" label="Text (M6 EasyOCR)" value={layers.text}
            onChange={onToggle} swatch={OVERLAY_COLORS.text}
            disabled={textLoading}
          />
          {textLoading && <Spinner />}
          {!textLoading && textElapsedMs !== undefined && (
            <span className="text-[10px] text-slate-500 ml-1">{Math.round(textElapsedMs)}ms</span>
          )}
        </div>
      </div>
    </div>
  )
}

function Spinner() {
  return (
    <span
      className="w-3 h-3 border-2 border-blue-400 border-t-transparent rounded-full animate-spin ml-1"
      aria-label="loading"
    />
  )
}
