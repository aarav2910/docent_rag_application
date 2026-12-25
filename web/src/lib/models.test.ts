import { beforeEach, describe, expect, it, vi } from 'vitest'
import { loadModels, modelChoice, saveModels, type ModelSettings } from './models'

const store = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => store.get(key) ?? null,
  setItem: (key: string, value: string) => store.set(key, value),
})

beforeEach(() => store.clear())

const own: ModelSettings = {
  active: 'gemini',
  saved: { gemini: { apiKey: 'k', model: 'gemini-3.8-flash' } },
}

describe('model settings', () => {
  it('uses the free model until the user chooses', () => {
    expect(modelChoice(loadModels('u1'))).toBeUndefined()
  })

  it('keeps the keys of each user apart', () => {
    saveModels('u1', own)
    expect(loadModels('u1')).toEqual(own)
    expect(loadModels('u2').saved).toEqual({})
  })

  it('sends the chosen provider, model and key', () => {
    expect(modelChoice(own)).toEqual({ provider: 'gemini', name: 'gemini-3.8-flash', api_key: 'k' })
    expect(modelChoice({ ...own, active: 'free' })).toBeUndefined()
  })
})
