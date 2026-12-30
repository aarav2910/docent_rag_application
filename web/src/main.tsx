import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import '@fontsource-variable/bricolage-grotesque'
import '@fontsource-variable/schibsted-grotesk'
import { applySavedTheme } from './lib/theme'
import './styles.css'

applySavedTheme()

// Wakes a sleeping API early. Nothing waits for it, and a failure shows up later.
const api = import.meta.env.VITE_API_URL
if (api) fetch(`${api}/health`).catch(() => {})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
)
