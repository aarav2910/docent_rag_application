import { pageLabel, splitCitations, type Source } from '../lib/chat'

type Props = {
  answer: string
  sources: Source[]
  /** The number of the source showing in the panel, if it is one of these. */
  open: number | null
  onToggle: (source: Source, opener: HTMLElement) => void
}

/** An answer with its citations as buttons. Everything is shown as plain text. */
export default function Answer({ answer, sources, open, onToggle }: Props) {
  return (
    <>
      <p className="answer-text">
        {splitCitations(answer, sources).map((part, index) =>
          typeof part === 'string' ? (
            part
          ) : (
            <button
              key={index}
              className="marker"
              aria-label={`Source ${part.number}`}
              aria-expanded={open === part.number}
              onClick={(e) => onToggle(part, e.currentTarget)}
            >
              {part.number}
            </button>
          ),
        )}
      </p>
      {sources.length > 0 && (
        <div className="source-list">
          <h2>Sources</h2>
          <ul>
            {sources.map((s) => (
              <li key={s.number}>
                <button aria-expanded={open === s.number} onClick={(e) => onToggle(s, e.currentTarget)}>
                  <span className="marker">{s.number}</span>
                  <span>{[s.file_name, pageLabel(s)].filter(Boolean).join(', ')}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  )
}
