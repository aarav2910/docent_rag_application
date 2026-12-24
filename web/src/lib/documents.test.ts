import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  canReprocess,
  downloadLink,
  formatAdded,
  statusLabel,
  reprocessDocument,
  deleteDocument,
  isPending,
  listDocuments,
  rejectionReason,
  statusDetail,
  uploadDocuments,
  type DocumentRow,
  type UploadState,
} from './documents'

const fake = vi.hoisted(() => ({ request: vi.fn() }))

vi.mock('./api', () => ({ request: fake.request }))

const file = (name: string, size = 10) => new File([new Uint8Array(size)], name)

async function run(files: File[]) {
  const states: UploadState[] = []
  await uploadDocuments(files, 'session-1', (i, s) => (states[i] = s))
  return states
}

beforeEach(() => fake.request.mockReset().mockResolvedValue({}))

describe('checks before upload', () => {
  it('rejects a wrong type, an empty file and one over 20 MB', async () => {
    const states = await run([file('a.exe'), file('b.txt', 0), file('c.pdf', 20 * 1024 * 1024 + 1)])
    expect(states.map((s) => s.state)).toEqual(['failed', 'failed', 'failed'])
    expect(fake.request).not.toHaveBeenCalled()
  })

  it('accepts exactly 20 MB and upper-case extensions', () => {
    expect(rejectionReason(file('A.PDF', 20 * 1024 * 1024))).toBeNull()
  })
})

describe('upload', () => {
  it('sends one form with the file per request', async () => {
    await run([file('a.txt'), file('b.md')])

    const sent = fake.request.mock.calls.map(([method, path, form]) => [
      method,
      path,
      (form.get('file') as File).name,
    ])
    expect(sent).toEqual([
      ['POST', '/api/sessions/session-1/documents', 'a.txt'],
      ['POST', '/api/sessions/session-1/documents', 'b.md'],
    ])
  })

  it('keeps going when one file fails, and shows why', async () => {
    fake.request.mockRejectedValueOnce(new Error('Too many uploads. Please wait a minute.'))
    const states = await run([file('a.txt'), file('b.txt'), file('c.txt'), file('d.txt')])
    expect(states.map((s) => s.state)).toEqual(['failed', 'done', 'done', 'done'])
    expect(states[0]).toMatchObject({ reason: 'Too many uploads. Please wait a minute.' })
  })

  it('runs at most 3 uploads at once, across batches', async () => {
    let running = 0
    let peak = 0
    fake.request.mockImplementation(async () => {
      peak = Math.max(peak, ++running)
      await new Promise((resolve) => setTimeout(resolve, 5))
      running--
    })
    const batch = () => Array.from({ length: 5 }, (_, i) => file(`${i}.txt`))
    await Promise.all([run(batch()), run(batch())])
    expect(fake.request).toHaveBeenCalledTimes(10)
    expect(peak).toBe(3)
  })
})

describe('list and delete', () => {
  it('asks the API', async () => {
    fake.request.mockResolvedValue({ items: [{ id: 'doc-1' }], total: 1 })

    expect(await listDocuments('session-1')).toEqual([{ id: 'doc-1' }])
    await deleteDocument('doc-1')

    expect(fake.request.mock.calls).toEqual([
      ['GET', '/api/sessions/session-1/documents?limit=100'],
      ['DELETE', '/api/documents/doc-1'],
    ])
  })
})

describe('status on the documents page', () => {
  const row = (status: string, changes: Partial<DocumentRow> = {}): DocumentRow => ({
    id: 'doc-1',
    file_name: 'a.txt',
    created_at: '2026-01-01T00:00:00Z',
    chunk_count: null,
    error: null,
    status,
    ...changes,
  })

  it('keeps refreshing only while something is waiting or processing', () => {
    expect(isPending([row('ready'), row('uploaded')])).toBe(true)
    expect(isPending([row('processing')])).toBe(true)
    expect(isPending([row('ready'), row('failed')])).toBe(false)
    expect(isPending([])).toBe(false)
  })

  it('shows chunks when ready and the error only when failed', () => {
    expect(statusDetail(row('ready', { chunk_count: 13 }))).toBe('13 chunks')
    expect(statusDetail(row('ready', { chunk_count: 1 }))).toBe('1 chunk')
    expect(statusDetail(row('failed', { error: 'This file is empty.' }))).toBe('This file is empty.')
    expect(statusDetail(row('uploaded', { error: 'Something went wrong.' }))).toBe('')
    expect(statusDetail(row('processing'))).toBe('')
  })
})

describe('download and process again', () => {
  it('asks the API', async () => {
    fake.request.mockResolvedValue({ url: 'https://files.test/x', expires_in: 60 })

    expect(await downloadLink('doc-1')).toBe('https://files.test/x')
    await reprocessDocument('doc-1')

    expect(fake.request.mock.calls).toEqual([
      ['GET', '/api/documents/doc-1/download'],
      ['POST', '/api/documents/doc-1/ingest'],
    ])
  })

  it('offers to process again only a finished document', () => {
    const can = (status: string) => canReprocess({ status } as DocumentRow)
    expect(['uploaded', 'processing', 'ready', 'failed'].map(can)).toEqual([false, false, true, true])
  })
})

describe('how a document is described', () => {
  const now = new Date(2026, 11, 24, 18, 0)
  const at = (day: number, hour: number) => new Date(2026, 11, day, hour, 10).toISOString()

  it('shows the time today, then "Yesterday", then the date', () => {
    expect(formatAdded(at(24, 16), now)).toMatch(/^Today, (4|16):10/)
    expect(formatAdded(at(23, 23), now)).toBe('Yesterday')
    expect(formatAdded(at(22, 9), now)).toMatch(/22/)
    expect(formatAdded(at(22, 9), now)).toMatch(/2026/)
  })

  it('calls an uploaded document "Waiting"', () => {
    expect(['uploaded', 'processing', 'ready', 'failed'].map(statusLabel)).toEqual([
      'Waiting',
      'Processing',
      'Ready',
      'Failed',
    ])
  })
})
