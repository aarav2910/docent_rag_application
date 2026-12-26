import type { Session } from '@supabase/supabase-js'
import { useEffect, useState } from 'react'
import { Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { supabase } from './lib/supabase'
import DocumentsPage from './pages/DocumentsPage'
import { ForgotPassword, ResetPassword } from './pages/PasswordPages'
import SignInPage from './pages/SignInPage'

export default function App() {
  // undefined = still reading the saved sign-in, null = signed out
  const [session, setSession] = useState<Session | null | undefined>(undefined)

  const navigate = useNavigate()

  useEffect(() => {
    // Fires once with the saved sign-in, then on every sign in and sign out.
    const { data } = supabase.auth.onAuthStateChange((event, next) => {
      setSession(next)
      // Also if the reset link landed somewhere else on the site.
      if (event === 'PASSWORD_RECOVERY') navigate('/reset-password', { replace: true })
    })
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
        path="/forgot-password"
        element={session ? <Navigate to="/" replace /> : <ForgotPassword />}
      />
      {/* Without a sign-in the link was old or already used, so offer a new one. */}
      <Route
        path="/reset-password"
        element={session ? <ResetPassword /> : <Navigate to="/forgot-password" replace />}
      />
      <Route
        path="/"
        element={session ? <DocumentsPage user={session.user} /> : <Navigate to="/sign-in" replace />}
      />
      <Route path="*" element={<Navigate to={session ? '/' : '/sign-in'} replace />} />
    </Routes>
  )
}
