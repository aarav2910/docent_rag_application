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

/** Calls the API as the signed-in user. */
export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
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
  if (response.status === 204) return undefined as T

  const payload = await response.json().catch(() => null)
  if (!response.ok || payload === null) {
    const error = payload?.error
    throw new ApiError(error?.code ?? 'INTERNAL_ERROR', error?.message ?? 'Something went wrong.')
  }
  return payload as T
}
