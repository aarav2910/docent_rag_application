import { useEffect, useState } from 'react'
import {
  createSession,
  deleteSession,
  loadSessions,
  MAX_TITLE,
  renameSession,
  type ChatSession,
} from '../lib/sessions'

type Props = { selectedId: string; onSelect: (id: string) => void }

export default function SessionPicker({ selectedId, onSelect }: Props) {
  const [sessions, setSessions] = useState<ChatSession[] | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let ignore = false
    loadSessions().then(
      (loaded) => {
        if (ignore) return
        setSessions(loaded)
        onSelect(loaded[0].id)
      },
      (e: Error) => {
        if (!ignore) setError(`Could not load your sessions: ${e.message}`)
      },
    )
    return () => {
      ignore = true
    }
  }, [onSelect])

  const selected = sessions?.find((s) => s.id === selectedId)

  /** Runs one change at a time, and shows why it failed. */
  async function change(action: string, task: () => Promise<void>) {
    setBusy(true)
    setError('')
    try {
      await task()
    } catch (e) {
      setError(`Could not ${action}: ${(e as Error).message}`)
    } finally {
      setBusy(false)
    }
  }

  function addSession() {
    void change('create a session', async () => {
      const created = await createSession(`Session ${(sessions?.length ?? 0) + 1}`)
      setSessions((current) => [created, ...(current ?? [])])
      onSelect(created.id)
    })
  }

  function rename(session: ChatSession) {
    const title = window.prompt('New name for this session', session.title)?.trim()
    if (!title || title === session.title) return
    if (title.length > MAX_TITLE) {
      setError(`A session name can be up to ${MAX_TITLE} characters.`)
      return
    }
    void change('rename the session', async () => {
      const renamed = await renameSession(session.id, title)
      setSessions((current) => current?.map((s) => (s.id === renamed.id ? renamed : s)) ?? null)
    })
  }

  function remove(session: ChatSession) {
    const question = `Delete "${session.title}"? Its files and chat history are removed for good.`
    if (!window.confirm(question)) return
    void change('delete the session', async () => {
      await deleteSession(session.id)
      const rest = (sessions ?? []).filter((s) => s.id !== session.id)
      setSessions(rest)
      onSelect(rest[0]?.id ?? '')
      if (rest.length === 0) {
        const fresh = await loadSessions() // creates "My session"
        setSessions(fresh)
        onSelect(fresh[0].id)
      }
    })
  }

  return (
    <section>
      {sessions ? (
        <div className="toolbar">
          <label htmlFor="session">Session</label>
          <select id="session" value={selectedId} onChange={(e) => onSelect(e.target.value)}>
            {sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
          <button onClick={addSession} disabled={busy}>
            New session
          </button>
          <button onClick={() => selected && rename(selected)} disabled={busy || !selected}>
            Rename
          </button>
          <button
            className="danger"
            onClick={() => selected && remove(selected)}
            disabled={busy || !selected}
          >
            Delete
          </button>
        </div>
      ) : (
        !error && <p>Loading sessions…</p>
      )}
      {error && <p role="alert" className="error">{error}</p>}
    </section>
  )
}
