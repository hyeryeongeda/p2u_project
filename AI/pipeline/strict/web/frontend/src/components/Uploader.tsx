import { useRef, useState } from 'react'
import type { DragEvent } from 'react'

interface Props {
  onUpload: (file: File) => void
}

export function Uploader({ onUpload }: Props) {
  const [dragOver, setDragOver] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files[0]
    if (file) onUpload(file)
  }

  return (
    <div
      onClick={() => inputRef.current?.click()}
      onDragOver={e => { e.preventDefault(); setDragOver(true) }}
      onDragLeave={() => setDragOver(false)}
      onDrop={handleDrop}
      className={
        'border-2 border-dashed rounded-lg p-4 text-center cursor-pointer transition-colors select-none ' +
        (dragOver
          ? 'border-blue-400 bg-blue-600/10'
          : 'border-slate-700 hover:border-blue-600 hover:bg-slate-800/50')
      }
    >
      <div className="text-2xl mb-1">📁</div>
      <div className="text-sm font-medium">이미지 업로드</div>
      <div className="text-xs text-slate-500 mt-1">클릭 또는 드래그&amp;드롭</div>
      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        hidden
        onChange={e => {
          const f = e.target.files?.[0]
          if (f) onUpload(f)
          e.target.value = ''
        }}
      />
    </div>
  )
}
