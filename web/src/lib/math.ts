/** A piece of an answer: plain text, or a formula written in LaTeX. */
export type MathPart = string | { tex: string; display: boolean }

// \( \) is a formula within a line; \[ \] and $$ $$ stand on their own.
// A single $ is left alone, since it usually means money.
const FORMULA = /(\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\]|\$\$[\s\S]+?\$\$)/

export function splitMath(text: string): MathPart[] {
  // With a capturing group, every second piece is a formula.
  return text
    .split(FORMULA)
    .map((piece, index): MathPart =>
      index % 2 === 0
        ? piece
        : { tex: piece.slice(2, -2).trim(), display: !piece.startsWith('\\(') },
    )
    .filter((part) => part !== '')
}
