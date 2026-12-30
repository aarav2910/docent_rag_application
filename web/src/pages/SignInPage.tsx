import { useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { supabase } from '../lib/supabase'
import ThemeSwitch from './ThemeSwitch'

/** A still picture of what the app does. Nothing in it can be clicked. */
function Example() {
  return (
    <aside className="example" aria-labelledby="example-label">
      <div>
        <p id="example-label" className="muted">
          Example
        </p>
        <p className="example-question">How many sick days do I get?</p>
        <p>
          You get 10 sick days per year <span className="marker">1</span>.
        </p>
        <p className="example-source">
          <span className="marker">1</span> handbook.pdf, page 12
        </p>
      </div>
    </aside>
  )
}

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
    <div className="auth">
      <main className="auth-form">
        <strong className="brand">Docent</strong>
        <p className="muted">
          Docent answers questions about your documents and cites the passages it used.{' '}
          <a href="https://github.com/aarav2910/docent_rag_application">View on GitHub</a>
        </p>
        <h1>{isSignUp ? 'Create account' : 'Sign in'}</h1>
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
            {busy ? 'Please wait…' : isSignUp ? 'Create account' : 'Sign in'}
          </button>
        </form>
        <p className="muted switch">
          {isSignUp ? 'Have an account? ' : 'New here? '}
          <Link to={isSignUp ? '/sign-in' : '/sign-up'}>
            {isSignUp ? 'Sign in' : 'Create account'}
          </Link>
        </p>
        <ThemeSwitch />
      </main>
      <Example />
    </div>
  )
}
