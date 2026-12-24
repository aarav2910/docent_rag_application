import { request } from './api'

export type DocumentRow = {
  id: string
  file_name: string
  status: string
  created_at: string
  chunk_count: number | null
  error: string | null
}

export type UploadState =
  | { state: 'waiting' }
  | { state: 'uploading' }
  | { state: 'done' }
  | { state: 'failed'; reason: string }

const MAX_BYTES = 20 * 1024 * 1024
const PARALLEL_UPLOADS = 3

const EXTENSIONS = ['.pdf', '.docx', '.txt', '.md']

export const ACCEPT = EXTENSIONS.join(',')

/** Why the file cannot be uploaded, or null if it can. */
export function rejectionReason(file: File): string | null {
  const name = file.name.toLowerCase()
  if (!EXTENSIONS.some((extension) => name.endsWith(extension))) return 'Only .pdf, .docx, .txt and .md files are allowed'
  if (file.size === 0) return 'The file is empty'
  if (file.size > MAX_BYTES) return 'The file is larger than 20 MB'
  return null
}

async function uploadOne(file: File, sessionId: string): Promise<void> {
  const form = new FormData()
  form.append('file', file)
  await request('POST', `/api/sessions/${sessionId}/documents`, form)
}

let active = 0
const queue: (() => void)[] = []

/** Runs the task when fewer than 3 others are running. */
async function limited<T>(task: () => Promise<T>): Promise<T> {
  if (active < PARALLEL_UPLOADS) active++
  // A finishing task hands its place straight to the next one in the queue.
  else await new Promise<void>((resolve) => queue.push(resolve))
  try {
    return await task()
  } finally {
    const next = queue.shift()
    if (next) next()
    else active--
  }
}

/** Uploads every file, reporting each one's state. One failure does not stop the others. */
export async function uploadDocuments(
  files: File[],
  sessionId: string,
  onState: (index: number, state: UploadState) => void,
): Promise<void> {
  await Promise.all(
    files.map(async (file, index) => {
      const reason = rejectionReason(file)
      if (reason) return onState(index, { state: 'failed', reason })

      onState(index, { state: 'waiting' })
      await limited(async () => {
        onState(index, { state: 'uploading' })
        try {
          await uploadOne(file, sessionId)
          onState(index, { state: 'done' })
        } catch (e) {
          onState(index, { state: 'failed', reason: (e as Error).message })
        }
      })
    }),
  )
}

/** Newest first. A user can keep 30 documents, so one page holds them all. */
export async function listDocuments(sessionId: string): Promise<DocumentRow[]> {
  const path = `/api/sessions/${sessionId}/documents?limit=100`
  return (await request<{ items: DocumentRow[] }>('GET', path)).items
}

/** True while the worker still has something to do, so the list will change. */
export function isPending(rows: DocumentRow[]): boolean {
  return rows.some((d) => d.status === 'uploaded' || d.status === 'processing')
}

/** The text under a document's status: its size when ready, the reason when failed. */
export function statusDetail({ status, chunk_count, error }: DocumentRow): string {
  if (status === 'failed') return error ?? ''
  if (status !== 'ready' || chunk_count === null) return ''
  return chunk_count === 1 ? '1 chunk' : `${chunk_count} chunks`
}

/** The API removes the file, then the row. If the file stays, so does the row. */
export function deleteDocument(documentId: string): Promise<void> {
  return request('DELETE', `/api/documents/${documentId}`)
}

/** A link to the original file. It stops working after a minute, so never keep it. */
export async function downloadLink(documentId: string): Promise<string> {
  return (await request<{ url: string }>('GET', `/api/documents/${documentId}/download`)).url
}

/** Only a finished document can be processed again. */
export function canReprocess({ status }: DocumentRow): boolean {
  return status === 'ready' || status === 'failed'
}

export async function reprocessDocument(documentId: string): Promise<void> {
  await request('POST', `/api/documents/${documentId}/ingest`)
}

const STATUS_LABELS: Record<string, string> = {
  waiting: 'Waiting',
  uploading: 'Uploading…',
  done: 'Done',
  uploaded: 'Waiting',
  processing: 'Processing',
  ready: 'Ready',
  failed: 'Failed',
}

/** The word shown for an upload's or a document's status. */
export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status
}

/** "Today, 4:10 pm", "Yesterday", or the date. */
export function formatAdded(created: string, now = new Date()): string {
  const date = new Date(created)
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1)
  if (date.toDateString() === now.toDateString()) {
    return `Today, ${date.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}`
  }
  if (date.toDateString() === yesterday.toDateString()) return 'Yesterday'
  return date.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}
