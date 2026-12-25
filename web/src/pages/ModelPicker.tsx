import { useRef, useState, type FormEvent } from 'react'
import { createPortal } from 'react-dom'
import { PROVIDERS, providerLabel, type ModelSettings, type ProviderId } from '../lib/models'

type Props = { settings: ModelSettings; onChange: (settings: ModelSettings) => void }

/** The sidebar button that says which model answers, and the dialog to change it. */
export default function ModelPicker({ settings, onChange }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  // What the dialog shows. Nothing changes until Save.
  const [active, setActive] = useState<ProviderId | 'free'>('free')
  const [apiKey, setApiKey] = useState('')
  const [model, setModel] = useState('')
  const provider = PROVIDERS.find((p) => p.id === active)

  function choose(next: ProviderId | 'free') {
    const found = PROVIDERS.find((p) => p.id === next)
    const saved = found && settings.saved[found.id]
    setActive(next)
    setApiKey(saved?.apiKey ?? '')
    setModel(saved?.model ?? found?.models[0] ?? '')
  }

  function open() {
    choose(settings.active)
    dialog.current?.showModal()
  }

  function save(event: FormEvent) {
    event.preventDefault()
    const saved = provider
      ? { ...settings.saved, [provider.id]: { apiKey: apiKey.trim(), model: model.trim() } }
      : settings.saved
    onChange({ active, saved })
    dialog.current?.close()
  }

  function removeKey(id: ProviderId) {
    const saved = { ...settings.saved }
    delete saved[id]
    onChange({ active: settings.active === id ? 'free' : settings.active, saved })
    setApiKey('')
  }

  return (
    <>
      <button type="button" className="side-item" aria-haspopup="dialog" onClick={open}>
        Model: {providerLabel(settings.active)}
      </button>
      {/* Outside the sidebar, which is hidden on small screens once it closes. */}
      {createPortal(
        <dialog ref={dialog} className="models" aria-labelledby="models-title">
          <form onSubmit={save}>
            <h2 id="models-title">Model</h2>
            <fieldset>
              <legend className="hidden">Which model answers</legend>
              {[{ id: 'free' as const, label: 'Free' }, ...PROVIDERS].map(({ id, label }) => (
                <label key={id}>
                  <input
                    type="radio"
                    name="provider"
                    checked={active === id}
                    onChange={() => choose(id)}
                  />
                  {label}
                </label>
              ))}
            </fieldset>
            {provider ? (
              <>
                <label>
                  {provider.label} API key
                  <input
                    type="password"
                    autoComplete="off"
                    required
                    pattern="\s*[!-~]+\s*"
                    maxLength={500}
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                  />
                </label>
                <label>
                  Model name
                  <input
                    list="model-names"
                    required
                    pattern="\s*[A-Za-z0-9._:\/\-]+\s*"
                    maxLength={100}
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                  />
                </label>
                <datalist id="model-names">
                  {provider.models.map((name) => (
                    <option key={name} value={name} />
                  ))}
                </datalist>
                <p className="muted">
                  <a href={provider.keysUrl} target="_blank" rel="noreferrer">
                    Get a key
                  </a>
                  . It is kept in this browser and sent with your questions, which your provider
                  may charge you for.
                </p>
              </>
            ) : (
              <p className="muted">The app's own model, with a daily number of free questions.</p>
            )}
            <div className="dialog-actions">
              {provider && settings.saved[provider.id] && (
                <button type="button" className="danger" onClick={() => removeKey(provider.id)}>
                  Remove key
                </button>
              )}
              <button type="button" onClick={() => dialog.current?.close()}>
                Cancel
              </button>
              <button className="primary">Save</button>
            </div>
          </form>
        </dialog>,
        document.body,
      )}
    </>
  )
}
