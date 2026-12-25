import katex from 'katex'
import { useLayoutEffect, useRef } from 'react'
import 'katex/dist/katex.min.css'

/** One formula. KaTeX builds its own elements and, by default, allows no links or HTML. */
export default function Formula({ tex, display }: { tex: string; display: boolean }) {
  const span = useRef<HTMLSpanElement>(null)

  useLayoutEffect(() => {
    // A formula it cannot read is shown as it was written.
    katex.render(tex, span.current!, { displayMode: display, throwOnError: false })
  }, [tex, display])

  return <span ref={span} className={display ? 'formula' : undefined} />
}
