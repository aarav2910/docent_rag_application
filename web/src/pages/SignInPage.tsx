import { useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { supabase } from '../lib/supabase'

export default function SignInPage() {
  const isSignUp = useLocation().pathname === '/sign-up'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const credentials = { email, password }
      const { data, error } = isSignUp
        ? await supabase.auth.signUp({
            ...credentials,
            options: { emailRedirectTo: window.location.origin },
          })
        : await supabase.auth.signInWithPassword(credentials)
      if (error) setError(error.message)
      // No session after sign up means Supabase wants the email confirmed first.
      else if (!data.session) setNotice('Check your email to confirm your account, then sign in.')
    } catch {
      setError('Could not reach the server. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth">
      <div className="card">
        <h1>{isSignUp ? 'Create your account' : 'Welcome back'}</h1>
        <p className="muted">
          {isSignUp ? 'Sign up to start uploading documents.' : 'Sign in to see your documents.'}
        </p>
        <form onSubmit={submit}>
          <label>
            Email
            <input
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label>
            Password
            <input
              type="password"
              autoComplete={isSignUp ? 'new-password' : 'current-password'}
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {error && <p role="alert" className="alert">{error}</p>}
          {notice && <p role="status" className="notice">{notice}</p>}
          <button className="primary" disabled={busy}>
            {busy ? 'Please wait…' : isSignUp ? 'Sign up' : 'Sign in'}
          </button>
        </form>
        <p className="muted switch">
          {isSignUp ? 'Have an account? ' : 'No account? '}
          <Link to={isSignUp ? '/sign-in' : '/sign-up'}>{isSignUp ? 'Sign in' : 'Sign up'}</Link>
        </p>
      </div>
    </main>
  )
}
