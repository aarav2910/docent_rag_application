import { useEffect, useState } from 'react'
import { ApiError } from '../lib/api'
import {
  canReprocess,
  deleteDocument,
  downloadLink,
  formatAdded,
  isPending,
  listDocuments,
  reprocessDocument,
  statusDetail,
  statusLabel,
  type DocumentRow,
} from '../lib/documents'
import { SLOW_MESSAGE, useSlow } from '../lib/useSlow'

/** reloadKey changes whenever an upload finishes, to fetch the list again. */
type Props = { sessionId: string; reloadKey: number }
type Loaded = { sessionId: string; rows: DocumentRow[]; error: string }
const REFRESH_MS = 5000

export default function DocumentTable({ sessionId, reloadKey }: Props) {
  const [loaded, setLoaded] = useState<Loaded | null>(null)

  // Documents with a delete or "process again" under way.
  const [busy, setBusy] = useState<string[]>([])
  const [actionError, setActionError] = useState('')
  // Raised after each change, to fetch the list again.
  const [changeCount, setChangeCount] = useState(0)
  const [refreshCount, setRefreshCount] = useState(0)

  const slow = useSlow(loaded?.sessionId !== sessionId)

  /** Runs a change to one document, shows why it failed, and reloads the list. */
  async function change(doc: DocumentRow, action: string, task: () => Promise<void>) {
    setBusy((ids) => [...ids, doc.id])
    setActionError('')
    try {
      await task()
    } catch (e) {
      // Already waiting or processing: the reload below shows that.
      if (!(e instanceof ApiError && e.code === 'ALREADY_PROCESSING')) {
        setActionError(`Could not ${action} "${doc.file_name}": ${(e as Error).message}`)
      }
    } finally {
      setBusy((ids) => ids.filter((id) => id !== doc.id))
      setChangeCount((n) => n + 1)
    }
  }

  function remove(doc: DocumentRow) {
    if (!window.confirm(`Delete "${doc.file_name}"? This cannot be undone.`)) return
    void change(doc, 'delete', () => deleteDocument(doc.id))
  }

  async function download(doc: DocumentRow) {
    setActionError('')
    try {
      // The link is served as an attachment, so the page stays where it is.
      window.location.assign(await downloadLink(doc.id))
    } catch (e) {
      setActionError(`Could not download "${doc.file_name}": ${(e as Error).message}`)
    }
  }

  useEffect(() => {
    let ignore = false
    listDocuments(sessionId).then(
      (rows) => {
        if (!ignore) setLoaded({ sessionId, rows, error: '' })
      },
      (e: Error) => {
        if (ignore) return
        // Keep the rows already shown, so a failed refresh is tried again.
        setLoaded((previous) => ({
          sessionId,
          rows: previous?.sessionId === sessionId ? previous.rows : [],
          error: e.message,
        }))
      },
    )
    return () => {
      ignore = true
    }
  }, [sessionId, reloadKey, changeCount, refreshCount])

  // Each load sets a new `loaded`, which starts the next wait if one is needed.
  useEffect(() => {
    if (!loaded || !isPending(loaded.rows)) return
    const timer = setTimeout(() => setRefreshCount((n) => n + 1), REFRESH_MS)
    return () => clearTimeout(timer)
  }, [loaded])

  // Never show another session's rows while this one is loading.
  if (loaded?.sessionId !== sessionId) {
    return (
      <>
        <p className="empty">Loading documents…</p>
        {slow && (
          <p role="status" className="empty">
            {SLOW_MESSAGE}
          </p>
        )}
      </>
    )
  }
  if (loaded.error && loaded.rows.length === 0) {
    return (
      <p role="alert" className="alert">
        Could not load documents: {loaded.error}
      </p>
    )
  }
  const failure = (
    <>
      {loaded.error && (
        <p role="alert" className="alert">
          Could not refresh documents: {loaded.error}
        </p>
      )}
      {actionError && (
        <p role="alert" className="alert">
          {actionError}
        </p>
      )}
    </>
  )
  if (loaded.rows.length === 0) {
    return (
      <>
        {failure}
        <p className="empty">
          No documents in this session. Upload one to start asking questions.
        </p>
      </>
    )
  }

  return (
    <>
      {failure}
      <div className="table">
      <table>
      <thead>
        <tr>
          <th>Name</th>
          <th>Status</th>
          <th>Added</th>
          <th>
            <span className="hidden">Actions</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {loaded.rows.map((d) => (
          <tr key={d.id}>
            <td className="file-name">{d.file_name}</td>
            <td className="state">
              <span className={`status ${d.status}`}>{statusLabel(d.status)}</span>
              {statusDetail(d) && (
                <small className={d.status === 'failed' ? 'detail error' : 'detail muted'}>
                  {statusDetail(d)}
                </small>
              )}
            </td>
            <td className="added">{formatAdded(d.created_at)}</td>
            <td>
              <div className="actions">
                <button onClick={() => download(d)}>Download</button>
                {canReprocess(d) && (
                  <button
                    onClick={() => change(d, 'process', () => reprocessDocument(d.id))}
                    disabled={busy.includes(d.id)}
                  >
                    Process again
                  </button>
                )}
                <button
                  className="danger"
                  aria-label="Delete document"
                  onClick={() => remove(d)}
                  disabled={busy.includes(d.id)}
                >
                  Delete
                </button>
              </div>
            </td>
          </tr>
        ))}
      </tbody>
      </table>
      </div>
    </>
  )
}
