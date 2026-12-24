import type { Session } from '@supabase/supabase-js'
import { useEffect, useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { supabase } from './lib/supabase'
import DocumentsPage from './pages/DocumentsPage'
import SignInPage from './pages/SignInPage'

export default function App() {
  // undefined = still reading the saved sign-in, null = signed out
  const [session, setSession] = useState<Session | null | undefined>(undefined)

  useEffect(() => {
    // Fires once with the saved sign-in, then on every sign in and sign out.
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next))
    return () => data.subscription.unsubscribe()
  }, [])

  if (session === undefined) return <p className="loading">Loading…</p>

  return (
    <Routes>
      {['/sign-in', '/sign-up'].map((path) => (
        <Route
          key={path}
          path={path}
          element={session ? <Navigate to="/" replace /> : <SignInPage key={path} />}
        />
      ))}
      <Route
        path="/"
        element={session ? <DocumentsPage user={session.user} /> : <Navigate to="/sign-in" replace />}
      />
      <Route path="*" element={<Navigate to={session ? '/' : '/sign-in'} replace />} />
    </Routes>
  )
}
