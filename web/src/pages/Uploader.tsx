import { useEffect, useRef, useState, type DragEvent } from 'react'
import { ACCEPT, statusLabel, uploadDocuments, type UploadState } from '../lib/documents'

type Props = { sessionId: string; onUploaded: () => void }
type Line = { key: number; name: string; status: UploadState }

export default function Uploader({ sessionId, onUploaded }: Props) {
  const [lines, setLines] = useState<Line[]>([])
  const [dragging, setDragging] = useState(false)
  const nextKey = useRef(0)
  const input = useRef<HTMLInputElement>(null)

  // Without this, a file dropped just outside the box makes the browser open it.
  useEffect(() => {
    const block = (e: Event) => e.preventDefault()
    window.addEventListener('dragover', block)
    window.addEventListener('drop', block)
    return () => {
      window.removeEventListener('dragover', block)
      window.removeEventListener('drop', block)
    }
  }, [])

  function start(files: File[]) {
    if (!sessionId || files.length === 0) return
    const first = nextKey.current
    nextKey.current += files.length
    setLines((current) => [
      ...current,
      ...files.map((f, i): Line => ({ key: first + i, name: f.name, status: { state: 'waiting' } })),
    ])
    void uploadDocuments(files, sessionId, (index, status) => {
      setLines((current) => current.map((l) => (l.key === first + index ? { ...l, status } : l)))
      if (status.state === 'done') onUploaded()
    })
  }

  function drop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    start(Array.from(event.dataTransfer.files))
  }

  return (
    <section>
      <div className="page-head">
        <h1>Documents</h1>
        <button className="primary" disabled={!sessionId} onClick={() => input.current?.click()}>
          Upload files
        </button>
      </div>
      <label
        className={dragging ? 'dropzone dragging' : 'dropzone'}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={drop}
      >
        <strong>Drop files here, or choose files</strong>
        <span className="muted">PDF, Word, TXT or Markdown, up to 20 MB each</span>
        <input
          ref={input}
          className="hidden"
          type="file"
          multiple
          accept={ACCEPT}
          disabled={!sessionId}
          onChange={(e) => {
            start(Array.from(e.target.files ?? []))
            e.target.value = '' // so the same file can be picked again
          }}
        />
      </label>
      <ul className="uploads" aria-live="polite">
        {lines.map((l) => (
          <li key={l.key}>
            <span className="file-name">{l.name}</span>
            <span className={`status ${l.status.state}`}>{statusLabel(l.status.state)}</span>
            {l.status.state === 'failed' && <small className="error">{l.status.reason}</small>}
          </li>
        ))}
      </ul>
    </section>
  )
}
