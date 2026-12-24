import { request } from './api'

export type ChatSession = { id: string; title: string; created_at: string }

export const MAX_TITLE = 100

export function createSession(title: string): Promise<ChatSession> {
  return request('POST', '/api/sessions', { title })
}

export function renameSession(id: string, title: string): Promise<ChatSession> {
  return request('PATCH', `/api/sessions/${id}`, { title })
}

/** Also removes the session's documents, files and chat history, for good. */
export function deleteSession(id: string): Promise<void> {
  return request('DELETE', `/api/sessions/${id}`)
}

async function listOrCreate(): Promise<ChatSession[]> {
  const { items } = await request<{ items: ChatSession[] }>('GET', '/api/sessions?limit=100')
  return items.length > 0 ? items : [await createSession('My session')]
}

let pending: Promise<ChatSession[]> | null = null

/**
 * The user's sessions, newest first. Creates "My session" if there is none.
 * Calls made at the same time share one request, so only one gets created.
 */
export function loadSessions(): Promise<ChatSession[]> {
  pending ??= listOrCreate().finally(() => {
    pending = null
  })
  return pending
}
