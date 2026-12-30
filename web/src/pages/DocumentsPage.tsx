import type { User } from '@supabase/supabase-js'
import { useEffect, useRef, useState } from 'react'
import { deleteAccount } from '../lib/account'
import { loadModels, modelChoice, saveModels, type ModelSettings } from '../lib/models'
import { supabase } from '../lib/supabase'
import { SLOW_MESSAGE } from '../lib/useSlow'
import Chat from './Chat'
import DocumentTable from './DocumentTable'
import ModelPicker from './ModelPicker'
import SessionPicker from './SessionPicker'
import ThemeSwitch from './ThemeSwitch'
import Uploader from './Uploader'

export default function DocumentsPage({ user }: { user: User }) {
  const [error, setError] = useState('')
  const [sessionId, setSessionId] = useState('')
  const [slow, setSlow] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [uploadCount, setUploadCount] = useState(0)
  const [models, setModels] = useState(() => loadModels(user.id))
  const [tab, setTab] = useState<'documents' | 'chat'>('documents')
  // Only matters on small screens, where the sidebar is closed until asked for.
  const [menuOpen, setMenuOpen] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)
  const sidebar = useRef<HTMLElement>(null)

  function closeMenu() {
    setMenuOpen(false)
    // Once the sidebar is hidden, keyboard users continue from the menu button.
    requestAnimationFrame(() => menuButton.current?.focus())
  }

  useEffect(() => {
    if (!menuOpen) return
    sidebar.current?.focus()
    // A wider window shows the sidebar anyway, so the drawer is no longer open.
    const wide = window.matchMedia('(min-width: 900px)')
    const widened = () => wide.matches && setMenuOpen(false)
    wide.addEventListener('change', widened)
    const escape = (e: KeyboardEvent) => e.key === 'Escape' && closeMenu()
    window.addEventListener('keydown', escape)
    return () => {
      wide.removeEventListener('change', widened)
      window.removeEventListener('keydown', escape)
    }
  }, [menuOpen])

  function show(next: 'documents' | 'chat') {
    setTab(next)
    if (menuOpen) closeMenu()
  }

  function changeModels(next: ModelSettings) {
    setModels(next)
    saveModels(user.id, next)
  }

  async function signOut() {
    // 'local' signs out this browser only, not the user's other devices.
    const { error } = await supabase.auth.signOut({ scope: 'local' })
    if (error) setError(error.message)
  }

  async function removeAccount() {
    const answer = window.prompt(
      'This deletes your account, documents and chat history for good. Type DELETE to confirm.',
    )
    if (answer === null) return
    if (answer.trim() !== 'DELETE') {
      setError('Your account was not deleted. Type DELETE to confirm.')
      return
    }
    setDeleting(true)
    setError('')
    try {
      await deleteAccount(user.id)
    } catch (e) {
      setError(`Could not delete your account: ${(e as Error).message}`)
      setDeleting(false)
    }
  }

  return (
    <div className="shell">
      <div className="mobile-bar" inert={menuOpen}>
        <button
          ref={menuButton}
          aria-expanded={menuOpen}
          aria-controls="sidebar"
          onClick={() => setMenuOpen(true)}
        >
          Menu
        </button>
        <strong className="brand">Docent</strong>
      </div>
      {menuOpen && <div className="backdrop" onClick={closeMenu} />}
      <aside
        id="sidebar"
        ref={sidebar}
        tabIndex={-1}
        className={menuOpen ? 'sidebar open' : 'sidebar'}
      >
        <div className="sidebar-head">
          <strong className="brand">Docent</strong>
          <button className="close-menu" onClick={closeMenu}>
            Close
          </button>
        </div>
        <SessionPicker
          selectedId={sessionId}
          onSelect={setSessionId}
          onSlow={setSlow}
          onPick={() => menuOpen && closeMenu()}
          onError={() => window.matchMedia('(max-width: 899px)').matches && setMenuOpen(true)}
        />
        <nav aria-label="Pages">
          <h2>Pages</h2>
          <button
            className="side-item"
            aria-current={tab === 'documents' ? 'page' : undefined}
            onClick={() => show('documents')}
          >
            Documents
          </button>
          <button
            className="side-item"
            aria-current={tab === 'chat' ? 'page' : undefined}
            onClick={() => show('chat')}
          >
            Chat
          </button>
          <ModelPicker settings={models} onChange={changeModels} />
        </nav>
        <div className="account">
          <span className="muted email" title={user.email}>
            {user.email}
          </span>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <ThemeSwitch />
          <button onClick={signOut} disabled={deleting}>
            Sign out
          </button>
          <button className="danger" onClick={removeAccount} disabled={deleting}>
            {deleting ? 'Deleting…' : 'Delete account'}
          </button>
        </div>
      </aside>
      <main className="page" inert={menuOpen}>
        {slow && (
          <p role="status" className="empty">
            {SLOW_MESSAGE}
          </p>
        )}
        {/* Both stay loaded, so switching pages loses no upload or pending answer. */}
        <div className="panel" hidden={tab !== 'documents'}>
          <Uploader sessionId={sessionId} onUploaded={() => setUploadCount((n) => n + 1)} />
          {sessionId && (
            <DocumentTable key={sessionId} sessionId={sessionId} reloadKey={uploadCount} />
          )}
        </div>
        <div className="panel chat-panel" hidden={tab !== 'chat'}>
          <h1>Chat</h1>
          {sessionId && <Chat
              key={sessionId}
              sessionId={sessionId}
              active={tab === 'chat'}
              model={modelChoice(models)}
              onShowDocuments={() => show('documents')}
            />}
        </div>
      </main>
    </div>
  )
}
