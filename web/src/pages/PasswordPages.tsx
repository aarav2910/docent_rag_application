import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { supabase } from '../lib/supabase'
import ThemeSwitch from './ThemeSwitch'

/** One field and one button, laid out as the sign-in page is. */
function PasswordForm({
  title,
  intro,
  button,
  submit,
  children,
}: {
  title: string
  intro: string
  button: string
  /** Returns a notice to show. Throws an error to show. */
  submit: () => Promise<string>
  children: ReactNode
}) {
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  async function send(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setNotice('')
    try {
      setNotice(await submit())
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth">
      <main className="auth-form">
        <strong>Documents</strong>
        <h1>{title}</h1>
        <p className="muted">{intro}</p>
        <form onSubmit={send}>
          {children}
          {error && <p role="alert" className="alert">{error}</p>}
          {notice && <p role="status" className="notice">{notice}</p>}
          <button className="primary" disabled={busy}>
            {busy ? 'Please wait…' : button}
          </button>
        </form>
        <p className="muted switch">
          <Link to="/sign-in">Back to sign in</Link>
        </p>
        <ThemeSwitch />
      </main>
    </div>
  )
}

export function ForgotPassword() {
  const [email, setEmail] = useState('')

  async function submit() {
    const { error } = await supabase.auth.resetPasswordForEmail(email, {
      redirectTo: `${window.location.origin}/reset-password`,
    })
    if (error) throw error
    // The same words whether or not there is such an account.
    return 'If there is an account for that email, a link to reset the password is on its way.'
  }

  return (
    <PasswordForm
      title="Forgot password"
      intro="We will email you a link to choose a new one. A link works once and expires."
      button="Send link"
      submit={submit}
    >
      <label>
        Email
        <input
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      </label>
    </PasswordForm>
  )
}

/** Reached from the emailed link, which signs the user in. */
export function ResetPassword() {
  const [password, setPassword] = useState('')
  const navigate = useNavigate()

  async function submit() {
    const { error } = await supabase.auth.updateUser({ password })
    if (error) throw error
    navigate('/', { replace: true })
    return ''
  }

  return (
    <PasswordForm
      title="Choose a new password"
      intro="You will stay signed in."
      button="Save password"
      submit={submit}
    >
      <label>
        New password
        <input
          type="password"
          autoComplete="new-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </label>
    </PasswordForm>
  )
}
