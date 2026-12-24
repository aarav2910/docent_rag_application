import { beforeEach, describe, expect, it, vi } from 'vitest'
import { deleteSession, loadSessions, renameSession } from './sessions'

const fake = vi.hoisted(() => ({ request: vi.fn() }))

vi.mock('./api', () => ({ request: fake.request }))

const session = (title: string) => ({ id: title, title, created_at: '2026-01-01T00:00:00Z' })

beforeEach(() => fake.request.mockReset())

describe('sessions', () => {
  it('returns the list without creating anything', async () => {
    fake.request.mockResolvedValue({ items: [session('b'), session('a')], total: 2 })

    expect((await loadSessions()).map((s) => s.title)).toEqual(['b', 'a'])
    expect(fake.request.mock.calls).toEqual([['GET', '/api/sessions?limit=100']])
  })

  it('creates "My session" only once when there is none', async () => {
    fake.request.mockImplementation(async (method: string) =>
      method === 'GET' ? { items: [], total: 0 } : session('My session'),
    )

    const [first, second] = await Promise.all([loadSessions(), loadSessions()])

    expect(first).toBe(second)
    expect(fake.request.mock.calls).toEqual([
      ['GET', '/api/sessions?limit=100'],
      ['POST', '/api/sessions', { title: 'My session' }],
    ])
  })

  it('renames and deletes by id', async () => {
    await renameSession('one', 'New name')
    await deleteSession('one')

    expect(fake.request.mock.calls).toEqual([
      ['PATCH', '/api/sessions/one', { title: 'New name' }],
      ['DELETE', '/api/sessions/one'],
    ])
  })
})
