import { describe, expect, it } from 'vitest'
import { splitMath } from './math'

describe('finding formulas in an answer', () => {
  it('splits inline formulas from the text', () => {
    expect(splitMath('a target \\(y\\) and \\(\\hat y = w_0x_0\\) [3].')).toEqual([
      'a target ',
      { tex: 'y', display: false },
      ' and ',
      { tex: '\\hat y = w_0x_0', display: false },
      ' [3].',
    ])
  })

  it('marks formulas that stand on their own', () => {
    expect(splitMath('\\[\nE = mc^2\n\\]')).toEqual([{ tex: 'E = mc^2', display: true }])
    expect(splitMath('$$a+b$$')).toEqual([{ tex: 'a+b', display: true }])
  })

  it('leaves money and unfinished formulas as text', () => {
    expect(splitMath('costs $5 and $10, \\(unfinished')).toEqual([
      'costs $5 and $10, \\(unfinished',
    ])
  })
})
