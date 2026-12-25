import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  askQuestion,
  loadHistory,
  mergeMessages,
  pageLabel,
  questionUsage,
  splitCitations,
  type Message,
  type Source,
} from './chat'

const fake = vi.hoisted(() => ({ request: vi.fn(), requestLines: vi.fn() }))

vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  request: fake.request,
  requestLines: fake.requestLines,
}))
vi.mock('./supabase', () => ({ supabase: {} }))

async function* lines(...events: object[]) {
  yield* events
}

const message = (id: string | null, minute: number): Message => ({
  id,
  question: `Q${minute}`,
  answer: 'A',
  sources: [],
  created_at: `2026-01-01T10:${String(minute).padStart(2, '0')}:00+00:00`,
})

beforeEach(() => {
  fake.request.mockReset()
  fake.requestLines.mockReset()
})

describe('chat', () => {
  it('loads history through the API', async () => {
    await loadHistory('s1', 50)

    expect(fake.request).toHaveBeenCalledWith('GET', '/api/sessions/s1/messages?limit=50&offset=50')
  })

  it('passes on each piece of an answer and returns the finished one', async () => {
    const done = message('a', 1)
    fake.requestLines.mockReturnValue(
      lines(
        { type: 'delta', text: 'Ten ' },
        { type: 'delta', text: 'days' },
        { type: 'done', message: done },
      ),
    )
    const pieces: string[] = []

    const answered = await askQuestion('s1', 'How many days?', undefined, (t) => pieces.push(t))

    expect(answered).toEqual(done)
    expect(pieces).toEqual(['Ten ', 'days'])
    expect(fake.requestLines).toHaveBeenCalledWith('/api/sessions/s1/chat/stream', {
      question: 'How many days?',
    })
  })

  it('throws the error a stream ends with', async () => {
    const error = { type: 'error', code: 'AI_BUSY', message: 'Busy.' }
    fake.requestLines.mockReturnValue(lines({ type: 'delta', text: 'Ten ' }, error))

    await expect(askQuestion('s1', 'Days?', undefined, () => {})).rejects.toMatchObject({
      code: 'AI_BUSY',
      message: 'Busy.',
    })
  })

  it('treats a stream that just stops as a failure', async () => {
    fake.requestLines.mockReturnValue(lines({ type: 'delta', text: 'Ten ' }))

    await expect(askQuestion('s1', 'Days?', undefined, () => {})).rejects.toThrow('cut off')
  })

  it('shows history oldest first', () => {
    const newestFirst = [message('c', 3), message('b', 2), message('a', 1)]
    expect(mergeMessages([], newestFirst).map((m) => m.id)).toEqual(['a', 'b', 'c'])
  })

  it('adds older messages without repeating any', () => {
    const shown = mergeMessages([], [message('c', 3), message('b', 2)])
    const merged = mergeMessages(shown, [message('b', 2), message('a', 1)])
    expect(merged.map((m) => m.id)).toEqual(['a', 'b', 'c'])
  })

  it('keeps every answer that was not saved', () => {
    const shown = mergeMessages([message(null, 1)], [message(null, 2)])
    expect(shown).toHaveLength(2)
  })
})

const source = (number: number, changes: Partial<Source> = {}): Source => ({
  number,
  document_id: 'd',
  file_name: 'a.pdf',
  heading: null,
  page_start: null,
  page_end: null,
  text: 't',
  ...changes,
})

describe('sources and the question count', () => {
  it('splits an answer into text and citations', () => {
    const [one, two] = [source(1), source(2)]
    expect(splitCitations('Ten days [1][2]. More [1]', [one, two])).toEqual([
      'Ten days ',
      one,
      two,
      '. More ',
      one,
    ])
  })

  it('leaves a number with no source as text', () => {
    expect(splitCitations('See [9] and a[0].', [source(1)])).toEqual(['See [9] and a[0].'])
  })

  it('names the pages only when there are some', () => {
    expect(pageLabel(source(1))).toBe('')
    expect(pageLabel(source(1, { page_start: 3, page_end: 3 }))).toBe('page 3')
    expect(pageLabel(source(1, { page_start: 3, page_end: 4 }))).toBe('pages 3-4')
  })

  it('reads the count and the limit from the API', async () => {
    fake.request.mockResolvedValue({
      usage: { questions_today: 4 },
      limits: { questions_per_day: 30 },
    })
    expect(await questionUsage()).toEqual({ used: 4, limit: 30 })
    expect(fake.request).toHaveBeenCalledWith('GET', '/api/me')
  })
})
