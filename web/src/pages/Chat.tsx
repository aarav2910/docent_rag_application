import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import {
  askQuestion,
  loadHistory,
  MAX_QUESTION,
  mergeMessages,
  questionUsage,
  type Message,
  type Usage,
} from '../lib/chat'
import { isPending, listDocuments } from '../lib/documents'
import Answer from './Answer'

/**
 * The chat of one session. The page gives each session its own copy, so a late
 * answer can never appear in another one. `active` is true while its tab shows.
 */
type Props = { sessionId: string; active: boolean }

export default function Chat({ sessionId, active }: Props) {
  const [messages, setMessages] = useState<Message[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [historyError, setHistoryError] = useState('')
  const [question, setQuestion] = useState('')
  const [waiting, setWaiting] = useState(false)
  const [error, setError] = useState('')
  const [noDocuments, setNoDocuments] = useState(false)
  const [usage, setUsage] = useState<Usage | null>(null)
  // Raised after each question, answered or not, since both can count.
  const [askCount, setAskCount] = useState(0)
  const end = useRef<HTMLDivElement>(null)
  // The newest message, so that only a new one scrolls, not loading older ones.
  const newest = messages.at(-1)

  // Saved messages already shown are the newest ones, so older ones come after.
  const saved = messages.filter((m) => m.id !== null).length

  async function load(offset: number) {
    setLoading(true)
    setHistoryError('')
    try {
      const page = await loadHistory(sessionId, offset)
      setMessages((shown) => mergeMessages(shown, page.items))
      setTotal(page.total)
    } catch (e) {
      setHistoryError(`Could not load the history: ${(e as Error).message}`)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load(0)
    // The session never changes for one copy of this component.
  }, [])

  useEffect(() => {
    if (active) end.current?.scrollIntoView({ block: 'end' })
  }, [newest, waiting, active])

  // Says so if nothing can be searched yet, and checks again while that may change.
  useEffect(() => {
    if (!active) return
    let ignore = false
    let timer: ReturnType<typeof setTimeout>
    async function check() {
      try {
        const documents = await listDocuments(sessionId)
        if (ignore) return
        const ready = documents.some((d) => d.status === 'ready')
        setNoDocuments(!ready)
        if (!ready && isPending(documents)) timer = setTimeout(check, 5000)
      } catch {
        // Only a hint. Asking a question shows any real problem.
      }
    }
    void check()
    return () => {
      ignore = true
      clearTimeout(timer)
    }
  }, [sessionId, active])

  // Read again whenever the tab is opened: other sessions use the same count.
  useEffect(() => {
    if (!active) return
    let ignore = false
    questionUsage().then(
      (next) => {
        if (!ignore) setUsage(next)
      },
      () => {}, // Only a hint, so a failure is not worth a message.
    )
    return () => {
      ignore = true
    }
  }, [active, askCount])

  async function send(event?: FormEvent) {
    event?.preventDefault()
    const text = question.trim()
    if (!text || waiting) return
    setWaiting(true)
    setError('')
    try {
      const message = await askQuestion(sessionId, text)
      setMessages((shown) => mergeMessages(shown, [message]))
      if (message.id !== null) setTotal((n) => n + 1)
      setQuestion('')
    } catch (e) {
      setError((e as Error).message) // the question stays in the box
    } finally {
      setWaiting(false)
      setAskCount((n) => n + 1)
    }
  }

  function keyDown(event: KeyboardEvent) {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
    event.preventDefault()
    void send()
  }

  return (
    <section className="chat">
      {historyError && (
        <p role="alert" className="alert">
          {historyError} <button onClick={() => load(saved)}>Try again</button>
        </p>
      )}
      {saved < total && (
        <button className="older" onClick={() => load(saved)} disabled={loading}>
          Load older
        </button>
      )}
      {messages.length === 0 && !waiting && !historyError && (
        <p className="empty">{loading ? 'Loading history…' : 'No questions yet.'}</p>
      )}
      <ol className="messages" aria-live="polite">
        {messages.map((m) => (
          <li key={m.id ?? m.created_at}>
            <p className="question">{m.question}</p>
            <div className="card answer">
              <Answer answer={m.answer} sources={m.sources} />
              {m.id === null && <small className="error">This answer was not saved.</small>}
            </div>
          </li>
        ))}
      </ol>
      {waiting && <p className="muted" role="status">Thinking…</p>}
      {noDocuments && (
        <p className="muted">No document in this session is ready to be searched yet.</p>
      )}
      {error && <p role="alert" className="alert">{error}</p>}
      <form className="ask" onSubmit={send}>
        <textarea
          aria-label="Your question"
          placeholder="Ask about the documents in this session"
          rows={2}
          maxLength={MAX_QUESTION}
          value={question}
          readOnly={waiting}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={keyDown}
        />
        <button className="primary" disabled={waiting || !question.trim()}>
          Ask
        </button>
      </form>
      {usage && (
        <small className="muted">
          {usage.used} of {usage.limit} questions used today
        </small>
      )}
      <div ref={end} />
    </section>
  )
}
