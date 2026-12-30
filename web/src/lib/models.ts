/**
 * Which model answers: the app's free one, or the user's own with their key.
 * Keys stay in this browser, and are sent only with the user's own questions.
 */
export type ProviderId = 'openai' | 'gemini' | 'anthropic'

export type Provider = {
  id: ProviderId
  label: string
  /** Suggestions. The first is used until the user types another. */
  models: string[]
  keysUrl: string
}

export const PROVIDERS: Provider[] = [
  {
    id: 'openai',
    label: 'ChatGPT',
    models: ['gpt-6.2-sol', 'gpt-6.3-astra', 'gpt-6.1-terra', 'gpt-6-luna'],
    keysUrl: 'https://platform.openai.com/api-keys',
  },
  {
    id: 'gemini',
    label: 'Gemini',
    models: ['gemini-3.8-flash', 'gemini-3.6-flash', 'gemini-3.5-flash-lite'],
    keysUrl: 'https://aistudio.google.com/apikey',
  },
  {
    id: 'anthropic',
    label: 'Claude',
    models: ['claude-sonnet-5-6', 'claude-opus-5-6', 'claude-haiku-5-5', 'claude-fable-5-2'],
    keysUrl: 'https://platform.claude.com/settings/keys',
  },
]

export type Saved = { apiKey: string; model: string }

export type ModelSettings = {
  active: ProviderId | 'free'
  saved: Partial<Record<ProviderId, Saved>>
}

/** What the API is sent for a question asked with the user's own key. */
export type ModelChoice = { provider: ProviderId; name: string; api_key: string }

const free = (): ModelSettings => ({ active: 'free', saved: {} })

// One entry per user, so another account on this browser does not get the keys.
const storageKey = (userId: string) => `models:${userId}`

export function loadModels(userId: string): ModelSettings {
  try {
    const stored = JSON.parse(localStorage.getItem(storageKey(userId)) ?? 'null')
    return stored?.saved ? stored : free()
  } catch {
    // Storage can be blocked. The free model then applies.
    return free()
  }
}

export function saveModels(userId: string, settings: ModelSettings) {
  try {
    localStorage.setItem(storageKey(userId), JSON.stringify(settings))
  } catch {
    // The choice then lasts until the page is reloaded.
  }
}

export function forgetModels(userId: string) {
  try {
    localStorage.removeItem(storageKey(userId))
  } catch {
    // Storage can be blocked, and then nothing was saved.
  }
}

/** Undefined means the free model. */
export function modelChoice({ active, saved }: ModelSettings): ModelChoice | undefined {
  if (active === 'free') return undefined
  const own = saved[active]
  return own && { provider: active, name: own.model, api_key: own.apiKey }
}

export const providerLabel = (id: ProviderId | 'free') =>
  PROVIDERS.find((p) => p.id === id)?.label ?? 'Free'
