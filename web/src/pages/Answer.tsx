import { Fragment } from 'react'
import { pageLabel, splitCitations, type Source } from '../lib/chat'
import { splitMath } from '../lib/math'
import Formula from './Formula'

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
        {/* Formulas first, so that nothing inside one is taken for a citation. */}
        {splitMath(answer).map((piece, index) =>
          typeof piece !== 'string' ? (
            <Formula key={index} {...piece} />
          ) : (
            <Fragment key={index}>
              {splitCitations(piece, sources).map((part, inner) =>
                typeof part === 'string' ? (
                  part
                ) : (
                  <button
                    key={inner}
                    className="marker"
                    aria-label={`Source ${part.number}`}
                    aria-expanded={open === part.number}
                    onClick={(e) => onToggle(part, e.currentTarget)}
                  >
                    {part.number}
                  </button>
                ),
              )}
            </Fragment>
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
