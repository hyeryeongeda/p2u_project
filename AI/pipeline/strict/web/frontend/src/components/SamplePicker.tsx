import type { Sample } from '../lib/types'

interface Props {
  samples: Sample[]
  selectedId: string | null
  onSelect: (s: Sample) => void
}

export function SamplePicker({ samples, selectedId, onSelect }: Props) {
  if (samples.length === 0) {
    return <div className="text-xs text-slate-500">샘플 로딩 중…</div>
  }

  const dummy = samples.filter(s => s.source === 'dummy')
  const val = samples.filter(s => s.source === 'val')

  return (
    <div className="flex flex-col gap-3">
      {dummy.length > 0 && (
        <div>
          <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">
            Dummy (cross-domain test)
          </div>
          <div className="flex flex-col gap-1">
            {dummy.map(s => (
              <button
                key={s.id}
                onClick={() => onSelect(s)}
                className={
                  'text-left text-sm px-3 py-2 rounded border transition-colors ' +
                  (selectedId === s.id
                    ? 'bg-blue-600/20 border-blue-500 text-blue-200'
                    : 'bg-slate-800 border-slate-700 hover:border-blue-600 hover:bg-slate-700')
                }
              >
                <div className="font-medium truncate">{s.name}</div>
                <div className="text-[11px] text-slate-400 truncate">{s.note}</div>
              </button>
            ))}
          </div>
        </div>
      )}

      {val.length > 0 && (
        <div>
          <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">
            Digitize-PID val (in-domain)
          </div>
          <div className="flex flex-col gap-1">
            {val.map(s => (
              <button
                key={s.id}
                onClick={() => onSelect(s)}
                className={
                  'text-left text-sm px-3 py-2 rounded border transition-colors ' +
                  (selectedId === s.id
                    ? 'bg-emerald-600/20 border-emerald-500 text-emerald-200'
                    : 'bg-slate-800 border-slate-700 hover:border-emerald-600 hover:bg-slate-700')
                }
              >
                <div className="font-mono text-sm truncate">{s.name}</div>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
