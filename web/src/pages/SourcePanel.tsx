import { useEffect, useRef } from 'react'
import { pageLabel, type Source } from '../lib/chat'

/** The passage an answer cites, beside the answer. Escape closes it. */
export default function SourcePanel({ source, onClose }: { source: Source; onClose: () => void }) {
  const close = useRef<HTMLButtonElement>(null)

  useEffect(() => close.current?.focus(), [source])

  useEffect(() => {
    const escape = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [onClose])

  return (
    <aside className="source-panel" aria-labelledby="source-title">
      <div className="source-head">
        <h2 id="source-title">
          <span className="marker">{source.number}</span> {source.file_name}
        </h2>
        <button ref={close} onClick={onClose}>
          Close
        </button>
      </div>
      <p className="muted">{[source.heading, pageLabel(source)].filter(Boolean).join(' · ')}</p>
      <p className="passage">
        <mark>{source.text}</mark>
      </p>
    </aside>
  )
}
