import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react'
import {
  askQuestion,
  loadHistory,
  MAX_QUESTION,
  mergeMessages,
  questionUsage,
  type Message,
  type Source,
  type Usage,
} from '../lib/chat'
import { isPending, listDocuments } from '../lib/documents'
import { providerLabel, type ModelChoice } from '../lib/models'
import Answer from './Answer'
import SourcePanel from './SourcePanel'

/**
 * The chat of one session. The page gives each session its own copy, so a late
 * answer can never appear in another one. `active` is true while its tab shows.
 */
type Props = {
  sessionId: string
  active: boolean
  /** The user's own model, or undefined for the free one. */
  model?: ModelChoice
  onShowDocuments: () => void
}

export default function Chat({ sessionId, active, model, onShowDocuments }: Props) {
  const [messages, setMessages] = useState<Message[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [historyError, setHistoryError] = useState('')
  const [question, setQuestion] = useState('')
  // The question being answered, shown as a bubble until its answer arrives.
  const [pending, setPending] = useState<string | null>(null)
  const waiting = pending !== null
  // The answer to it, as far as it has been written.
  const [partial, setPartial] = useState('')
  const [error, setError] = useState('')
  const [noDocuments, setNoDocuments] = useState(false)
  const [usage, setUsage] = useState<Usage | null>(null)
  // Raised after each question, answered or not, since both can count.
  const [askCount, setAskCount] = useState(0)
  const end = useRef<HTMLDivElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  // The source in the side panel, and the message it belongs to.
  const [open, setOpen] = useState<{ message: string; source: Source } | null>(null)
  // What opened the panel, to give it the focus back.
  const opener = useRef<HTMLElement | null>(null)

  const closeSource = useCallback(() => {
    setOpen(null)
    // On small screens the opener is only visible again after the panel has gone.
    requestAnimationFrame(() => opener.current?.focus())
  }, [])

  function toggleSource(message: string, source: Source, from: HTMLElement) {
    if (open?.message === message && open.source.number === source.number) return closeSource()
    opener.current = from
    setOpen({ message, source })
  }

  // The box grows with its text. The style sheet stops it at six lines.
  useLayoutEffect(() => {
    const field = box.current
    if (!field || !active) return
    field.style.height = 'auto'
    field.style.height = `${field.scrollHeight + field.offsetHeight - field.clientHeight}px`
  }, [question, active])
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
  }, [newest, waiting, partial, active])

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
    setPending(text)
    setQuestion('')
    setError('')
    try {
      const message = await askQuestion(sessionId, text, model, (piece) =>
        setPartial((shown) => shown + piece),
      )
      setMessages((shown) => mergeMessages(shown, [message]))
      if (message.id !== null) setTotal((n) => n + 1)
    } catch (e) {
      setError((e as Error).message)
      setQuestion(question) // back in the box, to try again
    } finally {
      setPending(null)
      setPartial('')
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
      <div className="chat-main">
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
          <p className="muted">
            {loading ? 'Loading history…' : 'Ask a question about the documents in this session.'}
          </p>
        )}
        <ol className="messages" aria-live="polite">
          {messages.map((m) => {
            const key = m.id ?? m.created_at
            return (
              <li key={key}>
                <p className="question">{m.question}</p>
                <div className="reply">
                  <Answer
                    answer={m.answer}
                    sources={m.sources}
                    open={open?.message === key ? open.source.number : null}
                    onToggle={(source, from) => toggleSource(key, source, from)}
                  />
                  {m.id === null && <small className="error">This answer was not saved.</small>}
                </div>
              </li>
            )
          })}
          {waiting && (
            <li>
              <p className="question">{pending}</p>
              {partial ? (
                // Hidden from screen readers, which hear the finished answer instead.
                <div className="reply" aria-hidden="true">
                  <p className="answer-text">{partial}</p>
                </div>
              ) : (
                <p className="muted reply" role="status">
                  Searching your documents...
                </p>
              )}
            </li>
          )}
        </ol>
        <div className="composer">
          {noDocuments && (
            <p className="muted">
              No document in this session is ready to be searched yet.{' '}
              <button className="link" onClick={onShowDocuments}>
                Go to Documents
              </button>
            </p>
          )}
          {error && (
            <p role="alert" className="alert">
              {error}
            </p>
          )}
          <form className="ask" onSubmit={send}>
            <textarea
              ref={box}
              aria-label="Your question"
              placeholder="Ask about your documents"
              rows={1}
              maxLength={MAX_QUESTION}
              value={question}
              readOnly={waiting}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={keyDown}
            />
            <button className="primary" disabled={waiting || !question.trim()}>
              Send
            </button>
          </form>
          {model ? (
            <small className="muted">
              Answered by {providerLabel(model.provider)} ({model.name}) with your key
            </small>
          ) : (
            usage && (
              <small className="muted">
                {usage.used} of {usage.limit} free questions used today
              </small>
            )
          )}
        </div>
        <div ref={end} />
      </div>
      {open && active && <SourcePanel source={open.source} onClose={closeSource} />}
    </section>
  )
}
