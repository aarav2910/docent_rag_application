import { beforeEach, describe, expect, it, vi } from 'vitest'
import { request, requestLines } from './api'

const fake = vi.hoisted(() => ({ getSession: vi.fn(), signOut: vi.fn(), fetch: vi.fn() }))

vi.mock('./supabase', () => ({
  supabase: { auth: { getSession: fake.getSession, signOut: fake.signOut } },
}))

const signedIn = (token: string) => ({ data: { session: { access_token: token } } })
const reply = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status })

beforeEach(() => {
  vi.stubEnv('VITE_API_URL', 'http://api.test')
  vi.stubGlobal('fetch', fake.fetch)
  fake.fetch.mockReset().mockImplementation(async () => reply(200, { ok: true }))
  fake.getSession.mockReset().mockResolvedValue(signedIn('token-1'))
  fake.signOut.mockReset().mockResolvedValue({ error: null })
})

describe('request', () => {
  it('sends the current token with every request', async () => {
    fake.getSession.mockResolvedValueOnce(signedIn('old')).mockResolvedValueOnce(signedIn('new'))

    await request('GET', '/api/me')
    await request('POST', '/api/sessions', { title: 'x' })

    const [first, second] = fake.fetch.mock.calls
    expect(first[0]).toBe('http://api.test/api/me')
    expect(first[1].headers).toEqual({ Authorization: 'Bearer old' })
    expect(second[1]).toEqual({
      method: 'POST',
      headers: { Authorization: 'Bearer new', 'Content-Type': 'application/json' },
      body: '{"title":"x"}',
    })
  })

  it('sends a form as it is, leaving its type to the browser', async () => {
    const form = new FormData()

    await request('POST', '/api/sessions/1/documents', form)

    const [, options] = fake.fetch.mock.calls[0]
    expect(options.body).toBe(form)
    expect(options.headers).toEqual({ Authorization: 'Bearer token-1' })
  })

  it('accepts an empty 204 answer', async () => {
    fake.fetch.mockResolvedValue(reply(204))
    await expect(request('DELETE', '/api/sessions/1')).resolves.toBeUndefined()
  })

  it('signs this browser out on 401', async () => {
    fake.fetch.mockResolvedValue(reply(401, { error: { code: 'NOT_SIGNED_IN', message: 'x' } }))

    await expect(request('GET', '/api/me')).rejects.toMatchObject({ code: 'NOT_SIGNED_IN' })
    expect(fake.signOut).toHaveBeenCalledWith({ scope: 'local' })
  })

  it('does not call the API without a token', async () => {
    fake.getSession.mockResolvedValue({ data: { session: null } })

    await expect(request('GET', '/api/me')).rejects.toMatchObject({ code: 'NOT_SIGNED_IN' })
    expect(fake.fetch).not.toHaveBeenCalled()
    expect(fake.signOut).toHaveBeenCalled()
  })

  it("shows the API's message and code", async () => {
    const error = { code: 'RATE_LIMITED', message: 'Please wait a minute.' }
    fake.fetch.mockResolvedValue(reply(429, { error }))

    await expect(request('GET', '/api/me')).rejects.toMatchObject(error)
    expect(fake.signOut).not.toHaveBeenCalled()
  })

  it('copes with an answer that is not from the API', async () => {
    fake.fetch.mockResolvedValue(new Response('<html>', { status: 502 }))

    await expect(request('GET', '/api/me')).rejects.toMatchObject({
      message: 'Something went wrong.',
    })
  })

  it('says when the server cannot be reached', async () => {
    fake.fetch.mockRejectedValue(new TypeError('Failed to fetch'))

    await expect(request('GET', '/api/me')).rejects.toMatchObject({
      message: 'Cannot reach the server.',
    })
  })
})

const streamed = (...pieces: string[]) =>
  new Response(
    new ReadableStream({
      start(controller) {
        for (const piece of pieces) controller.enqueue(new TextEncoder().encode(piece))
        controller.close()
      },
    }),
  )

async function collect() {
  const lines: unknown[] = []
  for await (const line of requestLines('/api/x', { a: 1 })) lines.push(line)
  return lines
}

describe('requestLines', () => {
  it('parses only complete lines, however the pieces arrive', async () => {
    fake.fetch.mockResolvedValue(streamed('{"n":', '1}\n{"n":2}\n{"n"', ':3}\n'))

    await expect(collect()).resolves.toEqual([{ n: 1 }, { n: 2 }, { n: 3 }])
  })

  it('reports an error before the stream as request does', async () => {
    const error = { code: 'RATE_LIMITED', message: 'Please wait a minute.' }
    fake.fetch.mockResolvedValue(reply(429, { error }))

    await expect(collect()).rejects.toMatchObject(error)
  })

  it('signs this browser out on 401', async () => {
    fake.fetch.mockResolvedValue(reply(401))

    await expect(collect()).rejects.toMatchObject({ code: 'NOT_SIGNED_IN' })
    expect(fake.signOut).toHaveBeenCalled()
  })
})
