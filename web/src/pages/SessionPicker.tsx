import { useEffect, useState } from 'react'
import {
  createSession,
  deleteSession,
  loadSessions,
  MAX_TITLE,
  renameSession,
  type ChatSession,
} from '../lib/sessions'
import { useSlow } from '../lib/useSlow'

type Props = {
  selectedId: string
  onSelect: (id: string) => void
  /** The user clicked a session in the list. */
  onPick: () => void
  /** Something went wrong, and the message is in this list. */
  onError: () => void
  /** Whether loading the sessions is taking long. */
  onSlow: (slow: boolean) => void
}

export default function SessionPicker({ selectedId, onSelect, onPick, onError, onSlow }: Props) {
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

  // On a small screen the list is closed, so open it to show the message.
  useEffect(() => {
    if (error) onError()
  }, [error])

  // Reported upwards: on a small screen this list is closed.
  const slow = useSlow(!sessions && !error)
  useEffect(() => onSlow(slow), [slow, onSlow])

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
    <section className="sessions">
      <button className="new-session" onClick={addSession} disabled={busy || !sessions}>
        New session
      </button>
      <h2 id="sessions-heading">Sessions</h2>
      {!sessions && !error && <p className="muted side-note">Loading sessions…</p>}
      <ul aria-labelledby="sessions-heading">
        {sessions?.map((session) => {
          const current = session.id === selectedId
          return (
            <li key={session.id}>
              <button
                className="side-item"
                aria-current={current ? 'true' : undefined}
                onClick={() => {
                  onSelect(session.id)
                  onPick()
                }}
              >
                {session.title}
              </button>
              {current && (
                <div className="session-actions">
                  <button onClick={() => rename(session)} disabled={busy}>
                    Rename
                  </button>
                  <button className="danger" onClick={() => remove(session)} disabled={busy}>
                    Delete session
                  </button>
                </div>
              )}
            </li>
          )
        })}
      </ul>
      {error && (
        <p role="alert" className="error side-note">
          {error}
        </p>
      )}
    </section>
  )
}
