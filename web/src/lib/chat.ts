import { ApiError, request, requestLines } from './api'
import type { ModelChoice } from './models'

export type Source = {
  number: number
  document_id: string
  file_name: string
  heading: string | null
  page_start: number | null
  page_end: number | null
  text: string
}

export type Message = {
  id: string | null // null if the answer could not be saved
  question: string
  answer: string
  sources: Source[]
  created_at: string
}

export const MAX_QUESTION = 1000
export const PAGE_SIZE = 50

type Event =
  | { type: 'delta'; text: string }
  | { type: 'done'; message: Message }
  | { type: 'error'; code: string; message: string }

/**
 * Asks a question. `onText` gets each new piece of the answer as it is written,
 * and the finished message is returned. Without `model`, the free model answers.
 */
export async function askQuestion(
  sessionId: string,
  question: string,
  model: ModelChoice | undefined,
  onText: (text: string) => void,
): Promise<Message> {
  const path = `/api/sessions/${sessionId}/chat/stream`
  for await (const event of requestLines<Event>(path, { question, ...(model && { model }) })) {
    if (event.type === 'done') return event.message
    if (event.type === 'error') throw new ApiError(event.code, event.message)
    onText(event.text)
  }
  throw new ApiError('INTERNAL_ERROR', 'The answer was cut off. Please try again.')
}

/** Newest first. `offset` is how many of the newest messages to skip. */
export function loadHistory(
  sessionId: string,
  offset: number,
): Promise<{ items: Message[]; total: number }> {
  const path = `/api/sessions/${sessionId}/messages?limit=${PAGE_SIZE}&offset=${offset}`
  return request('GET', path)
}

/** Both lists together, oldest first, without showing a saved message twice. */
export function mergeMessages(shown: Message[], incoming: Message[]): Message[] {
  const known = new Set(shown.map((m) => m.id))
  const added = incoming.filter((m) => m.id === null || !known.has(m.id))
  return [...shown, ...added].sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at))
}

/** A piece of an answer: plain text, or a citation of one of its sources. */
export type Part = string | Source

/** Splits at each [Sn] that has a source. Any other [Sn] stays as text. */
export function splitCitations(answer: string, sources: Source[]): Part[] {
  const parts: Part[] = []
  let text = ''
  // With a capturing group, every second piece is a number.
  answer.split(/\[S(\d+)\]/).forEach((piece, index) => {
    if (index % 2 === 0) {
      text += piece
      return
    }
    const source = sources.find((s) => s.number === Number(piece))
    if (!source) {
      text += `[S${piece}]`
      return
    }
    if (text) parts.push(text)
    parts.push(source)
    text = ''
  })
  if (text) parts.push(text)
  return parts
}

export function pageLabel({ page_start, page_end }: Source): string {
  if (page_start === null) return ''
  return page_start === page_end ? `page ${page_start}` : `pages ${page_start}-${page_end}`
}

export type Usage = { used: number; limit: number }

export async function questionUsage(): Promise<Usage> {
  const me = await request<{
    usage: { questions_today: number }
    limits: { questions_per_day: number }
  }>('GET', '/api/me')
  return { used: me.usage.questions_today, limit: me.limits.questions_per_day }
}
