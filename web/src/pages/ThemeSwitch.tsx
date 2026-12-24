import { useEffect, useState } from 'react'
import { chooseTheme, isDark, systemDark } from '../lib/theme'

export default function ThemeSwitch() {
  const [dark, setDark] = useState(isDark)

  // Keeps up with the system setting while the user has not chosen.
  useEffect(() => {
    const system = systemDark()
    const changed = () => setDark(isDark())
    system.addEventListener('change', changed)
    return () => system.removeEventListener('change', changed)
  }, [])

  return (
    <button
      type="button"
      role="switch"
      aria-checked={dark}
      className="theme-switch"
      onClick={() => {
        chooseTheme(!dark)
        setDark(!dark)
      }}
    >
      Dark mode
      <span className="track" aria-hidden="true" />
    </button>
  )
}
