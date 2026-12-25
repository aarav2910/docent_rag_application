import { supabase } from './supabase'

/** An error from the API. `code` says what happened; `message` can be shown. */
export class ApiError extends Error {
  code: string

  constructor(code: string, message: string) {
    super(message)
    this.code = code
  }
}

/** Signing out this browser makes App show the sign-in page. */
async function signedOut(): Promise<ApiError> {
  await supabase.auth.signOut({ scope: 'local' })
  return new ApiError('NOT_SIGNED_IN', 'Please sign in.')
}

function failure(payload: { code?: string; message?: string } | undefined): ApiError {
  return new ApiError(payload?.code ?? 'INTERNAL_ERROR', payload?.message ?? 'Something went wrong.')
}

/** Sends one request as the signed-in user. */
async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const base = import.meta.env.VITE_API_URL
  if (!base) throw new Error('Set VITE_API_URL in web/.env.local')

  // Read every time: the token expires and Supabase renews it.
  const { data } = await supabase.auth.getSession()
  if (!data.session) throw await signedOut()

  const headers: Record<string, string> = { Authorization: `Bearer ${data.session.access_token}` }
  // For a form the browser sets the type itself, with the boundary between parts.
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'

  let response: Response
  try {
    response = await fetch(`${base}${path}`, {
      method,
      headers,
      body: isForm ? body : body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('UNREACHABLE', 'Cannot reach the server.')
  }
  if (response.status === 401) throw await signedOut()
  return response
}

/** Calls the API as the signed-in user. */
export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await send(method, path, body)
  if (response.status === 204) return undefined as T

  const payload = await response.json().catch(() => null)
  if (!response.ok || payload === null) throw failure(payload?.error)
  return payload as T
}

/**
 * Posts to an endpoint that answers with one JSON object a line, and yields each
 * as it arrives. An error before the first line is thrown as `request` throws it.
 */
export async function* requestLines<T>(path: string, body: unknown): AsyncGenerator<T> {
  const response = await send('POST', path, body)
  if (!response.ok || !response.body) {
    const payload = await response.json().catch(() => null)
    throw failure(payload?.error)
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffered = ''
  try {
    while (true) {
      const { value, done } = await reader.read().catch(() => {
        throw new ApiError('UNREACHABLE', 'The connection to the server was lost.')
      })
      if (done) return
      // A piece can end inside a line, so the last one is kept until it is complete.
      const lines = (buffered + value).split('\n')
      buffered = lines.pop()!
      for (const line of lines) yield JSON.parse(line) as T
    }
  } finally {
    // Also reached when the caller stops early. A broken stream has nothing to stop.
    reader.cancel().catch(() => {})
  }
}
