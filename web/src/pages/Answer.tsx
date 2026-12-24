import { useState } from 'react'
import { pageLabel, splitCitations, type Source } from '../lib/chat'

/** An answer with its citations as buttons. Everything is shown as plain text. */
export default function Answer({ answer, sources }: { answer: string; sources: Source[] }) {
  const [open, setOpen] = useState<Source | null>(null)

  return (
    <>
      <p>
        {splitCitations(answer, sources).map((part, index) =>
          typeof part === 'string' ? (
            part
          ) : (
            <button
              key={index}
              className="cite"
              aria-label={`Source ${part.number}`}
              aria-expanded={open?.number === part.number}
              onClick={() => setOpen(open?.number === part.number ? null : part)}
            >
              [{part.number}]
            </button>
          ),
        )}
      </p>
      {open && (
        <aside className="source">
          <strong>
            {[`[${open.number}] ${open.file_name}`, open.heading, pageLabel(open)]
              .filter(Boolean)
              .join(' · ')}
          </strong>
          <p>{open.text}</p>
        </aside>
      )}
    </>
  )
}
