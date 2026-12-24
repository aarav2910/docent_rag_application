import type { User } from '@supabase/supabase-js'
import { useState } from 'react'
import { supabase } from '../lib/supabase'
import Chat from './Chat'
import DocumentTable from './DocumentTable'
import SessionPicker from './SessionPicker'
import Uploader from './Uploader'

export default function DocumentsPage({ user }: { user: User }) {
  const [error, setError] = useState('')
  const [sessionId, setSessionId] = useState('')
  const [uploadCount, setUploadCount] = useState(0)
  const [tab, setTab] = useState<'documents' | 'chat'>('documents')

  async function signOut() {
    // 'local' signs out this browser only, not the user's other devices.
    const { error } = await supabase.auth.signOut({ scope: 'local' })
    if (error) setError(error.message)
  }

  return (
    <>
      <header className="topbar">
        <strong>Documents</strong>
        <span className="muted email">{user.email}</span>
        <button onClick={signOut}>Sign out</button>
      </header>
      <main className="page">
      {error && <p role="alert" className="alert">{error}</p>}
      <SessionPicker selectedId={sessionId} onSelect={setSessionId} />
      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={tab === 'documents'} onClick={() => setTab('documents')}>
          Documents
        </button>
        <button role="tab" aria-selected={tab === 'chat'} onClick={() => setTab('chat')}>
          Chat
        </button>
      </div>
      {/* Both stay loaded, so switching tabs loses no upload or pending answer. */}
      <div className="panel" hidden={tab !== 'documents'}>
        <Uploader sessionId={sessionId} onUploaded={() => setUploadCount((n) => n + 1)} />
        {sessionId && <DocumentTable key={sessionId} sessionId={sessionId} reloadKey={uploadCount} />}
      </div>
      <div className="panel" hidden={tab !== 'chat'}>
        {sessionId && <Chat key={sessionId} sessionId={sessionId} active={tab === 'chat'} />}
      </div>
      </main>
    </>
  )
}
